// Placeholder hook for the real-time seat-availability WebSocket connection.
// Implemented in Phase 4 alongside the backend websocket layer
// (see docs/architecture.md and docs/sequence-diagrams.md).
export function useSeatSocket(_eventId: string): void {
  // Phase 4: open ws://.../ws/events/{eventId}/seats, subscribe to
  // Redis-Pub/Sub-sourced seat-state messages, update local seat map state.
}
