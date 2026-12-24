// Shared domain types, mirroring backend/app/schemas (Pydantic) response
// shapes field-for-field (snake_case, as FastAPI serializes them) so the
// API client needs no translation layer.

export type SeatStatus = "available" | "selected" | "temporarily_reserved" | "booked";

export interface User {
  id: string;
  email: string;
  full_name: string;
}

export interface EventSummary {
  id: string;
  venue_id: string;
  name: string;
  description: string;
  starts_at: string;
  ends_at: string;
  created_at: string;
}

export interface Seat {
  id: string;
  event_id: string;
  section_id: string;
  row_label: string;
  seat_number: number;
  price_cents: number;
  status: SeatStatus;
  version: number;
}

export type ReservationStatus = "active" | "converted" | "expired";

export interface Reservation {
  id: string;
  event_id: string;
  user_id: string;
  status: ReservationStatus;
  created_at: string;
  expires_at: string;
  seat_ids: string[];
}

export type BookingStatus = "pending" | "confirmed" | "failed" | "cancelled";

export interface BookingSeat {
  seat_id: string;
  price_cents: number;
}

export interface Booking {
  id: string;
  user_id: string;
  event_id: string;
  reservation_id: string;
  idempotency_key: string;
  status: BookingStatus;
  total_amount_cents: number;
  created_at: string;
  updated_at: string;
  booking_seats: BookingSeat[];
}

export interface SeatUpdateMessage {
  event_id: string;
  seat_id: string;
  status: SeatStatus;
}

export interface ApiErrorBody {
  detail?: string;
}
