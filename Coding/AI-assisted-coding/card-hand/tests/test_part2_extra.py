# NEW FILE: adversarial tests added for Part 2.
from __future__ import annotations

import random
import unittest
from collections import Counter

from card_hand import (PLAYER1, PLAYER2, TIE, build_default_evaluators, compare_hands,
                       compare_with_evaluators, score_hand)
from hand_utils import FULL_DECK, RANK_TO_VALUE

LADDER = [                                             # one hand per category, weakest first
    ["AH", "KD", "9C", "7S", "3D"],                    # high card
    ["2H", "2D", "5C", "7S", "9D"],                    # one pair
    ["2H", "2D", "3C", "3S", "4D"],                    # two pair
    ["2H", "2D", "2C", "4S", "5D"],                    # three of a kind
    ["2H", "2D", "2C", "3S", "3D"],                    # full house
    ["2H", "2D", "2C", "2S", "3D"],                    # four of a kind
]


def reference_score(hand: list[str]) -> tuple:
    # Independent: group by rank, order groups by (size, rank), category from the size pattern.
    counts = Counter(RANK_TO_VALUE[card[:-1]] for card in hand)
    groups = sorted(counts.items(), key=lambda item: (item[1], item[0]), reverse=True)
    pattern = tuple(size for _, size in groups)
    category = {(4, 1): 6, (3, 2): 5, (3, 1, 1): 4, (2, 2, 1): 3, (2, 1, 1, 1): 2}.get(pattern, 1)
    return category, tuple(rank for rank, _ in groups)


def reference_compare(hand1: list[str], hand2: list[str]) -> str:
    a, b = reference_score(hand1), reference_score(hand2)
    return PLAYER1 if a > b else PLAYER2 if b > a else TIE


class TestPart2CompleteHandsExtra(unittest.TestCase):
    def test_each_category_beats_every_lower_one(self):
        for i, stronger in enumerate(LADDER):
            for weaker in LADDER[:i]:
                self.assertEqual(PLAYER1, compare_hands(stronger, weaker), (stronger, weaker))
                self.assertEqual(PLAYER2, compare_hands(weaker, stronger), (weaker, stronger))

    def test_two_pair_compares_high_pair_then_low_pair_then_kicker(self):
        self.assertEqual(PLAYER1, compare_hands(["KH", "KD", "2C", "2S", "3D"], ["QH", "QD", "JC", "JS", "AD"]))
        self.assertEqual(PLAYER1, compare_hands(["KH", "KD", "5C", "5S", "3D"], ["KS", "KC", "4C", "4S", "AD"]))
        self.assertEqual(PLAYER2, compare_hands(["KH", "KD", "5C", "5S", "3D"], ["KS", "KC", "5D", "5H", "4D"]))

    def test_full_house_compares_triple_before_pair(self):
        self.assertEqual(PLAYER1, compare_hands(["3H", "3D", "3C", "2S", "2D"], ["2H", "2C", "2S", "AH", "AD"]))

    def test_four_of_a_kind_uses_the_kicker(self):
        self.assertEqual(PLAYER2, compare_hands(["9H", "9D", "9C", "9S", "2D"], ["9H", "9D", "9C", "9S", "3D"]))

    def test_tens_rank_between_nine_and_jack(self):
        tens = ["10H", "10D", "2C", "3S", "4D"]
        self.assertEqual(PLAYER1, compare_hands(tens, ["9H", "9D", "AC", "KS", "QD"]))
        self.assertEqual(PLAYER2, compare_hands(tens, ["JH", "JD", "2S", "3C", "4H"]))

    def test_kickers_are_compared_down_to_the_last_card(self):
        self.assertEqual(PLAYER1, compare_hands(["AH", "KD", "9C", "7S", "3D"], ["AS", "KC", "9D", "7H", "2C"]))
        self.assertEqual(PLAYER1, compare_hands(["5H", "5D", "KC", "9S", "4D"], ["5S", "5C", "KD", "9H", "3C"]))

    def test_suits_never_break_a_tie(self):
        self.assertEqual(TIE, compare_hands(["AH", "KH", "9H", "7H", "3H"], ["AS", "KD", "9C", "7S", "3D"]))

    def test_same_card_may_appear_in_both_hands(self):
        self.assertEqual(TIE, compare_hands(["AH", "KD", "9C", "7S", "3D"], ["AH", "KD", "9C", "7S", "3D"]))

    def test_wrong_hand_size_or_duplicate_raises(self):
        for bad in [["AH", "KD", "9C", "7S"], ["AH", "KD", "9C", "7S", "3D", "2C"], [],
                    ["AH", "AH", "9C", "7S", "3D"], ["AH", "KD", "9C", "7S", "1D"]]:
            with self.assertRaises(ValueError, msg=bad):
                compare_hands(bad, LADDER[0])

    def test_evaluator_list_order_does_not_matter(self):
        rules = build_default_evaluators()
        rng = random.Random(4)
        for _ in range(20):
            rng.shuffle(rules)
            self.assertEqual([score_hand(hand) for hand in LADDER], [score_hand(hand, rules) for hand in LADDER])

    def test_accepts_tuples_and_does_not_change_the_input(self):
        hand = ["AH", "KD", "9C", "7S", "3D"]
        self.assertEqual(TIE, compare_with_evaluators(tuple(hand), list(hand), build_default_evaluators()))
        self.assertEqual(["AH", "KD", "9C", "7S", "3D"], hand)

    def test_swapping_hands_flips_the_result(self):
        rng = random.Random(5)
        flip = {PLAYER1: PLAYER2, PLAYER2: PLAYER1, TIE: TIE}
        for _ in range(1000):
            cards = rng.sample(FULL_DECK, 10)
            self.assertEqual(flip[compare_hands(cards[:5], cards[5:])], compare_hands(cards[5:], cards[:5]))

    def test_matches_an_independent_scorer_on_random_hands(self):
        rng = random.Random(6)
        for _ in range(5000):
            cards = rng.sample(FULL_DECK, 10)
            self.assertEqual(reference_compare(cards[:5], cards[5:]), compare_hands(cards[:5], cards[5:]), cards)

    def test_matches_on_paired_heavy_hands(self):
        rng = random.Random(7)
        ranks = ["2", "3", "10", "A"]                  # few ranks: lots of pairs, trips, quads, full houses
        deck = [f"{r}{s}" for r in ranks for s in "HDCS"]
        for _ in range(3000):
            cards = rng.sample(deck, 10)
            self.assertEqual(reference_compare(cards[:5], cards[5:]), compare_hands(cards[:5], cards[5:]), cards)


if __name__ == "__main__":
    unittest.main()
