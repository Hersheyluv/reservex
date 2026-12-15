// Shared domain types, mirroring backend/app/schemas (Pydantic) response shapes.
// Kept minimal in Phase 1/2; expanded alongside the API in Phase 3+.

export type SeatStatus = "available" | "selected" | "temporarily_reserved" | "booked";

export interface Seat {
  id: string;
  sectionId: string;
  rowLabel: string;
  seatNumber: number;
  status: SeatStatus;
  priceCents: number;
}

export interface EventSummary {
  id: string;
  name: string;
  venueName: string;
  startsAt: string;
}

export interface Reservation {
  id: string;
  seatIds: string[];
  expiresAt: string;
}
