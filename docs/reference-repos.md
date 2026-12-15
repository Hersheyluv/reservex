# Reference Repositories

Open-source repositories studied (or worth studying) for patterns
relevant to ReserveX: seat/ticket inventory management, booking
concurrency, and queue/locking patterns around PostgreSQL. Only repos I
am confident actually exist and are well-known/credible are listed; where
I'm not fully certain of a detail (e.g. exact current license), that is
flagged explicitly rather than guessed.

## 1. [pretix](https://github.com/pretix/pretix) — ticket sales & event registration platform

- **License**: AGPLv3 with an additional "pretix Enterprise exception"
  for certain modules (see pretix's own licensing FAQ at
  `docs.pretix.eu/trust/licensing/faq/`) — i.e. mostly AGPLv3, not a
  permissive license; worth double-checking the exact terms before
  reusing code, but fully open-source and inspectable.
- **Relevance**: a real, production-grade, Django-based ticketing system
  handling ticket/ticket-type inventory, time-limited carts, quotas, and
  high-demand on-sale events. Good reference for how a mature project
  structures inventory/quota management and order/cart expiry — directly
  analogous to ReserveX's reservation-hold concept, at a much larger
  scale and feature set.

## 2. [cal.com](https://github.com/calcom/cal.com) — scheduling/booking platform

- **License**: originally MIT; the project [moved to
  AGPLv3](https://cal.com/blog/changing-to-agplv3-and-introducing-enterprise-edition)
  for the core product with a separate Enterprise Edition — check the
  specific version/tag before assuming MIT terms apply.
- **Relevance**: not seat-based ticketing, but directly relevant to
  booking-concurrency concerns (preventing two people from booking the
  same time slot/resource), built on a modern TypeScript/Next.js/Prisma
  stack similar in spirit to ReserveX's frontend choices. Useful for
  seeing how a real product structures booking APIs, availability
  computation, and webhooks/real-time-ish updates.

## 3. [eventuate-tram-sagas](https://github.com/eventuate-tram/eventuate-tram-sagas) — saga & transactional outbox pattern reference

- **License**: Apache-2.0 (Eventuate's open-source framework projects are
  published under Apache-2.0; verify on the specific repo before reuse).
- **Relevance**: companion/reference implementation from Chris
  Richardson's microservices-patterns work, demonstrating the
  **transactional outbox** and **saga** patterns in practice. ReserveX's
  `docs/sequence-diagrams.md` explicitly evaluates and defers adopting
  the transactional outbox pattern for real-time broadcast (choosing a
  simpler publish-after-commit approach for now) — this repo is the
  reference point for what the "more robust" alternative actually looks
  like in code, useful when revisiting that decision in Phase 6+.

## 4. [que](https://github.com/que-rb/que) — PostgreSQL-backed job queue using `SKIP LOCKED`

- **License**: MIT.
- **Relevance**: a well-known Ruby job queue built entirely on
  PostgreSQL's `SELECT ... FOR UPDATE SKIP LOCKED`, with no separate
  broker — the same core technique ReserveX's reservation-expiry worker
  uses (see `docs/reservation-expiry-design.md`). Good reference for
  battle-tested patterns around batching, polling intervals, and
  avoiding lock contention at scale with this exact mechanism, even
  though it's a general-purpose job queue rather than booking-specific.

## How these inform ReserveX

- Inventory/quota + time-limited hold concepts: **pretix**.
- Booking-API shape and real-time-ish UX for resource contention:
  **cal.com**.
- The road not taken for real-time event delivery (transactional
  outbox/saga), kept as a documented future option: **eventuate-tram-sagas**.
- The exact locking primitive ReserveX's expiry worker is built on,
  validated by a real production job-queue system: **que**.

None of ReserveX's code is copied from these; they were used purely as
design references while writing `docs/architecture.md`,
`docs/database-schema.md`, `docs/sequence-diagrams.md`, and
`docs/reservation-expiry-design.md`.
