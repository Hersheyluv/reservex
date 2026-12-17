"""Expiry worker logic test: manipulate `expires_at` into the past (no
real-time sleeping), run `run_expiry_sweep()` directly once, and assert
the seat becomes AVAILABLE again and the reservation transitions to
EXPIRED."""
from datetime import UTC, datetime, timedelta

from app.models.reservation import ReservationStatus
from app.models.seat import Seat, SeatStatus
from app.services import reservation_service
from app.workers.expiry_worker import run_expiry_sweep


async def test_expiry_sweep_releases_expired_reservation(session_factory, seeded_event):
    event_id, user_id, seat_ids = await seeded_event(num_seats=2)

    async with session_factory() as session:
        reservation = await reservation_service.create_reservation(
            session, event_id=event_id, user_id=user_id, seat_ids=seat_ids
        )
        reservation_id = reservation.id

    # Fast-forward: push expires_at into the past directly.
    async with session_factory() as session:
        async with session.begin():
            res = await reservation_service._lock_reservation(session, reservation_id)
            res.expires_at = datetime.now(UTC) - timedelta(seconds=1)

    async with session_factory() as session:
        expired_ids = await run_expiry_sweep(session)

    assert reservation_id in expired_ids

    async with session_factory() as session:
        res = await reservation_service.get_reservation(session, reservation_id)
        assert res.status == ReservationStatus.EXPIRED

        for seat_id in seat_ids:
            seat = await session.get(Seat, seat_id)
            assert seat.status == SeatStatus.AVAILABLE
            assert seat.reservation_id is None


async def test_expiry_sweep_leaves_unexpired_reservation_alone(session_factory, seeded_event):
    event_id, user_id, seat_ids = await seeded_event(num_seats=1)

    async with session_factory() as session:
        reservation = await reservation_service.create_reservation(
            session, event_id=event_id, user_id=user_id, seat_ids=seat_ids
        )
        reservation_id = reservation.id

    async with session_factory() as session:
        expired_ids = await run_expiry_sweep(session)

    assert reservation_id not in expired_ids

    async with session_factory() as session:
        res = await reservation_service.get_reservation(session, reservation_id)
        assert res.status == ReservationStatus.ACTIVE
        seat = await session.get(Seat, seat_ids[0])
        assert seat.status == SeatStatus.TEMPORARILY_RESERVED


async def test_expiry_sweep_does_not_touch_already_converted_reservation(
    session_factory, seeded_event
):
    """A reservation that was converted to a booking before its expires_at
    arrived (the normal checkout-before-expiry path) must never be
    touched by the expiry sweep, even if its expires_at is in the past by
    the time the sweep runs (e.g. because checkout took a while)."""
    from app.services import checkout_service

    event_id, user_id, seat_ids = await seeded_event(num_seats=1)

    async with session_factory() as session:
        reservation = await reservation_service.create_reservation(
            session, event_id=event_id, user_id=user_id, seat_ids=seat_ids
        )
        reservation_id = reservation.id

    async with session_factory() as session:
        booking = await checkout_service.checkout(
            session,
            reservation_id=reservation_id,
            user_id=user_id,
            idempotency_key="expiry-race-key",
        )

    # Force expires_at into the past retroactively (simulating a slow checkout).
    async with session_factory() as session:
        async with session.begin():
            res = await reservation_service._lock_reservation(session, reservation_id)
            res.expires_at = datetime.now(UTC) - timedelta(seconds=1)

    async with session_factory() as session:
        expired_ids = await run_expiry_sweep(session)

    assert reservation_id not in expired_ids

    async with session_factory() as session:
        res = await reservation_service.get_reservation(session, reservation_id)
        assert res.status == ReservationStatus.CONVERTED
        seat = await session.get(Seat, seat_ids[0])
        assert seat.status == SeatStatus.BOOKED
        assert booking.status.value == "confirmed"
