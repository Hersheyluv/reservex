import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { Booking } from "../types";

export default function BookingConfirmationPage() {
  const { bookingId } = useParams<{ bookingId: string }>();
  const [booking, setBooking] = useState<Booking | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!bookingId) return;
    let cancelled = false;
    api
      .getBooking(bookingId)
      .then((fetched) => {
        if (!cancelled) setBooking(fetched);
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
  }, [bookingId]);

  if (loading) return <main>Loading booking...</main>;
  if (error) return <main>Couldn&apos;t load booking: {error}</main>;
  if (!booking) return <main>Booking not found.</main>;

  return (
    <main>
      <h1>Booking confirmed</h1>
      <div style={{ border: "1px solid #ccc", borderRadius: 8, padding: "1rem", maxWidth: 420 }}>
        <p>
          <strong>Booking ID:</strong> {booking.id}
        </p>
        <p>
          <strong>Status:</strong> {booking.status}
        </p>
        <table style={{ width: "100%", borderCollapse: "collapse" }}>
          <thead>
            <tr>
              <th style={{ textAlign: "left" }}>Seat</th>
              <th style={{ textAlign: "right" }}>Price</th>
            </tr>
          </thead>
          <tbody>
            {booking.booking_seats.map((bs) => (
              <tr key={bs.seat_id}>
                <td>{bs.seat_id}</td>
                <td style={{ textAlign: "right" }}>${(bs.price_cents / 100).toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <td style={{ fontWeight: "bold" }}>Total</td>
              <td style={{ textAlign: "right", fontWeight: "bold" }}>
                ${(booking.total_amount_cents / 100).toFixed(2)}
              </td>
            </tr>
          </tfoot>
        </table>
      </div>
      <p style={{ marginTop: "1rem" }}>
        <Link to="/my-bookings">View my bookings</Link> | <Link to="/">Back to events</Link>
      </p>
    </main>
  );
}
