from collections.abc import AsyncGenerator

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import metrics
from app.db.session import get_db as _get_db
from app.services.exceptions import ConflictError, NotFoundError, ValidationError


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async for session in _get_db():
        yield session


async def run_service(coro, *, metric_name: str | None = None):
    """Run a service coroutine, translating service-layer exceptions into
    the matching HTTP status codes.

    When `metric_name` is given, records a `{metric_name}.success` /
    `.conflict` / `.not_found` / `.validation_error` counter (see
    app.core.metrics) -- used for the booking success/conflict rates on
    `GET /metrics`.
    """
    try:
        result = await coro
        if metric_name:
            metrics.increment(f"{metric_name}.success")
        return result
    except NotFoundError as exc:
        if metric_name:
            metrics.increment(f"{metric_name}.not_found")
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ConflictError as exc:
        if metric_name:
            metrics.increment(f"{metric_name}.conflict")
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValidationError as exc:
        if metric_name:
            metrics.increment(f"{metric_name}.validation_error")
        raise HTTPException(status_code=422, detail=str(exc)) from exc
