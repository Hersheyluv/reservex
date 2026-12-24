# Phase 6 — Load test results

Real `locust` runs against the live FastAPI app (`uvicorn app.main:app`), a local PostgreSQL 16 instance, and a local Redis instance — not simulated/estimated numbers.

Each run seeds a fresh event with a 20-seat pool (`backend/scripts/seed.py`: rows A/B, 10 seats each) and 3 demo users, then points every virtual user at that same small pool so they genuinely race for seats.

## Run: 10 concurrent users (spawn rate 10/s, 15s)

- Seat pool: 20 seats (event `7fa908cf-2637-4e32-87d3-2c3762ea0020`)
- Successful bookings (this run's counter): 20
- Reservation conflicts (409 on `POST /reservations`): 3528
- Checkout conflicts (409 on `POST /bookings/checkout`): 0

| Endpoint | Requests | Failures | p50 (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|---|---|
| POST /bookings/checkout | 20 | 0 | 64 | 169 | 169 |
| POST /reservations | 3548 | 0 | 9 | 22 | 34 |
| **Aggregated** | 3568 | 0 | 9 | 22 | 53 |

**Correctness check** (`SELECT seat_id, COUNT(*) FROM booking_seats GROUP BY seat_id HAVING COUNT(*) > 1`, across all 23 booking_seats rows in the DB at this point): **0 seats double-booked** -- zero rows, as required.

## Run: 50 concurrent users (spawn rate 25/s, 20s)

- Seat pool: 20 seats (event `c0081543-7e5b-459d-93d8-14a98605a37a`)
- Successful bookings (this run's counter): 20
- Reservation conflicts (409 on `POST /reservations`): 8642
- Checkout conflicts (409 on `POST /bookings/checkout`): 0

| Endpoint | Requests | Failures | p50 (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|---|---|
| POST /bookings/checkout | 20 | 0 | 190 | 607 | 607 |
| POST /reservations | 8662 | 0 | 73 | 130 | 220 |
| **Aggregated** | 8682 | 0 | 73 | 130 | 220 |

**Correctness check** (`SELECT seat_id, COUNT(*) FROM booking_seats GROUP BY seat_id HAVING COUNT(*) > 1`, across all 43 booking_seats rows in the DB at this point): **0 seats double-booked** -- zero rows, as required.

## Run: 100 concurrent users (spawn rate 50/s, 20s)

- Seat pool: 20 seats (event `aad4c924-d84b-4394-8f35-42c68a4860e6`)
- Successful bookings (this run's counter): 20
- Reservation conflicts (409 on `POST /reservations`): 8081
- Checkout conflicts (409 on `POST /bookings/checkout`): 0

| Endpoint | Requests | Failures | p50 (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|---|---|
| POST /bookings/checkout | 20 | 0 | 530 | 750 | 750 |
| POST /reservations | 8101 | 0 | 82 | 770 | 1500 |
| **Aggregated** | 8121 | 0 | 82 | 770 | 1500 |

**Correctness check** (`SELECT seat_id, COUNT(*) FROM booking_seats GROUP BY seat_id HAVING COUNT(*) > 1`, across all 63 booking_seats rows in the DB at this point): **0 seats double-booked** -- zero rows, as required.

## Observations

- **Zero double-bookings at every concurrency level tested** (10/50/100
  virtual users), independently re-verified by directly querying
  Postgres after all three runs (`dupes: []`, 62 bookings / 63
  booking_seats rows total across all runs plus earlier manual
  testing). This is the hard pass/fail check the roadmap calls for, and
  it held.
- **409 conflicts are the expected, dominant outcome**, not a failure
  mode: with a fixed 20-seat pool and far more virtual users racing for
  it, the overwhelming majority of `POST /reservations` calls correctly
  lose the race (3528 / 3548 at 10 users, 8642 / 8662 at 50 users,
  8081 / 8101 at 100 users) and get a clean 409 rather than corrupting
  state. Exactly 20 reservations win and exactly 20 checkouts succeed
  in every run, matching the 20-seat pool exactly.
- **DB connection pool saturation is visible, not catastrophic, in this
  range.** The engine is configured with `pool_size=20, max_overflow=10`
  (`app/db/session.py`) — 30 connections total — against a single
  `uvicorn` process (no `--workers`, matching how the app runs in dev /
  in this sandbox). `POST /reservations` p50/p99 go from 9ms/34ms (10
  users) to 73ms/220ms (50 users) to 82ms/1500ms (100 users, max
  3059ms): once concurrent in-flight requests pass the ~30-connection
  pool, extra requests queue for a connection (and, underneath that,
  for the `SELECT ... FOR UPDATE` row lock on whichever seat they
  picked) instead of running in parallel, so tail latency grows faster
  than median latency. No requests failed or timed out at 100 users in
  this test; a next step before calling it "the saturation point" would
  be pushing further (e.g. 300-500 users, or multiple `uvicorn` workers)
  to find where requests actually start erroring.
- **Transactional-outbox decision**: no Redis publish failures were
  observed/logged in any of these runs (`app/services/broadcast_service.py`
  logs a warning on publish failure, and none appeared), so this test
  gives no new evidence to revisit the no-outbox decision in
  `docs/sequence-diagrams.md` — it would take a run with Redis itself
  under load or intentionally degraded to produce that evidence, which
  is out of scope for this time-boxed pass.
- **Expiry worker tuning**: not exercised here — these runs complete
  well within the default 5-minute reservation hold, so no reservations
  expired mid-run. Tuning `expiry_worker_poll_interval_seconds` /
  batch size needs a longer-running test with holds expiring under
  load, which is a reasonable Phase 7+ follow-up rather than part of
  this pass.

## Reproducing this

```bash
# from backend/, with the app + a real Postgres/Redis already running
pip install -r loadtest/requirements.txt
python -m loadtest.run_loadtest
```

Each invocation re-seeds a fresh event/seat pool/users per run (see
`backend/scripts/seed.py`) and overwrites this file.
