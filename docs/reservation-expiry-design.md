# Reservation Expiry: Design Evaluation

A reservation holds seats for `RESERVATION_HOLD_SECONDS` (default 300s /
5 minutes). Something must detect expired holds and release the seats
back to `available`. This document evaluates the options and justifies
the chosen design.

## Requirements

1. **Correctness**: an expired reservation's seats must become available
   again exactly once — never left stuck as `temporarily_reserved`
   forever, never released twice, and never released while a concurrent
   checkout is mid-flight for that same reservation (see
   `docs/sequence-diagrams.md`, flow (c)).
2. **Timeliness**: seats should free up within a few seconds of expiry,
   not minutes — users are actively waiting to grab freed-up seats for
   popular events.
3. **Crash safety**: if the worker process crashes/restarts, no
   reservation should be permanently stuck, and no reservation should be
   double-processed in a way that corrupts state.
4. **Scalability**: must not degrade badly as the number of
   concurrent active reservations grows into the thousands.
5. **Operational simplicity**: fits a modular-monolith deployment (one
   extra process, not a new subsystem to operate).

## Options considered

### Option 1 — Postgres polling with `SELECT ... FOR UPDATE SKIP LOCKED` (chosen)

A single worker process loops: every `EXPIRY_WORKER_POLL_INTERVAL_SECONDS`
(default 2s), run

```sql
BEGIN;
SELECT id FROM reservations
WHERE status = 'active' AND expires_at < now()
ORDER BY expires_at
LIMIT :batch_size
FOR UPDATE SKIP LOCKED;
-- for each id: UPDATE reservations SET status='expired' WHERE id=...;
--              UPDATE seats SET status='available', reservation_id=NULL
--                WHERE reservation_id=...;
COMMIT;
```

**Pros:**
- Uses the same database, same transaction model, same row-locking
  primitives already used for the booking path — no new moving parts,
  no new failure domain.
- `SKIP LOCKED` means a reservation currently being locked by a
  concurrent checkout transaction is simply skipped this tick (not
  blocked on), so one in-flight checkout can never stall the whole
  expiry batch. It will be retried next tick if still expired-and-
  unconverted.
- Crash-safe by construction: the worker holds no in-memory state. If it
  crashes mid-batch, the transaction for that batch was never committed
  (uncommitted work is simply rolled back by Postgres), so no reservation
  is left half-expired. On restart, the exact same polling query simply
  finds the same (still-expired) reservations and processes them again —
  the operation is naturally idempotent because it's gated by `status =
  'active'`: a reservation already transitioned to `expired` or
  `converted` by the time the worker retries will no longer match the
  `WHERE` clause.
- The partial index `ix_reservations_active_expiry` (see
  `docs/database-schema.md`) keeps this query cheap even with a large
  total history of reservations, since it only indexes `active` rows.
- Multiple worker replicas could run concurrently for horizontal
  scaling with zero coordination code, because `SKIP LOCKED` already
  makes concurrent workers safely partition the work.

**Cons:**
- Polling has an inherent latency floor (~`poll_interval`), not
  instantaneous. Acceptable here: a few seconds of delay in releasing an
  expired seat is a UX nicety, not a correctness requirement.
- Under extremely high write volume, frequent polling adds steady
  background load on Postgres. Mitigated by the partial index and a
  tunable batch size/interval; measured concretely in Phase 6 load
  testing.

### Option 2 — Cron job + status check

A scheduled job (e.g. OS cron, or a cloud scheduler) runs the same kind
of query, but as a one-shot process invoked periodically instead of a
long-lived worker loop.

**Rejected because:** minimum practical cron granularity is usually ~1
minute, which is too coarse for a 5-minute hold where users are actively
waiting for seats to free up; also pays process-startup overhead every
invocation (DB connection setup, etc.) for no benefit over a persistent
worker with an in-process sleep loop.

### Option 3 — Redis TTL / keyspace notifications

Store each reservation's hold as a Redis key with `EXPIRE
reservation_hold_seconds`, and subscribe to Redis keyspace notifications
(`__keyevent@0__:expired`) to react the instant a key expires.

**Rejected because:** this would make Redis an authoritative source of
expiry truth, violating the architecture's core invariant that Postgres
alone decides booking state (`docs/architecture.md` §3). Keyspace
notifications are also explicitly best-effort in Redis — the notification
itself is **not persisted or redelivered**: if the subscriber is
disconnected at the exact moment a key expires, that expiry event is
silently lost forever, with no replay mechanism. That is an unacceptable
failure mode for "release seats that are being competed for" — a lost
event means seats stay locked up indefinitely until some other mechanism
notices, which reintroduces exactly the polling fallback this option was
meant to avoid, except now with an extra, less reliable subsystem in the
critical path. Redis could still be layered in later purely as a
latency optimization (e.g. a short-TTL cache invalidation hint), but never
as the mechanism of record.

### Option 4 — Job queue (Celery / APScheduler) with per-reservation delayed tasks

Schedule one delayed task per reservation at creation time (e.g. "run
`expire_reservation(R1)` in exactly 300 seconds"), using Celery with a
broker (Redis/RabbitMQ) or APScheduler's persistent job store.

**Rejected because:**
- Adds an entire extra subsystem (broker + task queue + scheduler
  storage) for a job that Postgres can already do with one indexed
  query. This is exactly the kind of unnecessary infrastructure the
  "modular monolith over microservices" decision (`docs/architecture.md`
  §1) argues against.
- Per-reservation scheduled tasks mean task-queue volume scales linearly
  with reservation volume (one scheduled job per hold), vs. the chosen
  approach where polling cost scales with *active reservation count at
  any instant*, which self-bounds at `hold_duration / arrival_rate`.
  Under a traffic spike (exactly when this system most needs to behave
  well), a task queue could itself become a bottleneck or a source of
  lost/duplicate task execution requiring idempotency handling that ends
  up looking just like the `status = 'active'` guard this design already
  has — without the benefit of transactional atomicity with the seat
  update, since task execution and the DB write are not the same
  transaction.
- APScheduler's persistent job stores still ultimately rely on polling a
  table for due jobs — so it reduces, in essence, to Option 1 but through
  an extra framework layer, with weaker guarantees about the job update
  and the seat-release update happening atomically together.

## Correctness after worker crash/restart (explicit walk-through)

1. Worker starts a batch transaction, locks reservations `{R5, R9}` via
   `SKIP LOCKED`, begins updating `R5`.
2. Process is killed (OOM, deploy, crash) before `COMMIT`.
3. Postgres automatically rolls back the entire uncommitted transaction
   — `R5` and `R9` remain exactly as they were (`status = 'active'`,
   locks released once the backend connection is torn down).
4. Worker restarts (e.g. under a process supervisor / Docker Compose
   `restart: unless-stopped`), begins polling again.
5. The same query finds `R5` and `R9` again (they're still `active` and
   still past `expires_at`) and processes them normally in a fresh,
   complete transaction.

No reservation is ever lost, stuck, or double-expired: expiry is a
pure, idempotent function of `(status, expires_at)` re-evaluated every
tick, not a one-shot event that can be "missed."

## Chosen configuration

- `expiry_worker_poll_interval_seconds = 2.0` — tight enough that users
  see freed seats within a few seconds; loose enough not to hammer
  Postgres. Tunable; to be validated against real numbers in Phase 6
  load testing.
- `expiry_worker_batch_size = 100` — bounds per-tick work so one
  worker tick can't run unboundedly long if a backlog built up (e.g.
  after the worker was down for a while).
- Deployed as its own Docker Compose service (`worker`) so it scales and
  restarts independently of the API process, while sharing the exact
  same `app/services` and `app/models` code — see
  `infra/docker-compose.yml`.
