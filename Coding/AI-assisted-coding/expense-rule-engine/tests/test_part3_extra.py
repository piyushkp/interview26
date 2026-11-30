# NEW FILE: adversarial tests added for Part 3.
from __future__ import annotations

import random
import time
import unittest
from decimal import Decimal

from expense_engine import evaluate_rules
from expense_rules import ExpenseAmountLimitRule, TripCategoryLimitRule, TripTotalLimitRule
from tests.test_helpers import sample_expenses
from tests.test_part2_extra import expense

TRIP_RULES = [TripTotalLimitRule("trip_over_2000", 2000), TripCategoryLimitRule("meals_over_200", "meals", 200)]


def trips(result: dict) -> dict:
    return result["trip_violations"]


class TestPart3TripRulesExtra(unittest.TestCase):
    def test_trip_limits_are_strict(self):
        at = [expense("a", "1000.00", trip_id="at"), expense("b", "1000.00", "supplies", trip_id="at")]
        over = [expense("c", "1000.00", "supplies", trip_id="over"), expense("d", "1000.01", "supplies",
                                                                            trip_id="over")]
        self.assertEqual({"at": ["meals_over_200"], "over": ["trip_over_2000"]},
                         trips(evaluate_rules(TRIP_RULES, at + over)))

    def test_category_limit_only_counts_its_category(self):
        rows = [expense("m1", "150.00", trip_id="t"), expense("s1", "500.00", "supplies", trip_id="t"),
                expense("m2", "50.00", trip_id="t")]
        self.assertEqual({}, trips(evaluate_rules(TRIP_RULES, rows)))       # meals = 200.00 exactly
        rows.append(expense("m3", "0.01", trip_id="t"))
        self.assertEqual({"t": ["meals_over_200"]}, trips(evaluate_rules(TRIP_RULES, rows)))

    def test_many_small_amounts_add_up_exactly(self):
        rows = [expense(str(i), "0.10", trip_id="t") for i in range(2000)]   # 2000 x 0.10 = 200.00
        self.assertEqual({}, trips(evaluate_rules(TRIP_RULES, rows)))
        rows.append(expense("x", "0.01", trip_id="t"))
        self.assertEqual({"t": ["meals_over_200"]}, trips(evaluate_rules(TRIP_RULES, rows)))

    def test_trip_ids_and_expense_ids_can_be_the_same(self):
        rows = [expense("001", "300.00", trip_id="001"), expense("002", "1800.00", "supplies", trip_id="001")]
        result = evaluate_rules([ExpenseAmountLimitRule("over_250", 250), *TRIP_RULES], rows)
        self.assertEqual({"001": ["over_250"], "002": ["over_250"]}, result["expense_violations"])
        self.assertEqual({"001": ["trip_over_2000", "meals_over_200"]}, result["trip_violations"])

    def test_interleaved_trips_are_grouped(self):
        rows = [expense("1", "150.00", trip_id="a"), expense("2", "10.00", trip_id="b"),
                expense("3", "60.00", trip_id="a")]
        self.assertEqual({"a": ["meals_over_200"]}, trips(evaluate_rules(TRIP_RULES, rows)))

    def test_trip_order_and_rule_order(self):
        rows = [expense("1", "2500.00", trip_id="z"), expense("2", "2500.00", trip_id="a")]
        result = evaluate_rules(list(reversed(TRIP_RULES)), rows)
        self.assertEqual(["z", "a"], list(trips(result)))
        self.assertEqual(["meals_over_200", "trip_over_2000"], trips(result)["z"])

    def test_only_trip_rules_or_only_expense_rules(self):
        self.assertEqual({}, evaluate_rules(TRIP_RULES, sample_expenses())["expense_violations"])
        self.assertEqual({}, evaluate_rules([ExpenseAmountLimitRule("x", 250)], sample_expenses())["trip_violations"])

    def test_expense_without_trip_id_raises_when_trip_rules_run(self):
        with self.assertRaises(KeyError):
            evaluate_rules(TRIP_RULES, [{"expense_id": "1", "amount_usd": "1.00", "expense_type": "meals"}])

    def test_matches_a_decimal_reference_on_random_trips(self):
        rng = random.Random(5)
        for _ in range(300):
            rows = [expense(str(i), f"{rng.randint(0, 900)}.{rng.randint(0, 99):02d}",
                            rng.choice(["meals", "supplies", "airfare"]), trip_id=f"t{rng.randint(0, 4)}")
                    for i in range(rng.randint(0, 20))]
            expected: dict[str, list[str]] = {}
            for trip_id in dict.fromkeys(row["trip_id"] for row in rows):
                mine = [row for row in rows if row["trip_id"] == trip_id]
                total = sum(Decimal(row["amount_usd"]) for row in mine)
                meals = sum(Decimal(row["amount_usd"]) for row in mine if row["expense_type"] == "meals")
                hits = [rid for rid, over in [("trip_over_2000", total > 2000), ("meals_over_200", meals > 200)]
                        if over]
                if hits:
                    expected[trip_id] = hits
            self.assertEqual(expected, trips(evaluate_rules(TRIP_RULES, rows)))

    def test_large_batch(self):
        rows = [expense(str(i), "12.34", ["meals", "supplies"][i % 2], trip_id=f"t{i % 1000}")
                for i in range(100_000)]
        started = time.perf_counter()
        result = evaluate_rules(TRIP_RULES, rows)
        self.assertLess(time.perf_counter() - started, 3.0)
        # i % 1000 and i % 2 share parity: even trips are all meals (1234 > 200), odd trips all supplies
        # (1234 < 2000). So exactly the 500 even trips break a rule.
        self.assertEqual(500, len(trips(result)))
        self.assertTrue(all(int(t[1:]) % 2 == 0 and ids == ["meals_over_200"] for t, ids in trips(result).items()))


if __name__ == "__main__":
    unittest.main()
