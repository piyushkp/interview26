# NEW FILE: adversarial tests added for Part 1.
from __future__ import annotations

import copy
import unittest

from recommenders import is_valid_suggestion
from social_graph import Network


def sample_network() -> Network:
    g = Network()
    for a, b in [("alice", "bob"), ("alice", "carol"), ("bob", "dave"),
                 ("bob", "erin"), ("carol", "dave"), ("dave", "frank")]:
        g.add_friendship(a, b)
    return g


class TestPart1ValidationExtra(unittest.TestCase):
    def test_self_hidden_among_valid_candidates_is_rejected(self):
        g = sample_network()
        self.assertFalse(is_valid_suggestion(g, "alice", ["dave", "erin", "alice"]))

    def test_unknown_candidate_is_rejected(self):
        g = sample_network()
        self.assertFalse(is_valid_suggestion(g, "alice", ["zoe"]))
        self.assertFalse(is_valid_suggestion(g, "alice", ["dave", "Dave"]))      # IDs are case-sensitive

    def test_unknown_target_is_rejected(self):
        g = sample_network()
        self.assertFalse(is_valid_suggestion(g, "zoe", ["dave"]))
        self.assertFalse(is_valid_suggestion(g, "zoe", []))

    def test_friend_later_in_the_list_is_rejected(self):
        g = sample_network()
        self.assertFalse(is_valid_suggestion(g, "alice", ["dave", "erin", "carol"]))

    def test_duplicate_that_is_not_adjacent_is_rejected(self):
        g = sample_network()
        self.assertFalse(is_valid_suggestion(g, "alice", ["dave", "erin", "dave"]))

    def test_empty_list_is_valid(self):
        g = sample_network()
        self.assertTrue(is_valid_suggestion(g, "alice", []))

    def test_user_with_no_friends_can_give_and_receive_suggestions(self):
        g = sample_network()
        g.add_person("zoe")
        self.assertTrue(is_valid_suggestion(g, "alice", ["zoe"]))
        self.assertTrue(is_valid_suggestion(g, "zoe", ["alice", "bob"]))
        self.assertFalse(is_valid_suggestion(g, "zoe", ["zoe"]))

    def test_friendship_counts_from_both_sides(self):
        g = sample_network()
        self.assertFalse(is_valid_suggestion(g, "dave", ["frank"]))
        self.assertFalse(is_valid_suggestion(g, "frank", ["dave"]))

    def test_check_does_not_change_its_inputs(self):
        g = sample_network()
        before = copy.deepcopy(g._people)
        suggested = ["dave", "erin", "alice"]
        is_valid_suggestion(g, "alice", suggested)
        self.assertEqual((before, ["dave", "erin", "alice"]), (g._people, suggested))


if __name__ == "__main__":
    unittest.main()
