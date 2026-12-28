from datetime import date, datetime, time
from uuid import uuid4

from sqlalchemy import Date, DateTime, String, Text, Time, func
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class InquiryRecord(Base):
    __tablename__ = "inquiries"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    client_name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    service_type: Mapped[str] = mapped_column(String(32), nullable=False)
    event_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    booking_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    booking_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    draft_reply: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
