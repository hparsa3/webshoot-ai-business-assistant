from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, LargeBinary, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, deferred

from .database import Base
from .portal_models import new_id


class TeaserReview(Base):
    __tablename__ = "teaser_reviews"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("portal_projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(150))
    filename: Mapped[str] = mapped_column(String(180))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(24), default="processing")
    original: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    preview: Mapped[bytes | None] = deferred(mapped_column(LargeBinary, nullable=True))
    preview_size: Mapped[int | None] = mapped_column(BigInteger)
    original_size: Mapped[int] = mapped_column(BigInteger)
    feedback: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivery_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    delivery_expires: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TeaserChunk(Base):
    __tablename__ = "teaser_chunks"
    review_id: Mapped[str] = mapped_column(ForeignKey("teaser_reviews.id", ondelete="CASCADE"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(8), primary_key=True)
    position: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class TeaserDriveSource(Base):
    __tablename__ = "teaser_drive_sources"
    review_id: Mapped[str] = mapped_column(ForeignKey("teaser_reviews.id", ondelete="CASCADE"), primary_key=True)
    file_id: Mapped[str] = mapped_column(String(200))
    resource_key: Mapped[str | None] = mapped_column(String(200))
    error: Mapped[str | None] = mapped_column(Text)


class PaymentConfirmation(Base):
    __tablename__ = "payment_confirmations"
    # No cascading foreign keys. Deleting a teaser preserves the financial total.
    review_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    service: Mapped[str] = mapped_column(String(32), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
