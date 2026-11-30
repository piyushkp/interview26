# NEW FILE: adversarial tests added for Part 3.
from __future__ import annotations

import random
import unittest

from compiler_optimizer import analyze, eliminate_dead_code, extract_time_and_mem_cost, parse_program
from optimizer_utils import load_instruction_case
from tests.test_helpers import case_path

COSTS = {"+": 1, "-": 2, "*": 5, "/": 7}


def targets(lines: list[str]) -> list[str]:
    return [target for target, _ in eliminate_dead_code(parse_program(lines))]


def reference_live_lines(lines: list[str]) -> list[str]:
    # O(N^2) reference: keep deleting lines (other than res) that no remaining line reads, until none change.
    rows = [(line.split("=")[0].strip(), set(line.split("=")[1].split())) for line in lines]
    changed = True
    while changed:
        changed = False
        for i, (target, _) in enumerate(rows):
            if target != "res" and not any(target in reads for _, reads in rows):
                del rows[i]
                changed = True
                break
    return [target for target, _ in rows]


def random_program(rng: random.Random) -> list[str]:
    names: list[str] = []
    lines = []
    for i in range(rng.randint(1, 10)):
        pool = names + ["var1", "var2", "3"]
        parts = [rng.choice(pool)]
        for _ in range(rng.randint(0, 2)):
            parts += [rng.choice("+-*/"), rng.choice(pool)]
        lines.append(f"t{i} = {' '.join(parts)}")
        names.append(f"t{i}")
    pos = rng.randint(0, len(lines))
    reads = rng.sample(names[:pos], rng.randint(1, pos)) if pos else ["var1"]
    lines.insert(pos, f"res = {' + '.join(reads)}")
    return lines


class TestPart3DeadCodeExtra(unittest.TestCase):
    def test_dead_chain_is_removed_and_live_lines_keep_their_order(self):
        _, _, lines = load_instruction_case(case_path("instruction4.txt"))
        self.assertEqual(["keep", "res"], targets(lines))

    def test_nothing_is_removed_when_everything_feeds_res(self):
        _, _, lines = load_instruction_case(case_path("instruction5.txt"))
        self.assertEqual(["a", "b", "c", "d", "res"], targets(lines))

    def test_dead_line_after_res_is_removed(self):
        self.assertEqual(["a", "res"], targets(["a = var1 + 1", "res = a * 2", "late = res + 1"]))

    def test_value_used_only_by_dead_code_is_dead_too(self):
        lines = ["a = var1 + 1", "b = a * 2", "c = b - 1", "res = var2 + 3"]
        self.assertEqual(["res"], targets(lines))

    def test_shared_value_survives_when_one_reader_is_dead(self):
        lines = ["a = var1 + 1", "dead = a * 9", "res = a + 2"]
        self.assertEqual(["a", "res"], targets(lines))

    def test_dead_code_lowers_peak_memory(self):
        lines = ["a = var1 + 1", "d1 = var2 * 2", "d2 = var3 * 3", "d3 = d1 + d2", "res = a + 1"]
        program = parse_program(lines)
        self.assertEqual(((13, 3), (2, 1)),
                         (analyze(program, COSTS), analyze(eliminate_dead_code(program), COSTS)))

    def test_res_that_reads_only_inputs_or_literals(self):
        self.assertEqual(["res"], targets(["a = var1 * 2", "res = 4"]))

    def test_missing_res_raises(self):
        with self.assertRaises(ValueError):
            eliminate_dead_code(parse_program(["a = var1 + 1"]))

    def test_matches_fixed_point_reference_on_random_programs(self):
        rng = random.Random(9)
        for _ in range(500):
            lines = random_program(rng)
            self.assertEqual(reference_live_lines(lines), targets(lines), lines)

    def test_dead_code_never_increases_time_or_memory(self):
        rng = random.Random(10)
        for _ in range(300):
            program = parse_program(random_program(rng))
            before, after = analyze(program, COSTS), analyze(eliminate_dead_code(program), COSTS)
            self.assertLessEqual(after[0], before[0])
            self.assertLessEqual(after[1], before[1])

    def test_long_chain_runs_fast_and_keeps_everything(self):
        n = 50000
        lines = [f"t{i} = t{i - 1} + 1" if i else "t0 = var1 + 1" for i in range(n)] + [f"res = t{n - 1}"]
        self.assertEqual(n + 1, len(eliminate_dead_code(parse_program(lines))))

    def test_given_cases_1_to_5_are_unchanged_or_improved(self):
        for n, totals in {1: (4, 2), 2: (18, 2), 3: (16, 1), 4: (3, 1), 5: (20, 1)}.items():
            self.assertEqual(totals, extract_time_and_mem_cost(case_path(f"instruction{n}.txt")), f"case {n}")


if __name__ == "__main__":
    unittest.main()
