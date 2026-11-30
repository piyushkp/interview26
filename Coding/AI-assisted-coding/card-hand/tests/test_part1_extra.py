# NEW FILE: adversarial tests added for Part 1.
from __future__ import annotations

import unittest

from hand_utils import FULL_DECK, RANK_TO_VALUE, parse_card, summarize_hand


class TestPart1ParsingExtra(unittest.TestCase):
    def test_every_card_in_the_deck_parses_back_to_itself(self):
        for text in FULL_DECK:
            card = parse_card(text)
            self.assertEqual((RANK_TO_VALUE[text[:-1]], text[-1], text), (card.rank, card.suit, card.text))

    def test_ten_in_every_suit(self):
        self.assertEqual([(10, s) for s in "HDCS"], [(parse_card(f"10{s}").rank, parse_card(f"10{s}").suit)
                                                      for s in "HDCS"])

    def test_lowercase_is_normalized(self):
        self.assertEqual(("QS", 12), (parse_card("qs").text, parse_card("qs").rank))
        self.assertEqual("10H", parse_card("10h").text)

    def test_extra_characters_in_the_rank_are_rejected(self):
        for bad in ["AKH", "100H", "1H", "01H", "1OH", "11H"]:
            with self.assertRaises(ValueError, msg=bad):
                parse_card(bad)

    def test_bad_suit_or_too_short_is_rejected(self):
        for bad in ["", "H", "A", "10", "AX", "10X"]:
            with self.assertRaises(ValueError, msg=bad):
                parse_card(bad)

    def test_ten_counts_correctly_in_a_hand_summary(self):
        summary = summarize_hand(["10H", "10D", "JC", "9S", "2D"])
        self.assertEqual(((10, 2), (11, 1), (9, 1), (2, 1)), summary.rank_counts)
        self.assertEqual((11, 10, 10, 9, 2), summary.sorted_ranks_desc)

    def test_ten_ranks_between_nine_and_jack(self):
        self.assertLess(parse_card("9H").rank, parse_card("10H").rank)
        self.assertLess(parse_card("10H").rank, parse_card("JH").rank)

    def test_duplicate_ten_is_caught_even_with_different_case(self):
        with self.assertRaises(ValueError):
            summarize_hand(["10H", "10h", "2C", "3D", "4S"])


if __name__ == "__main__":
    unittest.main()
