# Roadmap

Status as of this document: **Phase 1 through Phase 6 complete; Phase 7 partially done (see below).**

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

## Phase 6 — Load testing & benchmarking (done)

- `backend/loadtest/locustfile.py`: a real Locust scenario where every
  virtual user repeatedly races for a seat from the *same* small
  20-seat pool on one event (`POST /reservations`, then, if that wins,
  `POST /bookings/checkout`). A 409 at either step is treated as the
  expected "someone else got there first" signal (not a failure) and
  counted separately from genuinely unexpected status codes, which do
  fail the request.
- `backend/loadtest/run_loadtest.py`: orchestrates the whole thing --
  reseeds a fresh event/seat pool/users per run via
  `backend/scripts/seed.py`, runs Locust headless at 10/50/100
  concurrent users against the live `uvicorn` app, then runs the hard
  correctness check (`SELECT seat_id, COUNT(*) FROM booking_seats
  GROUP BY seat_id HAVING COUNT(*) > 1`) against the real local
  Postgres instance after every run.
- **Actually run** against real local Postgres 16 + Redis (not
  estimated): see `backend/loadtest/RESULTS.md` for the full numbers
  (p50/p95/p99 per endpoint, conflict counts, correctness check per
  run) and `backend/loadtest/results/*.csv` for the raw Locust output.
  Headline: **zero double-bookings at every concurrency level tested**
  (independently re-verified by a direct DB query after all runs),
  exactly 20/20 seats booked in every run regardless of how many
  virtual users raced for them, and reservation-endpoint tail latency
  (p99) growing from 34ms (10 users) to 220ms (50 users) to 1500ms (100
  users) as concurrent requests start exceeding the DB pool's 30
  connections (`pool_size=20, max_overflow=10`) -- see RESULTS.md
  "Observations" for the detail and honest caveats (what wasn't tested:
  the point where requests start actually failing, outbox-loss-rate
  under Redis load, and expiry-worker tuning under load).

## Phase 7 — Polish, docs, deploy (partial)

Done:
- **Structured logging + request IDs**, API and worker:
  `app/core/logging.py` (JSON formatter, a `request_id` contextvar),
  `app/core/request_logging.py` (ASGI middleware: assigns/propagates
  `X-Request-ID`, logs one JSON line per request with method, path,
  status, duration_ms). The expiry worker uses the same JSON formatter
  and logs its own structured lines (reservations expired per sweep,
  sweep errors). Verified live against the running `uvicorn` process:
  real JSON log lines with matching `request_id` values and a real
  `X-Request-ID` response header.
- **`/metrics` endpoint**: `app/core/metrics.py` (minimal in-process
  counters, deliberately not a full Prometheus client given this is the
  first thing to drop if short on time) wired into `run_service`
  (`app/api/deps.py`) for the reservation-create and checkout routes,
  giving `reservation_create.{success,conflict,...}` and
  `checkout.{success,conflict,...}` counts at `GET /api/v1/metrics`.
  Verified live: reserving + checking out a seat, then trying to
  reserve the same seat again, produced
  `{"reservation_create.success":1,"checkout.success":1,"reservation_create.conflict":1}`.
  Known limitation: the API and the expiry worker are separate
  processes with separate in-memory counters, so the worker's
  `expiry_worker.*` counters aren't visible on the API's `/metrics` --
  fine for this dev/demo-grade version, but a real deployment would
  need a shared backend (Prometheus pushgateway, Redis, etc.).

Not done (out of scope for this time-boxed pass):
- Deploying a live demo.
- A demo video/GIF for the README/resume.
- The final interview-readiness docs pass.
