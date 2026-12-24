import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, run_service
from app.models.reservation import Reservation
from app.schemas.reservation import ReservationCreate, ReservationExtend, ReservationRead
from app.services import reservation_service

router = APIRouter(prefix="/reservations", tags=["reservations"])


def _to_read(reservation: Reservation) -> ReservationRead:
    return ReservationRead(
        id=reservation.id,
        event_id=reservation.event_id,
        user_id=reservation.user_id,
        status=reservation.status,
        created_at=reservation.created_at,
        expires_at=reservation.expires_at,
        seat_ids=[seat.id for seat in reservation.seats],
    )


@router.post("", response_model=ReservationRead, status_code=201)
async def create_reservation(
    payload: ReservationCreate, db: AsyncSession = Depends(get_db)
) -> ReservationRead:
    reservation = await run_service(
        reservation_service.create_reservation(
            db,
            event_id=payload.event_id,
            user_id=payload.user_id,
            seat_ids=payload.seat_ids,
        ),
        metric_name="reservation_create",
    )
    return _to_read(reservation)


@router.get("/{reservation_id}", response_model=ReservationRead)
async def get_reservation(
    reservation_id: uuid.UUID, db: AsyncSession = Depends(get_db)
) -> ReservationRead:
    reservation = await run_service(reservation_service.get_reservation(db, reservation_id))
    return _to_read(reservation)


@router.post("/{reservation_id}/extend", response_model=ReservationRead)
async def extend_reservation(
    reservation_id: uuid.UUID,
    payload: ReservationExtend,
    db: AsyncSession = Depends(get_db),
) -> ReservationRead:
    reservation = await run_service(
        reservation_service.extend_reservation(
            db, reservation_id=reservation_id, additional_seconds=payload.additional_seconds
        )
    )
    reservation = await run_service(reservation_service.get_reservation(db, reservation.id))
    return _to_read(reservation)


@router.post("/{reservation_id}/cancel", response_model=ReservationRead)
async def cancel_reservation(
    reservation_id: uuid.UUID, db: AsyncSession = Depends(get_db)
) -> ReservationRead:
    reservation = await run_service(
        reservation_service.cancel_reservation(db, reservation_id=reservation_id)
    )
    reservation = await run_service(reservation_service.get_reservation(db, reservation.id))
    return _to_read(reservation)
