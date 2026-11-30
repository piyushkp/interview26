# NEW FILE: adversarial, cross-check and end-to-end tests added for Part 2.
from __future__ import annotations

import random
import time
import unittest

from engine import PERFECT_SCORE, build_pack, is_legal_pick, play_round
from pieces import Mark
from strategies import choose_first_valid
from tests.test_helpers import p


class TestPart2BaselineExtra(unittest.TestCase):
    def test_returns_real_table_cards_when_amounts_repeat(self):
        shown = [p(5, Mark.SUN), p(5, Mark.MOON), p(5, Mark.STAR), p(5, Mark.CLOUD)]
        result = choose_first_valid(shown, [])
        self.assertTrue(is_legal_pick(shown, result))
        self.assertEqual(3, len(set(result)))                        # three different cards

    def test_fewer_than_three_cards(self):
        self.assertIsNone(choose_first_valid([], []))
        self.assertIsNone(choose_first_valid([p(7, Mark.SUN), p(8, Mark.MOON)], []))

    def test_inputs_are_not_changed(self):
        shown = [p(2, Mark.SUN), p(4, Mark.MOON), p(9, Mark.STAR)]
        reserve = [p(1, Mark.SUN)]
        choose_first_valid(shown, reserve)
        self.assertEqual(([p(2, Mark.SUN), p(4, Mark.MOON), p(9, Mark.STAR)], [p(1, Mark.SUN)]),
                         (shown, reserve))

    def test_finds_a_move_exactly_when_one_exists_on_random_tables(self):
        rng = random.Random(4)
        pack = build_pack()
        for _ in range(500):
            shown = rng.sample(pack, rng.randint(0, 16))
            exists = any(shown[i].amount + shown[j].amount + shown[k].amount == 15
                         for i in range(len(shown)) for j in range(i + 1, len(shown))
                         for k in range(j + 1, len(shown)))               # independent search
            result = choose_first_valid(shown, [])
            self.assertEqual(exists, result is not None, shown)
            if result is not None:
                self.assertTrue(is_legal_pick(shown, result))

    def test_full_games_end_cleanly(self):
        start = time.perf_counter()
        for seed in range(200):
            score = play_round(choose_first_valid, seed=seed)
            self.assertEqual(0, score % 15)
            self.assertLessEqual(score, PERFECT_SCORE)
        self.assertLess(time.perf_counter() - start, 10, "generous bound")


if __name__ == "__main__":
    unittest.main()
