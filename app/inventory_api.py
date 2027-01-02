import csv
import io
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import Date, DateTime, Integer, JSON, LargeBinary, Numeric, String, Text, inspect, select, text
from sqlalchemy.schema import CreateColumn
from sqlalchemy.orm import Mapped, Session, mapped_column

from .database import Base, get_db


def utc_now():
    return datetime.now(timezone.utc)


class CompanyPurchase(Base):
    __tablename__ = "company_purchases"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    purchase_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    vendor: Mapped[str] = mapped_column(String(200), nullable=False)
    item: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    tax: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    receipt: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    entry_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default="purchase", default="purchase")
    document_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default="invoice", default="invoice")
    tax_treatment: Mapped[str | None] = mapped_column(String(24))
    federal_tax_type: Mapped[str | None] = mapped_column(String(16))
    invoice_date: Mapped[date | None] = mapped_column(Date)
    gst: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    qst: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    cad_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    business_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    classification: Mapped[str | None] = mapped_column(String(32))
    gst_number: Mapped[str | None] = mapped_column(String(40))
    qst_number: Mapped[str | None] = mapped_column(String(40))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class LedgerAudit(Base):
    __tablename__ = "company_ledger_audit"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    entry_id: Mapped[str] = mapped_column(String(36), index=True)
    action: Mapped[str] = mapped_column(String(32))
    snapshot: Mapped[dict] = mapped_column(JSON)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class LedgerDocument(Base):
    __tablename__ = "company_ledger_documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    entry_id: Mapped[str] = mapped_column(String(36), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    media_type: Mapped[str] = mapped_column(String(40))
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


def ensure_ledger_columns(connection):
    if connection.dialect.name == "postgresql":
        connection.execute(text("SELECT pg_advisory_xact_lock(713490221)"))
    existing = {c["name"] for c in inspect(connection).get_columns("company_purchases")}
    for name in ("entry_type", "document_type", "tax_treatment", "federal_tax_type", "invoice_date", "gst", "qst", "cad_rate", "business_percent",
                 "classification", "gst_number", "qst_number", "deleted_at"):
        if name not in existing:
            column = CompanyPurchase.__table__.columns[name]
            definition = str(CreateColumn(column).compile(dialect=connection.dialect))
            connection.execute(text("ALTER TABLE company_purchases ADD COLUMN " + definition))


def audit_entry(db, purchase, action, extra=None):
    snapshot = purchase_json(purchase)
    if extra:
        snapshot["event"] = extra
    db.add(LedgerAudit(entry_id=purchase.id, action=action, snapshot=snapshot))


class PurchaseInput(BaseModel):
    purchase_date: date
    vendor: str = Field(min_length=1, max_length=200)
    item: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=100)
    quantity: int = Field(gt=0, le=1000000)
    total: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    tax: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    receipt: str = Field(default="", max_length=500)
    notes: str = Field(default="", max_length=4000)
    entry_type: Literal["purchase", "sale"] = "purchase"
    document_type: Literal["invoice", "credit_note"] = "invoice"
    tax_treatment: Literal["taxable", "zero_rated", "exempt", "out_of_scope", "mixed", "unreviewed"] | None = None
    federal_tax_type: Literal["GST", "HST", "none", "unreviewed"] | None = None
    invoice_date: date | None = None
    gst: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    qst: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    cad_rate: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=8)
    business_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    classification: Literal["operating", "capital", "inventory", "other", "unreviewed"] | None = None
    gst_number: str | None = Field(default=None, max_length=40)
    qst_number: str | None = Field(default=None, max_length=40)

    @field_validator("vendor", "item", "category", "receipt", "notes", mode="before")
    @classmethod
    def trim_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_tax(self):
        if self.tax is not None and self.tax > self.total:
            raise ValueError("Tax included cannot exceed the total paid.")
        if (self.gst or Decimal(0)) + (self.qst or Decimal(0)) > self.total:
            raise ValueError("GST and QST cannot exceed the total.")
        if self.currency == "CAD" and self.cad_rate not in (None, Decimal(1)):
            raise ValueError("CAD exchange rate must be 1.")
        return self


router = APIRouter(prefix="/portal-admin/inventory", tags=["Company inventory"])


def purchase_json(p: CompanyPurchase):
    return {
        "id": p.id, "purchase_date": p.purchase_date.isoformat(), "vendor": p.vendor,
        "item": p.item, "category": p.category, "quantity": p.quantity,
        "total": f"{p.total:.2f}", "tax": None if p.tax is None else f"{p.tax:.2f}",
        "currency": p.currency, "receipt": p.receipt, "notes": p.notes,
        "entry_type": p.entry_type, "document_type": p.document_type,
        "tax_treatment": p.tax_treatment, "federal_tax_type": p.federal_tax_type,
        "invoice_date": p.invoice_date.isoformat() if p.invoice_date else None,
        "gst": None if p.gst is None else f"{p.gst:.2f}", "qst": None if p.qst is None else f"{p.qst:.2f}",
        "cad_rate": None if p.cad_rate is None else str(p.cad_rate),
        "business_percent": None if p.business_percent is None else str(p.business_percent),
        "classification": p.classification, "gst_number": p.gst_number, "qst_number": p.qst_number,
    }


def find_purchase(db: Session, purchase_id: str):
    purchase = db.get(CompanyPurchase, purchase_id)
    if purchase is None or purchase.deleted_at is not None:
        raise HTTPException(404, "Purchase not found.")
    return purchase


def purchase_rows(db: Session, start: date | None, end: date | None, entry_type="purchase"):
    if start and end and start > end:
        raise HTTPException(400, "Start date must be on or before end date.")
    query = select(CompanyPurchase).where(CompanyPurchase.deleted_at.is_(None))
    if entry_type:
        query = query.where(CompanyPurchase.entry_type == entry_type)
    if start:
        query = query.where(CompanyPurchase.purchase_date >= start)
    if end:
        query = query.where(CompanyPurchase.purchase_date <= end)
    return db.scalars(query.order_by(CompanyPurchase.purchase_date.desc(), CompanyPurchase.created_at.desc())).all()


@router.post("/purchases", status_code=201)
@router.post("/entries", status_code=201)
def create_purchase(data: PurchaseInput, db: Session = Depends(get_db)):
    purchase = CompanyPurchase(**data.model_dump())
    db.add(purchase)
    db.flush()
    audit_entry(db, purchase, "created")
    db.commit()
    db.refresh(purchase)
    return purchase_json(purchase)


@router.put("/purchases/{purchase_id}")
@router.put("/entries/{purchase_id}")
def update_purchase(purchase_id: str, data: PurchaseInput, db: Session = Depends(get_db)):
    ensure_not_reconciled(db, purchase_id)
    purchase = find_purchase(db, purchase_id)
    audit_entry(db, purchase, "before_update")
    for key, value in data.model_dump().items():
        setattr(purchase, key, value)
    audit_entry(db, purchase, "updated")
    db.commit()
    db.refresh(purchase)
    return purchase_json(purchase)


@router.delete("/purchases/{purchase_id}")
@router.delete("/entries/{purchase_id}")
def delete_purchase(purchase_id: str, db: Session = Depends(get_db)):
    ensure_not_reconciled(db, purchase_id)
    purchase = find_purchase(db, purchase_id)
    purchase.deleted_at = utc_now()
    audit_entry(db, purchase, "voided")
    db.commit()
    return {"deleted": True}


def ensure_not_reconciled(db, purchase_id):
    from .bank_models import BankTransaction
    db.scalar(select(CompanyPurchase.id).where(CompanyPurchase.id == purchase_id).with_for_update())
    linked = db.scalar(select(BankTransaction.id).where(BankTransaction.ledger_id == purchase_id))
    if linked:
        raise HTTPException(409, "Unmatch the bank transaction before editing or voiding this entry.")


@router.get("/report")
def inventory_report(start: date | None = None, end: date | None = None, db: Session = Depends(get_db)):
    rows = purchase_rows(db, start, end)
    totals = {}
    categories = {}
    for p in rows:
        summary = totals.setdefault(p.currency, {"total": Decimal(0), "tax": Decimal(0), "count": 0, "unknownTax": 0})
        sign = -1 if p.document_type == "credit_note" else 1
        summary["total"] += p.total * sign
        summary["count"] += 1
        recorded_tax = p.gst + p.qst if p.gst is not None and p.qst is not None else p.tax
        if recorded_tax is None:
            summary["unknownTax"] += 1
        else:
            summary["tax"] += recorded_tax * sign
        key = (p.category, p.currency)
        categories[key] = categories.get(key, Decimal(0)) + p.total * sign
    return {
        "count": len(rows), "purchases": [purchase_json(p) for p in rows],
        "totals": [{"currency": c, "total": f"{v['total']:.2f}", "tax": f"{v['tax']:.2f}",
                    "count": v["count"], "unknownTax": v["unknownTax"]} for c, v in sorted(totals.items())],
        "categories": [{"category": k[0], "currency": k[1], "total": f"{v:.2f}"} for k, v in sorted(categories.items())],
    }


def csv_text(value: str):
    # Prevent spreadsheet applications from interpreting user-supplied text as a formula.
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value


@router.get("/report.csv")
def inventory_csv(start: date | None = None, end: date | None = None, db: Session = Depends(get_db)):
    rows = purchase_rows(db, start, end)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Purchase date", "Vendor", "Item", "Category", "Quantity", "Gross", "Legacy tax",
                     "Currency", "Receipt reference", "Notes", "Invoice date", "Document type", "GST/TPS",
                     "QST/TVQ", "CAD per currency unit", "Business use percent", "Classification",
                     "GST number", "QST number", "Tax treatment", "Federal tax type"])
    for p in rows:
        writer.writerow([p.purchase_date.isoformat(), csv_text(p.vendor), csv_text(p.item), csv_text(p.category),
                         p.quantity, f"{p.total:.2f}", "" if p.tax is None else f"{p.tax:.2f}", p.currency,
                         csv_text(p.receipt), csv_text(p.notes), p.invoice_date, p.document_type, p.gst, p.qst,
                         p.cad_rate, p.business_percent, p.classification, csv_text(p.gst_number or ""),
                         csv_text(p.qst_number or ""), p.tax_treatment, p.federal_tax_type])
    return Response("\ufeff" + output.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="webshoot-purchases.csv"', "Cache-Control": "no-store"})
