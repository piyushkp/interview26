# NEW FILE: adversarial tests added for Part 4.
from __future__ import annotations

import copy
import random
import unittest

from recommenders import (pick_best_suggestion, pick_best_suggestion_brute_force,
                          pick_random_suggestion, recommendation_score)
from social_graph import Network


def sample_network() -> Network:
    g = Network()
    for a, b in [("alice", "bob"), ("alice", "carol"), ("bob", "dave"),
                 ("bob", "erin"), ("carol", "dave"), ("dave", "frank")]:
        g.add_friendship(a, b)
    return g


def random_network(rng: random.Random, n: int, p: float) -> Network:
    g = Network()
    for i in range(n):
        g.add_person(f"u{i}")
    for i in range(n):
        for j in range(i + 1, n):
            if rng.random() < p:
                g.add_friendship(f"u{i}", f"u{j}")
    return g


class TestPart4BestExtra(unittest.TestCase):
    def test_unknown_target_returns_none(self):
        self.assertIsNone(pick_best_suggestion(sample_network(), "zoe"))

    def test_score_beats_alphabetical_order(self):
        g = Network()
        g.add_friendship("t", "f1")
        g.add_friendship("t", "f2")
        g.add_friendship("f1", "zed")
        g.add_friendship("f2", "zed")
        g.add_friendship("f1", "amy")
        self.assertEqual(pick_best_suggestion(g, "t"), "zed")             # 2 beats amy's 1

    def test_tie_break_is_string_order_not_insertion_order(self):
        g = Network()
        g.add_friendship("t", "f")
        for name in ["zed", "Bob", "amy"]:                                 # "B" < "a" in string order
            g.add_friendship("f", name)
        self.assertEqual(pick_best_suggestion(g, "t"), "Bob")

    def test_no_mutual_friends_returns_smallest_valid_user(self):
        g = Network()
        g.add_friendship("t", "a")
        g.add_person("m")
        g.add_person("c")
        self.assertEqual(pick_best_suggestion(g, "t"), "c")                # score 0, still valid

    def test_target_with_no_friends_gets_smallest_other_user(self):
        g = sample_network()
        g.add_person("aaron")
        self.assertEqual(pick_best_suggestion(g, "aaron"), "alice")

    def test_never_returns_self_or_a_friend_with_many_mutuals(self):
        g = Network()
        for x in ["m1", "m2", "m3"]:
            g.add_friendship("a", x)
            g.add_friendship("b", x)
        g.add_friendship("a", "b")
        g.add_friendship("m1", "c")
        self.assertEqual(pick_best_suggestion(g, "a"), "c")                # not b (friend, 3 mutuals)

    def test_matches_brute_force_on_random_graphs(self):
        rng = random.Random(11)
        for _ in range(300):
            g = random_network(rng, rng.randint(1, 10), rng.choice([0.1, 0.3, 0.6]))
            for target in g.all_user_ids():
                self.assertEqual(pick_best_suggestion(g, target),
                                 pick_best_suggestion_brute_force(g, target))

    def test_never_scores_below_the_random_baseline(self):
        rng = random.Random(5)
        for _ in range(100):
            g = random_network(rng, 12, 0.25)
            for target in g.all_user_ids():
                best = pick_best_suggestion(g, target)
                pick = pick_random_suggestion(g, target, random.Random(rng.random()))
                if pick is None:
                    self.assertIsNone(best)
                else:
                    self.assertGreaterEqual(recommendation_score(g, target, best),
                                            recommendation_score(g, target, pick))

    def test_does_not_change_the_graph(self):
        g = sample_network()
        before = copy.deepcopy(g._people)
        pick_best_suggestion(g, "alice")
        self.assertEqual(before, g._people)


if __name__ == "__main__":
    unittest.main()
