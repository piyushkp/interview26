# NEW FILE: not in the original. Tests the solution-only method (solve_brute_force), scale, concurrency and
# adversarial cases.
"""Solution-only checks: optimized solve must agree with the brute force, scale, and be thread-safe."""

import os
import sys

# NEW: lets this file run directly (python3 test_x.py); run.sh's PYTHONPATH still takes priority.
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "solution", "src"))
import random
import string
import threading
import time
import unittest

from solver import MaxUniqueSolver
from word_list import WordList
from words import get_large_words, get_wordle_words  # NEW: get_wordle_words for the shuffle test


class SolutionOnlyTest(unittest.TestCase):
    def test_solve_matches_brute_force(self) -> None:
        rng = random.Random(7)
        for _ in range(300):
            alphabet = string.ascii_lowercase[: rng.randint(3, 12)]
            words = ["".join(rng.choices(alphabet, k=rng.randint(0, 5))) for _ in range(rng.randint(0, 14))]
            wl = WordList(words, alphabet)
            solver = MaxUniqueSolver(wl)
            optimized = solver.solve()
            brute = solver.solve_brute_force()
            self.assertEqual(wl.total_unique_chars(optimized), wl.total_unique_chars(brute), words)
            used = set()
            for word in optimized:
                self.assertTrue(used.isdisjoint(wl.char_set(word)), (words, optimized))
                used |= wl.char_set(word)

    def test_brute_force_edge_cases(self) -> None:
        self.assertEqual(MaxUniqueSolver(WordList([], "abc")).solve_brute_force(), [])
        wl = WordList(["abcd", "aef", "bgh", "cd"], "abcdefgh")
        self.assertEqual(wl.total_unique_chars(MaxUniqueSolver(wl).solve_brute_force()), 8)

    def test_scale_10000_words(self) -> None:
        rng = random.Random(5)
        words = ["".join(rng.sample(string.ascii_lowercase, rng.randint(2, 6))) for _ in range(10000)]
        wl = WordList(words, string.ascii_lowercase)
        start = time.time()
        result = MaxUniqueSolver(wl).solve()
        elapsed = time.time() - start
        self.assertEqual(wl.total_unique_chars(result), 26)
        self.assertLess(elapsed, 1.0, f"took {elapsed:.2f}s")

    def test_concurrent_solve_is_consistent(self) -> None:
        words, alphabet = get_large_words()
        wl = WordList(words, alphabet)
        expected = MaxUniqueSolver(wl).solve()
        results = []

        def worker() -> None:
            results.append(MaxUniqueSolver(wl).solve())

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results, [expected] * 8)

    # NEW: boundary - alphabet of size 0 and 1, so the full-alphabet early stop fires at 0 and at 1.
    def test_alphabet_size_zero_and_one(self) -> None:
        for words, alphabet, expected in [(["", "a"], "", []), (["a", "a", "aa", ""], "a", ["a"])]:
            solver = MaxUniqueSolver(WordList(words, alphabet))
            self.assertEqual(solver.solve(), expected)
            self.assertEqual(solver.solve_brute_force(), expected)

    # NEW: state - calling twice gives the same answer, and neither the input nor the WordList changes.
    def test_repeated_calls_leave_inputs_unchanged(self) -> None:
        words = ["abc", "cab", "de", "aef", "bgh", "cd", "aa"]
        wl = WordList(words, "abcdefgh")
        solver = MaxUniqueSolver(wl)
        first = solver.solve()
        first_brute = solver.solve_brute_force()
        first.append("zz")  # mutating a returned list must not leak into the next call
        self.assertEqual(solver.solve(), first[:-1])
        self.assertEqual(solver.solve_brute_force(), first_brute)
        self.assertEqual(words, ["abc", "cab", "de", "aef", "bgh", "cd", "aa"])
        self.assertEqual(wl.valid_words(), ["abc", "cab", "de", "aef", "bgh", "cd"])

    # NEW: ordering - shuffled input gives the same exact total (the given tests only check >= 20).
    def test_shuffled_input_gives_same_total(self) -> None:
        words, alphabet = get_wordle_words()
        wl = WordList(words, alphabet)
        expected = wl.total_unique_chars(MaxUniqueSolver(wl).solve_brute_force())
        large, _ = get_large_words()
        for seed in range(3):
            rng = random.Random(seed)
            for shuffled, total in [(rng.sample(words, len(words)), expected), (rng.sample(large, len(large)), 22)]:
                wl = WordList(shuffled, alphabet)
                self.assertEqual(wl.total_unique_chars(MaxUniqueSolver(wl).solve()), total)

    # NEW: scale - 100,000 words that never use "z", so the full-alphabet early stop can't fire.
    def test_scale_100k_words_with_unused_letter(self) -> None:
        rng = random.Random(11)
        words = ["".join(rng.sample(string.ascii_lowercase[:25], rng.randint(2, 6))) for _ in range(100000)]
        wl = WordList(words, string.ascii_lowercase)
        start = time.time()
        result = MaxUniqueSolver(wl).solve()
        elapsed = time.time() - start
        self.assertEqual(wl.total_unique_chars(result), 25)
        self.assertLess(elapsed, 3.0, f"took {elapsed:.2f}s")


if __name__ == "__main__":
    unittest.main()
