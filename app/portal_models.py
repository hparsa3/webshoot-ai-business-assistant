from datetime import date, datetime, timezone
from uuid import uuid4

from sqlalchemy import Date, DateTime, ForeignKey, LargeBinary, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, deferred

from .database import Base


def new_id() -> str:
    return str(uuid4())


class PortalUser(Base):
    __tablename__ = "portal_users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PortalSession(Base):
    __tablename__ = "portal_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("portal_users.id", ondelete="CASCADE"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PortalProject(Base):
    __tablename__ = "portal_projects"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("portal_users.id", ondelete="CASCADE"), index=True)
    inquiry_id: Mapped[str | None] = mapped_column(ForeignKey("inquiries.id"), unique=True, nullable=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    service: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    target: Mapped[date] = mapped_column(Date, nullable=False)
    milestone: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=lambda: datetime.now(timezone.utc)
    )


class ProjectBooking(Base):
    __tablename__ = "project_bookings"
    project_id: Mapped[str] = mapped_column(ForeignKey("portal_projects.id", ondelete="CASCADE"), primary_key=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), unique=True, nullable=False)
    timezone_name: Mapped[str] = mapped_column(String(100), nullable=False)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class ProjectReportEvent(Base):
    __tablename__ = "project_report_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    # Keep aggregate history after a project is deleted, without retaining client details.
    project_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    service: Mapped[str] = mapped_column(String(32), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False,
                                                 default=lambda: datetime.now(timezone.utc))


class PortalUpdate(Base):
    __tablename__ = "portal_updates"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("portal_projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PortalMessage(Base):
    __tablename__ = "portal_messages"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("portal_projects.id", ondelete="CASCADE"), index=True)
    author: Mapped[str] = mapped_column(String(32), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MessageRead(Base):
    __tablename__ = "portal_message_reads"
    user_id: Mapped[str] = mapped_column(ForeignKey("portal_users.id", ondelete="CASCADE"), primary_key=True)
    message_id: Mapped[str] = mapped_column(ForeignKey("portal_messages.id", ondelete="CASCADE"), primary_key=True)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TeamMessageRead(Base):
    __tablename__ = "portal_team_message_reads"
    message_id: Mapped[str] = mapped_column(ForeignKey("portal_messages.id", ondelete="CASCADE"), primary_key=True)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MessageMetadata(Base):
    __tablename__ = "portal_message_metadata"
    message_id: Mapped[str] = mapped_column(ForeignKey("portal_messages.id", ondelete="CASCADE"), primary_key=True)
    pinned: Mapped[bool] = mapped_column(default=False, nullable=False)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MessageEmailJob(Base):
    __tablename__ = "portal_message_email_jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    message_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    recipient: Mapped[str] = mapped_column(String(254), nullable=False)
    audience: Mapped[str] = mapped_column(String(12), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    state: Mapped[str] = mapped_column(String(16), default="pending", nullable=False, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MessageImage(Base):
    __tablename__ = "portal_message_images"
    message_id: Mapped[str] = mapped_column(ForeignKey("portal_messages.id", ondelete="CASCADE"), primary_key=True)
    media_type: Mapped[str] = mapped_column(String(40), nullable=False)
    content: Mapped[bytes] = deferred(mapped_column(LargeBinary, nullable=False))


class PortalAttachment(Base):
    __tablename__ = "portal_attachments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("portal_projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    media_type: Mapped[str] = mapped_column(String(80), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[bytes] = deferred(mapped_column(LargeBinary, nullable=False))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
