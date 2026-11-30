# NEW FILE: adversarial tests added for Part 2.
from __future__ import annotations

import copy
import time
import unittest

from expense_engine import evaluate_rules
from expense_rules import (ExpenseAmountLimitRule, ExpenseRule, ExpenseTypeDisallowedRule,
                           VendorTypeAmountLimitRule)
from tests.test_helpers import sample_expenses


def expense(expense_id: str, amount: str, expense_type: str = "meals", vendor_type: str = "restaurant",
            trip_id: str = "t1") -> dict[str, str]:
    return {"expense_id": expense_id, "trip_id": trip_id, "amount_usd": amount,
            "expense_type": expense_type, "vendor_type": vendor_type, "vendor_name": "V"}


BASIC_RULES = [
    VendorTypeAmountLimitRule("restaurant_over_75", "restaurant", 75),
    ExpenseTypeDisallowedRule("no_airfare", "airfare"),
    ExpenseTypeDisallowedRule("no_entertainment", "entertainment"),
    ExpenseAmountLimitRule("over_250", 250),
]


class TestPart2BasicRulesExtra(unittest.TestCase):
    def test_no_rules_or_no_expenses(self):
        empty = {"expense_violations": {}, "trip_violations": {}}
        self.assertEqual(empty, evaluate_rules([], sample_expenses()))
        self.assertEqual(empty, evaluate_rules(BASIC_RULES, []))

    def test_clean_expenses_are_left_out(self):
        result = evaluate_rules(BASIC_RULES, [expense("a", "10.00"), expense("b", "80.00")])
        self.assertEqual({"b": ["restaurant_over_75"]}, result["expense_violations"])

    def test_rule_ids_follow_rule_order(self):
        result = evaluate_rules(list(reversed(BASIC_RULES)), sample_expenses())
        self.assertEqual(["over_250", "no_airfare"], result["expense_violations"]["004"])

    def test_expenses_follow_input_order(self):
        result = evaluate_rules(BASIC_RULES, list(reversed(sample_expenses())))
        self.assertEqual(["007", "004", "003"], list(result["expense_violations"]))

    def test_limits_are_strict(self):
        result = evaluate_rules(BASIC_RULES, [expense("at", "75.00"), expense("over", "75.01"),
                                              expense("big_at", "250.00", vendor_type="hotel"),
                                              expense("big_over", "250.01", vendor_type="hotel")])
        self.assertEqual({"over": ["restaurant_over_75"], "big_over": ["over_250"]}, result["expense_violations"])

    def test_one_expense_can_break_every_rule_that_applies(self):
        result = evaluate_rules(BASIC_RULES, [expense("x", "300.00", "airfare", "restaurant")])
        self.assertEqual({"x": ["restaurant_over_75", "no_airfare", "over_250"]}, result["expense_violations"])

    def test_field_matching_is_exact_and_missing_fields_do_not_match(self):
        bare = {"expense_id": "m", "trip_id": "t", "amount_usd": "100.00"}
        result = evaluate_rules(BASIC_RULES, [expense("c", "100.00", "Airfare", "Restaurant"), bare])
        self.assertEqual({}, result["expense_violations"])

    def test_duplicate_expense_or_rule_ids_raise(self):
        with self.assertRaises(ValueError):
            evaluate_rules(BASIC_RULES, [expense("a", "1.00"), expense("a", "2.00")])
        with self.assertRaises(ValueError):
            evaluate_rules([ExpenseTypeDisallowedRule("r", "x"), ExpenseTypeDisallowedRule("r", "y")], [])

    def test_unknown_rule_scope_raises(self):
        class FleetRule(ExpenseRule):
            scope = "fleet"

        with self.assertRaises(ValueError):
            evaluate_rules([FleetRule("f")], sample_expenses())

    def test_inputs_are_not_changed(self):
        expenses = sample_expenses()
        before = copy.deepcopy(expenses)
        evaluate_rules(BASIC_RULES, expenses)
        self.assertEqual(before, expenses)

    def test_large_batch(self):
        expenses = [expense(str(i), f"{i % 400}.{i % 100:02d}", ["meals", "airfare", "supplies"][i % 3])
                    for i in range(100_000)]
        started = time.perf_counter()
        result = evaluate_rules(BASIC_RULES, expenses)
        self.assertLess(time.perf_counter() - started, 3.0)
        self.assertEqual(sum(1 for e in expenses if e["expense_type"] == "airfare"),
                         sum("no_airfare" in ids for ids in result["expense_violations"].values()))


if __name__ == "__main__":
    unittest.main()
