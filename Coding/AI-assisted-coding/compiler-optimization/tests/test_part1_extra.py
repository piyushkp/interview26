# NEW FILE: adversarial tests added for Part 1.
from __future__ import annotations

import os
import tempfile
import unittest

from optimizer_utils import DEFAULT_COSTS, load_instruction_case
from tests.test_helpers import case_path


def write_case(text: str) -> str:
    handle = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
    handle.write(text)
    handle.close()
    return handle.name


class TestPart1CaseLoadingExtra(unittest.TestCase):
    def setUp(self):
        self.paths: list[str] = []

    def tearDown(self):
        for path in self.paths:
            os.remove(path)

    def load(self, text: str):
        self.paths.append(write_case(text))
        return load_instruction_case(self.paths[-1])

    def test_every_shipped_case_reads_its_own_costs_and_expected_totals(self):
        expected = {
            1: ({"+": 1, "-": 1, "*": 5, "/": 5}, (4, 2), 4),
            2: ({"+": 2, "-": 2, "*": 7, "/": 9}, (18, 2), 3),
            3: ({"+": 3, "-": 4, "*": 6, "/": 8}, (16, 1), 3),
            4: ({"+": 1, "-": 2, "*": 8, "/": 13}, (3, 1), 4),
            5: ({"+": 4, "-": 4, "*": 10, "/": 10}, (20, 1), 5),
            6: ({"+": 2, "-": 3, "*": 11, "/": 17}, (11, 1), 5),
            7: ({"+": 5, "-": 7, "*": 13, "/": 19}, (38, 2), 5),
        }
        for n, (costs, totals, lines) in expected.items():
            cost_model, got_totals, program = load_instruction_case(case_path(f"instruction{n}.txt"))
            self.assertEqual((costs, totals, lines), (cost_model, got_totals, len(program)), f"case {n}")

    def test_multi_digit_values_both_ending_in_the_same_digit(self):
        costs, totals, _ = self.load("# COST * 21\n# EXPECTED_TIME 101\n# EXPECTED_MEM 11\nres = var1\n")
        self.assertEqual((21, (101, 11)), (costs["*"], totals))

    def test_zero_cost_and_zero_totals(self):
        costs, totals, _ = self.load("# COST + 0\n# EXPECTED_TIME 0\n# EXPECTED_MEM 0\nres = var1\n")
        self.assertEqual((0, (0, 0)), (costs["+"], totals))

    def test_metadata_order_and_extra_spaces_do_not_matter(self):
        costs, totals, program = self.load(
            "#   EXPECTED_MEM   3  \nres = var1 + var2\n#COST   /   40\n\t# EXPECTED_TIME 12\n")
        self.assertEqual((40, (12, 3), ["res = var1 + var2"]), (costs["/"], totals, program))

    def test_missing_cost_line_keeps_the_default(self):
        costs, _, _ = self.load("# COST + 9\nres = var1\n")
        self.assertEqual({**DEFAULT_COSTS, "+": 9}, costs)

    def test_comment_that_mentions_cost_is_not_metadata(self):
        costs, _, program = self.load("# COST of this program is low\n# costly loop below\nres = var1\n")
        self.assertEqual((DEFAULT_COSTS, ["res = var1"]), (costs, program))

    def test_program_lines_are_stripped_and_last_line_needs_no_newline(self):
        _, _, program = self.load("  a = var1 + var2  \r\n\n   \nres = a")
        self.assertEqual(["a = var1 + var2", "res = a"], program)

    def test_loading_twice_gives_fresh_results(self):
        first, _, _ = self.load("# COST + 9\nres = var1\n")
        second, _, _ = self.load("res = var1\n")
        self.assertEqual((9, 1, 1), (first["+"], second["+"], DEFAULT_COSTS["+"]))

    def test_bad_number_raises(self):
        with self.assertRaises(ValueError):
            self.load("# COST + two\nres = var1\n")


if __name__ == "__main__":
    unittest.main()
