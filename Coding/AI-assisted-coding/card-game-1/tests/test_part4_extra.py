# NEW FILE: cross-check, consistency and comparison tests added for Part 4.
from __future__ import annotations

import random
import time
import unittest

from engine import begin_round, build_pack, is_legal_pick, play_round
from pieces import Mark
from strategies import (
    best_total,
    best_total_brute_force,
    choose_best_outcome,
    choose_first_valid,
    count_perfect_finishes,
)
from tests.test_helpers import p


class TestPart4ImprovedExtra(unittest.TestCase):
    def test_no_move_and_tiny_tables(self):
        self.assertIsNone(choose_best_outcome([p(1, Mark.SUN), p(1, Mark.MOON), p(1, Mark.STAR)], []))
        self.assertIsNone(choose_best_outcome([], []))
        shown = [p(5, Mark.SUN), p(5, Mark.MOON), p(5, Mark.STAR)]
        self.assertTrue(is_legal_pick(shown, choose_best_outcome(shown, [])))

    def test_matches_brute_force_on_small_random_states(self):
        rng = random.Random(8)
        pack = build_pack()
        for _ in range(150):
            cards = rng.sample(pack, rng.randint(3, 9))
            split = rng.randint(min(3, len(cards)), len(cards))
            visible, reserve = cards[:split], cards[split:]
            self.assertEqual(best_total_brute_force(visible, reserve), best_total(visible, reserve),
                             (visible, reserve))
            move = choose_best_outcome(visible, reserve)
            if move is not None:
                self.assertTrue(is_legal_pick(visible, move))

    def test_predicted_best_equals_the_real_game_score(self):
        # If the search modelled the refill wrongly, the real game would score differently.
        for seed in range(300):
            state = begin_round(seed=seed)
            self.assertEqual(best_total(state.visible, state.reserve),
                             play_round(choose_best_outcome, seed=seed), seed)

    def test_never_worse_than_the_baseline_on_the_same_seeds(self):
        for seed in range(300):
            self.assertGreaterEqual(play_round(choose_best_outcome, seed=seed),
                                    play_round(choose_first_valid, seed=seed), seed)

    def test_more_perfect_games_than_the_baseline_and_fast(self):
        start = time.perf_counter()
        better = count_perfect_finishes(choose_best_outcome, attempts=300)
        self.assertLess(time.perf_counter() - start, 20, "generous bound; measured about 1.3 s")
        baseline = count_perfect_finishes(choose_first_valid, attempts=300)
        self.assertGreater(better, baseline)


if __name__ == "__main__":
    unittest.main()
