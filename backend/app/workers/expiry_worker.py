"""Reservation expiry worker entrypoint (stub).

Phase 2 fills in the real polling loop (SELECT ... FOR UPDATE SKIP LOCKED
against the reservations table) — see docs/reservation-expiry-design.md.
This stub exists so `infra/docker-compose.yml` has a working `worker`
service from Phase 1 onward.
"""
import asyncio
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("reservex.worker")


async def main() -> None:
    logger.info("ReserveX expiry worker starting (stub implementation)")
    while True:
        logger.info("tick: expiry sweep not yet implemented (see Phase 2 docs)")
        await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(main())
