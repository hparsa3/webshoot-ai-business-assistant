import csv
import io
from datetime import date
from decimal import Decimal, DecimalException
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .bank_models import BankAudit, BankTransaction
from .database import get_db
from .inventory_api import CompanyPurchase, csv_text
from .pdf_reports import pdf_response
from .quebec_ledger import cad_value

router = APIRouter(prefix="/portal-admin/bank", tags=["Bank reconciliation"])


class ImportInput(BaseModel):
    account: str = Field(min_length=1, max_length=100)
    csv: str = Field(max_length=2_000_000)


class MatchInput(BaseModel):
    ledger_id: str = Field(min_length=1, max_length=36)


class IgnoreInput(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)


def signed_ledger_amount(entry):
    value = cad_value(entry.total, entry)
    if value is None:
        return None
    positive = (entry.entry_type == "sale") != (entry.document_type == "credit_note")
    return value if positive else -value


def transaction_json(t):
    return {"id": t.id, "account": t.account, "reference": t.reference, "date": t.date.isoformat(),
            "description": t.description, "amount": f"{t.amount:.2f}", "status": t.status,
            "ledger_id": t.ledger_id, "reason": t.reason}


def audit(db, t, action, details=None):
    db.add(BankAudit(transaction_id=t.id, action=action, details=details or {}))


def get_transaction(db, id, lock=False):
    query = select(BankTransaction).where(BankTransaction.id == id)
    if lock:
        query = query.with_for_update()
    t = db.scalar(query)
    if not t:
        raise HTTPException(404, "Bank transaction not found.")
    return t


def bank_rows(db, start=None, end=None, account=None):
    if start and end and start > end:
        raise HTTPException(400, "Start date must be on or before end date.")
    q = select(BankTransaction)
    if start:
        q = q.where(BankTransaction.date >= start)
    if end:
        q = q.where(BankTransaction.date <= end)
    if account:
        q = q.where(BankTransaction.account == account)
    return db.scalars(q.order_by(BankTransaction.date.desc(), BankTransaction.reference)).all()


@router.post("/import")
def import_bank(data: ImportInput, db: Session = Depends(get_db)):
    account = data.account.strip()
    if not account:
        raise HTTPException(422, "Enter an account label.")
    reader = csv.DictReader(io.StringIO(data.csv.lstrip("\ufeff")), strict=True)
    parsed = {}
    try:
        if reader.fieldnames != ["date", "description", "amount", "reference"]:
            raise HTTPException(422, "CSV headers must be date,description,amount,reference in that order.")
        for line, row in enumerate(reader, 2):
            if line > 10001:
                raise ValueError("Maximum 10,000 transactions per import.")
            if None in row or any(v is None for v in row.values()):
                raise ValueError(f"Invalid columns on line {line}.")
            day = date.fromisoformat(row["date"].strip())
            description, reference = row["description"].strip(), row["reference"].strip()
            amount = Decimal(row["amount"].strip())
            if (not description or len(description) > 500 or not reference or len(reference) > 200
                    or not amount.is_finite() or not amount or abs(amount) >= Decimal("1000000000000")
                    or amount != amount.quantize(Decimal(".01"))):
                raise ValueError(f"Invalid fields on line {line}.")
            value = (day, description, amount, reference)
            if reference in parsed and parsed[reference] != value:
                raise ValueError(f"Conflicting reference on line {line}.")
            parsed[reference] = value
    except (ValueError, DecimalException, csv.Error, OverflowError) as exc:
        raise HTTPException(422, "Invalid CSV: " + str(exc)) from exc
    if not parsed:
        raise HTTPException(422, "CSV contains no transactions.")
    existing = {r.reference: r for r in db.scalars(select(BankTransaction).where(
        BankTransaction.account == account, BankTransaction.reference.in_(list(parsed)))).all()}
    added = skipped = 0
    for ref, (day, description, amount, _) in parsed.items():
        if ref in existing:
            old = existing[ref]
            if (old.date, old.description, old.amount) != (day, description, amount):
                raise HTTPException(409, "A reference already exists with different data: " + ref)
            skipped += 1
            continue
        t = BankTransaction(id=str(uuid4()), account=account, reference=ref, date=day, description=description, amount=amount)
        db.add(t)
        audit(db, t, "imported", {"account": account, "reference": ref, "amount": str(amount)})
        added += 1
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Concurrent import detected. Please retry.") from exc
    return {"added": added, "skipped": skipped}


@router.get("/report")
def bank_report(start: date | None = None, end: date | None = None, account: str | None = None,
                db: Session = Depends(get_db)):
    rows = bank_rows(db, start, end, account)
    totals = {s: {"count": 0, "amount": Decimal(0)} for s in ("unmatched", "matched", "ignored")}
    for t in rows:
        totals[t.status]["count"] += 1
        totals[t.status]["amount"] += t.amount
    return {"transactions": [transaction_json(t) for t in rows],
            "totals": {k: {"count": v["count"], "amount": f"{v['amount']:.2f}"} for k, v in totals.items()}}


@router.get("/transactions/{id}/candidates")
def candidates(id: str, db: Session = Depends(get_db)):
    t = get_transaction(db, id)
    linked = select(BankTransaction.ledger_id).where(BankTransaction.ledger_id.is_not(None))
    entries = db.scalars(select(CompanyPurchase).where(CompanyPurchase.deleted_at.is_(None),
                         CompanyPurchase.id.not_in(linked))).all()
    return [{"id": p.id, "date": str(p.invoice_date or p.purchase_date), "description": p.item,
             "counterparty": p.vendor, "amount": f"{t.amount:.2f}"} for p in entries if signed_ledger_amount(p) == t.amount]


@router.post("/transactions/{id}/match")
def match_transaction(id: str, data: MatchInput, db: Session = Depends(get_db)):
    # Lock the ledger row first, in the same order as ledger edits.
    p = db.scalar(select(CompanyPurchase).where(CompanyPurchase.id == data.ledger_id).with_for_update())
    t = get_transaction(db, id, True)
    if not p or p.deleted_at:
        raise HTTPException(404, "Ledger entry not found.")
    if t.status != "unmatched" or db.scalar(select(BankTransaction.id).where(BankTransaction.ledger_id == p.id)):
        raise HTTPException(409, "Transaction or ledger entry is already reconciled.")
    if signed_ledger_amount(p) != t.amount:
        raise HTTPException(409, "Amounts must match exactly in CAD.")
    t.status, t.ledger_id = "matched", p.id
    audit(db, t, "matched", {"ledger_id": p.id, "amount": f"{t.amount:.2f}"})
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Ledger entry is already matched.") from exc
    return transaction_json(t)


@router.post("/transactions/{id}/ignore")
def ignore_transaction(id: str, data: IgnoreInput, db: Session = Depends(get_db)):
    t = get_transaction(db, id, True)
    if t.status != "unmatched" or not data.reason.strip():
        raise HTTPException(409, "Only unmatched transactions can be excluded with a reason.")
    t.status, t.reason = "ignored", data.reason.strip()
    audit(db, t, "ignored", {"reason": t.reason})
    db.commit()
    return transaction_json(t)


@router.post("/transactions/{id}/reset")
def reset_transaction(id: str, db: Session = Depends(get_db)):
    t = get_transaction(db, id, True)
    if t.status == "unmatched":
        raise HTTPException(409, "Transaction is already unmatched.")
    audit(db, t, "reset", {"previous_status": t.status, "ledger_id": t.ledger_id, "reason": t.reason})
    t.status, t.ledger_id, t.reason = "unmatched", None, None
    db.commit()
    return transaction_json(t)


@router.get("/transactions/{id}/audit")
def bank_audit(id: str, db: Session = Depends(get_db)):
    get_transaction(db, id)
    rows = db.scalars(select(BankAudit).where(BankAudit.transaction_id == id).order_by(BankAudit.created_at)).all()
    return [{"action": r.action, "at": r.created_at.isoformat(), "details": r.details} for r in rows]


@router.get("/report.csv")
def bank_csv(start: date | None = None, end: date | None = None, account: str | None = None, db: Session = Depends(get_db)):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(["Account", "Date", "Reference", "Description", "CAD amount", "Status", "Ledger ID", "Reason"])
    for t in bank_rows(db, start, end, account):
        writer.writerow([csv_text(t.account), str(t.date), csv_text(t.reference), csv_text(t.description),
                         f"{t.amount:.2f}", t.status, t.ledger_id, csv_text(t.reason or "")])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="webshoot-reconciliation.csv"', "Cache-Control": "no-store"})


@router.get("/report.pdf")
def bank_pdf(start: date | None = None, end: date | None = None, account: str | None = None, db: Session = Depends(get_db)):
    rows = bank_rows(db, start, end, account)
    sections = [(f"{t.date} | {t.account} | CAD {t.amount:.2f}", [
        f"{t.description} | Reference: {t.reference} | Status: {t.status}",
        f"Ledger ID: {t.ledger_id or '—'} | Reason: {t.reason or '—'}"]) for t in rows]
    return pdf_response("webshoot-reconciliation", "Bank reconciliation", f"{start or 'All dates'} to {end or 'All dates'} | CAD only", sections)


@router.get("/template.csv")
def bank_template():
    return Response("date,description,amount,reference\r\n", media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="bank-import-template.csv"', "Cache-Control": "no-store"})
