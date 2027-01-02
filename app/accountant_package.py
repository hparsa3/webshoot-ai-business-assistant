import hashlib
import json
import tempfile
import zipfile
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .bank_models import BankAudit
from .accounting_review import accounting_review_pdf
from .bank_reconciliation import bank_csv, bank_pdf, bank_rows
from .database import get_db
from .inventory_api import CompanyPurchase, LedgerAudit, LedgerDocument
from .quebec_ledger import accounting_csv, accounting_pdf

router = APIRouter(prefix="/portal-admin/accountant", tags=["Accountant package"])
MAX_DOCUMENT_BYTES = 100 * 1024 * 1024


@router.get("/package.zip")
def accountant_package(start: date, end: date, db: Session = Depends(get_db)):
    if start > end:
        raise HTTPException(400, "Start date must be on or before end date.")
    if db.get_bind().dialect.name == "postgresql":
        # All reports and attachments must describe the same database snapshot.
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    # Include voided records in the audit and supporting documents.
    effective = func.coalesce(CompanyPurchase.invoice_date, CompanyPurchase.purchase_date)
    ids = list(db.scalars(select(CompanyPurchase.id).where(effective >= start, effective <= end)).all())
    bank_ids = [t.id for t in bank_rows(db, start, end)]
    docs = db.execute(select(LedgerDocument.id, LedgerDocument.entry_id, LedgerDocument.filename,
                             LedgerDocument.media_type, LedgerDocument.sha256, func.length(LedgerDocument.content))
                      .where(LedgerDocument.entry_id.in_(ids))).all() if ids else []
    if sum(row[5] for row in docs) > MAX_DOCUMENT_BYTES:
        raise HTTPException(413, "Attachments exceed 100 MB. Export a shorter date range.")

    output = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024, mode="w+b")
    manifest = {"period": {"start": str(start), "end": str(end)}, "generatedAt": datetime.now(timezone.utc).isoformat(),
                "dateBasis": "Ledger invoice date, falling back to transaction date; bank statement date for bank records",
                "files": [], "documents": []}
    def json_bytes(value):
        return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
    def write(archive, name, content):
        archive.writestr(name, content)
        manifest["files"].append({"path": name, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()})
    try:
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
            write(archive, "accounting/ledger.csv", accounting_csv(start, end, db).body)
            write(archive, "accounting/ledger.pdf", accounting_pdf(start, end, db).body)
            write(archive, "bank/reconciliation.csv", bank_csv(start, end, None, db).body)
            write(archive, "bank/reconciliation.pdf", bank_pdf(start, end, None, db).body)
            write(archive, "accounting/review-checklist.pdf", accounting_review_pdf(start, end, db).body)
            ledger_events = db.scalars(select(LedgerAudit).where(LedgerAudit.entry_id.in_(ids))
                                       .order_by(LedgerAudit.occurred_at)).all() if ids else []
            bank_events = db.scalars(select(BankAudit).where(BankAudit.transaction_id.in_(bank_ids))
                                     .order_by(BankAudit.created_at)).all() if bank_ids else []
            write(archive, "audit/ledger.json", json_bytes([
                {"entryId": r.entry_id, "action": r.action, "at": r.occurred_at.isoformat(), "snapshot": r.snapshot}
                for r in ledger_events]))
            write(archive, "audit/bank.json", json_bytes([
                {"transactionId": r.transaction_id, "action": r.action, "at": r.created_at.isoformat(), "details": r.details}
                for r in bank_events]))
            for row in docs:
                document = db.get(LedgerDocument, row.id)
                content = document.content
                if hashlib.sha256(content).hexdigest() != row.sha256:
                    raise HTTPException(409, "A supporting document failed its integrity check.")
                ext = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg"}[row.media_type]
                path = f"receipts/{row.entry_id}/{row.id}.{ext}"
                write(archive, path, content)
                manifest["documents"].append({"path": path, "entryId": row.entry_id, "originalFilename": row.filename})
            write(archive, "README.txt", (
                "Webshoot Inc. — accountant working papers\n"
                "Ledger reports exclude voided entries. Audit history and receipts include entries in the selected period, including voids.\n"
                "History reflects all recorded changes for those entries as of export. Bank reports use the bank transaction date.\n"
                "Amounts and tax eligibility require accountant review. This archive is not a filed tax return or a database backup.\n"
                "Keep original records and store this archive securely.\n").encode("utf-8"))
            archive.writestr("manifest.json", json_bytes(manifest))
        output.seek(0)
    except BaseException:
        output.close()
        raise

    def chunks():
        try:
            while chunk := output.read(64 * 1024):
                yield chunk
        finally:
            output.close()
    return StreamingResponse(chunks(), media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="webshoot-accountant-{start}-{end}.zip"',
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
