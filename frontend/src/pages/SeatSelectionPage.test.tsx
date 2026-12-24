import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import SeatSelectionPage from "./SeatSelectionPage";
import { api } from "../api/client";
import type { Seat } from "../types";

vi.mock("../api/client", () => ({
  api: {
    listEventSeats: vi.fn(),
    createReservation: vi.fn(),
  },
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.status = status;
    }
  },
}));

vi.mock("../hooks/useSeatSocket", () => ({
  useSeatSocket: vi.fn(),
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

function makeSeat(overrides: Partial<Seat>): Seat {
  return {
    id: "seat-a1",
    event_id: "event-1",
    section_id: "section-1",
    row_label: "A",
    seat_number: 1,
    price_cents: 2000,
    status: "available",
    version: 0,
    ...overrides,
  };
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/events/event-1/seats"]}>
      <Routes>
        <Route path="/events/:eventId/seats" element={<SeatSelectionPage />} />
        <Route path="/checkout/:reservationId" element={<div>Checkout page</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("SeatSelectionPage", () => {
  beforeEach(() => {
    vi.mocked(api.listEventSeats).mockReset();
    vi.mocked(api.createReservation).mockReset();
  });

  it("renders available seats and lets the user select them, updating the running total", async () => {
    vi.mocked(api.listEventSeats).mockResolvedValue([
      makeSeat({ id: "seat-a1", seat_number: 1, price_cents: 2000 }),
      makeSeat({ id: "seat-a2", seat_number: 2, price_cents: 3000 }),
    ]);
    renderPage();

    const seatButton = await screen.findByTitle(/A1.*available/);
    expect(screen.getByText(/0 seat\(s\) selected/)).toBeInTheDocument();

    await userEvent.click(seatButton);

    expect(await screen.findByText(/1 seat\(s\) selected/)).toBeInTheDocument();
    expect(screen.getByText(/\$20\.00/)).toBeInTheDocument();
  });

  it("does not allow selecting an already-booked seat", async () => {
    vi.mocked(api.listEventSeats).mockResolvedValue([
      makeSeat({ id: "seat-a1", seat_number: 1, status: "booked" }),
    ]);
    renderPage();

    const seatButton = await screen.findByTitle(/A1.*booked/);
    expect(seatButton).toBeDisabled();
  });

  it("reserves the selected seats by calling createReservation with the right ids", async () => {
    vi.mocked(api.listEventSeats).mockResolvedValue([
      makeSeat({ id: "seat-a1", seat_number: 1 }),
    ]);
    vi.mocked(api.createReservation).mockResolvedValue({
      id: "reservation-1",
      event_id: "event-1",
      user_id: "user-1",
      status: "active",
      created_at: new Date().toISOString(),
      expires_at: new Date(Date.now() + 5 * 60 * 1000).toISOString(),
      seat_ids: ["seat-a1"],
    });
    renderPage();

    const seatButton = await screen.findByTitle(/A1/);
    await userEvent.click(seatButton);
    await userEvent.click(screen.getByText("Reserve selected seats"));

    await waitFor(() => {
      expect(api.createReservation).toHaveBeenCalledWith({
        event_id: "event-1",
        user_id: "user-1",
        seat_ids: ["seat-a1"],
      });
    });
  });
});
