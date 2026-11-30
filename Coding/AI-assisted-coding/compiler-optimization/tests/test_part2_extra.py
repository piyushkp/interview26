# NEW FILE: adversarial tests added for Part 2.
from __future__ import annotations

import os
import random
import tempfile
import unittest

from compiler_optimizer import analyze, extract_time_and_mem_cost, parse_expression, parse_program
from optimizer_utils import load_instruction_case
from tests.test_helpers import case_path

COSTS = {"+": 1, "-": 2, "*": 5, "/": 7}


def evaluate(tree, env):
    if isinstance(tree, int):
        return tree
    if isinstance(tree, str):
        return env[tree]
    op, left, right = tree
    a, b = evaluate(left, env), evaluate(right, env)
    return {"+": a + b, "-": a - b, "*": a * b}[op]


def reference_peak(lines: list[str]) -> int:
    # O(N^2) reference: after line i, hold its target plus every earlier computed value read after line i.
    targets = [line.split("=")[0].strip() for line in lines]
    rhs_words = [set(line.split("=")[1].replace("(", " ").replace(")", " ").split()) for line in lines]
    peak = 0
    for i, target in enumerate(targets):
        held = {target}
        for j in range(i):
            name = targets[j]
            if name == "res" or any(name in rhs_words[k] for k in range(i + 1, len(lines))):
                held.add(name)
        peak = max(peak, len(held))
    return peak


def random_program(rng: random.Random) -> list[str]:
    names: list[str] = []
    lines = []
    for i in range(rng.randint(1, 8)):
        pool = names + ["var1", "var2", "var3", "4", "7"]
        parts = [rng.choice(pool)]
        for _ in range(rng.randint(0, 3)):
            parts += [rng.choice("+-*/"), rng.choice(pool)]
        target = f"t{i}"
        lines.append(f"{target} = {' '.join(parts)}")
        names.append(target)
    lines.append(f"res = {rng.choice(names)} + var1")
    return lines


class TestPart2BasicAnalyzerExtra(unittest.TestCase):
    def test_unoptimized_totals_for_cases_4_to_7(self):
        expected = {4: (24, 2), 5: (20, 1), 6: (20, 2), 7: (81, 3)}
        for n, totals in expected.items():
            costs, _, lines = load_instruction_case(case_path(f"instruction{n}.txt"))
            self.assertEqual(totals, analyze(parse_program(lines), costs), f"case {n}")

    def test_precedence_and_left_to_right(self):
        self.assertEqual(("+", "a", ("*", "b", "c")), parse_expression("a + b * c"))
        self.assertEqual(("-", ("-", "a", "b"), "c"), parse_expression("a - b - c"))
        self.assertEqual(("*", ("/", "a", "b"), "c"), parse_expression("a / b * c"))
        self.assertEqual(("*", ("+", "a", "b"), "c"), parse_expression("(a + b) * c"))
        self.assertEqual(("+", "x1", ("*", 10, "y")), parse_expression("x1+10*y"))

    def test_tree_evaluates_like_python_on_random_expressions(self):
        rng = random.Random(1)
        env = {"a": 3, "b": -4, "c": 7}
        for _ in range(300):
            text = rng.choice("abc")
            for _ in range(rng.randint(1, 5)):
                text += f" {rng.choice('+-*')} {rng.choice(['a', 'b', 'c', str(rng.randint(0, 9))])}"
                if rng.random() < 0.2:
                    text = f"({text})"
            self.assertEqual(eval(text, {}, dict(env)), evaluate(parse_expression(text), env), text)

    def test_cost_is_operator_count_times_its_price(self):
        rng = random.Random(2)
        for _ in range(200):
            lines = random_program(rng)
            body = " ".join(line.split("=")[1] for line in lines)
            expected = sum(body.count(op) * price for op, price in COSTS.items())
            self.assertEqual(expected, analyze(parse_program(lines), COSTS)[0], lines)

    def test_peak_matches_quadratic_reference_on_random_programs(self):
        rng = random.Random(3)
        for _ in range(300):
            lines = random_program(rng)
            self.assertEqual(reference_peak(lines), analyze(parse_program(lines), COSTS)[1], lines)

    def test_inputs_and_literals_never_count(self):
        self.assertEqual((3, 1), analyze(parse_program(["res = var1 + var2 + var3 + 9"]), COSTS))

    def test_copy_costs_nothing_and_reuses_the_slot(self):
        self.assertEqual((5, 1), analyze(parse_program(["a = var1 * var2", "b = a", "res = b"]), COSTS))

    def test_value_read_twice_in_one_line_is_freed_once(self):
        self.assertEqual((6, 1), analyze(parse_program(["a = var1 + var2", "res = a * a"]), COSTS))

    def test_unused_value_takes_memory_only_on_its_own_line(self):
        lines = ["a = var1 + var2", "dead = var3 * var4", "b = a + 1", "c = b + 1", "res = c + a"]
        self.assertEqual((9, 2), analyze(parse_program(lines), COSTS))

    def test_value_kept_for_a_late_use_raises_the_peak(self):
        lines = ["a = var1 + 1", "b = var2 + 1", "c = var3 + 1", "res = a + b + c"]
        self.assertEqual(3, analyze(parse_program(lines), COSTS)[1])

    def test_uses_the_costs_in_the_file(self):
        def run(costs: str) -> tuple[int, int]:
            handle = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
            handle.write(costs + "\nres = var1 * var2 + var3\n")
            handle.close()
            try:
                return extract_time_and_mem_cost(handle.name)
            finally:
                os.remove(handle.name)
        self.assertEqual(((6, 1), (103, 1)),
                         (run("# COST * 5\n# COST + 1"), run("# COST * 100\n# COST + 3")))

    def test_long_single_line_does_not_hit_the_recursion_limit(self):
        line = "res = " + " + ".join(["var1"] * 5000)
        self.assertEqual((4999, 1), analyze(parse_program([line]), COSTS))

    def test_malformed_lines_raise(self):
        for bad in ["res = var1 +", "res var1", "res = (var1 + var2", "res = var1 var2", "1x = var1",
                    "res = var1 % var2", "res = "]:
            with self.assertRaises(ValueError, msg=bad):
                parse_program([bad])


if __name__ == "__main__":
    unittest.main()
