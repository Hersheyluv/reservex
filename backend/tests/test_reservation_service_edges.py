"""Service-level edge cases for reservation_service and checkout_service
not already covered by the concurrency/idempotency/expiry tests: not
found / conflict / validation paths, extend, and cancel."""
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.models.reservation import ReservationStatus
from app.models.seat import Seat, SeatStatus
from app.services import checkout_service, reservation_service
from app.services.exceptions import ConflictError, NotFoundError, ValidationError


async def test_create_reservation_rejects_empty_seat_ids(db, seeded_event):
    event_id, user_id, _ = await seeded_event(num_seats=1)
    with pytest.raises(ValidationError):
        await reservation_service.create_reservation(
            db, event_id=event_id, user_id=user_id, seat_ids=[]
        )


async def test_create_reservation_unknown_event_raises_not_found(db, seeded_event):
    _, user_id, seat_ids = await seeded_event(num_seats=1)
    with pytest.raises(NotFoundError):
        await reservation_service.create_reservation(
            db, event_id=uuid.uuid4(), user_id=user_id, seat_ids=seat_ids
        )


async def test_create_reservation_unknown_seat_raises_not_found(db, seeded_event):
    event_id, user_id, _ = await seeded_event(num_seats=1)
    with pytest.raises(NotFoundError):
        await reservation_service.create_reservation(
            db, event_id=event_id, user_id=user_id, seat_ids=[uuid.uuid4()]
        )


async def test_create_reservation_already_reserved_seat_raises_conflict(
    session_factory, seeded_event
):
    event_id, user_id, seat_ids = await seeded_event(num_seats=1)
    async with session_factory() as s1:
        await reservation_service.create_reservation(
            s1, event_id=event_id, user_id=user_id, seat_ids=seat_ids
        )
    async with session_factory() as s2:
        with pytest.raises(ConflictError):
            await reservation_service.create_reservation(
                s2, event_id=event_id, user_id=user_id, seat_ids=seat_ids
            )


async def test_extend_reservation_pushes_back_expiry(db, seeded_event):
    event_id, user_id, seat_ids = await seeded_event(num_seats=1)
    reservation = await reservation_service.create_reservation(
        db, event_id=event_id, user_id=user_id, seat_ids=seat_ids
    )
    original_expiry = reservation.expires_at

    extended = await reservation_service.extend_reservation(
        db, reservation_id=reservation.id, additional_seconds=120
    )
    assert extended.expires_at > original_expiry


async def test_extend_reservation_unknown_id_raises_not_found(db):
    with pytest.raises(NotFoundError):
        await reservation_service.extend_reservation(
            db, reservation_id=uuid.uuid4(), additional_seconds=60
        )


async def test_extend_already_expired_reservation_raises_conflict(db, seeded_event):
    event_id, user_id, seat_ids = await seeded_event(num_seats=1)
    reservation = await reservation_service.create_reservation(
        db, event_id=event_id, user_id=user_id, seat_ids=seat_ids
    )
    async with db.begin():
        res = await reservation_service._lock_reservation(db, reservation.id)
        res.expires_at = datetime.now(UTC) - timedelta(seconds=1)

    with pytest.raises(ConflictError):
        await reservation_service.extend_reservation(
            db, reservation_id=reservation.id, additional_seconds=60
        )


async def test_cancel_reservation_releases_seats(db, seeded_event):
    event_id, user_id, seat_ids = await seeded_event(num_seats=2)
    reservation = await reservation_service.create_reservation(
        db, event_id=event_id, user_id=user_id, seat_ids=seat_ids
    )

    cancelled = await reservation_service.cancel_reservation(db, reservation_id=reservation.id)
    assert cancelled.status == ReservationStatus.EXPIRED

    for seat_id in seat_ids:
        seat = await db.get(Seat, seat_id)
        assert seat.status == SeatStatus.AVAILABLE
        assert seat.reservation_id is None


async def test_cancel_already_cancelled_reservation_raises_conflict(db, seeded_event):
    event_id, user_id, seat_ids = await seeded_event(num_seats=1)
    reservation = await reservation_service.create_reservation(
        db, event_id=event_id, user_id=user_id, seat_ids=seat_ids
    )
    await reservation_service.cancel_reservation(db, reservation_id=reservation.id)

    with pytest.raises(ConflictError):
        await reservation_service.cancel_reservation(db, reservation_id=reservation.id)


async def test_checkout_unknown_reservation_raises_not_found(db):
    with pytest.raises(NotFoundError):
        await checkout_service.checkout(
            db,
            reservation_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            idempotency_key=f"k-{uuid.uuid4()}",
        )


async def test_checkout_wrong_user_raises_conflict(db, seeded_event):
    event_id, user_id, seat_ids = await seeded_event(num_seats=1)
    reservation = await reservation_service.create_reservation(
        db, event_id=event_id, user_id=user_id, seat_ids=seat_ids
    )
    with pytest.raises(ConflictError):
        await checkout_service.checkout(
            db,
            reservation_id=reservation.id,
            user_id=uuid.uuid4(),
            idempotency_key=f"k-{uuid.uuid4()}",
        )


async def test_checkout_expired_reservation_raises_conflict(db, seeded_event):
    event_id, user_id, seat_ids = await seeded_event(num_seats=1)
    reservation = await reservation_service.create_reservation(
        db, event_id=event_id, user_id=user_id, seat_ids=seat_ids
    )
    async with db.begin():
        res = await reservation_service._lock_reservation(db, reservation.id)
        res.expires_at = datetime.now(UTC) - timedelta(seconds=1)

    with pytest.raises(ConflictError):
        await checkout_service.checkout(
            db,
            reservation_id=reservation.id,
            user_id=user_id,
            idempotency_key=f"k-{uuid.uuid4()}",
        )


async def test_checkout_success_marks_reservation_converted_and_seats_booked(
    db, seeded_event
):
    event_id, user_id, seat_ids = await seeded_event(num_seats=2)
    reservation = await reservation_service.create_reservation(
        db, event_id=event_id, user_id=user_id, seat_ids=seat_ids
    )
    booking = await checkout_service.checkout(
        db,
        reservation_id=reservation.id,
        user_id=user_id,
        idempotency_key=f"k-{uuid.uuid4()}",
    )
    assert booking.status.value == "confirmed"
    assert len(booking.booking_seats) == 2
    assert booking.payment_simulation is not None

    res = await reservation_service.get_reservation(db, reservation.id)
    assert res.status == ReservationStatus.CONVERTED
    for seat_id in seat_ids:
        seat = await db.get(Seat, seat_id)
        assert seat.status == SeatStatus.BOOKED
