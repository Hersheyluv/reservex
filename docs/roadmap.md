# Roadmap

Status as of this document: **Phase 1 and Phase 2 complete.**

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

## Phase 3 — Core backend booking logic + tests

Milestones:
- Implement `app/services/reservation_service.py`:
  `create_reservation()` with sorted-seat-id locking (per
  `database-schema.md`), `extend/cancel` paths.
- Implement `app/services/checkout_service.py`: idempotency-key lookup,
  seat -> booking transition, `payment_simulations` write.
- Implement `app/schemas/*` Pydantic request/response models for
  events, seats, reservations, bookings.
- Implement `app/api/routes/{events,seats,reservations,bookings}.py`.
- Seed script / fixtures to create a sample venue + event + seat map for
  manual testing.
- `tests/test_concurrent_reservations.py`: spin up N concurrent asyncio
  tasks (or real concurrent DB sessions) racing for the same seat;
  assert exactly one wins.
- `tests/test_idempotent_checkout.py`: duplicate requests with the same
  idempotency key return the same booking, never create two.
- `tests/test_reservation_expiry.py`: fast-forward via a manipulated
  `expires_at`, run the expiry service function directly, assert seat
  state and reservation status transitions.
- Target: >80% coverage on `app/services`.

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

## Phase 5 — Frontend

Milestones:
- Replace placeholder pages with real implementations:
  - Landing/event discovery: event list + search/filter.
  - Event details: venue info, section/price legend.
  - Seat selection: interactive seat map (SVG/canvas grid), live status
    via `useSeatSocket`, multi-select with running total.
  - Checkout: idempotency-key generation (client-side UUID, persisted
    across retries), countdown timer synced to `reservation.expires_at`.
  - Booking confirmation: booking summary, seat list, receipt-style
    layout.
  - My bookings: list past/upcoming bookings for the logged-in user.
- Auth flow (login/signup) wired to a backend auth endpoint (JWT).
- API client layer (`src/api`) fully typed against backend schemas.
- Component tests (Vitest + React Testing Library) for seat selection
  and countdown logic.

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
