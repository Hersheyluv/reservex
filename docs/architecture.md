# Architecture

## 1. Why a modular monolith, not microservices

ReserveX is one deployable FastAPI application (plus a background worker
process that shares the same codebase and models). This is a deliberate
choice, not a shortcut:

**The core hard problem — preventing double-booking under concurrency —
is fundamentally a single-transaction problem.** Resolving a race between
two users for the same seat requires taking a row lock, checking state,
and committing an update, all inside one ACID transaction against one
database. If "check seat availability" and "reserve seat" were split
across two services (e.g. a Seats service and a Reservations service)
communicating over the network, the transaction boundary would be broken
exactly at the point that matters most, and you'd need to reinvent
atomicity with distributed transactions/sagas — more moving parts, more
latency, more failure modes, for a workload that doesn't need independent
scaling of "seats" vs "reservations" at this stage.

**Trade-offs considered:**

| | Modular monolith (chosen) | Microservices |
|---|---|---|
| Transactional integrity for booking | Native (single DB transaction) | Requires distributed transaction/saga pattern |
| Operational complexity | One deploy unit, one DB, one worker | Multiple deploys, service discovery, network failure handling |
| Team size fit | Fits a single developer / small team | Pays off with multiple independent teams |
| Independent scaling | Coarser (scale the whole app / worker) | Finer-grained, but unneeded at this scale |
| Development speed | Fast iteration, one codebase | Slower due to cross-service contracts |

Within the monolith, **layer boundaries are still enforced by convention**
so the codebase doesn't degrade into a ball of mud, and so that splitting
a layer out into its own service later (if ever justified) is a
refactor, not a rewrite:

```
app/api/        FastAPI routers — HTTP/WebSocket request parsing,
                 response shaping, auth dependency injection. No business
                 logic or direct DB queries here.
app/schemas/     Pydantic request/response models (the API contract).
app/services/    Business logic: reservation creation, checkout, expiry
                 processing. Owns transaction boundaries. Calls the
                 repository/data layer, never raw SQLAlemy sessions
                 passed around ad hoc from routers.
app/models/      SQLAlchemy ORM models (the persistence layer / schema).
app/db/          Engine/session setup, and repository-style query
                 helpers used by services.
app/workers/     Long-running background processes (reservation expiry
                 worker) — same codebase, separate OS process/container.
```

A request flows: **API layer -> service layer -> data layer -> Postgres**,
with the service layer as the only place that opens a DB transaction and
decides commit/rollback. This keeps "where is the lock taken, and when is
it released" answerable by reading one file per flow (e.g.
`app/services/reservation_service.py`), instead of hunting across
services.

## 2. Component breakdown

```mermaid
flowchart TB
    subgraph Client
        UI[React SPA]
    end

    subgraph Backend["FastAPI app (single deployable)"]
        API[API layer<br/>app/api routers]
        WS[WebSocket layer<br/>app/api/ws]
        SVC[Service layer<br/>app/services]
        REPO[Data layer<br/>app/db + app/models]
    end

    subgraph BackgroundProcess["Worker process (same codebase)"]
        WORKER[Reservation expiry worker<br/>app/workers/expiry_worker.py]
    end

    PG[(PostgreSQL<br/>single source of truth)]
    REDIS[(Redis<br/>Pub/Sub + cache only)]

    UI -- "HTTP (REST)" --> API
    UI -- "WebSocket" --> WS
    API --> SVC
    SVC --> REPO
    REPO <--> PG
    SVC -- "publish seat-state change\n(after commit)" --> REDIS
    WORKER -- "SELECT ... FOR UPDATE SKIP LOCKED" --> PG
    WORKER -- "publish expiry event\n(after commit)" --> REDIS
    REDIS -- "subscribe" --> WS
    WS -- "push update" --> UI
```

**API layer** (`app/api`): FastAPI routers for events, venues, seats,
reservations, bookings, plus a WebSocket router for live seat updates.
Responsible for request validation (via Pydantic schemas), auth, and
translating service-layer exceptions into HTTP status codes. Contains no
SQL and no locking logic.

**Service layer** (`app/services`): owns business rules and transaction
boundaries. Key services: `ReservationService` (create/extend/expire
holds), `CheckoutService` (idempotent booking creation), `SeatService`
(read-side seat-map queries), `BroadcastService` (publishes committed
state changes to Redis). Every write path that touches seat state opens
exactly one DB transaction, takes the necessary row lock(s), mutates
state, commits, and only *after* commit publishes to Redis — never
before, which would let subscribers see state that could still be rolled
back.

**Data layer** (`app/db`, `app/models`): SQLAlchemy 2.x async engine/
session, ORM models, and lower-level query functions (e.g.
`select(Seat).where(...).with_for_update()`). Nothing above this layer
writes raw SQL directly against the engine.

**Worker layer** (`app/workers`): a separate OS process (and separate
Docker Compose service) running the same codebase's service layer, so
expiry logic is not duplicated between the API process and the worker.
It never talks to the API process directly — it only talks to Postgres
(to find and expire reservations) and Redis (to announce the result).

**WebSocket layer** (`app/api/ws`, planned for Phase 4): maintains
per-event subscriber connections and relays messages received from a
Redis Pub/Sub subscriber coroutine to the relevant connected clients. It
holds no booking state of its own — it is a pure fan-out layer.

## 3. How Postgres, Redis, and WebSockets divide responsibility

This is the single most important invariant in the system, so it is
stated plainly:

> **Postgres is the only source of truth for whether a seat is
> available, held, or booked. Redis is never consulted to make that
> decision, and a client's WebSocket connection never drives a booking
> decision either.**

Concretely:

- Every state-changing operation (select seat / reserve / checkout /
  expire) is decided by a transaction against Postgres, using row-level
  locking. The HTTP response to that request is Postgres-confirmed truth.
- Redis Pub/Sub is used **only** to fan out "this already happened"
  notifications after a Postgres transaction commits, so that *other*
  already-connected clients can refresh their view without polling. If
  Redis is down, booking correctness is completely unaffected — the
  system degrades to "real-time updates don't arrive," not "double
  bookings happen."
- Redis is also used for simple ephemeral caching (e.g. a short-TTL cache
  of "list of events" for the landing page), which is invalidated
  liberally, never trusted as authoritative, and always falls back to a
  Postgres query on a miss.
- WebSocket connections are purely a transport for the above
  notifications to the browser. A client's local seat-map state is a
  read-side projection that can always be rebuilt from a plain
  `GET /events/{id}/seats` call to the API (backed by Postgres) — the
  WebSocket feed is an optimization, not a dependency for correctness.

This separation means a correctness bug can never come from "Redis and
Postgres disagreed" — Redis is never asked to agree or disagree, it's
only ever told something that already happened.

## 4. Error-handling strategy

- **Expected business errors** (seat already taken, reservation expired,
  invalid idempotency key reuse with a different payload) are raised as
  typed exceptions in the service layer (e.g. `SeatUnavailableError`,
  `ReservationExpiredError`) and mapped to 4xx responses by a FastAPI
  exception handler registered in `app/main.py`. These are expected,
  documented, and tested — not treated as bugs.
- **Lock contention / transient DB errors** (e.g. serialization failures
  under `SERIALIZABLE`, though ReserveX primarily relies on explicit row
  locks rather than the serializable isolation level — see
  `docs/sequence-diagrams.md`) are retried a bounded number of times with
  jittered backoff at the service layer, then surfaced as a 409 Conflict
  if still contended, so the client can retry the user-facing action.
- **Unexpected errors** are caught by a top-level exception handler,
  logged with a correlation/request ID, and returned as a generic 500 —
  never leaking internals (stack traces, SQL) to the client.
- **Worker errors**: the expiry worker wraps each batch in its own
  transaction; a failure in processing one reservation logs and continues
  to the next rather than crashing the whole poll loop (see
  `docs/reservation-expiry-design.md` for crash-recovery semantics).
- **WebSocket errors**: a dropped Redis connection in the WS layer
  triggers a reconnect-with-backoff loop; connected clients are not
  disconnected just because the Pub/Sub feed hiccups — they simply stop
  receiving live updates until it reconnects, and can always reconcile by
  re-fetching seat state over REST.

## 5. Related documents

- [`database-schema.md`](database-schema.md) — full schema, ER diagram,
  and the constraints that prevent double-booking at the DB level.
- [`sequence-diagrams.md`](sequence-diagrams.md) — concurrent booking,
  idempotent checkout, expiry-vs-checkout race, and real-time broadcast
  flows.
- [`reservation-expiry-design.md`](reservation-expiry-design.md) — why
  `SELECT ... FOR UPDATE SKIP LOCKED` polling was chosen for the expiry
  worker over alternatives.
- [`reference-repos.md`](reference-repos.md) — open-source repositories
  studied while designing this system.
- [`roadmap.md`](roadmap.md) — what happens in Phases 3-7.
