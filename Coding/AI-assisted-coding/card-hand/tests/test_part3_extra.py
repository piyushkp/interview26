# NEW FILE: adversarial tests added for Part 3.
from __future__ import annotations

import random
import unittest

from card_hand import (PLAYER1, PLAYER2, TIE, UNKNOWN, compare_hands, compare_partial_hands,
                       compare_partial_hands_brute_force)
from hand_utils import FULL_DECK


class TestPart3PartialHandsExtra(unittest.TestCase):
    def test_complete_hands_give_the_part_2_answer(self):
        pairs = [(["AH", "AD", "KC", "7S", "2D"], ["AS", "AC", "KD", "7H", "2C"]),
                 (["QH", "QD", "QS", "2C", "2D"], ["AH", "AD", "AS", "7C", "3D"]),
                 (["AH", "KD", "9C", "7S", "3D"], ["QH", "QD", "8C", "5S", "2D"])]
        for a, b in pairs:
            self.assertEqual(compare_hands(a, b), compare_partial_hands(a, b))

    def test_card_in_the_other_hand_cannot_be_drawn(self):
        # Player 1 needs AS for four aces, but player 2 holds it: four kings always win.
        self.assertEqual(PLAYER2, compare_partial_hands(["AH", "AD", "AC", "QH"], ["AS", "KH", "KD", "KC", "KS"]))
        # Same hands, but AS still unseen: player 1 might draw it.
        self.assertEqual(UNKNOWN, compare_partial_hands(["AH", "AD", "AC", "QH"], ["2S", "KH", "KD", "KC", "KS"]))

    def test_complete_hand_against_a_forced_partial(self):
        self.assertEqual(PLAYER1, compare_partial_hands(["AH", "AD", "AC", "KH"], ["2H", "2D", "5C", "7S", "9D"]))

    def test_four_aces_missing_the_kicker_beat_an_empty_hand(self):
        self.assertEqual(PLAYER1, compare_partial_hands(["AH", "AD", "AC", "AS"], []))

    def test_empty_hand_cannot_beat_four_aces_with_king(self):
        self.assertEqual(PLAYER2, compare_partial_hands([], ["AH", "AD", "AC", "AS", "KD"]))

    def test_both_hands_empty_is_unknown(self):
        self.assertEqual(UNKNOWN, compare_partial_hands([], []))

    def test_identical_complete_ranks_tie(self):
        self.assertEqual(TIE, compare_partial_hands(["AH", "KD", "9C", "7S", "3D"], ["AS", "KC", "9D", "7H", "3C"]))

    def test_one_missing_card_on_each_side(self):
        # Two pair already beats anything 2-3-4-6 plus one card can make (at most one pair).
        self.assertEqual(PLAYER2, compare_partial_hands(["2H", "3D", "4C", "6S"], ["AH", "AD", "KC", "KS"]))
        # Pair of 2s vs A-K-Q-J: player 2 wins only by pairing up.
        self.assertEqual(UNKNOWN, compare_partial_hands(["2H", "2D", "4C", "6S"], ["AH", "KD", "QC", "JS"]))

    def test_invalid_input_raises(self):
        with self.assertRaises(ValueError):
            compare_partial_hands(["AH", "KD", "9C", "7S", "3D", "2C"], [])
        with self.assertRaises(ValueError):
            compare_partial_hands(["AH", "AH"], [])
        with self.assertRaises(ValueError):
            compare_partial_hands(["AH"], ["XX"])
        with self.assertRaises(ValueError):
            compare_partial_hands(["AH"], [], hand_size=6)

    def test_input_is_not_changed(self):
        hand1, hand2 = ["AH", "AD", "AC", "AS"], ["KH"]
        compare_partial_hands(hand1, hand2)
        self.assertEqual((["AH", "AD", "AC", "AS"], ["KH"]), (hand1, hand2))

    def test_swapping_hands_flips_the_result(self):
        rng = random.Random(8)
        flip = {PLAYER1: PLAYER2, PLAYER2: PLAYER1, TIE: TIE, UNKNOWN: UNKNOWN}
        for _ in range(40):
            cards = rng.sample(FULL_DECK, 10)
            a, b = cards[:rng.randint(3, 5)], cards[5:5 + rng.randint(3, 5)]
            self.assertEqual(flip[compare_partial_hands(a, b)], compare_partial_hands(b, a), (a, b))

    def test_matches_brute_force_on_random_small_gaps(self):
        rng = random.Random(9)
        deck = [f"{r}{s}" for r in ["2", "3", "10", "K", "A"] for s in "HDCS"]   # pair-heavy known cards
        seen_outcomes = set()
        for _ in range(150):
            missing1, missing2 = rng.choice([(1, 0), (0, 1), (1, 1), (2, 0), (0, 2)])
            cards = rng.sample(deck, 10 - missing1 - missing2)
            a, b = cards[:5 - missing1], cards[5 - missing1:]
            expected = compare_partial_hands_brute_force(a, b)
            self.assertEqual(expected, compare_partial_hands(a, b), (a, b))
            seen_outcomes.add(expected)
        self.assertEqual({PLAYER1, PLAYER2, UNKNOWN}, seen_outcomes - {TIE})


if __name__ == "__main__":
    unittest.main()
