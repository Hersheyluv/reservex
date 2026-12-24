import { Routes, Route, Link } from "react-router-dom";
import LandingPage from "./pages/LandingPage";
import EventDetailsPage from "./pages/EventDetailsPage";
import SeatSelectionPage from "./pages/SeatSelectionPage";
import CheckoutPage from "./pages/CheckoutPage";
import BookingConfirmationPage from "./pages/BookingConfirmationPage";
import MyBookingsPage from "./pages/MyBookingsPage";
import { useCurrentUser } from "./context/CurrentUserContext";

function UserSelector() {
  const { users, currentUserId, setCurrentUserId, loading, error } = useCurrentUser();

  if (loading) return <span>loading users...</span>;
  if (error) return <span>couldn&apos;t load users: {error}</span>;

  return (
    <label>
      Acting as:{" "}
      <select
        value={currentUserId ?? ""}
        onChange={(e) => setCurrentUserId(e.target.value)}
      >
        {users.map((user) => (
          <option key={user.id} value={user.id}>
            {user.full_name}
          </option>
        ))}
      </select>
    </label>
  );
}

/**
 * Route map, mirroring the core flow: discover event -> view details
 * -> pick seats -> checkout (countdown) -> confirmation -> my bookings.
 *
 * Auth/JWT is deferred (see docs/roadmap.md Phase 5); `UserSelector`
 * stands in for a login flow so the booking flow can be exercised
 * end-to-end as different users.
 */
export default function App() {
  return (
    <div>
      <nav style={{ display: "flex", justifyContent: "space-between", padding: "0.75rem 1rem" }}>
        <div>
          <Link to="/">Events</Link> | <Link to="/my-bookings">My Bookings</Link>
        </div>
        <UserSelector />
      </nav>
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route path="/events/:eventId" element={<EventDetailsPage />} />
        <Route path="/events/:eventId/seats" element={<SeatSelectionPage />} />
        <Route path="/checkout/:reservationId" element={<CheckoutPage />} />
        <Route path="/bookings/:bookingId/confirmation" element={<BookingConfirmationPage />} />
        <Route path="/my-bookings" element={<MyBookingsPage />} />
      </Routes>
    </div>
  );
}
