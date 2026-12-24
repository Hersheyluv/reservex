"""Reservation expiry worker.

Implements the Postgres-polling design from
docs/reservation-expiry-design.md: `SELECT ... FOR UPDATE SKIP LOCKED`
over active-and-past-expiry reservations, releasing their seats back to
AVAILABLE and marking the reservation EXPIRED, in one transaction per
batch. `SKIP LOCKED` means a reservation currently locked by an in-flight
checkout transaction is simply skipped this tick (not blocked on) -- see
docs/sequence-diagrams.md's expiry-vs-checkout race.

`run_expiry_sweep()` is the unit tested directly (no real-time sleeping
required: tests manipulate `expires_at` into the past and call it once).
`main()` is the long-running process entrypoint used by
`infra/docker-compose.yml`'s `worker` service.
"""
import asyncio
import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import metrics
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.db.session import AsyncSessionLocal
from app.models.reservation import Reservation, ReservationStatus
from app.models.seat import Seat, SeatStatus
from app.services import broadcast_service

logger = logging.getLogger("reservex.worker")

settings = get_settings()


async def run_expiry_sweep(db: AsyncSession, *, batch_size: int | None = None) -> list:
    """Expire one batch of due reservations. Returns the list of
    reservation ids that were expired in this call."""
    batch_size = batch_size or settings.expiry_worker_batch_size
    now = datetime.now(UTC)

    expired_ids: list = []
    released_by_event: dict = {}
    async with db.begin():
        result = await db.execute(
            select(Reservation)
            .where(Reservation.status == ReservationStatus.ACTIVE, Reservation.expires_at < now)
            .order_by(Reservation.expires_at)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
        reservations = list(result.scalars().all())

        for reservation in reservations:
            seats_result = await db.execute(
                select(Seat)
                .where(Seat.reservation_id == reservation.id)
                .order_by(Seat.id)
                .with_for_update(skip_locked=True)
            )
            seats = list(seats_result.scalars().all())
            for seat in seats:
                seat.status = SeatStatus.AVAILABLE
                seat.reservation_id = None
                seat.version += 1

            reservation.status = ReservationStatus.EXPIRED
            expired_ids.append(reservation.id)
            released_by_event.setdefault(reservation.event_id, []).extend(
                seat.id for seat in seats
            )

    # Published only after the transaction above has committed -- a
    # worker crash between commit and publish just means one stale seat
    # map until the next poll/reconnect (see docs/sequence-diagrams.md).
    for event_id, seat_ids in released_by_event.items():
        await broadcast_service.publish_seat_updates(
            event_id=event_id, seat_ids=seat_ids, status=SeatStatus.AVAILABLE.value
        )

    return expired_ids


async def main() -> None:
    setup_logging()
    logger.info("ReserveX expiry worker starting")
    while True:
        try:
            async with AsyncSessionLocal() as session:
                expired_ids = await run_expiry_sweep(session)
            if expired_ids:
                metrics.increment("expiry_worker.expired", len(expired_ids))
                logger.info(
                    "expired reservation(s)",
                    extra={"count": len(expired_ids), "reservation_ids": [str(r) for r in expired_ids]},
                )
        except Exception:  # noqa: BLE001 - worker must keep running across transient DB errors
            metrics.increment("expiry_worker.sweep_errors")
            logger.exception("expiry sweep failed; will retry next tick")
        await asyncio.sleep(settings.expiry_worker_poll_interval_seconds)


if __name__ == "__main__":
    asyncio.run(main())
