import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.booking import BookingStatus


class CheckoutRequest(BaseModel):
    reservation_id: uuid.UUID
    user_id: uuid.UUID
    idempotency_key: str = Field(min_length=1, max_length=255)


class BookingSeatRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    seat_id: uuid.UUID
    price_cents: int


class BookingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    event_id: uuid.UUID
    reservation_id: uuid.UUID
    idempotency_key: str
    status: BookingStatus
    total_amount_cents: int
    created_at: datetime
    updated_at: datetime
    booking_seats: list[BookingSeatRead] = Field(default_factory=list)
