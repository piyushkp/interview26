# NEW FILE: adversarial tests added for Part 2.
from __future__ import annotations

import copy
import random
import unittest

from recommenders import is_valid_suggestion, pick_random_suggestion
from social_graph import Network


def sample_network() -> Network:
    g = Network()
    for a, b in [("alice", "bob"), ("alice", "carol"), ("bob", "dave"),
                 ("bob", "erin"), ("carol", "dave"), ("dave", "frank")]:
        g.add_friendship(a, b)
    return g


def random_network(rng: random.Random) -> Network:
    g = Network()
    n = rng.randint(1, 8)
    for i in range(n):
        g.add_person(f"u{i}")
    for i in range(n):
        for j in range(i + 1, n):
            if rng.random() < 0.4:
                g.add_friendship(f"u{i}", f"u{j}")
    return g


class TestPart2BaselineExtra(unittest.TestCase):
    def test_unknown_target_returns_none(self):
        self.assertIsNone(pick_random_suggestion(sample_network(), "zoe", random.Random(0)))

    def test_only_user_in_the_graph_returns_none(self):
        g = Network()
        g.add_person("solo")
        self.assertIsNone(pick_random_suggestion(g, "solo", random.Random(0)))

    def test_exactly_one_candidate_is_always_returned(self):
        g = Network()
        g.add_friendship("a", "b")
        g.add_person("c")
        for seed in range(20):
            self.assertEqual(pick_random_suggestion(g, "a", random.Random(seed)), "c")

    def test_user_with_no_friends_can_get_anyone_else(self):
        g = sample_network()
        g.add_person("zoe")
        results = {pick_random_suggestion(g, "zoe", random.Random(s)) for s in range(200)}
        self.assertEqual(results, {"alice", "bob", "carol", "dave", "erin", "frank"})

    def test_every_valid_candidate_can_be_returned(self):
        g = sample_network()
        results = {pick_random_suggestion(g, "alice", random.Random(s)) for s in range(200)}
        self.assertEqual(results, {"dave", "erin", "frank"})

    def test_same_seed_gives_the_same_answer(self):
        g = sample_network()
        self.assertEqual(pick_random_suggestion(g, "alice", random.Random(7)),
                         pick_random_suggestion(g, "alice", random.Random(7)))

    def test_works_without_an_rng(self):
        self.assertIn(pick_random_suggestion(sample_network(), "alice"), {"dave", "erin", "frank"})

    def test_matches_validator_on_random_graphs(self):
        rng = random.Random(42)
        for _ in range(300):
            g = random_network(rng)
            target = rng.choice(g.all_user_ids())
            result = pick_random_suggestion(g, target, random.Random(rng.random()))
            any_valid = any(is_valid_suggestion(g, target, [u]) for u in g.all_user_ids())
            if result is None:
                self.assertFalse(any_valid)
            else:
                self.assertTrue(is_valid_suggestion(g, target, [result]))

    def test_does_not_change_the_graph(self):
        g = sample_network()
        before = copy.deepcopy(g._people)
        pick_random_suggestion(g, "alice", random.Random(0))
        self.assertEqual(before, g._people)


if __name__ == "__main__":
    unittest.main()
