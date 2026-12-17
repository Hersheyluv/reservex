"""Idempotent checkout: the same idempotency key, fired concurrently and
then again sequentially, must result in exactly one booking row and every
response must reference that same booking."""
import asyncio
import uuid

from sqlalchemy import func, select

from app.models.booking import Booking
from app.services import checkout_service, reservation_service


async def test_concurrent_checkout_same_idempotency_key_creates_one_booking(
    session_factory, seeded_event
):
    event_id, user_id, seat_ids = await seeded_event(num_seats=2)

    async with session_factory() as session:
        reservation = await reservation_service.create_reservation(
            session, event_id=event_id, user_id=user_id, seat_ids=seat_ids
        )
        reservation_id = reservation.id

    idempotency_key = f"idem-{uuid.uuid4()}"

    async def attempt():
        async with session_factory() as session:
            booking = await checkout_service.checkout(
                session,
                reservation_id=reservation_id,
                user_id=user_id,
                idempotency_key=idempotency_key,
            )
            return booking.id

    concurrency = 8
    booking_ids = await asyncio.gather(*[attempt() for _ in range(concurrency)])

    assert len(set(booking_ids)) == 1, f"expected one unique booking, got: {set(booking_ids)}"

    async with session_factory() as session:
        count = (
            await session.execute(
                select(func.count()).select_from(Booking).where(
                    Booking.idempotency_key == idempotency_key
                )
            )
        ).scalar_one()
        assert count == 1


async def test_sequential_duplicate_checkout_returns_same_booking(session_factory, seeded_event):
    event_id, user_id, seat_ids = await seeded_event(num_seats=1)

    async with session_factory() as session:
        reservation = await reservation_service.create_reservation(
            session, event_id=event_id, user_id=user_id, seat_ids=seat_ids
        )
        reservation_id = reservation.id

    idempotency_key = f"idem-seq-{uuid.uuid4()}"

    async with session_factory() as session:
        first = await checkout_service.checkout(
            session,
            reservation_id=reservation_id,
            user_id=user_id,
            idempotency_key=idempotency_key,
        )

    async with session_factory() as session:
        second = await checkout_service.checkout(
            session,
            reservation_id=reservation_id,
            user_id=user_id,
            idempotency_key=idempotency_key,
        )

    assert first.id == second.id
    assert first.total_amount_cents == second.total_amount_cents

    async with session_factory() as session:
        count = (
            await session.execute(
                select(func.count()).select_from(Booking).where(
                    Booking.idempotency_key == idempotency_key
                )
            )
        ).scalar_one()
        assert count == 1
