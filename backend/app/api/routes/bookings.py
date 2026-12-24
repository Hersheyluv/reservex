import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_db, run_service
from app.models.booking import Booking
from app.schemas.booking import BookingRead, CheckoutRequest
from app.services import checkout_service

router = APIRouter(prefix="/bookings", tags=["bookings"])


def _to_read(booking: Booking) -> BookingRead:
    return BookingRead.model_validate(booking)


@router.get("", response_model=list[BookingRead])
async def list_bookings(
    user_id: uuid.UUID, db: AsyncSession = Depends(get_db)
) -> list[BookingRead]:
    """List bookings for a single user (My Bookings page).

    Scoped by a required `user_id` query param rather than returning
    every booking -- there's no auth layer yet (deferred, see
    docs/roadmap.md Phase 5), so this is the only access control we have.
    """
    result = await db.execute(
        select(Booking)
        .where(Booking.user_id == user_id)
        .options(selectinload(Booking.booking_seats), selectinload(Booking.payment_simulation))
        .order_by(Booking.created_at.desc())
    )
    return [_to_read(b) for b in result.scalars().all()]


@router.post("/checkout", response_model=BookingRead, status_code=201)
async def checkout(payload: CheckoutRequest, db: AsyncSession = Depends(get_db)) -> BookingRead:
    booking = await run_service(
        checkout_service.checkout(
            db,
            reservation_id=payload.reservation_id,
            user_id=payload.user_id,
            idempotency_key=payload.idempotency_key,
        ),
        metric_name="checkout",
    )
    return _to_read(booking)


@router.get("/{booking_id}", response_model=BookingRead)
async def get_booking(booking_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> BookingRead:
    result = await db.execute(
        select(Booking)
        .where(Booking.id == booking_id)
        .options(selectinload(Booking.booking_seats), selectinload(Booking.payment_simulation))
    )
    booking = result.scalar_one_or_none()
    if booking is None:
        raise HTTPException(status_code=404, detail=f"booking {booking_id} not found")
    return _to_read(booking)
