# NEW FILE: adversarial tests added for Part 3.
from __future__ import annotations

import copy
import random
import unittest

from recommenders import is_valid_suggestion, recommendation_score
from social_graph import Network


def sample_network() -> Network:
    g = Network()
    for a, b in [("alice", "bob"), ("alice", "carol"), ("bob", "dave"),
                 ("bob", "erin"), ("carol", "dave"), ("dave", "frank")]:
        g.add_friendship(a, b)
    return g


class TestPart3ScoringExtra(unittest.TestCase):
    def test_one_mutual_friend(self):
        g = sample_network()
        self.assertEqual(recommendation_score(g, "alice", "erin"), 1)     # via bob

    def test_score_is_symmetric(self):
        g = sample_network()
        self.assertEqual(recommendation_score(g, "dave", "alice"), 2)

    def test_friend_of_friend_of_friend_scores_zero(self):
        g = sample_network()
        self.assertEqual(recommendation_score(g, "alice", "frank"), 0)    # 3 hops away

    def test_friends_with_many_mutuals_still_score_zero(self):
        g = Network()
        for x in ["m1", "m2", "m3"]:
            g.add_friendship("a", x)
            g.add_friendship("b", x)
        g.add_friendship("a", "b")
        self.assertEqual(recommendation_score(g, "a", "b"), 0)

    def test_unknown_users_score_zero(self):
        g = sample_network()
        self.assertEqual(recommendation_score(g, "alice", "zoe"), 0)
        self.assertEqual(recommendation_score(g, "zoe", "alice"), 0)

    def test_user_with_no_friends_scores_zero(self):
        g = sample_network()
        g.add_person("zoe")
        self.assertEqual(recommendation_score(g, "alice", "zoe"), 0)
        self.assertEqual(recommendation_score(g, "zoe", "alice"), 0)

    def test_matches_a_plain_count_on_random_graphs(self):
        rng = random.Random(3)
        for _ in range(200):
            g = Network()
            n = rng.randint(2, 9)
            ids = [f"u{i}" for i in range(n)]
            for u in ids:
                g.add_person(u)
            for i in range(n):
                for j in range(i + 1, n):
                    if rng.random() < 0.4:
                        g.add_friendship(ids[i], ids[j])
            for a in ids:
                for b in ids:
                    expected = 0
                    if is_valid_suggestion(g, a, [b]):
                        expected = sum(1 for m in ids
                                       if m in g.get_person(a).connections and m in g.get_person(b).connections)
                    self.assertEqual(recommendation_score(g, a, b), expected)

    def test_does_not_change_the_graph(self):
        g = sample_network()
        before = copy.deepcopy(g._people)
        recommendation_score(g, "alice", "dave")
        self.assertEqual(before, g._people)


if __name__ == "__main__":
    unittest.main()
