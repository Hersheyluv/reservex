import uuid

from pydantic import BaseModel, ConfigDict

from app.models.seat import SeatStatus


class SeatRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_id: uuid.UUID
    section_id: uuid.UUID
    row_label: str
    seat_number: int
    price_cents: int
    status: SeatStatus
    version: int
