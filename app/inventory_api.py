import csv
import io
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import Date, DateTime, Integer, Numeric, String, Text, select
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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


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

    @field_validator("vendor", "item", "category", "receipt", "notes", mode="before")
    @classmethod
    def trim_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_tax(self):
        if self.tax is not None and self.tax > self.total:
            raise ValueError("Tax included cannot exceed the total paid.")
        return self


router = APIRouter(prefix="/portal-admin/inventory", tags=["Company inventory"])


def purchase_json(p: CompanyPurchase):
    return {
        "id": p.id, "purchase_date": p.purchase_date.isoformat(), "vendor": p.vendor,
        "item": p.item, "category": p.category, "quantity": p.quantity,
        "total": f"{p.total:.2f}", "tax": None if p.tax is None else f"{p.tax:.2f}",
        "currency": p.currency, "receipt": p.receipt, "notes": p.notes,
    }


def find_purchase(db: Session, purchase_id: str):
    purchase = db.get(CompanyPurchase, purchase_id)
    if purchase is None:
        raise HTTPException(404, "Purchase not found.")
    return purchase


def purchase_rows(db: Session, start: date | None, end: date | None):
    if start and end and start > end:
        raise HTTPException(400, "Start date must be on or before end date.")
    query = select(CompanyPurchase)
    if start:
        query = query.where(CompanyPurchase.purchase_date >= start)
    if end:
        query = query.where(CompanyPurchase.purchase_date <= end)
    return db.scalars(query.order_by(CompanyPurchase.purchase_date.desc(), CompanyPurchase.created_at.desc())).all()


@router.post("/purchases", status_code=201)
def create_purchase(data: PurchaseInput, db: Session = Depends(get_db)):
    purchase = CompanyPurchase(**data.model_dump())
    db.add(purchase)
    db.commit()
    db.refresh(purchase)
    return purchase_json(purchase)


@router.put("/purchases/{purchase_id}")
def update_purchase(purchase_id: str, data: PurchaseInput, db: Session = Depends(get_db)):
    purchase = find_purchase(db, purchase_id)
    for key, value in data.model_dump().items():
        setattr(purchase, key, value)
    db.commit()
    db.refresh(purchase)
    return purchase_json(purchase)


@router.delete("/purchases/{purchase_id}")
def delete_purchase(purchase_id: str, db: Session = Depends(get_db)):
    purchase = find_purchase(db, purchase_id)
    db.delete(purchase)
    db.commit()
    return {"deleted": True}


@router.get("/report")
def inventory_report(start: date | None = None, end: date | None = None, db: Session = Depends(get_db)):
    rows = purchase_rows(db, start, end)
    totals = {}
    categories = {}
    for p in rows:
        summary = totals.setdefault(p.currency, {"total": Decimal(0), "tax": Decimal(0), "count": 0, "unknownTax": 0})
        summary["total"] += p.total
        summary["count"] += 1
        if p.tax is None:
            summary["unknownTax"] += 1
        else:
            summary["tax"] += p.tax
        key = (p.category, p.currency)
        categories[key] = categories.get(key, Decimal(0)) + p.total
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
    writer.writerow(["Purchase date", "Vendor", "Item", "Category", "Quantity", "Total paid", "Tax included",
                     "Currency", "Receipt reference", "Notes"])
    for p in rows:
        writer.writerow([p.purchase_date.isoformat(), csv_text(p.vendor), csv_text(p.item), csv_text(p.category),
                         p.quantity, f"{p.total:.2f}", "" if p.tax is None else f"{p.tax:.2f}", p.currency,
                         csv_text(p.receipt), csv_text(p.notes)])
    return Response("\ufeff" + output.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="webshoot-purchases.csv"', "Cache-Control": "no-store"})
