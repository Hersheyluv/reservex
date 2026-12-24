import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { EventSummary, Seat } from "../types";

export default function EventDetailsPage() {
  const { eventId } = useParams<{ eventId: string }>();
  const [event, setEvent] = useState<EventSummary | null>(null);
  const [seats, setSeats] = useState<Seat[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!eventId) return;
    let cancelled = false;
    Promise.all([api.getEvent(eventId), api.listEventSeats(eventId)])
      .then(([fetchedEvent, fetchedSeats]) => {
        if (cancelled) return;
        setEvent(fetchedEvent);
        setSeats(fetchedSeats);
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
  }, [eventId]);

  if (loading) return <main>Loading event...</main>;
  if (error) return <main>Couldn&apos;t load event: {error}</main>;
  if (!event) return <main>Event not found.</main>;

  const availableCount = seats.filter((s) => s.status === "available").length;
  const prices = seats.map((s) => s.price_cents);
  const minPrice = prices.length ? Math.min(...prices) : 0;
  const maxPrice = prices.length ? Math.max(...prices) : 0;

  return (
    <main>
      <h1>{event.name}</h1>
      <p>{event.description}</p>
      <p>
        {new Date(event.starts_at).toLocaleString()} &ndash;{" "}
        {new Date(event.ends_at).toLocaleString()}
      </p>
      <p>
        {availableCount} of {seats.length} seats available
        {prices.length > 0 && (
          <>
            {" "}
            &middot; price{" "}
            {minPrice === maxPrice
              ? `$${(minPrice / 100).toFixed(2)}`
              : `$${(minPrice / 100).toFixed(2)} - $${(maxPrice / 100).toFixed(2)}`}
          </>
        )}
      </p>
      <Link to={`/events/${event.id}/seats`}>
        <button disabled={availableCount === 0}>Select seats</button>
      </Link>
    </main>
  );
}
