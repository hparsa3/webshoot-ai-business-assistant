from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select, text

from .portal_models import PortalProject
from .reporting import period_bounds, report_zone
from .teaser_models import PaymentConfirmation, TeaserReview


def record_payment(db, review, project):
    db.add(PaymentConfirmation(review_id=review.id, project_id=project.id, service=project.service,
                               amount=review.amount, currency=review.currency, confirmed_at=review.paid_at))


def backfill_payments(db):
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(713490220)"))
    existing = set(db.scalars(select(PaymentConfirmation.review_id)).all())
    rows = db.execute(select(TeaserReview, PortalProject).join(PortalProject, TeaserReview.project_id == PortalProject.id)
                      .where(TeaserReview.status == "paid", TeaserReview.paid_at.is_not(None))).all()
    for review, project in rows:
        if review.id not in existing:
            record_payment(db, review, project)


def payment_report(db, period, anchor):
    zone = report_zone()
    anchor = anchor or datetime.now(zone).date()
    if anchor.year < 1900 or anchor.year >= 9999:
        from fastapi import HTTPException
        raise HTTPException(422, "Choose a date between 1900 and 9998.")
    start, end = period_bounds(period, anchor)
    lower = datetime.combine(start, time.min, zone).astimezone(timezone.utc)
    upper = datetime.combine(end, time.min, zone).astimezone(timezone.utc)
    rows = db.execute(select(PaymentConfirmation, PortalProject.name).outerjoin(
        PortalProject, PortalProject.id == PaymentConfirmation.project_id).where(
        PaymentConfirmation.confirmed_at >= lower, PaymentConfirmation.confirmed_at < upper
    ).order_by(PaymentConfirmation.confirmed_at.desc(), PaymentConfirmation.review_id)).all()
    if period == "day":
        labels = [f"{hour:02d}:00" for hour in range(24)]
    elif period == "year":
        labels = [f"{start.year}-{month:02d}" for month in range(1, 13)]
    else:
        labels = [(start + timedelta(days=i)).isoformat() for i in range((end - start).days)]
    series = {label: defaultdict(Decimal) for label in labels}
    totals = defaultdict(Decimal)
    counts = defaultdict(int)
    entries = []
    for payment, name in rows:
        stamp = payment.confirmed_at
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        local = stamp.astimezone(zone)
        label = f"{local.hour:02d}:00" if period == "day" else local.strftime("%Y-%m" if period == "year" else "%Y-%m-%d")
        if label not in series:
            continue
        totals[payment.currency] += payment.amount
        counts[payment.currency] += 1
        series[label][payment.currency] += payment.amount
        if len(entries) < 200:
            entries.append({"project": name or "Deleted project", "currency": payment.currency,
                            "amount": str(payment.amount), "confirmedAt": stamp.isoformat()})
    currencies = sorted(totals)
    return {"period": period, "anchor": anchor.isoformat(), "start": start.isoformat(), "endExclusive": end.isoformat(),
            "timeZone": str(zone), "totals": [{"currency": c, "amount": str(totals[c]), "count": counts[c]} for c in currencies],
            "series": [{"label": label, "amounts": {c: str(series[label][c]) for c in currencies}} for label in labels],
            "entries": entries, "entryCount": len(rows)}
