"""Reservation (seat-hold) service.

Implements the locking strategy described in docs/database-schema.md
("Lock ordering strategy") and docs/sequence-diagrams.md: every seat lock
acquisition sorts seat ids ascending before issuing `SELECT ... FOR
UPDATE`, so concurrent transactions that need overlapping seat sets never
deadlock -- one always wins the first lock and the other simply waits.
"""
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.models.event import Event
from app.models.reservation import Reservation, ReservationStatus
from app.models.seat import Seat, SeatStatus
from app.services import broadcast_service
from app.services.exceptions import ConflictError, NotFoundError, ValidationError

settings = get_settings()


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def create_reservation(
    db: AsyncSession,
    *,
    event_id: uuid.UUID,
    user_id: uuid.UUID,
    seat_ids: list[uuid.UUID],
    hold_seconds: int | None = None,
) -> Reservation:
    """Create a time-bound hold on `seat_ids` for `event_id`.

    Locks the seat rows in ascending id order, verifies the event exists
    and every seat belongs to it and is currently AVAILABLE, then creates
    the reservation and flips the seats to TEMPORARILY_RESERVED, all in
    one transaction.
    """
    if not seat_ids:
        raise ValidationError("seat_ids must not be empty")

    sorted_seat_ids = sorted(set(seat_ids), key=str)
    hold_seconds = hold_seconds or settings.reservation_hold_seconds

    async with db.begin():
        event = await db.get(Event, event_id)
        if event is None:
            raise NotFoundError(f"event {event_id} not found")

        result = await db.execute(
            select(Seat)
            .where(Seat.id.in_(sorted_seat_ids), Seat.event_id == event_id)
            .order_by(Seat.id)
            .with_for_update()
        )
        seats = list(result.scalars().all())

        if len(seats) != len(sorted_seat_ids):
            found_ids = {s.id for s in seats}
            missing = [str(sid) for sid in sorted_seat_ids if sid not in found_ids]
            raise NotFoundError(f"seat(s) not found for this event: {missing}")

        unavailable = [str(s.id) for s in seats if s.status != SeatStatus.AVAILABLE]
        if unavailable:
            raise ConflictError(f"seat(s) no longer available: {unavailable}")

        now = _utcnow()
        reservation = Reservation(
            event_id=event_id,
            user_id=user_id,
            status=ReservationStatus.ACTIVE,
            expires_at=now + timedelta(seconds=hold_seconds),
        )
        db.add(reservation)
        await db.flush()  # assign reservation.id

        for seat in seats:
            seat.status = SeatStatus.TEMPORARILY_RESERVED
            seat.reservation_id = reservation.id
            seat.version += 1

        reservation_id = reservation.id
        locked_seat_ids = [seat.id for seat in seats]

    # Published only after the transaction above has committed -- see
    # docs/sequence-diagrams.md ("Real-time broadcast of seat-state change").
    await broadcast_service.publish_seat_updates(
        event_id=event_id,
        seat_ids=locked_seat_ids,
        status=SeatStatus.TEMPORARILY_RESERVED.value,
    )

    return await get_reservation(db, reservation_id)


async def _lock_reservation(db: AsyncSession, reservation_id: uuid.UUID) -> Reservation:
    result = await db.execute(
        select(Reservation).where(Reservation.id == reservation_id).with_for_update()
    )
    reservation = result.scalar_one_or_none()
    if reservation is None:
        raise NotFoundError(f"reservation {reservation_id} not found")
    return reservation


async def extend_reservation(
    db: AsyncSession, *, reservation_id: uuid.UUID, additional_seconds: int
) -> Reservation:
    """Push back `expires_at` on a still-active, unexpired reservation."""
    async with db.begin():
        reservation = await _lock_reservation(db, reservation_id)

        if reservation.status != ReservationStatus.ACTIVE:
            raise ConflictError(f"reservation {reservation_id} is not active")
        if reservation.expires_at <= _utcnow():
            raise ConflictError(f"reservation {reservation_id} has already expired")

        reservation.expires_at = reservation.expires_at + timedelta(seconds=additional_seconds)

    return reservation


async def cancel_reservation(db: AsyncSession, *, reservation_id: uuid.UUID) -> Reservation:
    """Release an active reservation's seats back to AVAILABLE early
    (user-initiated cancel, as opposed to passive expiry by the worker)."""
    async with db.begin():
        reservation = await _lock_reservation(db, reservation_id)

        if reservation.status != ReservationStatus.ACTIVE:
            raise ConflictError(f"reservation {reservation_id} is not active")

        result = await db.execute(
            select(Seat)
            .where(Seat.reservation_id == reservation.id)
            .order_by(Seat.id)
            .with_for_update()
        )
        seats = list(result.scalars().all())
        for seat in seats:
            seat.status = SeatStatus.AVAILABLE
            seat.reservation_id = None
            seat.version += 1

        reservation.status = ReservationStatus.EXPIRED
        event_id = reservation.event_id
        released_seat_ids = [seat.id for seat in seats]

    await broadcast_service.publish_seat_updates(
        event_id=event_id, seat_ids=released_seat_ids, status=SeatStatus.AVAILABLE.value
    )

    return reservation


async def get_reservation(db: AsyncSession, reservation_id: uuid.UUID) -> Reservation:
    result = await db.execute(
        select(Reservation)
        .where(Reservation.id == reservation_id)
        .options(selectinload(Reservation.seats))
    )
    reservation = result.scalar_one_or_none()
    # Read-only: commit immediately so this call never leaves an
    # autobegun transaction open on the caller's session.
    await db.commit()
    if reservation is None:
        raise NotFoundError(f"reservation {reservation_id} not found")
    return reservation
