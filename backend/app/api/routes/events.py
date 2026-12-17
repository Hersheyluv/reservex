import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.models.event import Event
from app.models.seat import Seat
from app.schemas.event import EventRead
from app.schemas.seat import SeatRead

router = APIRouter(prefix="/events", tags=["events"])


@router.get("", response_model=list[EventRead])
async def list_events(db: AsyncSession = Depends(get_db)) -> list[Event]:
    result = await db.execute(select(Event).order_by(Event.starts_at))
    return list(result.scalars().all())


@router.get("/{event_id}", response_model=EventRead)
async def get_event(event_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Event:
    event = await db.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail=f"event {event_id} not found")
    return event


@router.get("/{event_id}/seats", response_model=list[SeatRead])
async def list_event_seats(event_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[Seat]:
    event = await db.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail=f"event {event_id} not found")

    result = await db.execute(
        select(Seat).where(Seat.event_id == event_id).order_by(Seat.row_label, Seat.seat_number)
    )
    return list(result.scalars().all())
