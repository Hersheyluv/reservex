# ReserveX

A concurrency-safe event booking platform: seat selection, time-bound
reservations, and idempotent checkout for high-demand events (concerts,
sports, theatre) where thousands of users may compete for the same
limited set of seats.

## Problem statement

When a popular event goes on sale, many concurrent requests target the
same small set of seats. A naive implementation either double-books
seats (two users both "succeed" for the same seat) or serializes every
request behind a global lock (destroying throughput). ReserveX is built
to demonstrate, end to end, how to solve this correctly and efficiently:

- **Exactly one booking per seat**, enforced at the database level, not
  just in application code.
- **Time-bound holds**: selecting a seat reserves it for 5 minutes, after
  which it is automatically released if checkout isn't completed.
- **Idempotent checkout**: retried/duplicate checkout requests (e.g. from
  client retries or flaky networks) never create duplicate bookings or
  double-charge.
- **Real-time seat availability**: every connected client sees seat
  state changes (selected/reserved/booked/released) within sub-second
  latency, without polling.
- **Correctness under concurrency**, verified with load testing, not
  just assumed.

See [`docs/architecture.md`](docs/architecture.md) for the full design.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Vite |
| Backend | Python, FastAPI, SQLAlchemy 2.x, Pydantic v2 |
| Database | PostgreSQL, Alembic migrations |
| Real-time / caching | Redis (Pub/Sub), WebSockets |
| Testing / tooling | Pytest, Docker, Docker Compose, GitHub Actions, Locust |

## Repository layout

```
backend/    FastAPI app (app/api, app/core, app/models, app/schemas,
            app/services, app/workers, app/db), Alembic migrations, tests
frontend/   Vite + React + TypeScript app (6 pages, routed)
infra/      docker-compose.yml wiring postgres, redis, backend, worker, frontend
docs/       Architecture, schema, sequence diagrams, and design-decision docs
.github/    CI workflow (lint + test for backend and frontend)
```

## Quickstart

```bash
git clone <this-repo-url> reservex
cd reservex
cp .env.example .env            # adjust secrets if needed
docker compose -f infra/docker-compose.yml up --build
```

- Backend health check: `http://localhost:8000/api/v1/health`
- Frontend dev server: `http://localhost:5173`
- Postgres: `localhost:5432` (user/db `reservex`)
- Redis: `localhost:6379`

Running the backend locally without Docker:

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

## Architecture

Full details in [`docs/architecture.md`](docs/architecture.md). Summary:

- **Modular monolith**, not microservices: a single FastAPI deployable
  with clearly separated layers (API -> service -> repository/data,
  plus a background worker process and a websocket layer), so
  transactional seat-locking logic isn't split across network calls.
  Trade-offs discussed in the doc.
- **PostgreSQL is the single source of truth** for seat/reservation/
  booking state. Row-level locking (`SELECT ... FOR UPDATE`) on seats
  resolves concurrent booking races; see
  [`docs/sequence-diagrams.md`](docs/sequence-diagrams.md).
- **Redis is used only for distribution**, not as a source of truth:
  Pub/Sub broadcasts committed state changes to WebSocket clients.
  See [`docs/architecture.md`](docs/architecture.md) for why Redis never
  independently decides seat availability.
- **Reservation expiry** is handled by a background worker polling with
  `SELECT ... FOR UPDATE SKIP LOCKED`; alternatives (Redis TTL/keyspace
  notifications, Celery, cron) are evaluated in
  [`docs/reservation-expiry-design.md`](docs/reservation-expiry-design.md).
- **Database schema** (users, venues, events, seats, reservations,
  bookings, booking_seats, payment_simulations) with partial unique
  indexes preventing double-booking is in
  [`docs/database-schema.md`](docs/database-schema.md).
- Reference open-source repos studied for this design are listed in
  [`docs/reference-repos.md`](docs/reference-repos.md).
- Project roadmap (Phases 3-7) is in [`docs/roadmap.md`](docs/roadmap.md).

## Status

Phase 1 (scaffolding/tooling) and Phase 2 (architecture, schema,
migrations, design docs) are complete. Phase 3 (core booking logic +
tests) is next — see [`docs/roadmap.md`](docs/roadmap.md).
