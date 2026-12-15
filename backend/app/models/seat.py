import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ENUM as PGEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class SeatStatus(str, enum.Enum):
    """Denormalized, queryable status for fast seat-map reads.

    This column is a read-optimization / UI convenience. The actual source
    of truth for "is this seat bookable right now" is the combination of
    this status plus the row lock taken during a transaction — see
    docs/database-schema.md for the partial unique index that makes
    double-booking impossible even if this column were ever wrong.
    """

    AVAILABLE = "available"
    SELECTED = "selected"
    TEMPORARILY_RESERVED = "temporarily_reserved"
    BOOKED = "booked"


seat_status_enum = PGEnum(
    SeatStatus, name="seat_status", create_type=False, values_callable=lambda e: [m.value for m in e]
)


class Seat(Base):
    """A bookable seat for a specific event.

    Seats are modeled per-(event, section) rather than purely per-venue:
    the same physical chair is a distinct bookable row per event, which
    keeps the hot-path lock ("lock this seat for this event") a single
    row lookup by primary key, with no join needed at lock time.
    """

    __tablename__ = "seats"
    __table_args__ = (
        UniqueConstraint(
            "event_id", "section_id", "row_label", "seat_number", name="uq_seat_identity"
        ),
        CheckConstraint("price_cents >= 0", name="ck_seat_price_non_negative"),
        Index("ix_seats_event_status", "event_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"), nullable=False
    )
    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("seat_sections.id", ondelete="RESTRICT"), nullable=False
    )

    row_label: Mapped[str] = mapped_column(String(10), nullable=False)
    seat_number: Mapped[int] = mapped_column(Integer, nullable=False)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)

    status: Mapped[SeatStatus] = mapped_column(
        seat_status_enum, nullable=False, default=SeatStatus.AVAILABLE
    )

    # Optimistic-concurrency guard used alongside SELECT FOR UPDATE: every
    # state transition increments this, so a stale in-memory read can be
    # detected even outside the locked transaction (e.g. in cache layers).
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    reservation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reservations.id", ondelete="SET NULL"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    event: Mapped["Event"] = relationship(back_populates="seats")  # noqa: F821
    section: Mapped["SeatSection"] = relationship(back_populates="seats")  # noqa: F821
    reservation: Mapped["Reservation | None"] = relationship(  # noqa: F821
        back_populates="seats", foreign_keys=[reservation_id]
    )
