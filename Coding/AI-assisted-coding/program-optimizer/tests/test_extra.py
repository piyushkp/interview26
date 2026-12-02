# NEW FILE: edge cases, equivalence cross-checks and scale tests beyond the given tests.py.
import ast
import random
import time
import unittest
from fractions import Fraction

from compiler import evaluate_operations_cost, optimize_instructions, parse_program

_OPS = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b}


def _value(node, env):
    if isinstance(node, ast.Name):
        return env[node.id]
    if isinstance(node, ast.Constant):
        return Fraction(str(node.value))
    if isinstance(node, ast.UnaryOp):
        return -_value(node.operand, env)
    return _OPS[type(node.op)](_value(node.left, env), _value(node.right, env))


def run_program(lines, inputs):
    """Exact (Fraction) interpreter, independent of compiler.py, used as the equivalence oracle."""
    env = dict(inputs)
    for line in lines:
        target, expr = line.split("=", 1)
        env[target.strip()] = _value(ast.parse(expr.strip(), mode="eval").body, env)
    return env["result"]


def random_inputs(rng):
    return {f"var{i}": Fraction(rng.randint(1, 20), rng.randint(1, 5)) for i in range(1, 6)}


class TestCostModel(unittest.TestCase):
    def test_each_operator_has_its_own_weight(self):
        # 1 (line) + 1 (-) + 4 (*) + 6 (/) + 1 (+)
        self.assertEqual(evaluate_operations_cost(["result = var1 - var2 * var3 / var4 + var5"]), (13, 0))

    def test_reassigned_temporary_counts_once_in_memory(self):
        self.assertEqual(evaluate_operations_cost(parse_program("data/program_3.txt")), (18, 3))

    def test_negative_literal_is_free_but_negating_a_variable_is_a_subtraction(self):
        self.assertEqual(evaluate_operations_cost(["result = -5"]), (1, 0))
        self.assertEqual(evaluate_operations_cost(["result = -var1"]), (2, 0))

    def test_empty_and_malformed_input(self):
        self.assertEqual(evaluate_operations_cost([]), (0, 0))
        with self.assertRaises(ValueError):
            optimize_instructions([])
        with self.assertRaises(ValueError):
            evaluate_operations_cost(["res1 var1 + var2"])
        with self.assertRaises(ValueError):
            evaluate_operations_cost(["result = var1 ** 2"])


class TestOptimizer(unittest.TestCase):
    def test_small_coefficient_becomes_additions_only_when_cheaper(self):
        self.assertEqual(optimize_instructions(["result = var1 * 3"]), ["result = var1 + var1 + var1"])
        self.assertEqual(optimize_instructions(["result = var1 * 5"]), ["result = var1 * 5"])  # tie keeps *

    def test_like_terms_cancel(self):
        self.assertEqual(optimize_instructions(["res1 = var1 + var2", "result = res1 - var1"]), ["result = var2"])

    def test_common_factor_is_not_distributed(self):
        optimized = optimize_instructions(["res1 = var1 + var2", "result = res1 * 5"])
        self.assertEqual(optimized, ["result = (var1 + var2) * 5"])
        self.assertEqual(evaluate_operations_cost(optimized), (6, 0))

    def test_division_by_zero_is_kept_not_folded(self):
        program = ["res1 = 5 - 5", "result = var1 / res1"]
        optimized = optimize_instructions(program)
        self.assertEqual(optimized, ["result = var1 / 0"])
        with self.assertRaises(ZeroDivisionError):
            run_program(optimized, {"var1": Fraction(1)})

    def test_division_is_a_folding_barrier_unless_both_sides_are_numbers(self):
        self.assertEqual(optimize_instructions(["result = 30 / 4"]), ["result = 7.5"])
        optimized = optimize_instructions(["res1 = var1 * 30", "result = 100 * res1 / 10"])
        self.assertEqual(optimized, ["result = (var1 / 10) * 3000"])  # not var1 * 300, as test_5_opt requires
        self.assertEqual(evaluate_operations_cost(optimized), (11, 0))

    def test_input_list_is_not_modified(self):
        program = parse_program("data/program_5.txt")
        snapshot = list(program)
        optimize_instructions(program)
        self.assertEqual(program, snapshot)

    def test_data_programs_keep_their_value(self):
        rng = random.Random(7)
        for i in range(1, 8):
            program = parse_program(f"data/program_{i}.txt")
            optimized = optimize_instructions(program)
            self.assertLessEqual(evaluate_operations_cost(optimized)[0], evaluate_operations_cost(program)[0])
            for _ in range(20):
                inputs = random_inputs(rng)
                self.assertEqual(run_program(optimized, inputs), run_program(program, inputs), f"program_{i}")

    def test_random_programs_match_original(self):
        rng = random.Random(42)
        checked = 0
        for _ in range(400):
            program = []
            for _ in range(rng.randint(1, 6)):
                target = rng.choice(["res1", "res2", "res3", "result"])
                terms = [rng.choice(["var1", "var2", "var3", "res1", "res2", str(rng.randint(0, 9))])
                         for _ in range(rng.randint(1, 4))]
                expr = terms[0]
                for term in terms[1:]:
                    expr += f" {rng.choice('+-*/')} {term}"
                program.append(f"{target} = {rng.choice([expr, f'({expr}) * 2', f'3 - ({expr})'])}")
            program.append(f"result = {rng.choice(['result', 'res1', 'res2'])} + var1")
            optimized = optimize_instructions(program)
            self.assertEqual(evaluate_operations_cost(optimized)[1], 0)
            inputs = {"var1": Fraction(3), "var2": Fraction(7, 2), "var3": Fraction(-5),
                      "res1": Fraction(11), "res2": Fraction(13), "result": Fraction(17)}
            try:
                expected = run_program(program, inputs)
            except ZeroDivisionError:
                continue  # original fails; x * 0 may legally fold the failure away
            checked += 1
            self.assertEqual(run_program(optimized, inputs), expected, program)
        self.assertGreater(checked, 300)

    def test_reused_temporary_does_not_blow_up(self):
        # Each line doubles the value; pasting the temp's text at every use would print 2**60 copies of var1.
        program = ["res0 = var1"] + [f"res{i} = res{i - 1} + res{i - 1}" for i in range(1, 61)] + ["result = res60"]
        self.assertEqual(optimize_instructions(program), [f"result = var1 * {2 ** 60}"])

    def test_reused_expensive_temp_trades_operations_for_memory(self):
        # Inlining always wins on memory, even when re-computing a costly reused temp adds operations.
        program = ["res1 = var1 * var2 / var3", "result = res1 * var4 + res1 * var5"]
        self.assertEqual(evaluate_operations_cost(program), (21, 1))
        self.assertEqual(evaluate_operations_cost(optimize_instructions(program)), (30, 0))

    def test_reused_cheap_temp_has_no_trade_off(self):
        # A cheap reused temp inlines and merges, so memory drops with no extra operations.
        program = ["res1 = var1 + var2", "result = res1 + res1"]
        self.assertEqual(evaluate_operations_cost(program), (4, 1))
        self.assertEqual(evaluate_operations_cost(optimize_instructions(program)), (4, 0))

    def test_scale_100k_lines(self):
        program = [f"t{i % 50} = t{(i - 1) % 50} + var{i % 20 + 1} * {i % 7 + 1}" for i in range(100_000)]
        program.append("result = t49 - t48")
        start = time.perf_counter()
        optimized = optimize_instructions(program)
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 5.0)
        self.assertEqual(evaluate_operations_cost(optimized)[1], 0)
        inputs = {**{f"var{i}": Fraction(i) for i in range(1, 21)}, **{f"t{i}": Fraction(0) for i in range(50)}}
        self.assertEqual(run_program(optimized, inputs), run_program(program, inputs))


if __name__ == "__main__":
    unittest.main()
