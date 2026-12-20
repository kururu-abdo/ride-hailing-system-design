# Trip Lifecycle

```mermaid
stateDiagram-v2
  [*] --> requested
  requested --> matched: driver accepts (lease + conditional update)
  requested --> no_drivers: search budget exhausted
  requested --> cancelled: rider cancels
  matched --> arriving: driver en route to pickup
  matched --> cancelled: rider/driver cancels (policy)
  arriving --> in_progress: rider picked up (code/confirm)
  arriving --> cancelled: no-show after wait timer
  in_progress --> completed: dropoff reached
  in_progress --> cancelled: safety/ops intervention only
  completed --> [*]
  cancelled --> [*]
  no_drivers --> [*]
```

## Transitions

| From | To | Actor | Guard / side effects |
|---|---|---|---|
| requested | matched | driver | holds dispatch lease; assignment unique |
| requested | no_drivers | system | rings/time budget exhausted; notify rider |
| requested | cancelled | rider | free |
| matched | arriving | system/driver | driver starts navigation; ETA to rider |
| matched/arriving | cancelled | rider | fee if after grace window & driver en route |
| matched/arriving | cancelled | driver | strike recorded; auto-rematch rider at priority |
| arriving | in_progress | driver | pickup code or rider confirmation |
| arriving | cancelled | driver/system | no-show: wait timer (e.g. 5 min) + contact attempts |
| in_progress | completed | driver | final fare, charge, receipts, ratings |

## Rules

- Every transition appends a `trip_events` row (actor, timestamp, position, metadata)
  and emits a Kafka event via outbox. Current state is a projection; history is truth.
- **Timeouts:** offer lease 10 s; matching budget 60–120 s; driver-arriving stall
  detection (no movement toward pickup → nudge, then rematch option for rider).
- **Cancellation policy:** free before match and during grace window (e.g. 2 min);
  fee after, compensating driver; driver cancellations affect acceptance score.
- **Rematch:** driver cancel/no-show returns trip to `requested` with priority boost and
  the cancelling driver excluded; rider sees "finding another driver", not a failure.
- Terminal states (`completed`, `cancelled`, `no_drivers`) are immutable; corrections
  happen as compensating records (refunds, adjustments), never edits.
