"""Integration test for the Phase 4 real-time layer.

Two WebSocket clients connect to the same event's seat-updates socket;
a plain HTTP reservation request is made; both clients must receive
the resulting seat-status broadcast. Exercises the full path:
reservation_service -> broadcast_service -> real Redis Pub/Sub ->
subscriber coroutine -> ConnectionRegistry -> WebSocket.
"""
import asyncio
from collections.abc import AsyncGenerator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_db
from app.main import create_app
from app.models.seat import SeatStatus
from tests.conftest import TEST_DATABASE_URL


@pytest.fixture
def client():
    # TestClient runs the whole ASGI app (including our dependency
    # override) in its own background thread with its own event loop,
    # so this engine must be created fresh here rather than reusing the
    # `engine`/`session_factory` fixtures (which are bound to *this*
    # test's pytest-asyncio event loop) -- asyncpg connections cannot be
    # shared across event loops.
    app_engine = create_async_engine(TEST_DATABASE_URL, pool_size=5, max_overflow=5)
    app_session_factory = async_sessionmaker(bind=app_engine, expire_on_commit=False, autoflush=False)

    app = create_app()

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with app_session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    asyncio.run(app_engine.dispose())


async def test_two_websocket_clients_receive_seat_update_on_reservation(client, seeded_event):
    event_id, user_id, seat_ids = await seeded_event(2)

    with (
        client.websocket_connect(f"/ws/events/{event_id}/seats") as ws_a,
        client.websocket_connect(f"/ws/events/{event_id}/seats") as ws_b,
    ):
        response = client.post(
            "/api/v1/reservations",
            json={
                "event_id": str(event_id),
                "user_id": str(user_id),
                "seat_ids": [str(seat_ids[0])],
            },
        )
        assert response.status_code == 201, response.text

        for ws in (ws_a, ws_b):
            message = ws.receive_json(mode="text")
            assert message["seat_id"] == str(seat_ids[0])
            assert message["status"] == SeatStatus.TEMPORARILY_RESERVED.value
