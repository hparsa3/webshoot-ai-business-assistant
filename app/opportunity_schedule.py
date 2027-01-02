"""Opt-in daily opportunity discovery. Each local date is claimed once."""
import logging
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from .database import Base, SessionLocal, get_db
from .opportunity_agent import Opportunity, SERVICES, assess_sources, configured, lock_opportunity_sources, search_sources

router = APIRouter(prefix="/portal-admin/opportunity-schedule", tags=["Opportunity schedule"])
logger = logging.getLogger(__name__)


def now():
    return datetime.now(timezone.utc)


class Schedule(Base):
    __tablename__ = "opportunity_schedule"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    hour: Mapped[int] = mapped_column(Integer, default=9)
    timezone_name: Mapped[str] = mapped_column(String(100), default="America/Toronto")
    query: Mapped[str] = mapped_column(String(300))
    focus: Mapped[str] = mapped_column(Text)
    max_results: Mapped[int] = mapped_column(Integer, default=3)


class ScheduleRun(Base):
    __tablename__ = "opportunity_schedule_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    local_date: Mapped[date] = mapped_column(Date, unique=True)
    state: Mapped[str] = mapped_column(String(20), default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    saved_count: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str] = mapped_column(Text, default="")


class ScheduleInput(BaseModel):
    enabled: bool = False
    hour: int = Field(default=9, ge=0, le=23)
    timezone_name: str = Field(default="America/Toronto", max_length=100)
    query: str = Field(default="Montreal Quebec corporate video production freelance contracts", min_length=3, max_length=300)
    focus: str = Field(default=SERVICES, min_length=1, max_length=1000)
    max_results: int = Field(default=3, ge=1, le=8)

    @field_validator("timezone_name")
    @classmethod
    def valid_zone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Enter a valid IANA time zone.") from None
        return value


def settings_json(row):
    if not row:
        return ScheduleInput().model_dump()
    return {"enabled": row.enabled, "hour": row.hour, "timezone_name": row.timezone_name,
            "query": row.query, "focus": row.focus, "max_results": row.max_results}


@router.get("")
def get_schedule(db: Session = Depends(get_db)):
    runs = db.scalars(select(ScheduleRun).order_by(ScheduleRun.started_at.desc()).limit(20)).all()
    return {"settings": settings_json(db.get(Schedule, 1)), "configured": bool(configured("OPENAI_API_KEY")),
            "runs": [{"date": str(r.local_date), "state": r.state, "savedCount": r.saved_count,
                      "message": r.message} for r in runs]}


@router.put("")
def put_schedule(data: ScheduleInput, db: Session = Depends(get_db)):
    if data.enabled and not configured("OPENAI_API_KEY"):
        raise HTTPException(503, "Configure OPENAI_API_KEY before enabling scheduled discovery.")
    row = db.get(Schedule, 1)
    if not row:
        row = Schedule(id=1)
        db.add(row)
    for name, value in data.model_dump().items():
        setattr(row, name, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Schedule changed concurrently. Refresh and retry.") from None
    return settings_json(row)


def claim_run(factory, instant):
    with factory() as db:
        row = db.get(Schedule, 1)
        if not row or not row.enabled:
            return None
        local = instant.astimezone(ZoneInfo(row.timezone_name))
        if local.hour < row.hour:
            return None
        if db.scalar(select(ScheduleRun.id).where(ScheduleRun.local_date == local.date())):
            return None
        run = ScheduleRun(local_date=local.date(), state="running")
        db.add(run)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return None
        return run.id, settings_json(row)


def still_enabled(factory):
    with factory() as db:
        row = db.get(Schedule, 1)
        return bool(row and row.enabled)


def finish_run(factory, run_id, state, message, count=0):
    with factory() as db:
        row = db.get(ScheduleRun, run_id)
        if row:
            row.state, row.message, row.saved_count, row.finished_at = state, message, count, now()
            db.commit()


def run_scheduled_discovery(factory=SessionLocal, instant=None):
    claim = claim_run(factory, instant or now())
    if not claim:
        return False
    run_id, settings = claim
    try:
        if not configured("OPENAI_API_KEY"):
            finish_run(factory, run_id, "failed", "OpenAI is not configured.")
            return True
        sources = search_sources(settings["query"], settings["focus"])[:settings["max_results"]]
        if not still_enabled(factory):
            finish_run(factory, run_id, "cancelled", "Schedule disabled during search.")
            return True
        # Avoid paying for another assessment of already saved sources.
        with factory() as db:
            urls = set(db.scalars(select(Opportunity.url).where(
                Opportunity.url.in_([s["url"] for s in sources]))).all()) if sources else set()
        sources = [s for s in sources if s["url"] not in urls]
        assessed = assess_sources(sources, settings["focus"]) if sources else []
        if not still_enabled(factory):
            finish_run(factory, run_id, "cancelled", "Schedule disabled during analysis.")
            return True
        count = 0
        with factory() as db:
            lock_opportunity_sources(db)
            current = db.scalar(select(Schedule).where(Schedule.id == 1).with_for_update())
            if not current or not current.enabled:
                run = db.get(ScheduleRun, run_id)
                run.state, run.message, run.finished_at = "cancelled", "Schedule disabled before saving.", now()
                db.commit()
                return True
            for result in assessed:
                source = result["source"]
                if db.scalar(select(Opportunity.id).where(Opportunity.url == source["url"])):
                    continue
                db.add(Opportunity(title=source["title"], url=source["url"], brief=source["brief"],
                                   analysis=result["assessment"], stage="new"))
                count += 1
            run = db.get(ScheduleRun, run_id)
            run.state, run.saved_count, run.finished_at = "completed", count, now()
            run.message = "Saved new sources for team review."
            db.commit()
    except Exception as exc:
        logger.warning("Scheduled opportunity discovery failed: %s", type(exc).__name__)
        message = exc.detail if isinstance(exc, HTTPException) else "Discovery failed. Check server configuration."
        finish_run(factory, run_id, "failed", str(message)[:500])
    return True


def recover_interrupted_runs(factory=SessionLocal):
    # A crashed process must not leave a run looking active forever. Do not retry it automatically.
    with factory() as db:
        rows = db.scalars(select(ScheduleRun).where(ScheduleRun.state == "running",
            ScheduleRun.started_at < now() - timedelta(minutes=15))).all()
        for row in rows:
            row.state, row.message, row.finished_at = "interrupted", "Worker interrupted; use manual search to retry.", now()
        db.commit()


def schedule_loop(stop):
    while not stop.is_set():
        try:
            recover_interrupted_runs()
            run_scheduled_discovery()
        except Exception:
            logger.exception("Opportunity schedule worker failed")
        stop.wait(60)
