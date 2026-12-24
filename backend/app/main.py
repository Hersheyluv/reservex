"""Application entrypoint using the app-factory pattern.

Keeping app construction inside `create_app()` (rather than at module
scope) makes the app trivially importable in tests with different
settings/overrides, and avoids import-time side effects.
"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import bookings, events, health, metrics, reservations, seats, users
from app.api.ws import seat_updates
from app.api.ws.subscriber import run_subscriber
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.core.request_logging import RequestLoggingMiddleware

setup_logging()
logger = logging.getLogger("reservex.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    subscriber_task = asyncio.create_task(run_subscriber())
    try:
        yield
    finally:
        subscriber_task.cancel()
        try:
            await subscriber_task
        except asyncio.CancelledError:
            pass


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        description="Concurrency-safe event booking platform.",
        version="0.1.0",
        debug=settings.debug,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RequestLoggingMiddleware)

    app.include_router(health.router, prefix="/api/v1")
    app.include_router(events.router, prefix="/api/v1")
    app.include_router(seats.router, prefix="/api/v1")
    app.include_router(reservations.router, prefix="/api/v1")
    app.include_router(bookings.router, prefix="/api/v1")
    app.include_router(users.router, prefix="/api/v1")
    app.include_router(metrics.router, prefix="/api/v1")
    app.include_router(seat_updates.router)

    return app


app = create_app()
