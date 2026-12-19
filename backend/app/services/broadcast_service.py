"""Publish-after-commit helper for seat-state-change notifications.

Per docs/sequence-diagrams.md ("Real-time broadcast of seat-state
change"): callers must only invoke `publish_seat_update` once their
transaction has already committed. Publishing before commit risks
broadcasting a change that gets rolled back.

Redis is a non-authoritative convenience layer here (see
docs/architecture.md §3 and the transactional-outbox discussion in
docs/sequence-diagrams.md) -- a publish that never arrives is a minor
UX gap, not a correctness bug, so this module deliberately does not
retry a failed publish; it logs and moves on.
"""
import json
import logging
import uuid
from typing import Any

from redis.asyncio import Redis

from app.core.config import get_settings

logger = logging.getLogger("reservex.broadcast")

settings = get_settings()

_redis: Redis | None = None


def _get_redis() -> Redis:
    global _redis
    if _redis is None:
        _redis = Redis.from_url(settings.redis_url)
    return _redis


async def publish_seat_update(
    *, event_id: uuid.UUID, seat_id: uuid.UUID, status: str
) -> None:
    """Publish a single seat-state-change event to the seat-updates channel.

    Call this ONLY after the DB transaction that made the change has
    committed successfully.
    """
    payload: dict[str, Any] = {
        "event_id": str(event_id),
        "seat_id": str(seat_id),
        "status": status,
    }
    try:
        await _get_redis().publish(settings.redis_channel_seat_updates, json.dumps(payload))
    except Exception:  # noqa: BLE001 - a lost notification is not a correctness bug
        logger.warning("failed to publish seat update %s", payload, exc_info=True)


async def publish_seat_updates(
    *, event_id: uuid.UUID, seat_ids: list[uuid.UUID], status: str
) -> None:
    """Convenience wrapper for publishing the same status change for
    multiple seats (e.g. every seat in a reservation/booking)."""
    for seat_id in seat_ids:
        await publish_seat_update(event_id=event_id, seat_id=seat_id, status=status)


async def close_redis() -> None:
    global _redis
    if _redis is not None:
        await _redis.aclose()
        _redis = None
