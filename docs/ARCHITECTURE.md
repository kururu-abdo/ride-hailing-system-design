# Architecture

## Service boundaries

| Service | Responsibility | State |
|---|---|---|
| Identity | accounts, OTP/password, tokens, KYC status | PostgreSQL |
| Rider | profiles, saved places, payment method refs | PostgreSQL |
| Driver | profiles, vehicles, documents, online status | PostgreSQL + Redis presence |
| Trip | trip lifecycle, state machine, trip events | PostgreSQL (partitioned) |
| Matching / dispatch | candidate search, ranking, offers, leases | Redis GEO, stateless compute |
| Pricing | fare estimate, surge zones, final fare | Redis (zone state), PostgreSQL (rules) |
| Payments | charges, wallet, refunds, payouts | PostgreSQL, payment providers |
| Location ingestion | validate + fan-in driver/rider positions | Redis GEO, Kafka |
| Notifications | push/SMS/email, in-app events | Kafka consumers |
| Fraud / safety | fake GPS, collusion, abuse signals | Kafka, ClickHouse |
| Maps/ETA adapter | routing, geocoding, ETA (provider abstraction) | cache in Redis |

Start as a **modular monolith** for identity/rider/driver/trip/pricing at small scale;
extract location ingestion and matching first (they scale on a different axis), then
payments (compliance), then notifications/fraud. See `DECISIONS.md` ADR-1.

## Sync vs async

- **Synchronous (request/response):** fare estimate, ride request, accept/decline,
  cancel, payment authorization. These are user-visible and latency-sensitive.
- **Asynchronous (Kafka events):** `trip.requested`, `trip.matched`, `trip.completed`,
  `payment.captured`, `driver.location.sampled`, `rating.submitted`. Consumers:
  notifications, analytics, fraud, search indexing, payout accrual.
- Rule: nothing on the trip critical path waits for analytics, notifications, or fraud.
  Events are written with the **transactional outbox** pattern so a DB commit and its
  event can never diverge.

## Edge

- **API gateway:** TLS, auth token validation, rate limits per user/IP/device, request
  ids, versioning (`/v1`), coarse abuse filtering.
- **WebSocket gateway:** separate fleet for long-lived connections (drivers + riders in
  trip). Sticky by connection, not by user; any node can deliver via Redis pub/sub
  backplane keyed by user id.
- **Service discovery / mesh:** platform-native (Kubernetes DNS + service mesh) with
  client-side load balancing, timeouts, and circuit breakers on every hop.

## Deployment topology

- **Multi-AZ** within a region for every tier (stateless fleets, Redis cluster,
  PostgreSQL primary + synchronous standby, Kafka RF=3).
- **Multi-region:** city-pinned active-active — each city has a home region that owns
  its trips; riders/drivers roam by routing to the city's region. Global data (identity)
  replicates async with conflict rules. This avoids cross-region write coordination on
  the hot path while surviving a region loss by failing cities over to a paired region.
- **Rollouts:** canary by city, feature flags for matching/pricing changes, schema
  migrations expand→migrate→contract.

## Data flow invariants

1. A driver has at most one active trip (enforced in DB + dispatch lease).
2. A trip's state transitions follow `TRIP_LIFECYCLE.md` only.
3. Money movement is idempotent end-to-end (client key → trip → charge → payout).
4. Location data is lossy by design; trip/payment data is never lossy.
