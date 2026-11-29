# NEW FILE: not in the original. Tests the new solution-only methods (bounded_compute, suggest_brute_force).
"""Solution-only checks: the optimized code must agree with the brute force on random inputs."""

import os
import sys

# NEW: lets this file run directly (python3 test_x.py); run.sh's PYTHONPATH still takes priority.
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "solution", "src"))
import random
import string
import threading
import time  # NEW: timing for the 100k scale test.
import unittest

from checker import Checker
from distance import EditDistance


class SolutionOnlyTest(unittest.TestCase):
    def test_bounded_compute_matches_compute(self) -> None:
        ed = EditDistance()
        rng = random.Random(1)
        for _ in range(3000):
            a = "".join(rng.choices("abc", k=rng.randint(0, 6)))
            b = "".join(rng.choices("abc", k=rng.randint(0, 6)))
            d = rng.randint(0, 4)
            expected = min(ed.compute(a, b), d + 1)
            self.assertEqual(ed.bounded_compute(a, b, d), expected, (a, b, d))

    def test_suggest_matches_brute_force(self) -> None:
        rng = random.Random(2)
        for _ in range(30):
            words = {"".join(rng.choices("abcde", k=rng.randint(1, 7))): rng.randint(1, 20) for _ in range(300)}
            checker = Checker(words)
            for _ in range(20):
                query = "".join(rng.choices("abcde", k=rng.randint(1, 7)))
                for d, k in [(0, 3), (1, 5), (2, 5), (3, 10)]:
                    self.assertEqual(checker.suggest(query, d, k), checker.suggest_brute_force(query, d, k), (query, d, k))


    def test_bounded_compute_edge_cases(self) -> None:
        ed = EditDistance()
        self.assertEqual(ed.bounded_compute("a", "abcd", 2), 3)     # E17 length gap > d, skips the DP
        self.assertEqual(ed.bounded_compute("aaaa", "bbbb", 1), 2)  # E18 early exit when a row passes d
        self.assertEqual(ed.bounded_compute("bac", "ccccb", 2), 3)  # E19 no early exit, result still capped
        self.assertEqual(ed.bounded_compute("cat", "cat", 0), 0)    # E20 d = 0, identical
        self.assertEqual(ed.bounded_compute("cat", "bat", 0), 1)    # E20 d = 0, one edit
        self.assertEqual(ed.bounded_compute("", "", 0), 0)          # E21 empty strings

    def test_brute_force_non_positive_limit(self) -> None:
        checker = Checker({"cat": 1})
        self.assertEqual(checker.suggest_brute_force("cat", max_suggestions=0), [])   # E32
        self.assertEqual(checker.suggest_brute_force("cat", max_suggestions=-1), [])


    # NEW: non-functional, concurrency. suggest only reads shared state, so parallel calls must agree.
    def test_concurrent_suggest_is_consistent(self) -> None:
        from dictionary import get_large_dictionary
        checker = Checker(get_large_dictionary())
        words = ["teh", "helo", "thier", "hourse", "knwo"]
        expected = {w: checker.suggest(w) for w in words}
        mismatches = []

        def worker() -> None:
            for _ in range(50):
                for w in words:
                    if checker.suggest(w) != expected[w]:
                        mismatches.append(w)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(mismatches, [])

    # NEW: adversarial, state. Repeated calls agree, and reads never change the dictionary or the length index.
    def test_repeated_calls_do_not_mutate_state(self) -> None:
        words = {"cat": 10, "bat": 30, "hat": 30, "cart": 99}
        snapshot = list(words.items())
        checker = Checker(words)
        index = {length: list(ws) for length, ws in checker.words_by_length.items()}
        first = checker.suggest("cat")
        checker.suggest("cat").clear()  # editing a returned list must not leak into later calls
        for _ in range(3):
            self.assertEqual(checker.suggest("cat"), first)
            self.assertEqual(checker.suggest_brute_force("cat"), first)
        checker.suggest("zzzzzzzz", max_distance=1)  # lengths 7-9 are absent: a read must not add them
        self.assertEqual(list(words.items()), snapshot)
        self.assertEqual(dict(checker.words_by_length), index)

    # NEW: adversarial, ordering. Insertion order must not change a tie-break, even where k cuts a tie group.
    def test_dictionary_order_does_not_change_ties(self) -> None:
        items = [("bat", 5), ("cat", 5), ("hat", 5), ("mat", 9), ("rat", 5), ("at", 5), ("rats", 5)]
        rng = random.Random(4)
        for _ in range(20):
            rng.shuffle(items)
            checker = Checker(dict(items))
            self.assertEqual(checker.suggest("xat", 1, 4), ["mat", "at", "bat", "cat"], items)
            self.assertEqual(checker.suggest_brute_force("xat", 1, 4), ["mat", "at", "bat", "cat"], items)

    # NEW: adversarial, boundaries. Exact threshold at both ends of the length range, empty word, case, d < 0.
    def test_exact_threshold_empty_word_case_and_negative_distance(self) -> None:
        checker = Checker({"": 5, "abcd": 1, "abcde": 9, "Ab": 7})
        # "Ab" is 1 edit (case counts); "" (len 0) and "abcd" (len 4) are exactly 2; "abcde" is 3.
        self.assertEqual(checker.suggest("ab", max_distance=2), ["Ab", "", "abcd"])
        self.assertEqual(checker.suggest_brute_force("ab", max_distance=2), ["Ab", "", "abcd"])
        self.assertEqual(checker.suggest("", max_distance=0), [""])  # empty query matches the empty word
        self.assertEqual(checker.suggest("AB", max_distance=0), [])  # d = 0 is exact and case-sensitive
        self.assertEqual(checker.suggest("ab", max_distance=-1), [])  # negative distance matches nothing
        self.assertEqual(checker.suggest_brute_force("ab", max_distance=-1), [])

    # NEW: adversarial, scale. 100k unique random words (2x the given limit), dense enough to add near-ties.
    def test_scale_100k_words(self) -> None:
        rng = random.Random(3)
        words = {}
        while len(words) < 100_000:
            words["".join(rng.choices(string.ascii_lowercase, k=rng.randint(3, 10)))] = rng.randint(1, 1000)
        planted = {"speling": "spelling", "checkr": "checker", "dictionry": "dictionary", "frequncy": "frequency",
                   "distanse": "distance", "sugest": "suggest", "lengh": "length", "indexs": "index",
                   "korrect": "correct", "matchs": "matches"}
        words.update({target: 10**6 for target in planted.values()})
        checker = Checker(words)
        start = time.perf_counter()
        for typo, target in planted.items():  # each typo is 1 edit from a planted, most frequent word
            self.assertEqual(checker.suggest(typo)[0], target, typo)
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 6.0, f"10 queries on 100k words took {elapsed:.2f}s")
        self.assertEqual(checker.suggest("speling"), checker.suggest_brute_force("speling"))


if __name__ == "__main__":
    unittest.main()
