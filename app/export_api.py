from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_db
from .inventory_api import purchase_json, purchase_rows
from .payment_reporting import payment_report
from .pdf_reports import pdf_response
from .portal_api import booking_data
from .portal_models import PortalProject, ProjectBooking
from .reporting import EVENTS, make_report

router = APIRouter(prefix="/portal-admin/exports", tags=["PDF exports"])
Period = Literal["day", "week", "month", "year"]


@router.get("/performance.pdf")
def performance_pdf(period: Period = "month", anchor: date | None = None, db: Session = Depends(get_db)):
    report = make_report(db, period, anchor)
    sections = [("Totals", [f"{key}: {report['totals'][key]}" for key in EVENTS])]
    sections += [(row["label"], [", ".join(f"{key}: {row['counts'][key]}" for key in EVENTS)])
                 for row in report["series"]]
    sections += [("Service: " + row["service"], [", ".join(f"{key}: {row['counts'][key]}" for key in EVENTS)])
                 for row in report["services"]]
    return pdf_response("webshoot-performance", "Team performance", f"{report['start']} to {report['endExclusive']} (exclusive) | {report['timeZone']}", sections)


@router.get("/payments.pdf")
def payments_pdf(period: Period = "month", anchor: date | None = None, db: Session = Depends(get_db)):
    report = payment_report(db, period, anchor)
    sections = [("Currency totals", [f"{r['currency']}: {r['amount']} ({r['count']} confirmations)" for r in report["totals"]])]
    sections += [(r["label"], [", ".join(f"{c}: {v}" for c, v in r["amounts"].items())]) for r in report["series"]]
    sections.append(("Recent confirmations", [f"{r['confirmedAt']} | {r['project']} | {r['currency']} {r['amount']}" for r in report["entries"]]))
    if report["entryCount"] > len(report["entries"]):
        sections.append(("Note", [f"Details show the latest {len(report['entries'])} of {report['entryCount']} confirmations. Totals include all."]))
    return pdf_response("webshoot-payments", "Confirmed payments", f"{report['start']} to {report['endExclusive']} (exclusive) | {report['timeZone']}", sections)


@router.get("/purchases.pdf")
def purchases_pdf(start: date | None = None, end: date | None = None, db: Session = Depends(get_db)):
    rows = [purchase_json(p) for p in purchase_rows(db, start, end)]
    sections = [(f"{p['purchase_date']} | {p['item']}", [
        f"Vendor: {p['vendor']} | Category: {p['category']} | Quantity: {p['quantity']}",
        f"Total: {p['currency']} {p['total']} | Tax included: {p['tax'] if p['tax'] is not None else 'Unknown'}",
        f"Document: {p['document_type']} | Invoice date: {p['invoice_date'] or 'Unknown'}",
        f"GST: {p['gst'] or 'Unknown'} | QST: {p['qst'] or 'Unknown'} | Classification: {p['classification'] or 'Unreviewed'}",
        f"Receipt: {p['receipt'] or 'Not recorded'}", f"Notes: {p['notes']}" ]) for p in rows]
    return pdf_response("webshoot-purchases", "Company purchases", f"{start or 'All dates'} to {end or 'All dates'} | {len(rows)} records", sections)


@router.get("/calendar.pdf")
def calendar_pdf(month: date | None = None, db: Session = Depends(get_db)):
    if month and month.day != 1:
        raise HTTPException(422, "Use the first day of the month.")
    rows = db.execute(select(PortalProject, ProjectBooking).join(
        ProjectBooking, ProjectBooking.project_id == PortalProject.id).order_by(ProjectBooking.starts_at)).all()
    sections = []
    for project, booking in rows:
        data = booking_data(booking)
        if month and data["date"][:7] != month.isoformat()[:7]:
            continue
        sections.append((f"{data['date']} {data['time']} | {project.name}", [f"Time zone: {data['timeZone']}"]))
    return pdf_response("webshoot-bookings", "Booking calendar", month.strftime("%Y-%m") if month else "All bookings", sections)
