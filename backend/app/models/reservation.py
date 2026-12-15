import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, func, text
from sqlalchemy.dialects.postgresql import ENUM as PGEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class ReservationStatus(str, enum.Enum):
    ACTIVE = "active"
    EXPIRED = "expired"
    CONVERTED = "converted"  # converted into a booking via successful checkout


reservation_status_enum = PGEnum(
    ReservationStatus,
    name="reservation_status",
    create_type=False,
    values_callable=lambda e: [m.value for m in e],
)


class Reservation(Base):
    """A time-bound hold on one or more seats for a single event.

    Created when a user selects seats; gives them `hold_seconds` to
    complete checkout before the expiry worker releases the seats. See
    docs/reservation-expiry-design.md for how expiry is detected and
    docs/sequence-diagrams.md for the race against checkout.
    """

    __tablename__ = "reservations"
    __table_args__ = (
        # The expiry worker's hot query is "find ACTIVE reservations whose
        # expires_at has passed"; this partial index keeps that scan cheap
        # regardless of how many EXPIRED/CONVERTED rows accumulate.
        Index(
            "ix_reservations_active_expiry",
            "expires_at",
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    status: Mapped[ReservationStatus] = mapped_column(
        reservation_status_enum, nullable=False, default=ReservationStatus.ACTIVE
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    seats: Mapped[list["Seat"]] = relationship(  # noqa: F821
        back_populates="reservation", foreign_keys="Seat.reservation_id"
    )
