"""In-process registry of WebSocket connections, keyed by event_id.

This is deliberately a plain in-memory dict: it only needs to fan out
messages to sockets held open by *this* process. Cross-process fan-out
(multiple API replicas) is what the Redis Pub/Sub subscriber is for --
every process subscribes to the same Redis channel and fans out to its
own local registry.
"""
import uuid

from fastapi import WebSocket


class ConnectionRegistry:
    def __init__(self) -> None:
        self._connections: dict[uuid.UUID, set[WebSocket]] = {}

    def register(self, event_id: uuid.UUID, websocket: WebSocket) -> None:
        self._connections.setdefault(event_id, set()).add(websocket)

    def unregister(self, event_id: uuid.UUID, websocket: WebSocket) -> None:
        sockets = self._connections.get(event_id)
        if sockets is None:
            return
        sockets.discard(websocket)
        if not sockets:
            del self._connections[event_id]

    async def broadcast(self, event_id: uuid.UUID, message: dict) -> None:
        sockets = list(self._connections.get(event_id, ()))
        for websocket in sockets:
            try:
                await websocket.send_json(message)
            except Exception:  # noqa: BLE001 - a dead socket is cleaned up, not fatal
                self.unregister(event_id, websocket)

    def connection_count(self, event_id: uuid.UUID) -> int:
        return len(self._connections.get(event_id, ()))


registry = ConnectionRegistry()
