import { useEffect, useRef } from "react";
import { API_BASE_URL } from "../api/client";
import type { SeatStatus, SeatUpdateMessage } from "../types";

function wsUrlForEvent(eventId: string): string {
  // API_BASE_URL is e.g. "http://localhost:8000/api/v1"; the websocket
  // endpoint lives at the API root (no /api/v1 prefix, no /seats path
  // nesting under it) per backend/app/api/ws/seat_updates.py.
  const apiUrl = new URL(API_BASE_URL);
  const wsProtocol = apiUrl.protocol === "https:" ? "wss:" : "ws:";
  return `${wsProtocol}//${apiUrl.host}/ws/events/${eventId}/seats`;
}

/**
 * Subscribes to live seat-status updates for a single event over the
 * `/ws/events/{event_id}/seats` WebSocket (see
 * backend/app/api/ws/seat_updates.py + broadcast_service.py). Calls
 * `onSeatUpdate` for every `{seat_id, status}` message received.
 *
 * This is a read-only, non-authoritative feed: callers should still
 * load the initial seat map via `api.listEventSeats`.
 */
export function useSeatSocket(
  eventId: string | undefined,
  onSeatUpdate: (seatId: string, status: SeatStatus) => void,
): void {
  const onSeatUpdateRef = useRef(onSeatUpdate);
  onSeatUpdateRef.current = onSeatUpdate;

  useEffect(() => {
    if (!eventId) return;

    let socket: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | undefined;
    let closedByCleanup = false;
    let attempt = 0;

    function connect() {
      socket = new WebSocket(wsUrlForEvent(eventId!));

      socket.onopen = () => {
        attempt = 0;
      };

      socket.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data) as SeatUpdateMessage;
          if (message.seat_id && message.status) {
            onSeatUpdateRef.current(message.seat_id, message.status);
          }
        } catch {
          // ignore malformed frames
        }
      };

      socket.onclose = () => {
        if (closedByCleanup) return;
        // Reconnect with capped exponential backoff rather than hammering
        // a backend that's briefly down (e.g. mid-deploy).
        const delay = Math.min(1000 * 2 ** attempt, 15000);
        attempt += 1;
        reconnectTimer = setTimeout(connect, delay);
      };

      socket.onerror = () => {
        socket?.close();
      };
    }

    connect();

    return () => {
      closedByCleanup = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      socket?.close();
    };
  }, [eventId]);
}
