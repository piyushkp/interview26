# NEW FILE: adversarial and real-simulation tests added for Part 3.
from __future__ import annotations

import unittest
from unittest.mock import patch

from engine import PERFECT_SCORE, play_round
from strategies import choose_first_valid, count_perfect_finishes, perfect_rate, report


class TestPart3EvaluationExtra(unittest.TestCase):
    def test_matches_a_plain_loop_over_real_games(self):
        expected = sum(play_round(choose_first_valid, seed=s) == PERFECT_SCORE for s in range(5, 55))
        self.assertEqual(expected, count_perfect_finishes(choose_first_valid, attempts=50, first_seed=5))

    def test_same_seeds_give_the_same_count(self):
        first = count_perfect_finishes(choose_first_valid, attempts=40, first_seed=100)
        self.assertEqual(first, count_perfect_finishes(choose_first_valid, attempts=40, first_seed=100))

    def test_negative_attempts_count_zero_and_play_nothing(self):
        with patch("strategies.play_round") as mock_play_round:
            self.assertEqual(0, count_perfect_finishes(choose_first_valid, attempts=-3))
        mock_play_round.assert_not_called()

    def test_a_chooser_that_never_moves_is_never_perfect(self):
        self.assertEqual(0, count_perfect_finishes(lambda visible, reserve: None, attempts=20))

    def test_rate_and_report(self):
        with patch("strategies.play_round", side_effect=[PERFECT_SCORE, 150, PERFECT_SCORE, 165]):
            self.assertEqual(0.5, perfect_rate(choose_first_valid, attempts=4))
        self.assertEqual(0.0, perfect_rate(choose_first_valid, attempts=0))
        with patch("strategies.play_round", side_effect=[PERFECT_SCORE, 150]):
            self.assertEqual("first: 1/2 perfect games (50.0%), seeds 0-1",
                             report("first", choose_first_valid, attempts=2))


if __name__ == "__main__":
    unittest.main()
