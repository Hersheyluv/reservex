import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { EventSummary } from "../types";

export default function LandingPage() {
  const [events, setEvents] = useState<EventSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .listEvents()
      .then((fetched) => {
        if (!cancelled) setEvents(fetched);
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
  }, []);

  if (loading) return <main>Loading events...</main>;
  if (error) return <main>Couldn&apos;t load events: {error}</main>;

  return (
    <main>
      <h1>Upcoming Events</h1>
      {events.length === 0 && <p>No events yet. Run the seed script to create one.</p>}
      <ul style={{ listStyle: "none", padding: 0 }}>
        {events.map((event) => (
          <li
            key={event.id}
            style={{ border: "1px solid #ccc", borderRadius: 8, padding: "1rem", marginBottom: "0.75rem" }}
          >
            <h2 style={{ margin: "0 0 0.25rem" }}>
              <Link to={`/events/${event.id}`}>{event.name}</Link>
            </h2>
            <p style={{ margin: "0 0 0.25rem", color: "#555" }}>{event.description}</p>
            <p style={{ margin: 0 }}>
              Starts {new Date(event.starts_at).toLocaleString()}
            </p>
          </li>
        ))}
      </ul>
    </main>
  );
}
