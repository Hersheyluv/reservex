import type {
  ApiErrorBody,
  Booking,
  EventSummary,
  Reservation,
  Seat,
  User,
} from "../types";

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000/api/v1";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = (await res.json()) as ApiErrorBody;
      if (body.detail) detail = body.detail;
    } catch {
      // response body wasn't JSON; fall back to the status text above
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const api = {
  listUsers: () => request<User[]>("/users"),

  listEvents: () => request<EventSummary[]>("/events"),
  getEvent: (eventId: string) => request<EventSummary>(`/events/${eventId}`),
  listEventSeats: (eventId: string) => request<Seat[]>(`/events/${eventId}/seats`),

  createReservation: (input: { event_id: string; user_id: string; seat_ids: string[] }) =>
    request<Reservation>("/reservations", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  getReservation: (reservationId: string) =>
    request<Reservation>(`/reservations/${reservationId}`),
  extendReservation: (reservationId: string, additionalSeconds = 300) =>
    request<Reservation>(`/reservations/${reservationId}/extend`, {
      method: "POST",
      body: JSON.stringify({ additional_seconds: additionalSeconds }),
    }),
  cancelReservation: (reservationId: string) =>
    request<Reservation>(`/reservations/${reservationId}/cancel`, { method: "POST" }),

  checkout: (input: { reservation_id: string; user_id: string; idempotency_key: string }) =>
    request<Booking>("/bookings/checkout", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  getBooking: (bookingId: string) => request<Booking>(`/bookings/${bookingId}`),
  listBookings: (userId: string) =>
    request<Booking[]>(`/bookings?user_id=${encodeURIComponent(userId)}`),
};
