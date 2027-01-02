from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy import select

from .booking import booking_zone_name
from .portal_models import PortalProject, PortalUpdate, ProjectReportEvent

STATUS_EVENTS = {"Planning": "planning", "In progress": "in_progress", "Awaiting feedback": "awaiting_feedback",
                 "Confirmed": "confirmed", "Completed": "completed", "Cancelled": "cancelled"}
EVENTS = ("created", "confirmed", "in_progress", "awaiting_feedback", "completed", "cancelled", "booking_released", "planning")


def created_id(project_id: str) -> str:
    return str(uuid5(NAMESPACE_URL, "webshoot:project-created:" + project_id))


def record_event(db, project, event_type: str, *, event_id=None, at=None):
    values = {"project_id": project.id, "service": project.service, "event_type": event_type}
    if event_id:
        values["id"] = event_id
    if at:
        values["occurred_at"] = at
    db.add(ProjectReportEvent(**values))


def record_created(db, project):
    db.flush()
    record_event(db, project, "created", event_id=created_id(project.id), at=project.created_at)
    if project.status in ("Completed", "Cancelled"):
        record_event(db, project, STATUS_EVENTS[project.status], at=project.created_at)


def backfill_report_history(db):
    # Serialize startup backfills across PostgreSQL workers.
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy import text
        db.execute(text("SELECT pg_advisory_xact_lock(713490219)"))
    existing = set(db.scalars(select(ProjectReportEvent.id)).all())
    projects = {p.id: p for p in db.scalars(select(PortalProject)).all()}
    for project in projects.values():
        eid = created_id(project.id)
        if project.created_at and eid not in existing:
            record_event(db, project, "created", event_id=eid, at=project.created_at)
    updates = db.scalars(select(PortalUpdate).where(PortalUpdate.title == "Project status changed")).all()
    for update in updates:
        project = projects.get(update.project_id)
        target = update.detail.rsplit(" → ", 1)
        if project and update.id not in existing and len(target) == 2 and target[1] in STATUS_EVENTS:
            record_event(db, project, STATUS_EVENTS[target[1]], event_id=update.id, at=update.created_at)


def report_zone():
    try:
        return ZoneInfo(booking_zone_name())
    except ZoneInfoNotFoundError as exc:
        raise HTTPException(503, "Booking time zone is not configured correctly.") from exc


def period_bounds(period: str, anchor: date):
    if period == "day":
        return anchor, anchor + timedelta(days=1)
    if period == "week":
        start = anchor - timedelta(days=anchor.weekday())
        return start, start + timedelta(days=7)
    if period == "month":
        start = anchor.replace(day=1)
        return start, (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    return date(anchor.year, 1, 1), date(anchor.year + 1, 1, 1)


def make_report(db, period: str, anchor: date | None):
    zone = report_zone()
    anchor = anchor or datetime.now(zone).date()
    if anchor.year >= 9999:
        raise HTTPException(422, "Choose a date before year 9999.")
    start, end = period_bounds(period, anchor)
    utc_start = datetime.combine(start, time.min, zone).astimezone(timezone.utc)
    utc_end = datetime.combine(end, time.min, zone).astimezone(timezone.utc)
    events = db.scalars(select(ProjectReportEvent).where(ProjectReportEvent.occurred_at >= utc_start,
                       ProjectReportEvent.occurred_at < utc_end)).all()
    if period == "day":
        labels = [f"{hour:02d}:00" for hour in range(24)]
    elif period == "year":
        labels = [f"{start.year}-{month:02d}" for month in range(1, 13)]
    else:
        labels = [(start + timedelta(days=i)).isoformat() for i in range((end - start).days)]
    buckets = {label: Counter() for label in labels}
    totals = Counter()
    services = {}
    for event in events:
        if event.event_type not in EVENTS:
            continue
        stamp = event.occurred_at
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        local = stamp.astimezone(zone)
        label = f"{local.hour:02d}:00" if period == "day" else local.strftime("%Y-%m" if period == "year" else "%Y-%m-%d")
        if label in buckets:
            buckets[label][event.event_type] += 1
            totals[event.event_type] += 1
            services.setdefault(event.service, Counter())[event.event_type] += 1
    counts = lambda counter: {event: counter[event] for event in EVENTS}
    return {"period": period, "anchor": anchor.isoformat(), "start": start.isoformat(), "endExclusive": end.isoformat(),
            "timeZone": str(zone), "totals": counts(totals),
            "series": [{"label": label, "counts": counts(buckets[label])} for label in labels],
            "services": [{"service": service, "counts": counts(count)} for service, count in sorted(services.items())]}
