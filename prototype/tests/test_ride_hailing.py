import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ride_hailing import (  # noqa: E402
    Dispatch, Driver, DriverIndex, InvalidTransition, Trip, TripStatus,
    eta_minutes, fare_estimate, haversine_km, rank_drivers, surge_multiplier,
)

RIYADH = (24.7136, 46.6753)


def make_index():
    idx = DriverIndex()
    idx.upsert(Driver("near", 24.7140, 46.6760, rating=4.8))
    idx.upsert(Driver("far", 24.7350, 46.6950, rating=5.0))
    idx.upsert(Driver("offline", 24.7137, 46.6754, online=False))
    idx.upsert(Driver("xl-only", 24.7138, 46.6755, vehicle_class="xl"))
    return idx


class TestMatching(unittest.TestCase):
    def test_nearest_eligible_wins(self):
        ranked = rank_drivers(make_index(), *RIYADH)
        self.assertEqual(ranked[0].id, "near")
        ids = [d.id for d in ranked]
        self.assertNotIn("offline", ids)
        self.assertNotIn("xl-only", ids)  # wrong vehicle class

    def test_busy_driver_excluded(self):
        ranked = rank_drivers(make_index(), *RIYADH, busy=frozenset({"near"}))
        self.assertEqual(ranked[0].id, "far")

    def test_distance_and_eta(self):
        d = haversine_km(24.7136, 46.6753, 24.7743, 46.7386)  # ~8.7 km
        self.assertTrue(7.5 < d < 10)
        self.assertGreater(eta_minutes(d), d)  # road factor + urban speed


class TestDispatchLeases(unittest.TestCase):
    def test_no_double_assignment_concurrent(self):
        idx = DriverIndex()
        idx.upsert(Driver("only", *RIYADH))
        dispatch = Dispatch(idx)
        results = []

        def request(trip_id):
            results.append(dispatch.offer(trip_id, *RIYADH))

        threads = [threading.Thread(target=request, args=(f"trip-{i}",))
                   for i in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        # Exactly one of 20 concurrent requests gets the single driver.
        self.assertEqual(results.count("only"), 1)
        self.assertEqual(results.count(None), 19)

    def test_accept_requires_lease_and_is_exclusive(self):
        dispatch = Dispatch(make_index())
        driver_id = dispatch.offer("trip-1", *RIYADH)
        self.assertEqual(driver_id, "near")
        self.assertFalse(dispatch.accept("trip-2", driver_id))  # wrong trip
        self.assertTrue(dispatch.accept("trip-1", driver_id))
        self.assertFalse(dispatch.accept("trip-1", driver_id))  # already assigned
        # Assigned driver is not offered again.
        self.assertNotEqual(dispatch.offer("trip-3", *RIYADH), "near")

    def test_decline_releases_for_next_offer(self):
        dispatch = Dispatch(make_index())
        driver_id = dispatch.offer("trip-1", *RIYADH)
        dispatch.decline("trip-1", driver_id)
        self.assertEqual(dispatch.offer("trip-2", *RIYADH), "near")


class TestSurgeAndFare(unittest.TestCase):
    def test_surge_bounds(self):
        self.assertEqual(surge_multiplier(0, 50), 1.0)
        self.assertEqual(surge_multiplier(500, 10), 3.0)   # capped
        self.assertEqual(surge_multiplier(10, 0), 3.0)     # no supply
        self.assertEqual(surge_multiplier(0, 0), 1.0)
        mid = surge_multiplier(20, 10)                       # ratio 2.0
        self.assertTrue(1.0 < mid < 3.0)

    def test_surge_smoothing_dampens_spike(self):
        spiked = surge_multiplier(500, 10)
        smoothed = surge_multiplier(500, 10, previous=1.0)
        self.assertLess(smoothed, spiked)

    def test_fare_estimate(self):
        est = fare_estimate(RIYADH, (24.7743, 46.7386), surge=1.0)
        self.assertGreater(est["distance_km"], 8)
        self.assertGreater(est["fare"], 12)  # above min fare
        surged = fare_estimate(RIYADH, (24.7743, 46.7386), surge=2.0)
        self.assertAlmostEqual(surged["fare"], est["fare"] * 2, delta=0.1)
        short = fare_estimate(RIYADH, (24.7140, 46.6760))
        self.assertEqual(short["fare"], 12.0)  # min fare floor


class TestTripLifecycle(unittest.TestCase):
    def test_happy_path(self):
        trip = Trip("t1", "rider-1", RIYADH, (24.7743, 46.7386))
        for to in (TripStatus.MATCHED, TripStatus.ARRIVING,
                   TripStatus.IN_PROGRESS, TripStatus.COMPLETED):
            trip.transition(to)
        self.assertEqual(trip.status, TripStatus.COMPLETED)
        self.assertEqual(len(trip.events), 4)

    def test_invalid_transitions_rejected(self):
        trip = Trip("t1", "rider-1", RIYADH, (24.7743, 46.7386))
        with self.assertRaises(InvalidTransition):
            trip.transition(TripStatus.COMPLETED)     # cannot skip matching
        with self.assertRaises(InvalidTransition):
            trip.transition(TripStatus.IN_PROGRESS)
        trip.transition(TripStatus.CANCELLED)
        with self.assertRaises(InvalidTransition):
            trip.transition(TripStatus.REQUESTED)     # terminal is immutable

    def test_rematch_path(self):
        trip = Trip("t1", "rider-1", RIYADH, (24.7743, 46.7386))
        trip.transition(TripStatus.MATCHED)
        trip.transition(TripStatus.REQUESTED)  # driver cancelled -> rematch
        trip.transition(TripStatus.MATCHED)
        self.assertEqual(trip.status, TripStatus.MATCHED)


if __name__ == "__main__":
    unittest.main()
