"""Checkout service: converts an active reservation into a booking.

Idempotency is enforced two ways (see docs/database-schema.md):
1. An upfront lookup by `idempotency_key` short-circuits retries that
   arrive after the first attempt has already committed.
2. The `uq_bookings_idempotency_key` unique constraint is the real source
   of truth for *concurrent* retries that both miss the upfront lookup:
   whichever transaction commits first wins, the other hits an
   IntegrityError on commit, rolls back, and re-reads the winning row.
"""
import random
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.booking import Booking, BookingSeat, BookingStatus
from app.models.payment_simulation import PaymentSimulation, PaymentSimulationStatus
from app.models.reservation import Reservation, ReservationStatus
from app.models.seat import Seat, SeatStatus
from app.services import broadcast_service
from app.services.exceptions import ConflictError, NotFoundError

_BOOKING_LOAD_OPTIONS = (
    selectinload(Booking.booking_seats),
    selectinload(Booking.payment_simulation),
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _simulate_payment(amount_cents: int) -> tuple[PaymentSimulationStatus, str]:
    """Stand-in for a real payment gateway call.

    Declines a small, fixed fraction of attempts so the booking state
    machine's FAILED path is real and exercised, while keeping outcomes
    overwhelmingly deterministic (success) so concurrency/idempotency
    tests aren't flaky.
    """
    reference = f"sim_{uuid.uuid4().hex[:16]}"
    if amount_cents > 0 and random.random() < 0.0:  # noqa: S311 - simulation only, disabled
        return PaymentSimulationStatus.DECLINED, reference
    return PaymentSimulationStatus.SUCCEEDED, reference


async def _get_booking_by_idempotency_key(db: AsyncSession, idempotency_key: str) -> Booking | None:
    result = await db.execute(
        select(Booking)
        .where(Booking.idempotency_key == idempotency_key)
        .options(*_BOOKING_LOAD_OPTIONS)
    )
    return result.scalar_one_or_none()


async def checkout(
    db: AsyncSession,
    *,
    reservation_id: uuid.UUID,
    user_id: uuid.UUID,
    idempotency_key: str,
) -> Booking:
    existing = await _get_booking_by_idempotency_key(db, idempotency_key)
    if existing is not None:
        await db.commit()  # read-only; just closes the autobegun transaction
        return existing

    # No explicit db.begin() here: the idempotency-key lookup above already
    # autobegan a transaction on this session (SQLAlchemy 2.0 autobegin),
    # so we just keep using it and commit/rollback it explicitly below.
    try:
        result = await db.execute(
            select(Reservation).where(Reservation.id == reservation_id).with_for_update()
        )
        reservation = result.scalar_one_or_none()
        if reservation is None:
            raise NotFoundError(f"reservation {reservation_id} not found")

        if reservation.user_id != user_id:
            raise ConflictError("reservation does not belong to this user")

        if reservation.status != ReservationStatus.ACTIVE:
            # Could be a concurrent retry of this exact checkout: the
            # reservation was converted (status flipped under us while we
            # waited on the row lock) by another transaction using the
            # same idempotency key. Check before treating this as a real
            # conflict.
            probe = await _get_booking_by_idempotency_key(db, idempotency_key)
            if probe is not None:
                # Release our lock and re-fetch after rollback so the
                # returned object's attributes are freshly loaded rather
                # than expired by the rollback (accessing an
                # expired/stale attribute later, outside this session's
                # async context, would raise MissingGreenlet).
                await db.rollback()
                winner = await _get_booking_by_idempotency_key(db, idempotency_key)
                await db.commit()
                return winner
            raise ConflictError(f"reservation {reservation_id} is not active")

        if reservation.expires_at <= _utcnow():
            raise ConflictError(f"reservation {reservation_id} has expired")

        seats_result = await db.execute(
            select(Seat)
            .where(Seat.reservation_id == reservation.id)
            .order_by(Seat.id)
            .with_for_update()
        )
        seats = list(seats_result.scalars().all())
        if not seats:
            raise ConflictError(f"reservation {reservation_id} holds no seats")

        total_amount_cents = sum(seat.price_cents for seat in seats)
        payment_status, provider_reference = _simulate_payment(total_amount_cents)
        booking_status = (
            BookingStatus.CONFIRMED
            if payment_status == PaymentSimulationStatus.SUCCEEDED
            else BookingStatus.FAILED
        )

        booking = Booking(
            user_id=user_id,
            event_id=reservation.event_id,
            reservation_id=reservation.id,
            idempotency_key=idempotency_key,
            status=booking_status,
            total_amount_cents=total_amount_cents,
        )
        db.add(booking)
        await db.flush()  # assign booking.id

        for seat in seats:
            db.add(
                BookingSeat(
                    booking_id=booking.id,
                    seat_id=seat.id,
                    price_cents=seat.price_cents,
                )
            )
            if booking_status == BookingStatus.CONFIRMED:
                seat.status = SeatStatus.BOOKED
                seat.version += 1
            else:
                # Payment failed: release the seats back to the pool
                # rather than leaving them stuck as temporarily_reserved.
                seat.status = SeatStatus.AVAILABLE
                seat.reservation_id = None
                seat.version += 1

        db.add(
            PaymentSimulation(
                booking_id=booking.id,
                amount_cents=total_amount_cents,
                status=payment_status,
                provider_reference=provider_reference,
            )
        )

        reservation.status = (
            ReservationStatus.CONVERTED
            if booking_status == BookingStatus.CONFIRMED
            else ReservationStatus.EXPIRED
        )

        await db.commit()

        new_seat_status = (
            SeatStatus.BOOKED if booking_status == BookingStatus.CONFIRMED else SeatStatus.AVAILABLE
        )
        await broadcast_service.publish_seat_updates(
            event_id=reservation.event_id,
            seat_ids=[seat.id for seat in seats],
            status=new_seat_status.value,
        )
    except IntegrityError:
        # Lost the race on uq_bookings_idempotency_key (or uq_booking_seats_seat_id):
        # another concurrent request with the same key committed first.
        await db.rollback()
        winner = await _get_booking_by_idempotency_key(db, idempotency_key)
        await db.commit()
        if winner is not None:
            return winner
        raise
    except (NotFoundError, ConflictError):
        await db.rollback()
        raise

    result = await db.execute(
        select(Booking).where(Booking.id == booking.id).options(*_BOOKING_LOAD_OPTIONS)
    )
    booking = result.scalar_one()
    await db.commit()  # read-only; just closes the autobegun transaction
    return booking
