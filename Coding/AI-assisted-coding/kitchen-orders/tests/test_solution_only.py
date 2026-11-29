# NEW FILE: not in the original. Tests solution-only methods (schedule_brute_force, _lower_bound),
# adversarial inputs, scale and concurrency.
"""Solution-only checks: optimized == brute force, the lower bound is safe, adversarial inputs, scale, threads."""

import os
import sys

# NEW: lets this file run directly (python3 test_x.py); run.sh's PYTHONPATH still takes priority.
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "solution", "src"))
import random
import threading
import time
import unittest

from chefs import ChefId, make_chef, make_default_chefs
from dish import DishStatus
from kitchen import Kitchen
from order import OrderStatus
from recipes import RecipeId
from schedule_cases import get_benchmark_cases
from test_kitchen import assert_valid, make_order


class SolutionOnlyTest(unittest.TestCase):
    def test_optimized_matches_brute_force(self) -> None:
        kitchen = Kitchen(make_default_chefs())
        rng = random.Random(11)
        for _ in range(150):
            order = make_order(*rng.choices(list(RecipeId), k=rng.randint(0, 6)))
            optimized = kitchen.schedule(order)
            brute = kitchen.schedule_brute_force(order)
            assert_valid(self, order, optimized)
            assert_valid(self, order, brute)
            self.assertEqual(optimized.makespan, brute.makespan)
            self.assertGreaterEqual(brute.makespan, kitchen._lower_bound(order.dishes))  # bound is safe

    def test_lower_bound_edge_cases(self) -> None:
        kitchen = Kitchen(make_default_chefs())
        self.assertEqual(kitchen._lower_bound([]), 0)
        self.assertEqual(kitchen._lower_bound(make_order(RecipeId.PASTA).dishes), 90)  # longest single dish
        deep = make_order(RecipeId.BURGER, RecipeId.PASTA, RecipeId.SALAD, RecipeId.SALAD, RecipeId.PASTA,
                          RecipeId.BURGER, RecipeId.SALAD, RecipeId.PASTA, RecipeId.SALAD)
        self.assertEqual(kitchen._lower_bound(deep.dishes), 240)  # 15 s first prep + 5 x 45 s grill

    def test_brute_force_empty_order(self) -> None:
        self.assertEqual(Kitchen(make_default_chefs()).schedule_brute_force(make_order()).makespan, 0)

    def test_scale_twelve_dishes(self) -> None:
        order = make_order(*([RecipeId.BURGER] * 4 + [RecipeId.SALAD] * 4 + [RecipeId.PASTA] * 4))
        start = time.perf_counter()
        schedule = Kitchen(make_default_chefs()).schedule(order)
        elapsed = time.perf_counter() - start
        assert_valid(self, order, schedule)
        self.assertEqual(schedule.makespan, 375)  # = lower bound: 15 s first prep + 8 grills x 45 s
        self.assertLess(elapsed, 5.0, f"took {elapsed:.2f}s")

    def test_concurrent_schedules_are_consistent(self) -> None:
        kitchen = Kitchen(make_default_chefs())
        order = make_order(RecipeId.BURGER, RecipeId.PASTA, RecipeId.SALAD, RecipeId.SALAD, RecipeId.PASTA,
                           RecipeId.BURGER, RecipeId.SALAD, RecipeId.PASTA, RecipeId.SALAD)
        expected = kitchen.schedule(order).entries
        results = []
        threads = [threading.Thread(target=lambda: results.append(kitchen.schedule(order).entries))
                   for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results, [expected] * 8)

    # NEW: scheduling must not mutate the order: same dish list, same order, statuses untouched.
    def test_schedule_leaves_order_unchanged(self) -> None:
        kitchen = Kitchen(make_default_chefs())
        order = make_order(RecipeId.BURGER, RecipeId.SALAD, RecipeId.PASTA, RecipeId.SALAD, RecipeId.BURGER)
        dishes = order.dishes
        before = [(d.id, d.recipe, d.status) for d in dishes]
        kitchen.schedule(order)
        kitchen.schedule_brute_force(order)
        self.assertIs(order.dishes, dishes)
        self.assertEqual([(d.id, d.recipe, d.status) for d in order.dishes], before)
        self.assertTrue(all(d.status == DishStatus.PENDING for d in order.dishes))
        self.assertEqual(order.status, OrderStatus.PENDING)  # schedule() does not call assign()

    # NEW: the best makespan is over all dish orders, so shuffling the input must not change it.
    def test_shuffled_input_gives_same_makespan(self) -> None:
        kitchen = Kitchen(make_default_chefs())
        rng = random.Random(7)
        for case in get_benchmark_cases():
            expected = kitchen.schedule(make_order(*case.recipe_ids)).makespan
            variants = [list(reversed(case.recipe_ids))] + [rng.sample(case.recipe_ids, len(case.recipe_ids))
                                                          for _ in range(3)]
            for recipe_ids in variants:
                order = make_order(*recipe_ids)
                schedule = kitchen.schedule(order)
                assert_valid(self, order, schedule)
                self.assertEqual(schedule.makespan, expected, (case.name, recipe_ids))

    # NEW: the bound and early stop must stay safe in other kitchens: no PREP specialist, and the chef
    # list reversed (changes which chef wins a tie).
    def test_other_kitchens_match_brute_force(self) -> None:
        rng = random.Random(3)
        kitchens = [Kitchen([make_chef(ChefId.BOB), make_chef(ChefId.ALICE)]),
                    Kitchen(list(reversed(make_default_chefs())))]
        for kitchen in kitchens:
            for _ in range(40):
                order = make_order(*rng.choices(list(RecipeId), k=rng.randint(1, 5)))
                optimized = kitchen.schedule(order)
                brute = kitchen.schedule_brute_force(order)
                assert_valid(self, order, optimized)
                self.assertEqual(optimized.makespan, brute.makespan)
                self.assertGreaterEqual(brute.makespan, kitchen._lower_bound(order.dishes))

    # NEW: 100k dishes of one recipe is a single ordering, so it must be fast and must not hit
    # Python's recursion limit (the search used to recurse once per dish and crashed at 1,000 dishes).
    def test_scale_100k_dishes_one_recipe(self) -> None:
        n = 100_000
        order = make_order(*([RecipeId.BURGER] * n))
        kitchen = Kitchen(make_default_chefs())
        start = time.perf_counter()
        schedule = kitchen.schedule(order)
        elapsed = time.perf_counter() - start
        self.assertEqual(len(schedule.entries), 2 * n)
        self.assertEqual(schedule.makespan, 15 + 45 * n)  # 15 s first prep + every grill back to back
        self.assertEqual(schedule.makespan, kitchen._lower_bound(order.dishes))
        self.assertLess(elapsed, 10.0, f"took {elapsed:.2f}s")


if __name__ == "__main__":
    unittest.main()
