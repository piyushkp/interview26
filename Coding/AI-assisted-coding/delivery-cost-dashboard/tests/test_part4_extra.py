# NEW FILE: adversarial tests added for Part 4.
from __future__ import annotations

import random
import time
import unittest

from delivery_dashboard import DeliveryCostSystem

DAY = 24 * 3600


def system_with_drivers(n: int) -> DeliveryCostSystem:
    system = DeliveryCostSystem()
    for driver in range(1, n + 1):
        system.add_driver(driver, 10.0)
    return system


class TestPart4PeakExtra(unittest.TestCase):
    def test_empty_and_zero_length(self):
        system = system_with_drivers(1)
        self.assertEqual(0, system.max_simultaneous_drivers_in_past_24_hours(1000))
        system.record_delivery(1, 500, 500)
        self.assertEqual(0, system.max_simultaneous_drivers_in_past_24_hours(1000))

    def test_end_and_start_at_the_same_second_do_not_overlap(self):
        system = system_with_drivers(2)
        system.record_delivery(1, 0, 10)
        system.record_delivery(2, 10, 20)
        self.assertEqual(1, system.max_simultaneous_drivers_in_past_24_hours(30))

    def test_one_driver_with_many_overlapping_deliveries_counts_once(self):
        system = system_with_drivers(2)
        for start in range(0, 1000, 5):
            system.record_delivery(1, start, start + 100)
        system.record_delivery(2, 50, 60)
        self.assertEqual(2, system.max_simultaneous_drivers_in_past_24_hours(2000))

    def test_window_edges(self):
        now = 200_000
        system = system_with_drivers(4)
        system.record_delivery(1, now - DAY - 100, now - DAY)       # ends exactly at the window start: out
        system.record_delivery(2, now, now + 100)                  # starts at now: out ([..., now) is open)
        system.record_delivery(3, now - DAY - 50, now - DAY + 50)  # crosses the window start: in
        system.record_delivery(4, now - 10, now + 500)             # still running at now: in
        self.assertEqual(1, system.max_simultaneous_drivers_in_past_24_hours(now))
        system.record_delivery(1, now - 20, now - 5)
        self.assertEqual(2, system.max_simultaneous_drivers_in_past_24_hours(now))

    def test_a_bigger_peak_before_the_window_is_ignored(self):
        now = 300_000
        system = system_with_drivers(3)
        for driver in (1, 2, 3):
            system.record_delivery(driver, now - DAY - 3000, now - DAY - 1000)
        system.record_delivery(1, now - 500, now - 100)
        self.assertEqual(1, system.max_simultaneous_drivers_in_past_24_hours(now))

    def test_out_of_order_recording(self):
        system = system_with_drivers(2)
        system.record_delivery(1, 5000, 6000)
        system.record_delivery(2, 5500, 5600)
        system.record_delivery(1, 100, 200)
        self.assertEqual(2, system.max_simultaneous_drivers_in_past_24_hours(10_000))

    def test_query_does_not_change_costs_or_payments(self):
        system = system_with_drivers(1)
        system.record_delivery(1, 0, 3600)
        system.max_simultaneous_drivers_in_past_24_hours(5000)
        self.assertEqual((10.0, 10.0), (system.get_total_cost(), system.get_total_cost_unpaid()))

    def test_matches_brute_force_on_random_histories(self):
        rng = random.Random(12)
        for _ in range(200):
            drivers = rng.randint(1, 6)
            system = system_with_drivers(drivers)
            for _ in range(rng.randint(0, 25)):
                start = rng.randint(0, 3 * DAY)
                system.record_delivery(rng.randint(1, drivers), start, start + rng.randint(0, 3 * 3600))
            for now in [rng.randint(0, 4 * DAY) for _ in range(5)] + [DAY, 2 * DAY]:
                self.assertEqual(system.max_simultaneous_drivers_brute_force(now),
                                 system.max_simultaneous_drivers_in_past_24_hours(now))

    def test_query_only_touches_the_window(self):
        system = system_with_drivers(50)
        rng = random.Random(13)
        for i in range(200_000):                        # 200,000 deliveries over about 60 days
            start = i * 26
            system.record_delivery(rng.randint(1, 50), start, start + rng.randint(60, 3 * 3600))
        now = 200_000 * 26
        started = time.perf_counter()
        result = system.max_simultaneous_drivers_in_past_24_hours(now)
        self.assertLess(time.perf_counter() - started, 0.5)
        self.assertGreater(result, 1)


if __name__ == "__main__":
    unittest.main()
