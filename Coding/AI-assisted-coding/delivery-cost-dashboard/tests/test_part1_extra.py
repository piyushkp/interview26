# NEW FILE: adversarial tests added for Part 1.
from __future__ import annotations

import random
import unittest
from fractions import Fraction

from delivery_models import calculate_delivery_cost_cents


def reference_cents(rate: str, seconds: int) -> int:
    # Exact rational arithmetic, rounded half up to a whole cent.
    exact = Fraction(rate) * 100 * seconds / 3600
    return int(exact + Fraction(1, 2)) if exact >= 0 else -int(-exact + Fraction(1, 2))


class TestPart1PrecisionExtra(unittest.TestCase):
    def test_just_under_an_hour_is_not_zero(self):
        self.assertEqual(1000, calculate_delivery_cost_cents(10.0, 0, 3599))   # 999.72 cents -> 1000

    def test_one_second(self):
        self.assertEqual(1, calculate_delivery_cost_cents(36.0, 0, 1))         # exactly 1 cent
        self.assertEqual(0, calculate_delivery_cost_cents(10.0, 0, 1))         # 0.28 cents -> 0

    def test_fractional_cents_round_to_nearest_not_down(self):
        self.assertEqual(28, calculate_delivery_cost_cents(10.0, 0, 100))      # 27.78 -> 28
        self.assertEqual(3, calculate_delivery_cost_cents(10.0, 0, 9))         # 2.5 exactly -> 3 (half up)

    def test_zero_duration_costs_nothing(self):
        self.assertEqual(0, calculate_delivery_cost_cents(25.0, 500, 500))

    def test_end_before_start_raises(self):
        with self.assertRaises(ValueError):
            calculate_delivery_cost_cents(10.0, 10, 9)

    def test_rates_that_are_not_exact_in_binary(self):
        self.assertEqual(100, calculate_delivery_cost_cents(0.1, 0, 36000))    # $0.10/h for 10 h = $1.00
        self.assertEqual(3330, calculate_delivery_cost_cents(33.3, 0, 3600))
        self.assertEqual(1999, calculate_delivery_cost_cents(19.99, 0, 3600))

    def test_large_absolute_times(self):
        start = 1_700_000_000
        self.assertEqual(1500, calculate_delivery_cost_cents(10.0, start, start + 5400))

    def test_long_delivery_and_integer_rate(self):
        self.assertEqual(8_640_000, calculate_delivery_cost_cents(36, 0, 24 * 3600 * 100))  # $36/h x 2,400 h

    def test_matches_exact_fraction_reference(self):
        rng = random.Random(1)
        for _ in range(5000):
            rate = f"{rng.randint(0, 200)}.{rng.randint(0, 99):02d}"
            seconds = rng.randint(0, 100_000)
            self.assertEqual(reference_cents(rate, seconds),
                             calculate_delivery_cost_cents(float(rate), 0, seconds), (rate, seconds))


if __name__ == "__main__":
    unittest.main()
