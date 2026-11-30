# NEW FILE: adversarial tests added for Part 1.
from __future__ import annotations

import unittest

from engine import begin_round, is_legal_pick, play_round
from pieces import Mark
from tests.test_helpers import p


class TestPart1LegalityExtra(unittest.TestCase):
    def test_same_card_three_times_is_rejected_even_when_the_sum_is_15(self):
        five = p(5, Mark.SUN)
        self.assertFalse(is_legal_pick([five, p(1, Mark.MOON), p(9, Mark.STAR)], [five, five, five]))

    def test_equal_amounts_with_different_marks_are_three_real_cards(self):
        shown = [p(5, Mark.SUN), p(5, Mark.MOON), p(5, Mark.STAR)]
        self.assertTrue(is_legal_pick(shown, list(shown)))

    def test_order_does_not_matter_and_size_must_be_three(self):
        shown = [p(2, Mark.SUN), p(4, Mark.MOON), p(9, Mark.STAR), p(6, Mark.CLOUD)]
        self.assertTrue(is_legal_pick(shown, [shown[2], shown[0], shown[1]]))
        self.assertFalse(is_legal_pick(shown, [shown[2], shown[3]]))                 # 2 cards, 15
        self.assertFalse(is_legal_pick(shown, [shown[0], shown[1], shown[2], shown[3]]))

    def test_check_does_not_change_its_inputs(self):
        shown = [p(2, Mark.SUN), p(4, Mark.MOON), p(9, Mark.STAR)]
        picked = list(shown)
        is_legal_pick(shown, picked)
        self.assertEqual(([p(2, Mark.SUN), p(4, Mark.MOON), p(9, Mark.STAR)], 3), (shown, len(picked)))

    def test_game_rejects_a_chooser_that_invents_a_card(self):
        state = begin_round(seed=1)
        on_table = {(c.amount, c.mark) for c in state.visible}
        fake = next(p(a, m) for a in range(1, 10) for m in Mark if (a, m) not in on_table)
        rest = [c for c in state.visible if c.amount + fake.amount < 15]

        def cheater(visible, reserve):
            for c in rest:
                need = 15 - fake.amount - c.amount
                if 1 <= need <= 9:
                    return [fake, c, p(need, c.mark)]
            return None

        # The legality check must stop it ("illegal pick"); before the fix it got as far as
        # removing cards and failed there instead.
        with self.assertRaisesRegex(ValueError, "illegal pick"):
            play_round(cheater, seed=1)


if __name__ == "__main__":
    unittest.main()
