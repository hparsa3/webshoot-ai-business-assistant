import os
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session


def booking_zone_name() -> str:
    return os.getenv("BOOKING_TIMEZONE", "UTC")


def booking_start(day: date, clock: time) -> datetime:
    if clock.tzinfo or clock.second or clock.microsecond:
        raise HTTPException(422, "Use a local booking time in whole minutes.")
    try:
        zone = ZoneInfo(booking_zone_name())
    except ZoneInfoNotFoundError as exc:
        raise HTTPException(503, "Booking time zone is not configured correctly.") from exc
    local = datetime.combine(day, clock)
    candidates = {local.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc) for fold in (0, 1)
                  if local.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) == local}
    if len(candidates) != 1:
        raise HTTPException(422, "This local time is ambiguous or unavailable. Choose another time.")
    return candidates.pop()


def lock_booking_schedule(db: Session) -> None:
    # Serialize booking approvals and inquiry checks across PostgreSQL workers.
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(713490218)"))


def booking_data(booking) -> dict | None:
    if not booking:
        return None
    start = booking.starts_at
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    local = start.astimezone(ZoneInfo(booking.timezone_name))
    return {"date": local.date().isoformat(), "time": local.strftime("%H:%M"), "timeZone": booking.timezone_name}
