import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import ENUM as PGEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class BookingStatus(str, enum.Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    FAILED = "failed"
    CANCELLED = "cancelled"


booking_status_enum = PGEnum(
    BookingStatus, name="booking_status", create_type=False, values_callable=lambda e: [m.value for m in e]
)


class Booking(Base):
    """A completed (or in-progress) checkout, uniquely keyed by an
    idempotency key supplied by the client.

    The unique constraint on `idempotency_key` is what makes checkout
    retries safe: a retried request with the same key hits the unique
    constraint / existing row instead of creating a second booking. See
    docs/sequence-diagrams.md (idempotent checkout retry) and
    docs/database-schema.md.
    """

    __tablename__ = "bookings"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"), nullable=False
    )
    reservation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reservations.id", ondelete="RESTRICT"), nullable=False
    )

    idempotency_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    status: Mapped[BookingStatus] = mapped_column(
        booking_status_enum, nullable=False, default=BookingStatus.PENDING
    )
    total_amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    booking_seats: Mapped[list["BookingSeat"]] = relationship(back_populates="booking")
    payment_simulation: Mapped["PaymentSimulation | None"] = relationship(  # noqa: F821
        back_populates="booking", uselist=False
    )


class BookingSeat(Base):
    """Join table: which seats were part of a given booking.

    Kept separate from `seats.reservation_id` because a seat's reservation
    link is cleared/reused over time, while a booking's seat list must
    remain a permanent historical record even after the seat is later
    involved in other events or (in a real system) refunded and resold.
    """

    __tablename__ = "booking_seats"
    __table_args__ = (
        # Defense in depth: even if a bug let two transactions both believe
        # a seat was free, the database refuses to let the same seat_id be
        # attached to two booking_seats rows. The primary race itself is
        # resolved earlier by SELECT ... FOR UPDATE on the seat row (see
        # docs/sequence-diagrams.md); this constraint guards against
        # mistakes in that application-level logic, not as the primary
        # defense.
        UniqueConstraint("seat_id", name="uq_booking_seats_seat_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    booking_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False
    )
    seat_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("seats.id", ondelete="RESTRICT"), nullable=False
    )
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)

    booking: Mapped["Booking"] = relationship(back_populates="booking_seats")
