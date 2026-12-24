# Roadmap

Status as of this document: **Phase 1 through Phase 5 complete.**

## Phase 1 — Repository & environment setup (done)

- Modular folder structure (backend/frontend/infra/docs/.github).
- FastAPI app factory + `/health` endpoint; Alembic wired to settings;
  Dockerfile.
- Vite + React + TS skeleton with routed placeholder pages; Dockerfile.
- `infra/docker-compose.yml` (postgres, redis, backend, worker,
  frontend) with healthchecks; `.env.example`; real `.gitignore`.
- `.github/workflows/ci.yml` (backend lint+test, frontend lint+build).
- Root README with quickstart.

## Phase 2 — Architecture & design (done)

- `docs/architecture.md`: layered architecture, modular-monolith
  rationale, Postgres/Redis/WebSocket responsibility split, error
  handling.
- `docs/database-schema.md`: full schema + ER diagram, double-booking
  prevention constraints, lock-ordering strategy.
- Real Alembic migration (`0001_initial_schema.py`) + matching
  SQLAlchemy models, **verified by actually running `alembic upgrade
  head` / `downgrade base` against a local PostgreSQL 16 instance.**
- `docs/sequence-diagrams.md`: concurrent reservation, idempotent
  checkout, expiry-vs-checkout race, real-time broadcast (+ outbox
  pattern evaluation).
- `docs/reservation-expiry-design.md`: `SKIP LOCKED` polling vs.
  alternatives, with crash-recovery walk-through.
- `docs/reference-repos.md`: credible OSS repos studied.

## Phase 3 — Core backend booking logic + tests (done)

- `app/services/reservation_service.py`: `create_reservation()` with
  sorted-seat-id locking + `SELECT ... FOR UPDATE` (per
  `database-schema.md`), `extend_reservation()`, `cancel_reservation()`,
  `get_reservation()`.
- `app/services/checkout_service.py`: idempotency-key lookup (checked
  both up front and via the `uq_bookings_idempotency_key` unique
  constraint for true concurrent retries), seat -> booking transition,
  `payment_simulations` write, all atomic with the reservation ->
  booking state change.
- `app/workers/expiry_worker.py`: real `SELECT ... FOR UPDATE SKIP
  LOCKED` polling sweep (`run_expiry_sweep()`, independently testable)
  plus the long-running `main()` loop.
- `app/schemas/*`: Pydantic v2 request/response models for events,
  seats, reservations, bookings.
- `app/api/routes/{events,seats,reservations,bookings}.py`: real FastAPI
  routes wired to the services above, with 404/409/422 mapped from
  service-layer exceptions (`app/services/exceptions.py`) via
  `app/api/deps.py`.
- `backend/scripts/seed.py`: creates a sample venue + event + 20-seat
  map + demo user for manual testing (verified against a real local
  Postgres 16 instance, including a full reservation -> checkout ->
  duplicate-checkout -> 409-on-booked-seat flow over real HTTP).
- Tests, run against a **real local PostgreSQL 16 instance** (not
  SQLite — see `backend/tests/README.md` for why):
  `test_concurrent_reservations.py` (N concurrent sessions racing for
  one seat; exactly one wins; opposite-order multi-seat lock ordering
  doesn't deadlock), `test_idempotent_checkout.py` (concurrent +
  sequential duplicate idempotency keys produce exactly one booking),
  `test_reservation_expiry.py` (expiry sweep run directly against a
  manipulated `expires_at`; never touches a converted reservation),
  `test_reservation_service_edges.py` (not-found/conflict/validation
  paths). 21 tests passing; 92% coverage on `app/services` (target was
  >80%).

## Phase 4 — Real-time layer

Milestones:
- `app/api/ws/seat_updates.py`: WebSocket endpoint
  `/ws/events/{event_id}/seats`, connection registry per event.
- `app/services/broadcast_service.py`: publish-after-commit helper used
  by reservation/checkout/expiry services.
- Redis Pub/Sub subscriber coroutine started on app startup (lifespan
  event), fanning out to the in-memory connection registry.
- Reconnect-with-backoff handling for the Redis subscription.
- Integration test: two WebSocket test clients, one HTTP reservation
  request, assert the other client receives the update.

## Phase 5 — Frontend (done)

- Replaced every placeholder page with a real implementation wired to
  the live backend (no mocked data):
  - `LandingPage`: fetches `GET /events`, links into event details.
  - `EventDetailsPage`: event info + derived available-seat count and
    price range from `GET /events/{id}/seats`.
  - `SeatSelectionPage`: interactive seat grid (button per seat, grouped
    by row via `src/lib/seats.ts`), multi-select with a running total,
    live seat-status updates via `useSeatSocket` (real WebSocket client
    for `/ws/events/{event_id}/seats`, with reconnect-with-backoff), and
    `POST /reservations` on "Reserve selected seats".
  - `CheckoutPage`: countdown timer computed directly from
    `reservation.expires_at` every second (`src/lib/format.ts`), a
    client-side idempotency key generated once per reservation and
    persisted in `sessionStorage` (so a page refresh/retry reuses it),
    "Confirm & pay" -> `POST /bookings/checkout`, "Extend hold" ->
    `POST /reservations/{id}/extend`, and a disabled/expired state once
    the countdown or reservation status says so.
  - `BookingConfirmationPage`: booking summary, per-seat price table,
    total.
  - `MyBookingsPage`: lists bookings for the current user via the new
    `GET /bookings?user_id=` endpoint.
- Auth/JWT explicitly **deferred**: instead of login/signup, a
  `CurrentUserProvider` (`src/context/CurrentUserContext.tsx`) lets you
  pick which seeded user you're acting as (backed by the new
  `GET /users` endpoint), persisted in `localStorage`, and that
  `user_id` is sent with every reservation/checkout request.
- `src/api/client.ts`: fully typed request wrapper covering every
  endpoint the pages use, with a shared `ApiError` (status + backend
  `detail`) instead of bare `Error`s.
- Component tests (Vitest + React Testing Library):
  `src/lib/format.test.ts`, `src/lib/seats.test.ts` (pure logic used by
  the countdown and seat grid), `SeatSelectionPage.test.tsx` (seat
  select/deselect, running total, disabled booked seats, reservation
  call), `CheckoutPage.test.tsx` (countdown reaching the backend's
  `expires_at` and disabling checkout on expiry). 10 tests passing.
- `npm run build` (tsc -b + vite build) passes with no type errors.
- Minimal backend additions needed to support the above (no auth
  layer): `GET /api/v1/users` (`app/api/routes/users.py`,
  `app/schemas/user.py`) and `GET /api/v1/bookings?user_id=`
  (`app/api/routes/bookings.py`); `backend/scripts/seed.py` now seeds 3
  demo users instead of 1, for a non-trivial user selector.
- Manually verified end-to-end over real HTTP against the real local
  Postgres/Redis instances: list events -> list seats -> create
  reservation -> checkout -> list bookings for that user, all through
  the live FastAPI app (`uvicorn`, not a mock).

## Phase 6 — Load testing & benchmarking

Milestones:
- Locust (or k6) scenario simulating N concurrent users hitting the
  same small seat pool for a single high-demand event.
- Metrics captured: successful bookings vs. 409 conflicts (expected,
  healthy signal — NOT an error rate to minimize to zero), p50/p95/p99
  latency for reservation and checkout endpoints, DB connection pool
  saturation point.
- Verify zero double-bookings at any concurrency level tested (a hard
  pass/fail check against the DB after each run: `COUNT(*) FROM
  booking_seats GROUP BY seat_id HAVING COUNT(*) > 1` must return zero
  rows).
- Revisit the transactional-outbox decision from
  `docs/sequence-diagrams.md` using real numbers on notification loss
  rate under load.
- Tune `expiry_worker_poll_interval_seconds` / batch size based on
  observed DB load.

## Phase 7 — Polish, docs, deploy

Milestones:
- Structured logging + request IDs across API and worker.
- Basic observability: `/metrics` endpoint or similar, dashboards for
  booking success/conflict rates.
- Deploy a live demo (e.g. a small VM or PaaS) with seed data, link in
  README.
- Record a short demo video/GIF of the concurrent-booking behavior for
  the README/resume.
- Final pass on docs for interview-readiness: be able to explain, from
  memory, every decision in `docs/architecture.md` and
  `docs/sequence-diagrams.md`.
