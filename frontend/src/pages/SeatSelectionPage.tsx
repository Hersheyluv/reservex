import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { useSeatSocket } from "../hooks/useSeatSocket";
import { useCurrentUser } from "../context/CurrentUserContext";
import { groupByRow } from "../lib/seats";
import type { Seat, SeatStatus } from "../types";

const STATUS_COLORS: Record<SeatStatus, string> = {
  available: "#2e7d32",
  selected: "#1565c0",
  temporarily_reserved: "#f9a825",
  booked: "#9e9e9e",
};

export default function SeatSelectionPage() {
  const { eventId } = useParams<{ eventId: string }>();
  const navigate = useNavigate();
  const { currentUserId } = useCurrentUser();

  const [seats, setSeats] = useState<Seat[]>([]);
  const [selectedSeatIds, setSelectedSeatIds] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reserving, setReserving] = useState(false);

  useEffect(() => {
    if (!eventId) return;
    let cancelled = false;
    api
      .listEventSeats(eventId)
      .then((fetched) => {
        if (!cancelled) setSeats(fetched);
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

  // Live seat-state updates: a seat another user reserves/books disappears
  // from "available" here in real time, and one that expires/gets
  // cancelled comes back.
  const handleSeatUpdate = useCallback((seatId: string, status: SeatStatus) => {
    setSeats((prev) => prev.map((seat) => (seat.id === seatId ? { ...seat, status } : seat)));
    if (status !== "available") {
      setSelectedSeatIds((prev) => {
        if (!prev.has(seatId)) return prev;
        const next = new Set(prev);
        next.delete(seatId);
        return next;
      });
    }
  }, []);
  useSeatSocket(eventId, handleSeatUpdate);

  const rows = useMemo(() => groupByRow(seats), [seats]);

  const selectedSeats = seats.filter((s) => selectedSeatIds.has(s.id));
  const totalCents = selectedSeats.reduce((sum, s) => sum + s.price_cents, 0);

  function toggleSeat(seat: Seat) {
    if (seat.status !== "available" && !selectedSeatIds.has(seat.id)) return;
    setSelectedSeatIds((prev) => {
      const next = new Set(prev);
      if (next.has(seat.id)) next.delete(seat.id);
      else next.add(seat.id);
      return next;
    });
  }

  async function handleReserve() {
    if (!eventId || !currentUserId || selectedSeatIds.size === 0) return;
    setReserving(true);
    setError(null);
    try {
      const reservation = await api.createReservation({
        event_id: eventId,
        user_id: currentUserId,
        seat_ids: Array.from(selectedSeatIds),
      });
      navigate(`/checkout/${reservation.id}`);
    } catch (err) {
      // 409 here is the expected "someone else grabbed a seat first"
      // signal (see docs/sequence-diagrams.md); surface it plainly and
      // let the live socket feed correct the seat map.
      setError(err instanceof ApiError ? err.message : "failed to reserve seats");
    } finally {
      setReserving(false);
    }
  }

  if (loading) return <main>Loading seats...</main>;

  return (
    <main>
      <h1>Select seats</h1>
      <div style={{ display: "flex", gap: "1rem", marginBottom: "1rem", fontSize: "0.9rem" }}>
        {(Object.keys(STATUS_COLORS) as SeatStatus[]).map((status) => (
          <span key={status} style={{ display: "flex", alignItems: "center", gap: "0.25rem" }}>
            <span
              style={{
                display: "inline-block",
                width: 12,
                height: 12,
                borderRadius: 3,
                background: STATUS_COLORS[status],
              }}
            />
            {status.replace("_", " ")}
          </span>
        ))}
      </div>

      {error && <p style={{ color: "#c62828" }}>{error}</p>}

      <div>
        {Array.from(rows.entries()).map(([rowLabel, rowSeats]) => (
          <div key={rowLabel} style={{ display: "flex", alignItems: "center", gap: "0.4rem", marginBottom: "0.4rem" }}>
            <span style={{ width: 20, fontWeight: "bold" }}>{rowLabel}</span>
            {rowSeats.map((seat) => {
              const isSelected = selectedSeatIds.has(seat.id);
              const displayStatus: SeatStatus = isSelected ? "selected" : seat.status;
              const clickable = seat.status === "available" || isSelected;
              return (
                <button
                  key={seat.id}
                  onClick={() => toggleSeat(seat)}
                  disabled={!clickable}
                  title={`${rowLabel}${seat.seat_number} - $${(seat.price_cents / 100).toFixed(2)} - ${seat.status}`}
                  style={{
                    width: 32,
                    height: 32,
                    borderRadius: 4,
                    border: "1px solid #333",
                    background: STATUS_COLORS[displayStatus],
                    color: "white",
                    cursor: clickable ? "pointer" : "not-allowed",
                    opacity: clickable ? 1 : 0.6,
                  }}
                >
                  {seat.seat_number}
                </button>
              );
            })}
          </div>
        ))}
      </div>

      <div style={{ marginTop: "1.5rem" }}>
        <p>
          {selectedSeats.length} seat(s) selected &middot; total $
          {(totalCents / 100).toFixed(2)}
        </p>
        <button
          onClick={handleReserve}
          disabled={selectedSeats.length === 0 || reserving || !currentUserId}
        >
          {reserving ? "Reserving..." : "Reserve selected seats"}
        </button>
      </div>
    </main>
  );
}
