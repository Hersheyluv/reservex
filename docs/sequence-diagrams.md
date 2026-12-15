# Sequence Diagrams

These describe the core concurrency-sensitive flows. All are implemented
against the schema in [`database-schema.md`](database-schema.md); backend
code for the full flows lands in Phase 3 ([`roadmap.md`](roadmap.md)) —
these diagrams define the contract that code must satisfy.

## (a) Concurrent seat reservation — two users racing for the same seat

Two users, A and B, both click "reserve" on the same seat at nearly the
same instant. Exactly one must succeed.

```mermaid
sequenceDiagram
    actor UserA as User A
    actor UserB as User B
    participant API as API layer
    participant SVC as ReservationService
    participant DB as PostgreSQL

    par Both requests arrive almost simultaneously
        UserA->>API: POST /events/{id}/reservations {seat_ids:[S1]}
        UserB->>API: POST /events/{id}/reservations {seat_ids:[S1]}
    end

    API->>SVC: create_reservation(user=A, seats=[S1])
    API->>SVC: create_reservation(user=B, seats=[S1])

    Note over SVC,DB: Both transactions attempt<br/>SELECT * FROM seats WHERE id = S1 FOR UPDATE

    SVC->>DB: BEGIN (txn A)
    SVC->>DB: SELECT ... FOR UPDATE WHERE id = S1 (txn A)
    DB-->>SVC: row locked, status = 'available' (txn A holds lock)

    SVC->>DB: BEGIN (txn B)
    SVC->>DB: SELECT ... FOR UPDATE WHERE id = S1 (txn B)
    Note right of DB: txn B blocks here — Postgres queues it<br/>behind txn A's row lock on S1

    SVC->>DB: UPDATE seats SET status='temporarily_reserved',<br/>reservation_id=R1, version=version+1 WHERE id=S1 (txn A)
    SVC->>DB: INSERT INTO reservations (...) (txn A)
    SVC->>DB: COMMIT (txn A)
    DB-->>SVC: txn A commits, lock released

    Note right of DB: txn B's SELECT FOR UPDATE now proceeds,<br/>reading the POST-COMMIT row (status='temporarily_reserved')

    DB-->>SVC: row returned to txn B, status = 'temporarily_reserved'
    SVC->>SVC: status != 'available' -> raise SeatUnavailableError
    SVC->>DB: ROLLBACK (txn B)

    SVC-->>API: 201 Created (reservation R1, seat S1 held for A)
    API-->>UserA: 201 Created

    SVC-->>API: SeatUnavailableError
    API-->>UserB: 409 Conflict {"seat_id": "S1", "reason": "already reserved"}
```

**Why this is correct, not just "usually works":** Postgres's row-level
lock (`FOR UPDATE`) guarantees txn B's `SELECT` physically cannot proceed
until txn A's transaction ends (commit or rollback). There is no window
where both transactions read `status = 'available'` simultaneously —
that's precisely what distinguishes this from a check-then-act race
condition using a plain `SELECT` + application-level check.

## (b) Idempotent checkout retry

A client's checkout request succeeds server-side, but the response is
lost (network blip). The client, following standard retry-with-
idempotency-key practice, retries the exact same request.

```mermaid
sequenceDiagram
    actor User
    participant API as API layer
    participant SVC as CheckoutService
    participant DB as PostgreSQL

    User->>API: POST /checkout {reservation_id, idempotency_key: "k1"}
    API->>SVC: checkout(reservation_id, "k1")
    SVC->>DB: BEGIN
    SVC->>DB: SELECT * FROM bookings WHERE idempotency_key = 'k1' FOR UPDATE
    DB-->>SVC: no row found
    SVC->>DB: SELECT * FROM reservations WHERE id=... FOR UPDATE
    DB-->>SVC: status='active', not expired
    SVC->>DB: UPDATE seats SET status='booked' WHERE id IN (...)
    SVC->>DB: INSERT INTO bookings (..., idempotency_key='k1', status='confirmed')
    SVC->>DB: INSERT INTO booking_seats (...)
    SVC->>DB: INSERT INTO payment_simulations (...)
    SVC->>DB: UPDATE reservations SET status='converted'
    SVC->>DB: COMMIT
    DB-->>SVC: committed

    Note over API,User: Response lost in transit (timeout / dropped connection)

    User->>API: POST /checkout {reservation_id, idempotency_key: "k1"} (retry)
    API->>SVC: checkout(reservation_id, "k1")
    SVC->>DB: BEGIN
    SVC->>DB: SELECT * FROM bookings WHERE idempotency_key = 'k1' FOR UPDATE
    DB-->>SVC: existing row found (status='confirmed')
    SVC->>DB: COMMIT (no-op, read-only)
    SVC-->>API: return existing booking (not a new one)
    API-->>User: 200 OK {booking_id, status: "confirmed"} (same booking as before)
```

**Key invariant:** the idempotency key lookup happens *inside* the same
transaction and *before* any seat mutation, guarded by `FOR UPDATE` on
the `bookings` row lookup pattern (or, if no row exists yet, the unique
constraint on `idempotency_key` acts as the final backstop: a concurrent
duplicate INSERT would fail with a unique-violation, which the service
layer catches and treats as "someone else just created this, fetch and
return it").

## (c) Reservation expiry racing against checkout

A reservation is about to expire at the same moment the user finally
submits checkout. Exactly one outcome must win.

```mermaid
sequenceDiagram
    actor User
    participant API as API layer
    participant SVC as CheckoutService
    participant Worker as Expiry Worker
    participant DB as PostgreSQL

    par Near-simultaneous
        User->>API: POST /checkout {reservation_id: R1}
        Worker->>Worker: poll tick (every N seconds)
    end

    Worker->>DB: BEGIN
    Worker->>DB: SELECT * FROM reservations<br/>WHERE status='active' AND expires_at < now()<br/>FOR UPDATE SKIP LOCKED

    API->>SVC: checkout(R1)
    SVC->>DB: BEGIN
    SVC->>DB: SELECT * FROM reservations WHERE id=R1 FOR UPDATE

    alt Worker's transaction locked R1 first
        Note right of DB: SVC's SELECT ... FOR UPDATE blocks<br/>(R1 not in SKIP LOCKED's result for SVC,<br/>since SVC does not use SKIP LOCKED — it must wait)
        Worker->>DB: UPDATE reservations SET status='expired' WHERE id=R1
        Worker->>DB: UPDATE seats SET status='available', reservation_id=NULL<br/>WHERE reservation_id=R1
        Worker->>DB: COMMIT
        DB-->>SVC: R1 lock released, SVC reads status='expired'
        SVC->>SVC: status != 'active' -> raise ReservationExpiredError
        SVC->>DB: ROLLBACK
        SVC-->>API: 410 Gone
        API-->>User: "Your hold expired, please reselect seats"
    else Checkout's transaction locked R1 first
        Note right of DB: Worker's SKIP LOCKED means it simply<br/>SKIPS R1 this tick instead of waiting
        SVC->>DB: UPDATE reservations SET status='converted'
        SVC->>DB: UPDATE seats SET status='booked'
        SVC->>DB: INSERT INTO bookings (...)
        SVC->>DB: COMMIT
        DB-->>SVC: committed
        SVC-->>API: 200 OK (booking confirmed)
        API-->>User: Booking confirmed
        Note over Worker,DB: Next poll tick: R1 status is now<br/>'converted', no longer matches the<br/>expiry WHERE clause — never touched again
    end
```

**Why `SKIP LOCKED` on the worker side matters here:** if the worker used
a plain `FOR UPDATE` (no `SKIP LOCKED`) over a batch of expired
candidates and one of them (R1) was concurrently locked by a checkout
transaction, the worker would block *its entire batch* waiting on that
one row, stalling expiry for every other legitimately-expired reservation
in the batch. `SKIP LOCKED` lets it skip R1 for this tick and keep
processing the rest of the batch; R1 is picked up next tick if it's
still expired-and-unconverted by then. See
[`reservation-expiry-design.md`](reservation-expiry-design.md) for the
full design rationale.

## (d) Real-time broadcast of seat-state change

After seat S1 is booked (or released by expiry), every other connected
browser viewing that event's seat map should see it update live.

```mermaid
sequenceDiagram
    participant SVC as Service layer (any write path)
    participant DB as PostgreSQL
    participant Redis as Redis Pub/Sub
    participant WS as WebSocket layer
    participant ClientB as Other connected clients

    SVC->>DB: BEGIN
    SVC->>DB: UPDATE seats SET status='booked' WHERE id=S1
    SVC->>DB: COMMIT
    Note over SVC,DB: Publish happens AFTER commit, never before —<br/>a rolled-back change must never be broadcast.
    SVC->>Redis: PUBLISH reservex:seat-updates<br/>{event_id, seat_id: S1, status: "booked"}
    Redis-->>WS: message delivered to subscriber coroutine
    WS->>ClientB: push {seat_id: S1, status: "booked"} to all<br/>sockets subscribed to this event_id
    ClientB->>ClientB: update local seat map (S1 now shown as booked)
```

**Evaluated alternative: transactional outbox pattern.** Instead of
publishing to Redis directly after commit (which has a small window where
the DB commit succeeds but the process crashes before the `PUBLISH` goes
out — losing that one real-time notification), a transactional outbox
would insert the "seat changed" event into an `outbox_events` table in
the *same* transaction as the seat update, and a separate relay process
would read `outbox_events` and publish to Redis, guaranteeing the event
is never lost even across a crash.

**Decision: not used for Phase 2-4, revisit in Phase 6+.** The outbox
pattern is the more robust choice for guaranteed delivery, but it adds a
table, a relay process, and at-least-once-delivery handling (consumers
must tolerate duplicate notifications) for a feed that is explicitly
designed to be a *non-authoritative* convenience layer (see
`docs/architecture.md` §3: Postgres is always the source of truth, and
any client can reconcile via a plain REST GET). A missed real-time
notification is a minor UX gap (seat map looks stale for one user until
their next poll/reconnect), not a correctness bug, so the simpler
publish-after-commit approach is used now. This trade-off is explicitly
revisited in Phase 6 once load testing quantifies how often notifications
would actually be lost in practice.
