# Database Schema

Implemented in `backend/app/models/*.py` (SQLAlchemy 2.x declarative
models) and `backend/alembic/versions/0001_initial_schema.py` (the real,
runnable migration — this doc describes what that migration creates).
Verified by actually running the migration against a local PostgreSQL 16
instance (`alembic upgrade head` / `alembic downgrade base` both succeed
cleanly).

## Entity-relationship diagram

```mermaid
erDiagram
    USERS ||--o{ RESERVATIONS : makes
    USERS ||--o{ BOOKINGS : makes
    VENUES ||--o{ SEAT_SECTIONS : has
    VENUES ||--o{ EVENTS : hosts
    EVENTS ||--o{ SEATS : "has bookable"
    SEAT_SECTIONS ||--o{ SEATS : contains
    EVENTS ||--o{ RESERVATIONS : "held for"
    RESERVATIONS ||--o{ SEATS : "temporarily holds"
    RESERVATIONS ||--o| BOOKINGS : "converts to"
    BOOKINGS ||--o{ BOOKING_SEATS : contains
    SEATS ||--o{ BOOKING_SEATS : "booked as"
    BOOKINGS ||--o| PAYMENT_SIMULATIONS : "paid via"

    USERS {
        uuid id PK
        string email UK
        string hashed_password
        string full_name
        timestamptz created_at
        timestamptz updated_at
    }

    VENUES {
        uuid id PK
        string name
        string city
        string address
        timestamptz created_at
    }

    SEAT_SECTIONS {
        uuid id PK
        uuid venue_id FK
        string name
        int display_order
    }

    EVENTS {
        uuid id PK
        uuid venue_id FK
        string name
        string description
        timestamptz starts_at
        timestamptz ends_at
        timestamptz created_at
    }

    SEATS {
        uuid id PK
        uuid event_id FK
        uuid section_id FK
        string row_label
        int seat_number
        int price_cents
        enum status
        int version
        uuid reservation_id FK
        timestamptz created_at
        timestamptz updated_at
    }

    RESERVATIONS {
        uuid id PK
        uuid event_id FK
        uuid user_id FK
        enum status
        timestamptz created_at
        timestamptz expires_at
    }

    BOOKINGS {
        uuid id PK
        uuid user_id FK
        uuid event_id FK
        uuid reservation_id FK
        string idempotency_key UK
        enum status
        int total_amount_cents
        timestamptz created_at
        timestamptz updated_at
    }

    BOOKING_SEATS {
        uuid id PK
        uuid booking_id FK
        uuid seat_id FK "UNIQUE"
        int price_cents
    }

    PAYMENT_SIMULATIONS {
        uuid id PK
        uuid booking_id FK "UNIQUE"
        int amount_cents
        enum status
        string provider_reference
        timestamptz created_at
    }
```

## Design decisions

### Seats are modeled per-event, not purely per-venue

A naive design has one `seats` row per physical chair (venue-scoped) and
a separate join/availability table per event. ReserveX instead gives each
event its own `seats` rows (`UNIQUE(event_id, section_id, row_label,
seat_number)`), generated from the venue's section layout when an event
is created. This means:

- The hot-path lock for booking ("lock seat X for event Y") is a single
  primary-key row lookup — `SELECT ... FROM seats WHERE id = :seat_id FOR
  UPDATE` — with no join against a separate availability table needed at
  lock time.
- A seat's `status` enum (`available` / `selected` / `temporarily_reserved`
  / `booked`) lives directly on that row. Because there is exactly **one**
  row per (event, physical seat), the row itself *is* the mutual-exclusion
  point: two concurrent transactions cannot both "win" a state transition
  on the same row — Postgres's row-level locking guarantees one waits for
  the other (see `docs/sequence-diagrams.md`).
- The trade-off: seat rows are duplicated per event rather than shared.
  This is intentional and matches how real venues reprice/reconfigure
  seating per event anyway (e.g. different `price_cents` per event for
  the same physical seat).

### Constraints/indexes that prevent double-booking

1. **`uq_seat_identity`** — `UNIQUE (event_id, section_id, row_label,
   seat_number)` on `seats`. Guarantees a given physical seat cannot be
   represented by two different rows for the same event (no
   accidental duplicate seat creation).
2. **Row-level locking at transition time** — every transition of a
   seat's `status` (available -> temporarily_reserved -> booked, or back
   to available on expiry) happens inside a transaction that first does
   `SELECT ... FOR UPDATE` on that seat row. This is the *primary*
   defense: it serializes concurrent attempts to reserve/book the same
   seat so only one commits the winning update; the loser sees the
   already-updated status and fails fast with a 409.
3. **`uq_booking_seats_seat_id`** — `UNIQUE (seat_id)` on
   `booking_seats`. This is defense-in-depth: even if application logic
   had a bug that let two transactions both believe a seat was free, the
   database physically refuses to let the same `seat_id` be attached to
   two `booking_seats` rows. This is the kind of "partial unique index /
   unique constraint that prevents double-booking at the DB level"
   pattern commonly used when seat state and seat-booking records are
   split across tables; here it's layered on top of the row-lock-based
   primary defense rather than being the only defense.
4. **`uq_bookings_idempotency_key`** — `UNIQUE (idempotency_key)` on
   `bookings`. Makes checkout retries safe: a client that doesn't receive
   a response (timeout, dropped connection) and retries with the same
   idempotency key will hit this constraint / an existing row lookup
   instead of creating a duplicate booking and double-charging seats.
5. **`ix_reservations_active_expiry`** — a **partial** index on
   `reservations(expires_at) WHERE status = 'active'`. Only active
   reservations are ever scanned by the expiry worker, so this index
   stays small and fast regardless of how many expired/converted
   reservations accumulate historically.
6. **`ck_seat_price_non_negative`** — a `CHECK (price_cents >= 0)`
   constraint, a basic data-integrity guard.

### Lock ordering strategy (deadlock avoidance)

When a reservation covers multiple seats (e.g. a user selects 4 seats at
once), the service layer **always acquires seat row locks in ascending
`seat_id` order**, never in the order the user clicked them. This is a
standard deadlock-avoidance technique: if two concurrent transactions
each try to lock seats `{A, B}` and `{B, A}` respectively (opposite
order), they can deadlock (transaction 1 holds A, waits for B; transaction
2 holds B, waits for A). By sorting seat IDs before issuing `SELECT ...
FOR UPDATE`, every transaction that needs both A and B always requests A
before B, so one transaction always wins the first lock and proceeds,
and the other simply waits (not deadlocks) for it to finish. This is
implemented as a one-line `sorted(seat_ids)` call in
`ReservationService.create_reservation` before the lock loop/`IN`-clause
query, and is covered by a concurrency test in Phase 3
(`tests/test_concurrent_reservations.py`, planned).

### Why `reservations` and `bookings` are separate tables

A `reservation` is a *hold* — it may expire and never become a booking.
A `booking` is a *commercial transaction* — created only once checkout
succeeds, and permanently retained for history/receipts/refunds even
after the reservation it came from is long expired-or-converted.
Keeping them separate means:

- The expiry worker only ever needs to reason about `reservations`.
- `bookings` (and `booking_seats`, `payment_simulations`) form a
  permanent, append-mostly audit trail that's never mutated by the
  expiry path.
- A `booking.reservation_id` links back to the reservation it was created
  from (for traceability), with `ondelete="RESTRICT"` so a reservation
  that has been converted into a booking can never be deleted out from
  under that booking.

### `payment_simulations`

Modeled as its own table (1:1 with `bookings`, enforced by `UNIQUE
(booking_id)`) rather than columns inlined onto `bookings`, so that: (a)
it's trivial to swap in a real payment gateway integration later without
an ALTER TABLE on the core `bookings` table, and (b) the booking's
`status` state machine (`pending -> confirmed`/`failed`) is driven by,
but conceptually separate from, the simulated gateway response.
