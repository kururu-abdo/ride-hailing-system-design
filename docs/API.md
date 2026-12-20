# API

REST for commands/queries, WebSocket for realtime. Contract in `openapi.yaml`.

## Conventions

- Base: `https://api.example.com/v1`, JSON, `Authorization: Bearer <JWT>` (short-lived
  access token + rotating refresh; driver/rider/admin scopes).
- **Idempotency:** all POST commands accept `Idempotency-Key`; ride request, accept,
  cancel, and payment operations require it. Replays return the original result.
- **Rate limits:** per user + IP + device at gateway (e.g. fare estimate 30/min,
  ride request 5/min, location via WS only). `429` with `Retry-After`.
- **Errors:** RFC 7807 problem JSON: `type`, `title`, `status`, `detail`, `request_id`.
- **Versioning:** URL major version; additive changes only within a version.

## Core endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/auth/otp/request`, `/auth/otp/verify` | phone login |
| POST | `/fare-estimate` | upfront price + ETA + surge for pickup/dropoff/class |
| POST | `/trips` | request ride (idempotency key required) |
| GET | `/trips/{id}` | trip state, driver, live ETA |
| POST | `/trips/{id}/cancel` | cancel with policy evaluation |
| POST | `/driver/online`, `/driver/offline` | presence |
| POST | `/trips/{id}/accept`, `/decline` | dispatch decision (lease-checked) |
| POST | `/trips/{id}/arrived`, `/start`, `/complete` | driver trip flow |
| GET | `/driver/earnings` | earnings + payout schedule |
| POST | `/trips/{id}/rating` | rate counterpart |
| GET | `/trips?cursor=` | history (cursor pagination) |

## WebSocket events

Connect: `wss://rt.example.com/v1?token=...` — server pushes, client sends location.

| Direction | Event | Payload sketch |
|---|---|---|
| driver → server | `location.update` | lat, lng, heading, speed, ts (every ~4 s) |
| server → driver | `dispatch.offer` | trip id, pickup, ETA, fare, lease expiry |
| server → rider | `trip.matched` | driver, vehicle, plate, ETA |
| server → rider | `driver.location` | lat, lng, ETA (throttled ~5 s) |
| server → both | `trip.status` | new state + timestamps |
| server → rider | `trip.no_drivers` | retry options |

Reconnect: client resumes with last event id; server replays missed trip events from
`trip_events`, so a dropped tunnel never loses trip state.
