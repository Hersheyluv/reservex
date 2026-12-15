"""Application entrypoint using the app-factory pattern.

Keeping app construction inside `create_app()` (rather than at module
scope) makes the app trivially importable in tests with different
settings/overrides, and avoids import-time side effects.
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import health
from app.core.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        description="Concurrency-safe event booking platform.",
        version="0.1.0",
        debug=settings.debug,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router, prefix="/api/v1")

    # Phase 3+ will add: events, venues, seats, reservations, bookings,
    # and the websocket router under app.api.routes / app.api.ws.

    return app


app = create_app()
