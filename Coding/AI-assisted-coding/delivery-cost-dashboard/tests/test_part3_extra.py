# NEW FILE: adversarial tests added for Part 3.
from __future__ import annotations

import random
import time
import unittest

from delivery_dashboard import DeliveryCostSystem
from delivery_models import calculate_delivery_cost_cents


def system_with(rate: float = 36.0) -> DeliveryCostSystem:
    system = DeliveryCostSystem()
    system.add_driver(1, rate)                          # $36/h = 1 cent per second
    return system


class TestPart3PaymentsExtra(unittest.TestCase):
    def test_cutoff_is_inclusive(self):
        system = system_with()
        system.record_delivery(1, 0, 100)
        system.record_delivery(1, 0, 101)
        system.pay_up_to(100)
        self.assertEqual(1.01, system.get_total_cost_unpaid())

    def test_delivery_still_running_at_cutoff_is_not_partly_paid(self):
        system = system_with()
        system.record_delivery(1, 50, 150)
        system.pay_up_to(100)
        self.assertEqual(1.0, system.get_total_cost_unpaid())

    def test_paying_before_any_delivery_is_a_no_op(self):
        system = system_with()
        system.pay_up_to(10_000)
        system.record_delivery(1, 0, 100)
        self.assertEqual(1.0, system.get_total_cost_unpaid())

    def test_late_recorded_delivery_waits_for_the_next_payment(self):
        system = system_with()
        system.record_delivery(1, 0, 500)
        system.pay_up_to(1000)
        system.record_delivery(1, 0, 200)               # ended before the last cutoff, recorded after it
        self.assertEqual(2.0, system.get_total_cost_unpaid())
        system.pay_up_to(1000)
        self.assertEqual(0.0, system.get_total_cost_unpaid())

    def test_out_of_order_recording(self):
        system = system_with()
        system.record_delivery(1, 4000, 5000)
        system.record_delivery(1, 0, 1000)
        system.pay_up_to(2000)
        self.assertEqual(10.0, system.get_total_cost_unpaid())

    def test_earlier_cutoff_never_unpays(self):
        system = system_with()
        system.record_delivery(1, 0, 100)
        system.pay_up_to(500)
        system.pay_up_to(50)
        self.assertEqual(0.0, system.get_total_cost_unpaid())

    def test_paying_does_not_change_the_total(self):
        system = system_with()
        system.record_delivery(1, 0, 100)
        system.record_delivery(1, 0, 300)
        system.pay_up_to(200)
        self.assertEqual((4.0, 3.0), (system.get_total_cost(), system.get_total_cost_unpaid()))

    def test_same_end_time_deliveries_are_paid_together(self):
        system = system_with()
        for start in range(10):
            system.record_delivery(1, start, 100)
        system.pay_up_to(100)
        self.assertEqual(0.0, system.get_total_cost_unpaid())

    def test_matches_a_full_scan_model_on_random_operations(self):
        rng = random.Random(4)
        system = DeliveryCostSystem()
        rates = {d: round(rng.uniform(5, 60), 2) for d in range(10)}
        for driver, rate in rates.items():
            system.add_driver(driver, rate)
        model: list[list] = []                          # [end_time, cents, paid]
        for _ in range(3000):
            if rng.random() < 0.7:
                driver, end = rng.randrange(10), rng.randint(0, 100_000)
                start = end - rng.randint(0, 3 * 3600)
                system.record_delivery(driver, start, end)
                model.append([end, calculate_delivery_cost_cents(rates[driver], start, end), False])
            else:
                cutoff = rng.randint(0, 100_000)
                system.pay_up_to(cutoff)
                for row in model:
                    if row[0] <= cutoff:
                        row[2] = True
            unpaid = sum(cents for _, cents, paid in model if not paid)
            self.assertEqual(unpaid / 100, system.get_total_cost_unpaid())
        self.assertEqual([row[2] for row in model], [record.paid for record in system._deliveries])

    def test_many_payment_calls_stay_fast(self):
        system = system_with()
        for i in range(100_000):
            system.record_delivery(1, i, i + 60)
        started = time.perf_counter()
        for t in range(0, 100_060, 1):
            system.pay_up_to(t)                         # each delivery paid once, across 100,060 calls
        for _ in range(100_000):
            system.pay_up_to(100_060)                   # nothing left: O(1) each
            system.get_total_cost_unpaid()
        self.assertLess(time.perf_counter() - started, 1.0)
        self.assertEqual(0.0, system.get_total_cost_unpaid())


if __name__ == "__main__":
    unittest.main()
