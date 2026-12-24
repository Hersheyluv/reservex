import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { useCurrentUser } from "../context/CurrentUserContext";
import { formatRemaining } from "../lib/format";
import type { Reservation } from "../types";

function idempotencyKeyFor(reservationId: string): string {
  const storageKey = `reservex.idempotency_key.${reservationId}`;
  const existing = sessionStorage.getItem(storageKey);
  if (existing) return existing;
  const generated = crypto.randomUUID();
  sessionStorage.setItem(storageKey, generated);
  return generated;
}

export default function CheckoutPage() {
  const { reservationId } = useParams<{ reservationId: string }>();
  const navigate = useNavigate();
  const { currentUserId } = useCurrentUser();

  const [reservation, setReservation] = useState<Reservation | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [checkingOut, setCheckingOut] = useState(false);
  const [remainingMs, setRemainingMs] = useState(0);

  const loadReservation = useCallback(() => {
    if (!reservationId) return;
    api
      .getReservation(reservationId)
      .then(setReservation)
      .catch((err: ApiError) => setError(err.message))
      .finally(() => setLoading(false));
  }, [reservationId]);

  useEffect(() => {
    loadReservation();
  }, [loadReservation]);

  // Countdown tied directly to reservation.expires_at (not a locally
  // re-derived TTL), so it stays correct even after an /extend call.
  useEffect(() => {
    if (!reservation) return;
    function tick() {
      setRemainingMs(new Date(reservation!.expires_at).getTime() - Date.now());
    }
    tick();
    const interval = setInterval(tick, 1000);
    return () => clearInterval(interval);
  }, [reservation]);

  const expired = reservation ? remainingMs <= 0 || reservation.status !== "active" : false;

  async function handleCheckout() {
    if (!reservationId || !currentUserId) return;
    setCheckingOut(true);
    setError(null);
    try {
      const booking = await api.checkout({
        reservation_id: reservationId,
        user_id: currentUserId,
        idempotency_key: idempotencyKeyFor(reservationId),
      });
      navigate(`/bookings/${booking.id}/confirmation`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "checkout failed");
    } finally {
      setCheckingOut(false);
    }
  }

  async function handleExtend() {
    if (!reservationId) return;
    try {
      const extended = await api.extendReservation(reservationId);
      setReservation(extended);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "failed to extend hold");
    }
  }

  if (loading) return <main>Loading reservation...</main>;
  if (error && !reservation) return <main>Couldn&apos;t load reservation: {error}</main>;
  if (!reservation) return <main>Reservation not found.</main>;

  return (
    <main>
      <h1>Checkout</h1>
      <p>{reservation.seat_ids.length} seat(s) held.</p>

      {expired ? (
        <p style={{ color: "#c62828", fontWeight: "bold" }}>
          This reservation has expired. Go back and select seats again.
        </p>
      ) : (
        <p style={{ fontSize: "1.5rem", fontWeight: "bold" }}>
          Time remaining: {formatRemaining(remainingMs)}
        </p>
      )}

      {error && <p style={{ color: "#c62828" }}>{error}</p>}

      <div style={{ display: "flex", gap: "0.5rem" }}>
        <button onClick={handleCheckout} disabled={expired || checkingOut}>
          {checkingOut ? "Confirming..." : "Confirm & pay"}
        </button>
        <button onClick={handleExtend} disabled={expired}>
          Extend hold +5 min
        </button>
      </div>
    </main>
  );
}
