# Ride-Hailing System Design

A production-oriented system design for an Uber-like ride-hailing platform serving
thousands to millions of users: fast matching, realtime location, dynamic pricing,
payments, and high availability across cities and regions.

> All numbers in this repository are **design assumptions and targets**, not measured
> production metrics. The prototype is a runnable simulation of the core algorithms
> (matching, dispatch leases, surge pricing, trip lifecycle), not the full platform.

## Product scope

- Riders request a ride, see fare estimate and ETA, get matched, track the driver live,
  pay in-app, rate the trip.
- Drivers go online, receive dispatch offers, navigate to pickup, complete trips,
  get paid out.
- Operations: city-level pricing zones, surge, fraud/safety monitoring, support tooling.

Out of scope for v1: food delivery, freight, scheduled rides, carpooling (design leaves
room for all four).

## Requirements

### Functional
1. Rider: register, set pickup/dropoff, fare estimate, request, cancel, live tracking,
   payment methods, receipts, ratings, trip history.
2. Driver: onboarding/KYC, vehicle, go online/offline, accept/decline offers, trip flow,
   earnings, payouts.
3. Matching: find the best nearby driver in seconds; no driver assigned to two trips.
4. Pricing: upfront fare estimate, surge by zone, final fare from actual route/time.
5. Payments: card/wallet/cash, refunds, driver payouts, invoices.
6. Safety: trip sharing, emergency button, fake-GPS and fraud detection, audit trail.

### Non-functional (design targets)
| Property | Target |
|---|---|
| Matching latency | p95 < 3 s from request to first offer |
| Location freshness | driver position visible to rider < 5 s old |
| Availability | 99.95% core trip path (request → match → complete) |
| Scale | 1M rider DAU, 200k driver DAU, multi-city, multi-region |
| Consistency | strong for assignment & payments; eventual for analytics/ratings |
| Durability | no lost completed-trip or payment records (RPO ≈ 0 for money) |

## Capacity estimation (assumptions shown)

Scenario: **1M rider DAU, 200k driver DAU**.

| Quantity | Math | Result |
|---|---|---|
| Rides/day | 1M DAU × 0.8 rides | **800k rides/day** |
| Peak ride requests | 12% of rides in peak hour | 96k/hour ≈ **27 req/s** (design headroom ×10 → 270/s) |
| Matching attempts | ~5 candidates evaluated/offered per ride | **~135 offers/s** peak |
| Concurrent online drivers (peak) | assumption | **60k** |
| Driver location ingestion | 60k drivers ÷ 4 s interval | **15k updates/s** |
| Rider trip-tracking fan-out | ~30k concurrent trips ÷ 5 s | **6k updates/s** |
| Location history persisted | avg 25k online, sampled every 15 s | 144M points/day ≈ **14 GB/day** raw, ~2–3 GB compressed |
| Trip records | 800k × ~2 KB with events | **~1.6 GB/day** |
| Concurrent WebSocket connections | 60k drivers + 100k riders browsing/tracking | **~160k sockets** peak |

Takeaway: the hot path is **location ingestion and geospatial lookup**, not ride
requests. Ride QPS is modest; location writes are 500× larger. The architecture is
shaped by that ratio.

## High-level architecture

```mermaid
flowchart LR
  Rider[Rider app] --> GW[API Gateway / WS Gateway]
  Driver[Driver app] --> GW
  GW --> Identity[Identity]
  GW --> Trip[Trip service]
  GW --> Pricing[Pricing]
  GW --> Pay[Payments]
  Driver -. location 4s .-> Loc[Location ingestion]
  Loc --> Redis[(Redis GEO + presence)]
  Loc --> Kafka[(Kafka event backbone)]
  Trip --> Match[Matching / dispatch]
  Match --> Redis
  Match --> Kafka
  Trip --> PG[(PostgreSQL partitioned)]
  Pricing --> Redis
  Pay --> PG
  Kafka --> Notify[Notifications]
  Kafka --> Analytics[(ClickHouse analytics)]
  Kafka --> Fraud[Fraud / safety]
  Notify --> Rider
  Notify --> Driver
```

Key ideas: stateless services behind a gateway; Redis for hot geospatial/presence data;
PostgreSQL as system of record for trips and money; Kafka as the event backbone so
notifications, analytics, and fraud never block the trip path.

## Key flows

1. **Request → match:** rider requests → pricing estimate → trip created (`requested`)
   → matching queries Redis GEO by H3 cell rings → ranked candidates → dispatch offer
   with lease → driver accepts → trip `matched`, others released.
2. **Live trip:** driver location streams in every ~4 s → Redis GEO + Kafka → rider
   receives throttled updates + ETA recomputation.
3. **Complete → pay:** driver ends trip → final fare → idempotent charge → receipt,
   rating prompts, driver earnings updated → payout batch later.

## Repository map

| Path | Contents |
|---|---|
| `docs/ARCHITECTURE.md` | services, sync/async, deployment topology |
| `docs/GEOSPATIAL_AND_MATCHING.md` | H3, location pipeline, matching, dispatch races |
| `docs/TRIP_LIFECYCLE.md` | trip state machine, timeouts, cancellation |
| `docs/DATA_MODEL.md`, `docs/schema.sql` | tables, partitioning, Redis/Cassandra/ClickHouse |
| `docs/API.md`, `docs/openapi.yaml` | REST + WebSocket contract |
| `docs/PRICING_AND_PAYMENTS.md` | fare, surge, payments, payouts, refunds |
| `docs/REALTIME.md` | streaming, ETA, socket scaling, backpressure |
| `docs/HIGH_AVAILABILITY.md` | SLOs, failover, degradation, DR |
| `docs/SCALING.md` | bottlenecks, sharding, load testing, cost |
| `docs/SECURITY.md` | auth, privacy, fraud, audit |
| `docs/DECISIONS.md` | architecture decision records |
| `prototype/` | runnable matching/surge/lifecycle simulation + tests |

## Prototype

```bash
cd prototype
python3 -m unittest discover -s tests -v
```

Stdlib-only Python: grid-indexed driver matching, dispatch leases preventing double
assignment, bounded surge pricing, fare/ETA calculation, and the trip state machine.

## License

MIT
