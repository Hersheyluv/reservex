import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { useCurrentUser } from "../context/CurrentUserContext";
import type { Booking } from "../types";

export default function MyBookingsPage() {
  const { currentUserId } = useCurrentUser();
  const [bookings, setBookings] = useState<Booking[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!currentUserId) return;
    let cancelled = false;
    setLoading(true);
    api
      .listBookings(currentUserId)
      .then((fetched) => {
        if (!cancelled) setBookings(fetched);
      })
      .catch((err: ApiError) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [currentUserId]);

  if (!currentUserId) return <main>Pick a user above to see their bookings.</main>;
  if (loading) return <main>Loading bookings...</main>;
  if (error) return <main>Couldn&apos;t load bookings: {error}</main>;

  return (
    <main>
      <h1>My bookings</h1>
      {bookings.length === 0 && <p>No bookings yet.</p>}
      <ul style={{ listStyle: "none", padding: 0 }}>
        {bookings.map((booking) => (
          <li
            key={booking.id}
            style={{ border: "1px solid #ccc", borderRadius: 8, padding: "1rem", marginBottom: "0.75rem" }}
          >
            <p style={{ margin: 0 }}>
              <Link to={`/bookings/${booking.id}/confirmation`}>{booking.id}</Link>
            </p>
            <p style={{ margin: 0 }}>
              Status: {booking.status} &middot; {booking.booking_seats.length} seat(s) &middot; $
              {(booking.total_amount_cents / 100).toFixed(2)}
            </p>
            <p style={{ margin: 0, color: "#555" }}>
              {new Date(booking.created_at).toLocaleString()}
            </p>
          </li>
        ))}
      </ul>
    </main>
  );
}
