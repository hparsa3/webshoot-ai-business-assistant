from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .bank_reconciliation import bank_rows
from .database import get_db
from .inventory_api import LedgerDocument
from .pdf_reports import pdf_response
from .quebec_ledger import ledger_rows

router = APIRouter(prefix="/portal-admin/accountant", tags=["Accountant review"])


def review_period(db, start, end):
    if start > end:
        raise HTTPException(400, "Start date must be on or before end date.")
    rows = ledger_rows(db, start, end)
    ids = [r.id for r in rows]
    attached = set(db.scalars(select(LedgerDocument.entry_id).where(
        LedgerDocument.entry_id.in_(ids)).distinct()).all()) if ids else set()
    entries = []
    for r in rows:
        issues = []
        if not r.invoice_date:
            issues.append("Invoice date missing")
        if r.gst is None or r.qst is None:
            issues.append("GST/QST amounts incomplete")
        if r.currency != "CAD" and r.cad_rate is None:
            issues.append("CAD exchange rate missing")
        if r.tax_treatment in (None, "unreviewed") or r.federal_tax_type in (None, "unreviewed"):
            issues.append("Tax treatment needs review")
        if r.classification in (None, "unreviewed"):
            issues.append("Classification needs review")
        if r.entry_type == "purchase":
            if r.business_percent is None:
                issues.append("Business use percentage missing")
            if (r.gst and not r.gst_number) or (r.qst and not r.qst_number):
                issues.append("Tax registration number missing")
        if not r.receipt:
            issues.append("Invoice reference missing")
        if r.id not in attached:
            issues.append("Original document not attached")
        if issues:
            entries.append({"id": r.id, "name": r.item, "date": str(r.invoice_date or r.purchase_date),
                            "issues": issues})
    bank = [{"id": t.id, "name": t.description, "date": str(t.date), "account": t.account}
            for t in bank_rows(db, start, end) if t.status == "unmatched"]
    return {"start": str(start), "end": str(end), "entryCount": len(rows),
            "entries": entries, "unmatchedBank": bank}


@router.get("/review")
def accounting_review(start: date, end: date, db: Session = Depends(get_db)):
    return review_period(db, start, end)


@router.get("/review.pdf")
def accounting_review_pdf(start: date, end: date, db: Session = Depends(get_db)):
    review = review_period(db, start, end)
    sections = [("Ledger items to review", [
        f"{r['date']} | {r['name']} | {r['id']} | {'; '.join(r['issues'])}" for r in review["entries"]]),
        ("Unmatched bank transactions", [
        f"{r['date']} | {r['account']} | {r['name']} | {r['id']}" for r in review["unmatchedBank"]]),
        ("Scope", ["Recorded data only. An empty checklist does not establish tax compliance or filing readiness."])]
    return pdf_response("webshoot-review", "Accountant review checklist", f"{start} to {end}", sections)
