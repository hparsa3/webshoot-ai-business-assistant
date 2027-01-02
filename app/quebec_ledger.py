import csv
import hashlib
import io
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import PurePath

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .database import get_db
from .inventory_api import (CompanyPurchase, LedgerAudit, LedgerDocument, audit_entry, find_purchase, purchase_json)
from .pdf_reports import pdf_response

router = APIRouter(prefix="/portal-admin/ledger", tags=["Accounting ledger"])
CENT = Decimal("0.01")
MAX_DOCUMENT = 10 * 1024 * 1024


def ledger_rows(db, start, end, kind=None):
    if start and end and start > end:
        raise HTTPException(400, "Start date must be on or before end date.")
    effective = func.coalesce(CompanyPurchase.invoice_date, CompanyPurchase.purchase_date)
    query = select(CompanyPurchase).where(CompanyPurchase.deleted_at.is_(None))
    if start:
        query = query.where(effective >= start)
    if end:
        query = query.where(effective <= end)
    if kind in ("purchase", "sale"):
        query = query.where(CompanyPurchase.entry_type == kind)
    return db.scalars(query.order_by(effective.desc(), CompanyPurchase.created_at.desc())).all()


def cad_value(value, entry):
    if value is None:
        return None
    rate = Decimal(1) if entry.currency == "CAD" else entry.cad_rate
    return None if rate is None else (value * rate).quantize(CENT, rounding=ROUND_HALF_UP)


def ledger_report(db, start, end, kind=None):
    rows = ledger_rows(db, start, end, kind)
    totals = {}
    entries = []
    for row in rows:
        group = totals.setdefault(row.entry_type, {"count": 0, "total": Decimal(0), "gst": Decimal(0),
                                                    "qst": Decimal(0), "needsReview": 0})
        group["count"] += 1
        values = [cad_value(v, row) for v in (row.total, row.gst, row.qst)]
        sign = -1 if row.document_type == "credit_note" else 1
        for key, value in zip(("total", "gst", "qst"), values):
            if value is not None:
                group[key] += value * sign
        needs_review = (any(v is None for v in values) or row.invoice_date is None
                        or row.tax_treatment in (None, "unreviewed") or row.federal_tax_type in (None, "unreviewed")
                        or (row.entry_type == "purchase" and row.business_percent is None)
                        or row.classification in (None, "unreviewed")
                        or not row.receipt or (row.entry_type == "purchase" and
                            ((bool(row.gst) and not row.gst_number) or (bool(row.qst) and not row.qst_number))))
        if needs_review:
            group["needsReview"] += 1
        entries.append({**purchase_json(row), "cad_total": None if values[0] is None else f"{values[0]:.2f}",
                        "cad_gst": None if values[1] is None else f"{values[1]:.2f}",
                        "cad_qst": None if values[2] is None else f"{values[2]:.2f}", "needsReview": needs_review})
    return {"start": str(start) if start else None, "end": str(end) if end else None, "entries": entries,
            "totals": [{"kind": k, **{n: f"{v:.2f}" if isinstance(v, Decimal) else v for n, v in group.items()}}
                       for k, group in sorted(totals.items())]}


@router.get("/report")
def accounting_report(start: date | None = None, end: date | None = None, db: Session = Depends(get_db)):
    return ledger_report(db, start, end)


@router.get("/report.csv")
def accounting_csv(start: date | None = None, end: date | None = None, db: Session = Depends(get_db)):
    from .inventory_api import csv_text
    report = ledger_report(db, start, end)
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(["Entry ID", "Type", "Document type", "Invoice date", "Transaction date", "Counterparty", "Description", "Category",
                     "Classification", "Quantity", "Currency", "Gross original", "GST/TPS original", "QST/TVQ original",
                     "CAD per currency unit", "Gross CAD", "GST CAD", "QST CAD", "Business use percent",
                     "GST registration", "QST registration", "Tax treatment", "Federal tax type", "Invoice reference", "Notes", "Review needed"])
    for r in report["entries"]:
        writer.writerow([r["id"], r["entry_type"], r["document_type"], r["invoice_date"], r["purchase_date"], csv_text(r["vendor"]),
                         csv_text(r["item"]), csv_text(r["category"]), r["classification"], r["quantity"], r["currency"],
                         r["total"], r["gst"], r["qst"], r["cad_rate"], r["cad_total"], r["cad_gst"], r["cad_qst"],
                         r["business_percent"], csv_text(r["gst_number"] or ""), csv_text(r["qst_number"] or ""),
                         r["tax_treatment"], r["federal_tax_type"],
                         csv_text(r["receipt"]), csv_text(r["notes"]), "Yes" if r["needsReview"] else "No"])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="webshoot-accounting.csv"', "Cache-Control": "no-store"})


@router.get("/report.pdf")
def accounting_pdf(start: date | None = None, end: date | None = None, db: Session = Depends(get_db)):
    report = ledger_report(db, start, end)
    sections = [("Recorded totals in CAD", [
        f"{r['kind']}: gross {r['total']}, GST {r['gst']}, QST {r['qst']}, records {r['count']}, review needed {r['needsReview']}"
        for r in report["totals"]])]
    for r in report["entries"]:
        sections.append((f"{r['invoice_date'] or r['purchase_date']} | {r['entry_type']} | {r['document_type']} | {r['item']}", [
            f"Counterparty: {r['vendor']} | Category: {r['category']} | Classification: {r['classification'] or 'Unreviewed'}",
            f"Original: {r['currency']} {r['total']} | GST/HST: {r['gst'] or 'Unknown'} | QST: {r['qst'] or 'Unknown'}",
            f"Tax treatment: {r['tax_treatment'] or 'Unreviewed'} | Federal tax: {r['federal_tax_type'] or 'Unreviewed'}",
            f"CAD rate: {r['cad_rate'] or ('1' if r['currency'] == 'CAD' else 'Unknown')} | CAD gross: {r['cad_total'] or 'Unknown'} | GST/HST CAD: {r['cad_gst'] or 'Unknown'} | QST CAD: {r['cad_qst'] or 'Unknown'}",
            f"Business use: {r['business_percent'] or 'Unknown'} | GST registration: {r['gst_number'] or 'Unknown'} | QST registration: {r['qst_number'] or 'Unknown'}",
            f"Reference: {r['receipt'] or 'Missing'} | Review: {'Needed' if r['needsReview'] else 'Confirm with accountant'}",
            f"Notes: {r['notes']} | ID: {r['id']}"]))
    sections.append(("Scope", ["Recorded amounts only. Missing values are excluded from CAD totals. GST/QST recovery and income tax treatment require accountant review."]))
    return pdf_response("webshoot-accounting", "Accounting ledger · Québec", f"{start or 'All dates'} to {end or 'All dates'} | Invoice date, or transaction date if missing", sections)


@router.get("/entries/{entry_id}/audit")
def entry_audit(entry_id: str, db: Session = Depends(get_db)):
    rows = db.scalars(select(LedgerAudit).where(LedgerAudit.entry_id == entry_id).order_by(LedgerAudit.occurred_at)).all()
    return [{"action": r.action, "at": r.occurred_at.isoformat(), "snapshot": r.snapshot} for r in rows]


@router.get("/entries/{entry_id}/documents")
def list_documents(entry_id: str, db: Session = Depends(get_db)):
    find_purchase(db, entry_id)
    rows = db.scalars(select(LedgerDocument).where(LedgerDocument.entry_id == entry_id)).all()
    return [{"id": r.id, "filename": r.filename, "sha256": r.sha256} for r in rows]


@router.post("/entries/{entry_id}/documents", status_code=201)
async def add_document(entry_id: str, request: Request, filename: str, db: Session = Depends(get_db)):
    entry = find_purchase(db, entry_id)
    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > MAX_DOCUMENT:
            raise HTTPException(413, "Document exceeds 10 MB.")
    raw = bytes(content)
    media = ("application/pdf" if raw.startswith(b"%PDF-") else "image/png" if raw.startswith(b"\x89PNG\r\n\x1a\n")
             else "image/jpeg" if raw.startswith(b"\xff\xd8\xff") else None)
    if not media:
        raise HTTPException(415, "Use a PDF, PNG or JPEG document.")
    name = PurePath(filename.replace("\\", "/")).name[:200] or "receipt"
    digest = hashlib.sha256(raw).hexdigest()
    document = LedgerDocument(entry_id=entry_id, filename=name, media_type=media, content=raw, sha256=digest)
    db.add(document)
    db.flush()
    audit_entry(db, entry, "document_added", {"document_id": document.id, "sha256": digest})
    db.commit()
    return {"id": document.id, "filename": name, "sha256": digest}


@router.get("/documents/{document_id}")
def download_document(document_id: str, db: Session = Depends(get_db)):
    doc = db.get(LedgerDocument, document_id)
    if not doc:
        raise HTTPException(404, "Document not found.")
    ext = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg"}[doc.media_type]
    return Response(doc.content, media_type=doc.media_type, headers={
        "Content-Disposition": f'attachment; filename="receipt-{doc.id}.{ext}"', "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff"})
