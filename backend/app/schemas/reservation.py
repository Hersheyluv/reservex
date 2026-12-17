import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.reservation import ReservationStatus


class ReservationCreate(BaseModel):
    event_id: uuid.UUID
    user_id: uuid.UUID
    seat_ids: list[uuid.UUID] = Field(min_length=1)


class ReservationExtend(BaseModel):
    additional_seconds: int = Field(default=300, gt=0, le=3600)


class ReservationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_id: uuid.UUID
    user_id: uuid.UUID
    status: ReservationStatus
    created_at: datetime
    expires_at: datetime
    seat_ids: list[uuid.UUID] = Field(default_factory=list)
