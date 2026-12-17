# Tests

These tests run against a **real local PostgreSQL 16 instance**
(database `reservex_test`), not SQLite.

## Why not SQLite

`test_concurrent_reservations.py` and `test_idempotent_checkout.py`
specifically exercise `SELECT ... FOR UPDATE` / row-locking semantics
across independent, concurrently-open database connections (via
`asyncio.gather`, each with its own `AsyncSession`). SQLite cannot
reproduce this faithfully: it serializes all writes at the file/database
level regardless of application-level `FOR UPDATE` statements, so a test
written against SQLite would "pass" even if the locking logic were
completely wrong (every writer is already serialized by SQLite itself,
not by the code under test). Postgres is required to prove the
row-lock-based concurrency control in `app/services/reservation_service.py`
and `app/services/checkout_service.py` actually works.

## Setup

A local Postgres 16 is expected at `localhost:5432` with a `reservex`
superuser/password (matching `backend/.env`). `tests/conftest.py`
creates/migrates a separate `reservex_test` database by running the real
Alembic migrations against it (not `Base.metadata.create_all` — this
ensures the exact same enum types / constraints as production are
exercised, not an ORM-reconstructed approximation).

```bash
createdb -U reservex -h localhost reservex_test  # if it doesn't exist yet
pytest
```

## What's covered

- `test_health.py` — basic liveness.
- `test_concurrent_reservations.py` — N concurrent sessions racing for
  the same seat (exactly one wins); two overlapping multi-seat
  reservations requested in opposite seat order (proves ascending
  seat-id lock ordering avoids deadlock).
- `test_idempotent_checkout.py` — concurrent and sequential duplicate
  checkout requests with the same idempotency key produce exactly one
  booking row.
- `test_reservation_expiry.py` — expiry sweep releases seats for truly
  expired reservations, leaves unexpired ones alone, and never touches a
  reservation already converted to a booking.
- `test_reservation_service_edges.py` — not-found/conflict/validation
  paths, extend, cancel.

Run with coverage:

```bash
pytest --cov=app.services --cov-report=term-missing
```
