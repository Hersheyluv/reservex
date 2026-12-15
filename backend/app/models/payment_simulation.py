import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import ENUM as PGEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class PaymentSimulationStatus(str, enum.Enum):
    SUCCEEDED = "succeeded"
    DECLINED = "declined"


payment_status_enum = PGEnum(
    PaymentSimulationStatus,
    name="payment_simulation_status",
    create_type=False,
    values_callable=lambda e: [m.value for m in e],
)


class PaymentSimulation(Base):
    """Stand-in for a real payment gateway integration.

    ReserveX's focus is booking concurrency correctness, not payments
    integration, so this table simulates a gateway call (deterministically
    or randomly succeeding/declining) while keeping the booking state
    machine (pending -> confirmed/failed) realistic and testable.
    """

    __tablename__ = "payment_simulations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    booking_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bookings.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[PaymentSimulationStatus] = mapped_column(payment_status_enum, nullable=False)
    provider_reference: Mapped[str] = mapped_column(String(255), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    booking: Mapped["Booking"] = relationship(back_populates="payment_simulation")  # noqa: F821
