# NEW FILE: adversarial tests added for Part 1.
from __future__ import annotations

import random
import unittest
from decimal import Decimal, InvalidOperation

from expense_rules import (ExpenseAmountLimitRule, VendorTypeAmountLimitRule, amount_exceeds,
                           amount_to_cents)


class TestPart1AmountsExtra(unittest.TestCase):
    def test_more_digits_is_not_automatically_bigger_or_smaller(self):
        self.assertTrue(amount_exceeds("153.00", 75))
        self.assertTrue(amount_exceeds("1996.00", 250))
        self.assertFalse(amount_exceeds("9.99", 75))
        self.assertFalse(amount_exceeds("80", 100))

    def test_equal_amount_does_not_exceed(self):
        for text, limit in [("75.00", 75), ("75", 75), ("75.0", 75.0), ("250.00", 250)]:
            self.assertFalse(amount_exceeds(text, limit), (text, limit))

    def test_one_cent_over_and_under(self):
        self.assertTrue(amount_exceeds("75.01", 75))
        self.assertFalse(amount_exceeds("74.99", 75))

    def test_fractional_thresholds(self):
        self.assertTrue(amount_exceeds("49.99", 49.98))
        self.assertFalse(amount_exceeds("49.99", 49.99))
        self.assertTrue(amount_exceeds("0.30", 0.1 + 0.2 - 0.1))     # float threshold 0.20000000000000004

    def test_zero_and_large_amounts(self):
        self.assertFalse(amount_exceeds("0.00", 0))
        self.assertTrue(amount_exceeds("0.01", 0))
        self.assertTrue(amount_exceeds("1000000.00", 999999.99))

    def test_whitespace_and_bad_text(self):
        self.assertTrue(amount_exceeds(" 100.00 ", 75))
        for bad in ["", "$100", "abc", "1,000.00"]:
            with self.assertRaises(InvalidOperation, msg=bad):
                amount_exceeds(bad, 75)

    def test_rules_that_use_it_now_flag_large_expenses(self):
        expense = {"amount_usd": "153.00", "vendor_type": "restaurant"}
        self.assertTrue(VendorTypeAmountLimitRule("r", "restaurant", 75).matches(expense))
        self.assertTrue(ExpenseAmountLimitRule("a", 100).matches(expense))
        self.assertFalse(ExpenseAmountLimitRule("a", 153).matches(expense))

    def test_matches_decimal_comparison_on_random_amounts(self):
        rng = random.Random(1)
        for _ in range(5000):
            amount = f"{rng.randint(0, 5000)}.{rng.randint(0, 99):02d}"
            limit = rng.choice([rng.randint(0, 5000), round(rng.uniform(0, 5000), 2)])
            expected = Decimal(amount) > Decimal(str(limit))
            self.assertEqual(expected, amount_exceeds(amount, limit), (amount, limit))
            self.assertEqual(expected, amount_to_cents(amount) > amount_to_cents(str(limit)))


if __name__ == "__main__":
    unittest.main()
