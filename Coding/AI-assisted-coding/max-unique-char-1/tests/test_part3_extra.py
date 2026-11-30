# NEW FILE: cross-check and scale tests added for Part 3.
from __future__ import annotations

import random
import string
import time
import unittest

from max_unique import (
    maximize_unique_characters,
    maximize_unique_characters_brute_force,
    maximize_unique_characters_optimized,
)
from tests.test_helpers import check_valid_subset, tally_distinct_chars


class TestPart3OptimizedExtra(unittest.TestCase):
    def test_public_function_uses_the_optimized_version(self):
        words = ["ab", "cd", "efg", "a", "cdef"]
        self.assertEqual(maximize_unique_characters_optimized(words), maximize_unique_characters(words))

    def test_anagrams_and_duplicates_count_once(self):
        words = ["ab", "ba", "ab", "cd", "dc"]
        chosen = maximize_unique_characters(words)
        check_valid_subset(self, words, chosen)
        self.assertEqual(4, tally_distinct_chars(chosen))

    def test_matches_brute_force_on_random_inputs(self):
        rng = random.Random(17)
        alphabet = "abcdefghij0123"
        for _ in range(500):
            words = ["".join(rng.choice(alphabet) for _ in range(rng.randint(0, 4)))
                     for _ in range(rng.randint(0, 14))]
            fast = maximize_unique_characters_optimized(words)
            slow = maximize_unique_characters_brute_force(words)
            check_valid_subset(self, words, fast)
            self.assertEqual(tally_distinct_chars(slow), tally_distinct_chars(fast), words)

    def test_scale_100k_words_needs_no_deep_recursion(self):
        rng = random.Random(1)
        alphabet = string.ascii_lowercase + string.digits
        words = ["".join(rng.sample(alphabet, rng.randint(1, 5))) for _ in range(100_000)]
        start = time.perf_counter()
        chosen = maximize_unique_characters(words)                 # crashed with RecursionError
        self.assertLess(time.perf_counter() - start, 10, "generous bound")
        check_valid_subset(self, words, chosen)
        self.assertEqual(36, tally_distinct_chars(chosen))

    def test_scale_every_pair_of_letters_and_digits(self):
        alphabet = string.ascii_lowercase + string.digits          # 36 characters, 630 words
        words = [a + b for i, a in enumerate(alphabet) for b in alphabet[i + 1:]]
        start = time.perf_counter()
        chosen = maximize_unique_characters(words)
        self.assertLess(time.perf_counter() - start, 5, "generous bound")
        check_valid_subset(self, words, chosen)
        self.assertEqual(36, tally_distinct_chars(chosen))


if __name__ == "__main__":
    unittest.main()
