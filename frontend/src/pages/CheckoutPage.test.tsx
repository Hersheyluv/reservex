import { act, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import CheckoutPage from "./CheckoutPage";
import { api } from "../api/client";

vi.mock("../api/client", () => ({
  api: {
    getReservation: vi.fn(),
    extendReservation: vi.fn(),
    checkout: vi.fn(),
  },
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.status = status;
    }
  },
}));

vi.mock("../context/CurrentUserContext", () => ({
  useCurrentUser: () => ({
    users: [],
    currentUserId: "user-1",
    setCurrentUserId: vi.fn(),
    loading: false,
    error: null,
  }),
}));

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/checkout/reservation-1"]}>
      <Routes>
        <Route path="/checkout/:reservationId" element={<CheckoutPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("CheckoutPage", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.mocked(api.getReservation).mockReset();
    vi.mocked(api.checkout).mockReset();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("counts down to reservation.expires_at and disables checkout once expired", async () => {
    vi.mocked(api.getReservation).mockResolvedValue({
      id: "reservation-1",
      event_id: "event-1",
      user_id: "user-1",
      status: "active",
      created_at: new Date().toISOString(),
      expires_at: new Date(Date.now() + 65 * 1000).toISOString(),
      seat_ids: ["seat-a1"],
    });

    renderPage();

    // Let the mocked getReservation() promise resolve without relying on
    // testing-library's findBy* (its internal polling uses real timers,
    // which would fight with the fake timers used below for the
    // countdown itself).
    await act(async () => {
      await Promise.resolve();
    });

    expect(screen.getByText(/Time remaining: 1:05/)).toBeInTheDocument();

    await act(async () => {
      vi.advanceTimersByTime(66 * 1000);
    });

    expect(screen.getByText(/has expired/)).toBeInTheDocument();
    expect(screen.getByText(/Confirm & pay/)).toBeDisabled();
  });
});
