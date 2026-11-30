# NEW FILE: adversarial and cross-check tests added for Part 1.
from __future__ import annotations

import random
import unittest

from subset_utils import validate_selection


def reference(words, chosen):
    """Independent check: every chosen word is listed, and no character appears twice overall."""
    if not chosen.issubset(set(words)):
        return False, 0
    letters = "".join(chosen)
    if len(letters) != len(set(letters)):
        return False, 0
    return True, len(set(letters))


class TestPart1ValidationExtra(unittest.TestCase):
    def test_empty_word_is_valid_and_covers_nothing(self):
        self.assertEqual(validate_selection(["", "ab"], {""}), (True, 0))
        self.assertEqual(validate_selection(["", "ab"], {"", "ab"}), (True, 2))

    def test_case_and_digits_are_distinct_characters(self):
        self.assertEqual(validate_selection(["aA", "1b"], {"aA", "1b"}), (True, 4))

    def test_repeat_inside_a_long_word_and_three_way_overlap(self):
        self.assertEqual(validate_selection(["abcdea"], {"abcdea"}), (False, 0))
        self.assertEqual(validate_selection(["ab", "cd", "ec"], {"ab", "cd", "ec"}), (False, 0))

    def test_inputs_are_not_changed(self):
        words, chosen = ["ab", "cd"], {"ab", "cd"}
        validate_selection(words, chosen)
        self.assertEqual((words, chosen), (["ab", "cd"], {"ab", "cd"}))

    def test_matches_an_independent_check_on_random_selections(self):
        rng = random.Random(5)
        for _ in range(2000):
            words = ["".join(rng.choice("abcdef") for _ in range(rng.randint(0, 3)))
                     for _ in range(rng.randint(1, 6))]
            chosen = set(rng.sample(words, rng.randint(0, len(words))))
            if rng.random() < 0.1:
                chosen.add("zz-not-listed")
            self.assertEqual(validate_selection(words, chosen), reference(words, chosen),
                             (words, chosen))


if __name__ == "__main__":
    unittest.main()
