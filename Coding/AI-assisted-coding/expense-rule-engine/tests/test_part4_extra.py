# NEW FILE: adversarial tests added for Part 4.
from __future__ import annotations

import itertools
import random
import time
import unittest

from expense_engine import evaluate_rules
from expense_rules import (AmountGreaterThanPredicate, AndPredicate, ExpenseTypeDisallowedRule,
                           FieldEqualsPredicate, NotPredicate, OrPredicate, Predicate, PredicateExpenseRule,
                           TripTotalLimitRule)
from tests.test_part2_extra import expense


class Const(Predicate):
    def __init__(self, value: bool, cost: int = 1) -> None:
        self.value, self.cost, self.calls = value, cost, 0

    def test(self, expense):
        self.calls += 1
        return self.value


class Explodes(Predicate):
    cost = 1000                                          # e.g. a database lookup

    def test(self, expense):
        raise AssertionError("slow predicate should have been skipped")


class TestPart4CompositeRulesExtra(unittest.TestCase):
    def test_truth_tables(self):
        for a, b in itertools.product([True, False], repeat=2):
            self.assertEqual(a and b, AndPredicate(Const(a), Const(b)).test({}))
            self.assertEqual(a or b, OrPredicate(Const(a), Const(b)).test({}))
        self.assertTrue(NotPredicate(Const(False)).test({}))
        self.assertTrue(NotPredicate(NotPredicate(Const(True))).test({}))

    def test_single_child_and_empty_combinations(self):
        self.assertTrue(AndPredicate(Const(True)).test({}))
        self.assertFalse(OrPredicate(Const(False)).test({}))
        for combinator in (AndPredicate, OrPredicate):
            with self.assertRaises(ValueError):
                combinator()

    def test_slow_predicate_is_skipped_when_a_cheap_one_decides(self):
        cheap_false, cheap_true = Const(False), Const(True)
        self.assertFalse(AndPredicate(Explodes(), cheap_false).test({}))   # written slow-first, run cheap-first
        self.assertTrue(OrPredicate(Explodes(), cheap_true).test({}))
        self.assertEqual((1, 1), (cheap_false.calls, cheap_true.calls))

    def test_slow_predicate_still_runs_when_needed(self):
        slow = Const(True, cost=1000)
        self.assertTrue(AndPredicate(slow, Const(True)).test({}))
        self.assertEqual(1, slow.calls)

    def test_amount_predicate_is_strict_and_missing_fields_do_not_match(self):
        self.assertFalse(AmountGreaterThanPredicate(50).test({"amount_usd": "50.00"}))
        self.assertTrue(AmountGreaterThanPredicate(50).test({"amount_usd": "50.01"}))
        self.assertFalse(FieldEqualsPredicate("vendor_name", "Staples").test({}))
        self.assertTrue(NotPredicate(FieldEqualsPredicate("vendor_name", "Staples")).test({}))

    def test_composite_rules_mix_with_simple_and_trip_rules(self):
        rows = [expense("1", "60.00"), expense("2", "1990.00", "airfare", "transportation")]
        rules = [PredicateExpenseRule("meal_over_50", AndPredicate(FieldEqualsPredicate("expense_type", "meals"),
                                                                   AmountGreaterThanPredicate(50))),
                 ExpenseTypeDisallowedRule("no_airfare", "airfare"),
                 TripTotalLimitRule("trip_over_2000", 2000)]
        result = evaluate_rules(rules, rows)
        self.assertEqual({"1": ["meal_over_50"], "2": ["no_airfare"]}, result["expense_violations"])
        self.assertEqual({"t1": ["trip_over_2000"]}, result["trip_violations"])

    def test_reordering_never_changes_the_answer_on_random_trees(self):
        rng = random.Random(7)
        leaves = [("expense_type", "meals"), ("vendor_type", "restaurant"), ("vendor_name", "Staples")]

        def build(depth):
            if depth == 0 or rng.random() < 0.3:
                if rng.random() < 0.5:
                    field, value = rng.choice(leaves)
                    return FieldEqualsPredicate(field, value), lambda e: e.get(field) == value
                limit = rng.randint(0, 300)
                return AmountGreaterThanPredicate(limit), lambda e: float(e["amount_usd"]) > limit
            kind = rng.choice(["and", "or", "not"])
            if kind == "not":
                child, ref = build(depth - 1)
                return NotPredicate(child), lambda e: not ref(e)
            parts = [build(depth - 1) for _ in range(rng.randint(1, 4))]
            node = (AndPredicate if kind == "and" else OrPredicate)(*[p for p, _ in parts])
            refs = [r for _, r in parts]
            return node, (lambda e: all(r(e) for r in refs)) if kind == "and" else (lambda e: any(r(e) for r in refs))

        for _ in range(500):
            tree, reference = build(4)
            for _ in range(10):
                row = {"amount_usd": f"{rng.randint(0, 300)}.{rng.choice(['00', '50'])}",
                       "expense_type": rng.choice(["meals", "supplies"]),
                       "vendor_type": rng.choice(["restaurant", "retailer"]),
                       "vendor_name": rng.choice(["Staples", "OfficeMax"])}
                self.assertEqual(reference(row), tree.test(row))

    def test_many_composite_rules_on_many_expenses(self):
        rules = [PredicateExpenseRule(f"r{i}", AndPredicate(FieldEqualsPredicate("expense_type", "meals"),
                                                            AmountGreaterThanPredicate(i * 10)))
                 for i in range(20)]
        rows = [expense(str(i), f"{i % 250}.00", ["meals", "supplies"][i % 2]) for i in range(50_000)]
        started = time.perf_counter()
        result = evaluate_rules(rules, rows)
        self.assertLess(time.perf_counter() - started, 5.0)
        self.assertNotIn("1", result["expense_violations"])          # supplies: amount never parsed


if __name__ == "__main__":
    unittest.main()
