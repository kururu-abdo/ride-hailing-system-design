# High Availability

## SLOs (design targets)

| Path | Availability | Latency |
|---|---|---|
| Ride request → first offer | 99.95% | p95 < 3 s |
| Location ingestion | 99.9% (lossy allowed) | p95 ingest < 200 ms |
| Payment capture | 99.95% | async completion acceptable |
| History/receipts | 99.9% | p95 < 500 ms |

Error budgets gate feature launches; matching/pricing changes ship behind flags with
automatic rollback on SLO burn.

## Redundancy

- **Multi-AZ** everywhere: stateless fleets, Redis cluster (replicas + failover),
  PostgreSQL synchronous standby, Kafka RF=3 min-ISR=2.
- **Multi-region, city-pinned active-active:** each city owned by a home region; paired
  region can take over a city (DNS/traffic steering) with data replicated async.
  Identity is global with async replication and last-writer rules.
- **Failover drills** quarterly; RPO ≈ 0 for payments/trips within region (sync
  standby), minutes cross-region; RTO target < 15 min for city failover.

## Resilience patterns

- Timeouts + **retries with exponential backoff and jitter**, only on idempotent ops.
- **Circuit breakers** around routing, payment, push providers; bulkheads per dependency.
- **Queues absorb spikes:** Kafka buffers notifications/analytics/fraud; matching sheds
  to wider rings/slower waves rather than failing requests.
- Load shedding by priority: protect request/match/complete; degrade estimates,
  heatmaps, history first.

## Graceful degradation

| Dependency down | What still works |
|---|---|
| Routing/ETA provider | matching + trips with haversine ETA estimates |
| Pricing/surge | trips at last known zone multiplier or 1.0, flagged |
| Payments provider | trips complete; charges queued and retried; cash fallback |
| Push provider | WS delivery continues; SMS fallback for critical events |
| Redis | presence rebuilds from streams; matching widens; DB constraints hold |
| Analytics/ClickHouse | no user impact; events buffer in Kafka |
| One AZ | automatic failover, brief latency blip |
| One region | cities fail over to paired region |

## Disaster recovery and chaos

- Backups: continuous WAL archiving + daily snapshots; restore tested, not assumed.
- Chaos testing: kill AZ, Redis failover, Kafka broker loss, provider timeouts,
  clock skew — in staging continuously, in production as scheduled game days.
- Every incident produces a blameless postmortem and a tracked reliability action.
