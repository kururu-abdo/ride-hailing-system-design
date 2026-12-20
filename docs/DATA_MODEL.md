# Data Model

System of record: **PostgreSQL**. Hot ephemeral state: **Redis**. Location history and
analytics: **ClickHouse** (or Cassandra for write-heavy history + ClickHouse for OLAP).
Full DDL in `schema.sql`.

## Core tables

- `users` — riders/drivers/admins, phone, status. `drivers` — KYC, rating aggregates,
  acceptance rate. `vehicles` — plate, class, capacity.
- `trips` — rider, driver, pickup/dropoff (lat/lng + H3 cells), status, fare fields,
  surge multiplier, timestamps per state, idempotency key.
- `trip_events` — append-only transition log (partitioned by month).
- `assignments` — offer/accept records; partial unique indexes enforce one active
  assignment per driver and per trip.
- `payments` — charges/refunds/payouts with provider refs and idempotency keys.
- `ratings` — rider↔driver, with trip FK, one per direction per trip.
- `pricing_zones` — city/zone rules, base fare, per-km/per-min, surge bounds.
- `outbox` — transactional event publishing.

## Partitioning and sharding

- `trips` and `trip_events` **partitioned by month** (range) — old partitions archive to
  cheap storage; hot partitions stay small and cache-friendly.
- At multi-region scale, shard by **city** (each city's trips live in its home region).
  Cross-city queries are analytics-only, served from ClickHouse, never the OLTP path.
- Read replicas serve trip history, receipts, driver earnings dashboards; primary serves
  the trip path. Replica lag is acceptable everywhere except assignment/payment reads,
  which pin to primary.

## Redis usage

| Key | Purpose | TTL |
|---|---|---|
| `cell:{h3}` sorted set | dispatch candidate pool | refreshed by location |
| `driver:{id}` hash | position, status, class, rating | presence 15 s |
| `lease:{driver_id}` | dispatch offer lease | 10 s |
| `zone:{h3}:demand/supply` | surge counters | rolling window |
| `eta:{from_cell}:{to_cell}` | routing cache | 60–300 s |
| `ws:user:{id}` | socket routing backplane | connection life |

Redis is a cache/coordination layer: losing it loses presence and leases (rebuilt from
streams in seconds), never trips or money.

## Location history

Sampled points (15 s) → Kafka → ClickHouse, partitioned by day, TTL ~13 months for
disputes/fraud, then aggregated. ~14 GB/day raw at the README scenario, columnar
compression brings this to a few GB/day.
