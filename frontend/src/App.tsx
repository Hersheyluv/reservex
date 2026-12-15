import { Routes, Route, Link } from "react-router-dom";
import LandingPage from "./pages/LandingPage";
import EventDetailsPage from "./pages/EventDetailsPage";
import SeatSelectionPage from "./pages/SeatSelectionPage";
import CheckoutPage from "./pages/CheckoutPage";
import BookingConfirmationPage from "./pages/BookingConfirmationPage";
import MyBookingsPage from "./pages/MyBookingsPage";

/**
 * Route map (placeholders until Phase 5). Mirrors the core flow:
 * discover event -> view details -> pick seats -> checkout (countdown)
 * -> confirmation -> my bookings.
 */
export default function App() {
  return (
    <div>
      <nav>
        <Link to="/">Events</Link> | <Link to="/my-bookings">My Bookings</Link>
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
