# NEW FILE: adversarial tests added for Part 4.
from __future__ import annotations

import unittest

from card_hand import (DEFAULT_RULES, PLAYER1, PLAYER2, TIE, UNKNOWN, HandCategoryEvaluator, RankingRules,
                       build_default_evaluators, compare_hands, compare_partial_hands,
                       compare_partial_hands_brute_force, compare_with_evaluators, score_hand)
from hand_utils import HandSummary


class AllRed(HandCategoryEvaluator):
    category_rank = 100

    def evaluate(self, summary: HandSummary):
        if all(card.suit in {"H", "D"} for card in summary.cards):
            return (self.category_rank, summary.sorted_ranks_desc)
        return None


class Counting(HandCategoryEvaluator):
    # Matches everything as high card and counts how often it runs.
    category_rank = 1
    uses_suits = False

    def __init__(self) -> None:
        self.calls = 0

    def evaluate(self, summary: HandSummary):
        self.calls += 1
        return (self.category_rank, summary.sorted_ranks_desc)


RED_HIGH = ["AH", "KD", "9H", "7D", "3H"]
PAIR_ACES = ["AS", "AC", "KS", "7C", "2D"]


class TestPart4ExtensibleDesignExtra(unittest.TestCase):
    def test_default_order_is_explicit_and_strongest_first(self):
        self.assertEqual([6, 5, 4, 3, 2, 1], [rule.category_rank for rule in DEFAULT_RULES.evaluators])

    def test_new_rule_position_comes_from_its_rank_not_list_position(self):
        rules = [*build_default_evaluators(), AllRed()]            # appended last, still checked first
        self.assertEqual(PLAYER1, compare_with_evaluators(RED_HIGH, PAIR_ACES, rules))
        self.assertEqual(PLAYER2, compare_hands(RED_HIGH, PAIR_ACES))   # default rules unchanged

    def test_duplicate_or_empty_rule_sets_are_rejected(self):
        with self.assertRaises(ValueError):
            RankingRules([*build_default_evaluators(), Counting()])  # two rules with category_rank 1
        with self.assertRaises(ValueError):
            RankingRules([])

    def test_hand_no_rule_matches_raises(self):
        with self.assertRaises(ValueError):
            score_hand(PAIR_ACES, [AllRed()])

    def test_each_distinct_hand_is_scored_once(self):
        counter = Counting()
        rules = RankingRules([counter])
        for _ in range(100):
            rules.compare(RED_HIGH, PAIR_ACES)
        self.assertEqual(2, counter.calls)

    def test_card_order_does_not_create_a_new_cache_entry(self):
        counter = Counting()
        rules = RankingRules([counter])
        rules.score(RED_HIGH)
        rules.score(list(reversed(RED_HIGH)))
        self.assertEqual(1, counter.calls)

    def test_plain_evaluator_lists_also_reuse_the_cache(self):
        counter = Counting()
        for _ in range(50):
            compare_with_evaluators(RED_HIGH, PAIR_ACES, [counter])
        self.assertEqual(2, counter.calls)

    def test_rule_sets_do_not_share_cached_scores(self):
        self.assertEqual(1, score_hand(RED_HIGH)[0])
        self.assertEqual(100, score_hand(RED_HIGH, [AllRed(), *build_default_evaluators()])[0])
        self.assertEqual(1, score_hand(RED_HIGH)[0])

    def test_tiny_cache_still_gives_correct_answers(self):
        rules = RankingRules(build_default_evaluators(), cache_size=1)
        hands = [RED_HIGH, PAIR_ACES, ["2H", "2D", "2C", "3S", "3D"]]
        for a in hands:
            for b in hands:
                self.assertEqual(compare_hands(a, b), rules.compare(a, b))

    def test_custom_rules_default_to_using_suits(self):
        self.assertTrue(RankingRules([AllRed(), *build_default_evaluators()]).uses_suits)
        self.assertFalse(DEFAULT_RULES.uses_suits)

    def test_partial_hands_with_a_suit_rule_use_real_cards(self):
        # Player 2 holds three aces. Default rules: player 1's best is a pair, so player 2 wins regardless.
        # With "all red" on top, a red fifth card wins for player 1, a black one loses: unknown.
        rules = [AllRed(), *build_default_evaluators()]
        partial, trip_aces = RED_HIGH[:4], ["AS", "AC", "AD", "7C", "2D"]
        self.assertEqual(PLAYER2, compare_partial_hands(partial, trip_aces))
        self.assertEqual(UNKNOWN, compare_partial_hands(partial, trip_aces, evaluators=rules))
        self.assertEqual(compare_partial_hands_brute_force(partial, trip_aces, evaluators=rules),
                         compare_partial_hands(partial, trip_aces, evaluators=rules))

    def test_rank_shortcut_still_used_for_suit_blind_custom_rules(self):
        class FiveDistinctHigh(HandCategoryEvaluator):            # suit-blind custom rule, ranked above quads
            category_rank = 7
            uses_suits = False

            def evaluate(self, summary):
                ranks = summary.sorted_ranks_desc
                return (7, ranks) if len(set(ranks)) == 5 and ranks[0] == 14 else None

        rules = [FiveDistinctHigh(), *build_default_evaluators()]
        self.assertEqual(PLAYER1, compare_with_evaluators(RED_HIGH, ["2H", "2D", "2C", "2S", "3D"], rules))
        self.assertEqual(compare_partial_hands_brute_force(["AH", "KD", "9C", "7S"], ["2H", "2D", "2C", "2S"],
                                                           evaluators=rules),
                         compare_partial_hands(["AH", "KD", "9C", "7S"], ["2H", "2D", "2C", "2S"], evaluators=rules))

    def test_public_functions_keep_their_part_2_and_3_behavior(self):
        self.assertEqual(TIE, compare_hands(["AH", "AD", "KC", "7S", "2D"], ["AS", "AC", "KD", "7H", "2C"]))
        self.assertEqual(PLAYER1, compare_partial_hands(["AH", "AD", "AC", "AS"], ["KH", "KD", "KC", "2S", "2D"]))


if __name__ == "__main__":
    unittest.main()
