# Realtime

## Streams

| Stream | Rate | Path |
|---|---|---|
| Driver location | every ~4 s while online/on trip | app → WS gateway → ingestion → Redis GEO + Kafka (sampled) |
| Rider tracking | every ~5 s during trip | Redis → WS gateway → rider |
| Dispatch offers | event-driven | matching → WS gateway → driver, push fallback |
| Trip status | event-driven | trip service → Kafka → WS/push |

## Connection scaling

- WS gateway fleet is stateless per connection; nodes hold ~50–100k sockets each
  (tuned OS limits, small per-connection buffers), so ~160k peak sockets ≈ a handful
  of nodes; scale horizontally behind L4 load balancing.
- Cross-node delivery via Redis pub/sub backplane keyed by user id; a rider and driver
  on different nodes still exchange updates.
- Heartbeats detect dead connections; presence TTL (15 s) removes silent drivers from
  dispatch. Reconnect uses event replay from `trip_events` (see API.md).

## ETA computation

- Routing provider for road ETA, cached by H3 cell pair (60–300 s TTL) — most queries
  hit cache. Live driver position + route progress refines ETA during trip.
- Fallback when provider is down: haversine distance × road factor ÷ average speed by
  zone/time. Degraded, never blocking.

## Backpressure and degraded modes

- Location ingestion sheds load by **sampling harder** (4 s → 10 s) before dropping;
  stale-but-present beats absent for matching.
- Rider updates throttle adaptively on slow connections; latest position wins, no queue
  of stale points.
- Kafka consumer lag alarms; notifications/analytics lag never blocks trip path.
- Push notifications are the fallback for dispatch offers when WS is disconnected,
  with offer lease extended to account for push latency.
