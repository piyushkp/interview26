# NEW FILE: adversarial tests added for Part 4.
from __future__ import annotations

import copy
import random
import unittest

from compiler_optimizer import analyze, eliminate_dead_code, fold_constants, parse_program
from optimizer_utils import load_instruction_case
from tests.test_helpers import case_path

COSTS = {"+": 1, "-": 2, "*": 5, "/": 7}


def optimize(lines: list[str]):
    return eliminate_dead_code(fold_constants(parse_program(lines)))


def totals(lines: list[str]) -> tuple[int, int]:
    return analyze(optimize(lines), COSTS)


def evaluate(tree, env):
    if isinstance(tree, int):
        return tree
    if isinstance(tree, str):
        return env[tree]
    op, left, right = tree
    a, b = evaluate(left, env), evaluate(right, env)
    return {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a // b}[op]()


def run(program, inputs):
    env = dict(inputs)
    for target, tree in program:
        env[target] = evaluate(tree, env)
    return env["res"]


def random_program(rng: random.Random) -> list[str]:
    names: list[str] = []
    lines = []
    for i in range(rng.randint(1, 7)):
        pool = names + ["var1", "var2", "0", "1", "2", "3", "7"]
        text = rng.choice(pool)
        for _ in range(rng.randint(0, 3)):
            text += f" {rng.choice('+-*/')} {rng.choice(pool)}"
            if rng.random() < 0.2:
                text = f"({text})"
        lines.append(f"t{i} = {text}")
        names.append(f"t{i}")
    lines.append(f"res = {' + '.join(rng.sample(names, rng.randint(1, len(names))))}")
    return lines


def foldable_nodes(tree) -> list:
    found, stack = [], [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, tuple):
            op, a, b = node
            ints = type(a) is int and type(b) is int
            if (ints and not (op == "/" and b == 0)) or (op == "+" and 0 in (a, b)) or (op == "-" and b == 0) \
                    or (op == "*" and (0 in (a, b) or 1 in (a, b))) or (op == "/" and b == 1):
                found.append(node)
            stack += [a, b]
    return found


class TestPart4ConstantFoldingExtra(unittest.TestCase):
    def test_given_cases_fold_to_the_expected_programs(self):
        _, _, six = load_instruction_case(case_path("instruction6.txt"))
        _, _, seven = load_instruction_case(case_path("instruction7.txt"))
        self.assertEqual([("tmp2", ("*", 10, "var1")), ("res", "tmp2")], optimize(six))
        self.assertEqual([("res1", ("*", 10, "var2")), ("res2", ("-", ("*", "var3", 100), "var4")),
                          ("res", ("+", "res2", "res1"))], optimize(seven))

    def test_each_listed_simplification(self):
        for rhs in ["var1 + 0", "0 + var1", "var1 - 0", "var1 * 1", "1 * var1", "var1 / 1"]:
            self.assertEqual([("res", "var1")], optimize([f"res = {rhs}"]), rhs)
        for rhs in ["var1 * 0", "0 * var1"]:
            self.assertEqual([("res", 0)], optimize([f"res = {rhs}"]), rhs)

    def test_precedence_decides_what_can_fold(self):
        self.assertEqual([("res", ("+", 2, ("*", 3, "var1")))], optimize(["res = 2 + 3 * var1"]))
        self.assertEqual([("res", ("+", 6, "var1"))], optimize(["res = 2 * 3 + var1"]))
        self.assertEqual([("res", ("*", 5, "var1"))], optimize(["res = (2 + 3) * var1"]))

    def test_integer_division_floors(self):
        self.assertEqual([("res", 3)], optimize(["res = 7 / 2"]))
        self.assertEqual([("res", -4)], optimize(["a = 3 - 10", "res = a / 2"]))

    def test_division_by_literal_zero_is_left_for_runtime(self):
        self.assertEqual((7, 1), totals(["res = 4 / 0"]))
        self.assertEqual((7, 1), totals(["z = 3 - 3", "res = var1 / z"]))

    def test_copies_propagate_through_a_chain(self):
        lines = ["a = var1 * 2", "b = a", "c = b * 1", "d = c + 0", "res = d"]
        self.assertEqual([("a", ("*", "var1", 2)), ("res", "a")], optimize(lines))
        self.assertEqual((5, 1), totals(lines))

    def test_times_zero_removes_a_whole_subtree(self):
        self.assertEqual((0, 1), totals(["res = (var1 + var2 * var3) * 0"]))

    def test_fully_constant_program(self):
        self.assertEqual([("res", 0)], optimize(["a = 2 + 3", "b = a * 4", "res = b - 20"]))

    def test_rules_outside_the_list_are_not_applied(self):
        self.assertEqual((7, 1), totals(["res = 0 / var1"]))                # var1 could be 0
        self.assertEqual((2, 1), totals(["res = var1 - var1"]))
        self.assertEqual((2, 1), totals(["res = var1 + 2 + 3"]))            # (var1 + 2) + 3: no reordering

    def test_same_result_as_the_original_on_random_programs(self):
        rng = random.Random(21)
        checked = 0
        for _ in range(600):
            lines = random_program(rng)
            for _ in range(3):
                inputs = {"var1": rng.randint(-9, 9), "var2": rng.randint(-9, 9)}
                try:
                    expected = run(parse_program(lines), inputs)
                except ZeroDivisionError:
                    continue
                self.assertEqual(expected, run(optimize(lines), inputs), (lines, inputs))
                checked += 1
        self.assertGreater(checked, 1000)

    def test_nothing_foldable_is_left_and_never_worse_than_dead_code_only(self):
        rng = random.Random(22)
        for _ in range(400):
            lines = random_program(rng)
            optimized = optimize(lines)
            for target, tree in optimized:
                self.assertEqual([], foldable_nodes(tree), (lines, target))
            before = analyze(eliminate_dead_code(parse_program(lines)), COSTS)
            after = analyze(optimized, COSTS)
            self.assertLessEqual(after[0], before[0], lines)
            self.assertLessEqual(after[1], before[1], lines)

    def test_long_lines_fold_without_recursion_errors(self):
        self.assertEqual([("res", 5000)], optimize(["res = " + " + ".join(["1"] * 5000)]))
        self.assertEqual([("res", "var1")], optimize(["res = var1" + " * 1" * 5000]))

    def test_input_program_is_not_changed(self):
        program = parse_program(["a = 2 + 3", "res = a * var1"])
        before = copy.deepcopy(program)
        eliminate_dead_code(fold_constants(program))
        self.assertEqual(before, program)


if __name__ == "__main__":
    unittest.main()
