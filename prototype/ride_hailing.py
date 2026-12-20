"""Ride-hailing core simulation: grid-indexed matching, dispatch leases,
bounded surge pricing, fare/ETA, and the trip state machine.

Stdlib only. This models the algorithms described in docs/, not the platform.
"""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field
from enum import Enum

EARTH_R_KM = 6371.0
ROAD_FACTOR = 1.3          # road distance / straight-line distance
AVG_SPEED_KMH = 32.0       # urban average, design assumption
CELL_DEG = 0.01            # ~1.1 km grid cells (H3-like bucketing for the sim)


def haversine_km(a_lat, a_lng, b_lat, b_lng) -> float:
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp = math.radians(b_lat - a_lat)
    dl = math.radians(b_lng - a_lng)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R_KM * math.asin(math.sqrt(h))


def eta_minutes(distance_km: float) -> float:
    return distance_km * ROAD_FACTOR / AVG_SPEED_KMH * 60


def cell_of(lat: float, lng: float) -> tuple[int, int]:
    return (math.floor(lat / CELL_DEG), math.floor(lng / CELL_DEG))


@dataclass
class Driver:
    id: str
    lat: float
    lng: float
    vehicle_class: str = "economy"
    rating: float = 5.0
    acceptance_rate: float = 1.0
    online: bool = True
    idle_since: float = field(default_factory=time.time)


class DriverIndex:
    """Grid index: cell -> driver ids, ring expansion for candidate search."""

    def __init__(self):
        self.drivers: dict[str, Driver] = {}
        self.cells: dict[tuple[int, int], set[str]] = {}

    def upsert(self, driver: Driver) -> None:
        old = self.drivers.get(driver.id)
        if old is not None:
            self.cells.get(cell_of(old.lat, old.lng), set()).discard(driver.id)
        self.drivers[driver.id] = driver
        self.cells.setdefault(cell_of(driver.lat, driver.lng), set()).add(driver.id)

    def candidates(self, lat, lng, min_count=5, max_ring=3):
        cx, cy = cell_of(lat, lng)
        found: list[Driver] = []
        for ring in range(max_ring + 1):
            for dx in range(-ring, ring + 1):
                for dy in range(-ring, ring + 1):
                    if max(abs(dx), abs(dy)) != ring:
                        continue
                    for did in self.cells.get((cx + dx, cy + dy), ()):
                        found.append(self.drivers[did])
            if len(found) >= min_count:
                break
        return found


def score(driver: Driver, pickup_lat, pickup_lng, now=None) -> float:
    """Lower is better: ETA dominates, rating/acceptance/idle time adjust."""
    now = time.time() if now is None else now
    dist = haversine_km(driver.lat, driver.lng, pickup_lat, pickup_lng)
    idle_min = max(0.0, (now - driver.idle_since) / 60)
    return (
        eta_minutes(dist)
        - 0.5 * (driver.rating - 4.0)
        - 1.0 * driver.acceptance_rate
        - 0.05 * min(idle_min, 20)
    )


def rank_drivers(index: DriverIndex, pickup_lat, pickup_lng, vehicle_class="economy",
                 busy: frozenset = frozenset(), now=None):
    pool = [
        d for d in index.candidates(pickup_lat, pickup_lng)
        if d.online and d.vehicle_class == vehicle_class and d.id not in busy
    ]
    return sorted(pool, key=lambda d: score(d, pickup_lat, pickup_lng, now))


class Dispatch:
    """Lease-based dispatch: one active offer/assignment per driver, ever."""

    def __init__(self, index: DriverIndex, lease_seconds=10.0):
        self.index = index
        self.lease_seconds = lease_seconds
        self._leases: dict[str, tuple[str, float]] = {}   # driver_id -> (trip_id, expiry)
        self._assigned: dict[str, str] = {}               # driver_id -> trip_id
        self._lock = threading.Lock()

    def busy_drivers(self) -> frozenset:
        now = time.time()
        with self._lock:
            leased = {d for d, (_, exp) in self._leases.items() if exp > now}
            return frozenset(leased | set(self._assigned))

    def offer(self, trip_id, pickup_lat, pickup_lng, vehicle_class="economy"):
        """Offer to best available driver; returns driver id or None."""
        ranked = rank_drivers(self.index, pickup_lat, pickup_lng, vehicle_class,
                              busy=self.busy_drivers())
        for driver in ranked:
            with self._lock:
                now = time.time()
                lease = self._leases.get(driver.id)
                if driver.id in self._assigned:
                    continue
                if lease and lease[1] > now:
                    continue
                self._leases[driver.id] = (trip_id, now + self.lease_seconds)
                return driver.id
        return None

    def accept(self, trip_id, driver_id) -> bool:
        with self._lock:
            lease = self._leases.get(driver_id)
            if not lease or lease[0] != trip_id or lease[1] <= time.time():
                return False
            if driver_id in self._assigned:
                return False
            self._assigned[driver_id] = trip_id
            del self._leases[driver_id]
            return True

    def decline(self, trip_id, driver_id) -> None:
        with self._lock:
            lease = self._leases.get(driver_id)
            if lease and lease[0] == trip_id:
                del self._leases[driver_id]

    def release(self, driver_id) -> None:
        with self._lock:
            self._assigned.pop(driver_id, None)
            self._leases.pop(driver_id, None)


def surge_multiplier(open_requests: int, idle_drivers: int,
                     surge_min=1.0, surge_max=3.0, previous=None) -> float:
    """Bounded, smoothed surge from supply/demand ratio."""
    if idle_drivers <= 0:
        raw = surge_max if open_requests > 0 else surge_min
    else:
        ratio = open_requests / idle_drivers
        raw = 1.0 + max(0.0, ratio - 0.8) * 0.9
    raw = min(surge_max, max(surge_min, raw))
    if previous is not None:  # exponential smoothing, avoid oscillation
        raw = 0.6 * previous + 0.4 * raw
    return round(min(surge_max, max(surge_min, raw)), 2)


@dataclass
class FareRules:
    base: float = 8.0
    per_km: float = 1.8
    per_min: float = 0.35
    min_fare: float = 12.0
    currency: str = "SAR"


def fare_estimate(pickup, dropoff, surge=1.0, rules=FareRules()):
    dist = haversine_km(*pickup, *dropoff) * ROAD_FACTOR
    mins = dist / AVG_SPEED_KMH * 60
    fare = max(rules.min_fare,
               (rules.base + rules.per_km * dist + rules.per_min * mins) * surge)
    return {
        "distance_km": round(dist, 2),
        "duration_min": round(mins, 1),
        "surge_multiplier": surge,
        "fare": round(fare, 2),
        "currency": rules.currency,
    }


class TripStatus(Enum):
    REQUESTED = "requested"
    MATCHED = "matched"
    ARRIVING = "arriving"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    NO_DRIVERS = "no_drivers"


TRANSITIONS = {
    TripStatus.REQUESTED: {TripStatus.MATCHED, TripStatus.CANCELLED, TripStatus.NO_DRIVERS},
    TripStatus.MATCHED: {TripStatus.ARRIVING, TripStatus.CANCELLED, TripStatus.REQUESTED},
    TripStatus.ARRIVING: {TripStatus.IN_PROGRESS, TripStatus.CANCELLED, TripStatus.REQUESTED},
    TripStatus.IN_PROGRESS: {TripStatus.COMPLETED, TripStatus.CANCELLED},
    TripStatus.COMPLETED: set(),
    TripStatus.CANCELLED: set(),
    TripStatus.NO_DRIVERS: set(),
}


class InvalidTransition(Exception):
    pass


@dataclass
class Trip:
    id: str
    rider_id: str
    pickup: tuple
    dropoff: tuple
    status: TripStatus = TripStatus.REQUESTED
    driver_id: str | None = None
    events: list = field(default_factory=list)

    def transition(self, to: TripStatus, actor="system") -> None:
        if to not in TRANSITIONS[self.status]:
            raise InvalidTransition(f"{self.status.value} -> {to.value}")
        self.events.append((self.status.value, to.value, actor, time.time()))
        self.status = to
