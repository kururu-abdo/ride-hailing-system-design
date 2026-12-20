# Architecture Decision Records

## ADR-1: Modular monolith first, extract by scale axis
**Decision:** start identity/rider/driver/trip/pricing as one deployable with strict
module boundaries; extract location ingestion and matching first.
**Why:** ride QPS is modest; premature microservices buy distributed-systems problems
before product-market fit. Location/matching scale 500× faster than the rest, so they
earn extraction first. Payments extracts for compliance, notifications/fraud for
isolation.
**Trade-off:** monolith deploys are coordinated; mitigated by flags and canaries.

## ADR-2: Kafka as event backbone with transactional outbox
**Decision:** domain events via outbox → Kafka; consumers for notifications, analytics,
fraud, payouts.
**Why:** trip path must never wait on side effects; outbox guarantees DB/event atomicity;
Kafka replay enables rebuilding analytics and recovering consumers.
**Trade-off:** eventual consistency for downstream views; acceptable outside money/assignment.

## ADR-3: Redis GEO for hot dispatch, PostGIS for analysis
**Decision:** candidate lookup in Redis (H3 cell sorted sets); PostGIS only offline.
**Why:** sub-millisecond in-memory lookups at 15k updates/s; presence TTL is native.
PostGIS write load from location updates would swamp the OLTP primary.
**Trade-off:** Redis is lossy/ephemeral — acceptable for presence, rebuilt from streams;
assignment correctness still enforced in PostgreSQL.

## ADR-4: H3 hexagonal grid over geohash
**Decision:** H3 resolution 8 dispatch, 7 surge zones.
**Why:** uniform neighbor rings make radius expansion predictable; hexagons reduce
edge distortion vs geohash rectangles; mature libraries.
**Trade-off:** less human-readable cells; tooling handles it.

## ADR-5: PostgreSQL partitioned by month, sharded by city later
**Decision:** single primary per region initially, monthly partitions, read replicas;
city sharding when a region outgrows one primary.
**Why:** trips are naturally city-local; partitioning keeps hot data small; strong
consistency where it matters (assignment, payments).
**Trade-off:** cross-city queries go to ClickHouse, not OLTP.

## ADR-6: Dedicated WebSocket gateway fleet
**Decision:** separate WS tier with Redis pub/sub backplane; push as fallback.
**Why:** long-lived connections scale and fail differently from REST; isolation prevents
socket storms from starving the API.
**Trade-off:** extra fleet to operate; reconnect/replay logic required.

## ADR-7: City-pinned active-active regions
**Decision:** each city has a home region owning its writes; paired region takes over on
failure.
**Why:** avoids cross-region consensus on the hot path while surviving region loss;
matches data-residency needs.
**Trade-off:** failover is a procedure (drilled), not automatic per-request routing.
