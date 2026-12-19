"""Redis Pub/Sub subscriber coroutine, started on app startup.

Subscribes to `settings.redis_channel_seat_updates` and fans each
message out to the in-process `ConnectionRegistry`. If the Redis
connection drops, reconnects with exponential backoff rather than
letting the background task die silently.
"""
import asyncio
import json
import logging
import uuid

from redis.asyncio import Redis

from app.api.ws.registry import ConnectionRegistry, registry
from app.core.config import get_settings

logger = logging.getLogger("reservex.ws-subscriber")

settings = get_settings()

_INITIAL_BACKOFF_SECONDS = 0.5
_MAX_BACKOFF_SECONDS = 30.0


async def _consume(redis: Redis, conn_registry: ConnectionRegistry) -> None:
    pubsub = redis.pubsub()
    await pubsub.subscribe(settings.redis_channel_seat_updates)
    try:
        async for message in pubsub.listen():
            if message["type"] != "message":
                continue
            try:
                data = json.loads(message["data"])
                event_id = uuid.UUID(data["event_id"])
            except (KeyError, ValueError, TypeError, json.JSONDecodeError):
                logger.warning("dropping malformed seat-update message: %r", message["data"])
                continue
            await conn_registry.broadcast(
                event_id, {"seat_id": data["seat_id"], "status": data["status"]}
            )
    finally:
        await pubsub.unsubscribe(settings.redis_channel_seat_updates)
        await pubsub.aclose()


async def run_subscriber(
    conn_registry: ConnectionRegistry | None = None,
    *,
    redis_url: str | None = None,
) -> None:
    """Long-running loop: (re)connect to Redis and consume forever,
    reconnecting with exponential backoff on any failure.

    Intended to be launched as a background asyncio task from the
    FastAPI lifespan handler and cancelled on shutdown.
    """
    conn_registry = conn_registry or registry
    backoff = _INITIAL_BACKOFF_SECONDS
    while True:
        redis = Redis.from_url(redis_url or settings.redis_url)
        try:
            await _consume(redis, conn_registry)
            # listen() only returns if the pubsub connection was closed
            # cleanly -- still worth backing off before retrying so we
            # don't spin in a tight loop against a flapping Redis.
            backoff = _INITIAL_BACKOFF_SECONDS
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - must survive any transient Redis error
            logger.warning(
                "seat-updates subscriber lost connection; retrying in %.1fs",
                backoff,
                exc_info=True,
            )
        finally:
            await redis.aclose()
        await asyncio.sleep(backoff)
        backoff = min(backoff * 2, _MAX_BACKOFF_SECONDS)
