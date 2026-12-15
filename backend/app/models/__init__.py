"""Import all models here so Base.metadata is fully populated wherever
`app.models` is imported (used by Alembic's env.py and app startup)."""
from app.models.booking import Booking, BookingSeat, BookingStatus  # noqa: F401
from app.models.event import Event  # noqa: F401
from app.models.payment_simulation import (  # noqa: F401
    PaymentSimulation,
    PaymentSimulationStatus,
)
from app.models.reservation import Reservation, ReservationStatus  # noqa: F401
from app.models.seat import Seat, SeatStatus  # noqa: F401
from app.models.user import User  # noqa: F401
from app.models.venue import SeatSection, Venue  # noqa: F401
