# Geospatial Indexing and Matching

## Index choice: H3 cells + Redis GEO

- Drivers are indexed by **H3 cell** (resolution 8, ~0.7 km², for dispatch; resolution 7
  for surge zones). H3 gives uniform neighbor rings, which makes "expand search radius"
  a ring walk instead of geometry math.
- Hot store: **Redis GEO / sorted sets per cell** — `cell:{h3}` → driver ids with
  last-seen timestamp; plus `driver:{id}` hash (position, status, rating, vehicle class).
- PostGIS is the fallback for offline analysis, not the hot path (ADR-3).

## Location pipeline

```mermaid
flowchart LR
  D[Driver app 4s] --> WS[WS gateway] --> Ingest[Location ingestion]
  Ingest -->|validate: speed, jump, freshness| Redis[(Redis GEO)]
  Ingest -->|sampled 15s| Kafka[(Kafka)] --> CH[(ClickHouse history)]
  Redis --> Match[Matching]
  Redis --> ETA[ETA / rider tracking]
```

Validation at ingest: reject impossible speed/jumps, stale timestamps, and positions
outside service areas; flag (don't silently accept) suspected fake GPS for fraud review.
Driver presence expires after ~15 s without updates → removed from dispatch pool.

## Matching algorithm

1. Compute pickup H3 cell; collect candidates from ring 0, expand to ring 1–3 until
   ≥ N eligible drivers (online, right vehicle class, not on trip, acceptance healthy).
2. Score each candidate:
   `score = w1·ETA + w2·distance − w3·rating − w4·acceptance_rate + w5·idle_time_bonus`
   ETA from routing provider (cached by cell pair), not straight-line distance.
3. Dispatch in **waves**: offer to best driver with a short lease (e.g. 10 s); on
   decline/timeout, next wave. Parallel offers to top-k only in low-supply zones, with
   first-accept wins and instant release of the rest.
4. If no driver accepts within the search budget (~60–120 s, widening rings), trip →
   `no_drivers`, rider offered retry/notify-me.

## Preventing double assignment (the core race)

Two riders must never get the same driver; one driver must never get two trips.

- **Lease:** offering a trip atomically sets `lease:{driver_id} = trip_id` in Redis
  (`SET NX PX 10000`). Only the lease holder's trip can be accepted.
- **DB backstop:** partial unique index — one active assignment per driver, one active
  driver per trip (`schema.sql`). Accept is a conditional update:
  `UPDATE trips SET driver_id=?, status='matched' WHERE id=? AND status='requested'`.
  Exactly one concurrent accept wins; losers get a clean conflict response.
- **Idempotency:** accept/decline carry client idempotency keys; retries are safe.

## Supply/demand and surge zones

- Per H3 res-7 cell, rolling counts: open requests vs idle drivers (Redis counters fed
  by Kafka). Ratio drives surge multiplier (bounded, smoothed — see pricing doc) and a
  **heatmap** shown to drivers to rebalance supply.
- Matching prefers drivers already in high-demand cells less (don't strip a hot zone for
  a marginal ETA gain) via a small zone-depletion penalty.

## Failure behavior

- Redis cell data is reconstructible from live location streams within ~15 s; matching
  degrades to wider rings, never to wrong assignments (DB constraints still hold).
- Routing/ETA provider down → fall back to haversine × road-factor estimates; matching
  continues with degraded ranking.
