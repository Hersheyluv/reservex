"""WebSocket endpoint for live seat-status updates on a single event.

Clients connect to `/ws/events/{event_id}/seats` and receive a JSON
message `{"seat_id": ..., "status": ...}` for every seat-state change
published for that event (see `app.services.broadcast_service` and
`app.api.ws.subscriber`). This is a read-only, non-authoritative feed:
the seat list obtained via `GET /api/v1/events/{event_id}/seats` (or an
equivalent REST read) remains the source of truth.
"""
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.api.ws.registry import registry

router = APIRouter()


@router.websocket("/ws/events/{event_id}/seats")
async def seat_updates(websocket: WebSocket, event_id: uuid.UUID) -> None:
    await websocket.accept()
    registry.register(event_id, websocket)
    try:
        while True:
            # This endpoint is push-only; we still need to await
            # something so we notice the client disconnecting.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        registry.unregister(event_id, websocket)
