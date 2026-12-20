-- Ride-hailing core schema (PostgreSQL). Design reference, not a migration runner.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE users (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  role        TEXT NOT NULL CHECK (role IN ('rider','driver','admin')),
  phone       TEXT NOT NULL UNIQUE,
  name        TEXT NOT NULL,
  status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','suspended','deleted')),
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE drivers (
  user_id         UUID PRIMARY KEY REFERENCES users(id),
  kyc_status      TEXT NOT NULL DEFAULT 'pending' CHECK (kyc_status IN ('pending','approved','rejected')),
  rating_avg      NUMERIC(3,2) NOT NULL DEFAULT 5.00,
  rating_count    INT NOT NULL DEFAULT 0,
  acceptance_rate NUMERIC(4,3) NOT NULL DEFAULT 1.000,
  online          BOOLEAN NOT NULL DEFAULT false
);

CREATE TABLE vehicles (
  id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  driver_id UUID NOT NULL REFERENCES drivers(user_id),
  plate     TEXT NOT NULL UNIQUE,
  class     TEXT NOT NULL CHECK (class IN ('economy','comfort','xl','premium')),
  seats     INT NOT NULL CHECK (seats BETWEEN 2 AND 12)
);

CREATE TABLE pricing_zones (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  city          TEXT NOT NULL,
  h3_cell       TEXT,                       -- NULL = city-wide default
  vehicle_class TEXT NOT NULL,
  base_fare     NUMERIC(10,2) NOT NULL,
  per_km        NUMERIC(10,2) NOT NULL,
  per_min       NUMERIC(10,2) NOT NULL,
  min_fare      NUMERIC(10,2) NOT NULL,
  surge_min     NUMERIC(4,2) NOT NULL DEFAULT 1.00,
  surge_max     NUMERIC(4,2) NOT NULL DEFAULT 3.00,
  currency      CHAR(3) NOT NULL DEFAULT 'SAR',
  UNIQUE (city, h3_cell, vehicle_class)
);

CREATE TABLE trips (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  rider_id        UUID NOT NULL REFERENCES users(id),
  driver_id       UUID REFERENCES drivers(user_id),
  city            TEXT NOT NULL,
  status          TEXT NOT NULL CHECK (status IN
                    ('requested','matched','arriving','in_progress','completed','cancelled','no_drivers')),
  pickup_lat      DOUBLE PRECISION NOT NULL,
  pickup_lng      DOUBLE PRECISION NOT NULL,
  pickup_h3       TEXT NOT NULL,
  dropoff_lat     DOUBLE PRECISION NOT NULL,
  dropoff_lng     DOUBLE PRECISION NOT NULL,
  dropoff_h3      TEXT NOT NULL,
  vehicle_class   TEXT NOT NULL,
  fare_estimate   NUMERIC(10,2),
  fare_final      NUMERIC(10,2),
  surge_multiplier NUMERIC(4,2) NOT NULL DEFAULT 1.00,
  distance_km     NUMERIC(8,2),
  duration_min    NUMERIC(8,2),
  idempotency_key TEXT NOT NULL,
  requested_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  matched_at      TIMESTAMPTZ,
  started_at      TIMESTAMPTZ,
  completed_at    TIMESTAMPTZ,
  UNIQUE (rider_id, idempotency_key)
) PARTITION BY RANGE (requested_at);

CREATE TABLE trips_2026_12 PARTITION OF trips
  FOR VALUES FROM ('2026-12-01') TO ('2027-01-01');
-- Further monthly partitions created by a scheduled job; old ones archived.

CREATE INDEX trips_rider_time_idx  ON trips (rider_id, requested_at DESC);
CREATE INDEX trips_driver_time_idx ON trips (driver_id, requested_at DESC);
CREATE INDEX trips_city_status_idx ON trips (city, status) WHERE status IN ('requested','matched','arriving','in_progress');

CREATE TABLE assignments (
  id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  trip_id    UUID NOT NULL,
  driver_id  UUID NOT NULL REFERENCES drivers(user_id),
  state      TEXT NOT NULL CHECK (state IN ('offered','accepted','declined','expired','released')),
  offered_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  decided_at TIMESTAMPTZ
);
-- The double-assignment backstop: one accepted assignment per driver, per trip.
CREATE UNIQUE INDEX one_active_assignment_per_driver
  ON assignments (driver_id) WHERE state = 'accepted';
CREATE UNIQUE INDEX one_active_assignment_per_trip
  ON assignments (trip_id) WHERE state = 'accepted';

CREATE TABLE trip_events (
  id         BIGINT GENERATED ALWAYS AS IDENTITY,
  trip_id    UUID NOT NULL,
  event      TEXT NOT NULL,
  actor      TEXT NOT NULL CHECK (actor IN ('rider','driver','system','ops')),
  lat        DOUBLE PRECISION,
  lng        DOUBLE PRECISION,
  metadata   JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
) PARTITION BY RANGE (created_at);
CREATE TABLE trip_events_2026_12 PARTITION OF trip_events
  FOR VALUES FROM ('2026-12-01') TO ('2027-01-01');
CREATE INDEX trip_events_trip_idx ON trip_events (trip_id, created_at);

CREATE TABLE payments (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  trip_id         UUID NOT NULL,
  payer_id        UUID NOT NULL REFERENCES users(id),
  kind            TEXT NOT NULL CHECK (kind IN ('charge','refund','payout','cancellation_fee')),
  amount          NUMERIC(10,2) NOT NULL CHECK (amount >= 0),
  currency        CHAR(3) NOT NULL DEFAULT 'SAR',
  provider        TEXT,
  provider_ref    TEXT,
  status          TEXT NOT NULL CHECK (status IN ('pending','succeeded','failed','reversed')),
  idempotency_key TEXT NOT NULL UNIQUE,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX payments_trip_idx ON payments (trip_id);

CREATE TABLE ratings (
  trip_id    UUID NOT NULL,
  from_user  UUID NOT NULL REFERENCES users(id),
  to_user    UUID NOT NULL REFERENCES users(id),
  stars      INT NOT NULL CHECK (stars BETWEEN 1 AND 5),
  comment    TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (trip_id, from_user)
);

CREATE TABLE outbox (
  id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  aggregate_id UUID NOT NULL,
  event_type   TEXT NOT NULL,
  payload      JSONB NOT NULL,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  published_at TIMESTAMPTZ
);
CREATE INDEX outbox_unpublished_idx ON outbox (created_at) WHERE published_at IS NULL;
