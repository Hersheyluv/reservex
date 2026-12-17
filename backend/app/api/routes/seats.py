import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.models.seat import Seat
from app.schemas.seat import SeatRead

router = APIRouter(prefix="/seats", tags=["seats"])


@router.get("/{seat_id}", response_model=SeatRead)
async def get_seat(seat_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Seat:
    seat = await db.get(Seat, seat_id)
    if seat is None:
        raise HTTPException(status_code=404, detail=f"seat {seat_id} not found")
    return seat
