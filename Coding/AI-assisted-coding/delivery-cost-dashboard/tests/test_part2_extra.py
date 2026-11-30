# NEW FILE: adversarial tests added for Part 2.
from __future__ import annotations

import random
import time
import unittest

from delivery_dashboard import DeliveryCostSystem
from delivery_models import calculate_delivery_cost_cents


class TestPart2LiveTotalExtra(unittest.TestCase):
    def test_empty_system_and_idle_driver_cost_nothing(self):
        system = DeliveryCostSystem()
        self.assertEqual(0.0, system.get_total_cost())
        system.add_driver(1, 50.0)
        self.assertEqual(0.0, system.get_total_cost())

    def test_zero_length_delivery_adds_nothing(self):
        system = DeliveryCostSystem()
        system.add_driver(1, 50.0)
        system.record_delivery(1, 100, 100)
        self.assertEqual(0.0, system.get_total_cost())

    def test_identical_deliveries_are_both_paid(self):
        system = DeliveryCostSystem()
        system.add_driver(1, 20.0)
        system.record_delivery(1, 0, 1800)
        system.record_delivery(1, 0, 1800)
        self.assertEqual(20.0, system.get_total_cost())

    def test_three_hour_delivery(self):
        system = DeliveryCostSystem()
        system.add_driver(1, 25.0)
        system.record_delivery(1, 0, 3 * 3600)
        self.assertEqual(75.0, system.get_total_cost())

    def test_many_small_payouts_do_not_drift(self):
        system = DeliveryCostSystem()
        system.add_driver(1, 3.6)                       # 100 s -> exactly 10 cents
        for i in range(1000):
            system.record_delivery(1, i * 100, i * 100 + 100)
        self.assertEqual(100.0, system.get_total_cost())   # a float "total += 0.10" loop gives 99.9999999999986

    def test_each_delivery_is_rounded_on_its_own(self):
        system = DeliveryCostSystem()
        system.add_driver(1, 10.0)
        system.record_delivery(1, 0, 9)                 # 2.5 cents -> 3
        system.record_delivery(1, 9, 18)                # 2.5 cents -> 3
        self.assertEqual(0.06, system.get_total_cost())  # not 0.05 from the 18 s total

    def test_total_is_visible_right_after_each_delivery(self):
        system = DeliveryCostSystem()
        system.add_driver(1, 10.0)
        system.add_driver(2, 12.0)
        seen = []
        for driver, start, end in [(1, 0, 3600), (2, 0, 1800), (1, 4000, 5800)]:
            system.record_delivery(driver, start, end)
            seen.append(system.get_total_cost())
        self.assertEqual([10.0, 16.0, 21.0], seen)

    def test_matches_a_full_recount_on_random_deliveries(self):
        rng = random.Random(3)
        system = DeliveryCostSystem()
        rates = {d: round(rng.uniform(5, 60), 2) for d in range(20)}
        for driver, rate in rates.items():
            system.add_driver(driver, rate)
        expected_cents = 0
        for _ in range(3000):
            driver = rng.randrange(20)
            start = rng.randint(0, 1_000_000)
            end = start + rng.randint(0, 3 * 3600)
            system.record_delivery(driver, start, end)
            expected_cents += calculate_delivery_cost_cents(rates[driver], start, end)
            self.assertEqual(expected_cents / 100, system.get_total_cost())

    def test_reading_the_total_does_not_depend_on_history_size(self):
        system = DeliveryCostSystem()
        system.add_driver(1, 15.0)
        for i in range(100_000):
            system.record_delivery(1, i, i + 60)
        started = time.perf_counter()
        for _ in range(100_000):
            system.get_total_cost()
        self.assertLess(time.perf_counter() - started, 0.5)   # O(1): ~0.01 s; a re-sum would take minutes


if __name__ == "__main__":
    unittest.main()
