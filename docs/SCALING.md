# Scaling

## Bottlenecks, in the order they bite

1. **Location ingestion** (15k updates/s at scenario scale) — stateless ingest fleet,
   Redis GEO sharded by H3 cell/city; sampling under load.
2. **Geospatial candidate lookup** — Redis sorted sets per cell; ring expansion bounded;
   hot cells (airport, stadium) get dedicated shards and cached candidate lists.
3. **WebSocket connections** — horizontal WS gateway fleet, Redis backplane.
4. **PostgreSQL writes** (trips/events) — monthly partitions, connection pooling,
   city sharding at multi-region scale; events append-only.
5. **Routing provider cost/limits** — cell-pair ETA cache, batch matrix calls.
6. **Kafka throughput** — partition by city/trip id; location sampled before publish.

## Per-service scaling

| Service | Scale axis | Notes |
|---|---|---|
| Location ingestion | drivers online | stateless, CPU-light validation |
| Matching | ride requests × candidates | stateless; Redis read-heavy |
| Trip | rides/day | DB-bound; partitions + pooling |
| Pricing | estimate QPS | cache zone state in Redis |
| Payments | completed trips | provider limits dominate; queue + retry |
| Notifications | events | Kafka consumers, provider quotas |

## Caching

- ETA by cell pair, fare rules by city/class, driver profile snippets for dispatch,
  surge zone state. All with short TTLs and explicit invalidation on rule changes.
- Read replicas for history/earnings; primary pinned for assignment/payment reads.

## Sharding strategy

Shard key = **city** (natural boundary: trips, drivers, pricing, surge are all local).
Within a city, Redis shards by H3 cell; PostgreSQL partitions by month, then by city
hash if a single city outgrows one primary. Cross-city features (identity, wallet
balance) stay global with async replication.

## Load testing plan

- Synthetic drivers (GPS traces) + rider request generators per city profile.
- Tests: steady peak (README scenario ×2), surge event spike (stadium exit: 20×
  requests in one zone for 15 min), AZ loss during peak, provider timeout storm.
- Pass criteria tied to SLOs: match p95, offer acceptance latency, ingest lag,
  error budget burn — not just "didn't crash".

## Cost drivers

Maps/routing API calls (cache aggressively), location storage (sample + TTL),
Kafka/ClickHouse retention, WS fleet idle connections, cross-region replication
bandwidth. Unit economics tracked as cost per completed trip.
