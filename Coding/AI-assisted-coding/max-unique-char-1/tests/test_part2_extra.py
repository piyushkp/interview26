# NEW FILE: adversarial and cross-check tests added for Part 2.
from __future__ import annotations

import itertools
import random
import unittest

from max_unique import maximize_unique_characters
from subset_utils import validate_selection
from tests.test_helpers import check_valid_subset, tally_distinct_chars


def best_score_by_combinations(words):
    """Independent reference: try every combination of distinct words, keep the best valid score."""
    unique = list(dict.fromkeys(words))
    best = 0
    for size in range(len(unique) + 1):
        for combo in itertools.combinations(unique, size):
            ok, score = validate_selection(words, set(combo))
            if ok:
                best = max(best, score)
    return best


class TestPart2SolverExtra(unittest.TestCase):
    def test_ties_return_any_optimal_subset(self):
        words = ["ab", "cd", "ac", "bd"]                    # {ab, cd} and {ac, bd} both cover 4
        chosen = maximize_unique_characters(words)
        check_valid_subset(self, words, chosen)
        self.assertEqual(4, tally_distinct_chars(chosen))

    def test_every_word_has_a_repeat(self):
        self.assertEqual(set(), maximize_unique_characters(["aa", "bb", "1001"]))

    def test_duplicates_and_empty_strings(self):
        chosen = maximize_unique_characters(["ab", "ab", "", "cd"])
        check_valid_subset(self, ["ab", "ab", "", "cd"], chosen)
        self.assertEqual(4, tally_distinct_chars(chosen))

    def test_type_error_even_when_the_bad_item_comes_last(self):
        with self.assertRaises(TypeError):
            maximize_unique_characters(["ab", "cd", None])  # type: ignore[list-item]

    def test_input_list_is_not_changed(self):
        words = ["ab", "aa", "cd"]
        maximize_unique_characters(words)
        self.assertEqual(["ab", "aa", "cd"], words)

    def test_matches_every_combination_on_random_inputs(self):
        rng = random.Random(9)
        for _ in range(300):
            words = ["".join(rng.choice("abcdefg") for _ in range(rng.randint(0, 4)))
                     for _ in range(rng.randint(0, 8))]
            chosen = maximize_unique_characters(words)
            check_valid_subset(self, words, chosen)
            self.assertEqual(best_score_by_combinations(words), tally_distinct_chars(chosen), words)


if __name__ == "__main__":
    unittest.main()
