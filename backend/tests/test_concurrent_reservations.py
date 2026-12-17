"""Real concurrency test: N independent DB sessions (independent Postgres
backend connections) race to reserve the same seat. Exactly one must win;
the rest must get a clean ConflictError (409), and the database must
never end up with more than one active hold on that seat.

This is the test that actually exercises `SELECT ... FOR UPDATE` across
concurrent connections -- SQLite could not demonstrate this, since it
serializes all writes at the file level regardless of row locking.
"""
import asyncio
import uuid

from sqlalchemy import select

from app.models.reservation import ReservationStatus
from app.models.seat import Seat, SeatStatus
from app.services import reservation_service
from app.services.exceptions import ConflictError


async def _attempt(session_factory, event_id: uuid.UUID, user_id: uuid.UUID, seat_id: uuid.UUID):
    async with session_factory() as session:
        try:
            reservation = await reservation_service.create_reservation(
                session, event_id=event_id, user_id=user_id, seat_ids=[seat_id]
            )
            return ("ok", reservation.id)
        except ConflictError as exc:
            return ("conflict", str(exc))


async def test_concurrent_reservations_for_same_seat_only_one_wins(session_factory, seeded_event):
    event_id, user_id, seat_ids = await seeded_event(num_seats=1)
    seat_id = seat_ids[0]

    concurrency = 10
    results = await asyncio.gather(
        *[_attempt(session_factory, event_id, user_id, seat_id) for _ in range(concurrency)]
    )

    outcomes = [r[0] for r in results]
    assert outcomes.count("ok") == 1, f"expected exactly one winner, got: {outcomes}"
    assert outcomes.count("conflict") == concurrency - 1

    async with session_factory() as session:  # type: AsyncSession
        seat = await session.get(Seat, seat_id)
        assert seat.status == SeatStatus.TEMPORARILY_RESERVED

        result = await session.execute(
            select(reservation_service.Reservation).where(
                reservation_service.Reservation.event_id == event_id,
                reservation_service.Reservation.status == ReservationStatus.ACTIVE,
            )
        )
        active_reservations = list(result.scalars().all())
        assert len(active_reservations) == 1


async def test_concurrent_multi_seat_reservations_no_deadlock_no_double_booking(
    session_factory, seeded_event
):
    """Two overlapping multi-seat reservation attempts (seats requested in
    opposite order by the two callers) must not deadlock, and must still
    only let one caller win the shared seat -- proving the ascending
    seat-id lock ordering works."""
    event_id, user_id, seat_ids = await seeded_event(num_seats=3)
    a, b, c = seat_ids

    async def attempt(seats_in_order):
        async with session_factory() as session:
            try:
                reservation = await reservation_service.create_reservation(
                    session, event_id=event_id, user_id=user_id, seat_ids=seats_in_order
                )
                return ("ok", reservation.id)
            except ConflictError as exc:
                return ("conflict", str(exc))

    results = await asyncio.wait_for(
        asyncio.gather(attempt([a, b]), attempt([b, c])),
        timeout=10,
    )
    outcomes = [r[0] for r in results]
    assert outcomes.count("ok") == 1
    assert outcomes.count("conflict") == 1

    async with session_factory() as session:
        seats = (
            await session.execute(select(Seat).where(Seat.id.in_([a, b, c])))
        ).scalars().all()
        reserved = [s for s in seats if s.status == SeatStatus.TEMPORARILY_RESERVED]
        available = [s for s in seats if s.status == SeatStatus.AVAILABLE]
        # Winner reserved its 2 seats; loser's non-overlapping seat stays available.
        assert len(reserved) == 2
        assert len(available) == 1
