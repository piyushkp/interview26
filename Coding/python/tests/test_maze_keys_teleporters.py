import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from maze_keys_teleporters import shortest_path, shortest_route  # noqa: E402


def g(*rows):
    return [list(row) for row in rows]


class ShortestPathTest(unittest.TestCase):
    def test_examples(self):
        self.assertEqual(shortest_path(g("S..#.", ".#a#.", ".#A..", "...#E")), 7)
        self.assertEqual(shortest_path(g("S.1#1.E", ".#.#.#.", "...#...")), 4)
        self.assertEqual(shortest_path(g("S1E", "###", "1..")), 4)

    def test_route_matches_moves(self):
        moves, route = shortest_route(g("S1E", "###", "1.."))
        self.assertEqual(moves, len(route))
        self.assertEqual(route, [((0, 1), (2, 0)), ((2, 1), (2, 1)),
                                 ((2, 0), (0, 1)), ((0, 2), (0, 2))])
        self.assertEqual(shortest_route(g("S#E")), (-1, []))

    def test_adjacent_and_unreachable(self):
        self.assertEqual(shortest_path(g("SE")), 1)
        self.assertEqual(shortest_path(g("S#E")), -1)

    def test_door_without_key_is_a_wall(self):
        self.assertEqual(shortest_path(g("SAE")), -1)
        self.assertEqual(shortest_path(g("SbAE")), -1)    # wrong key

    def test_backtrack_for_key(self):
        # Key is behind the start: go left 1, back right 2, through the door, onto E.
        self.assertEqual(shortest_path(g("aS.AE")), 5)

    def test_two_keys_in_order(self):
        self.assertEqual(shortest_path(g("SaAbBE")), 5)

    def test_key_e_opens_nothing(self):
        self.assertEqual(shortest_path(g("Se.E")), 3)

    def test_teleport_lands_on_twin_and_retriggers_only_when_stepped_on(self):
        # Stepping onto the 1 jumps to (2, 0). Step right, then back onto that 1 to land on
        # (0, 1) again (move 3), and walk right to E: 5 moves.
        self.assertEqual(shortest_path(g("S1.E", "#..#", "1..#")), 5)

    def test_teleport_to_key_region(self):
        # Key a sits beside the far twin; the door below that twin needs it.
        # Jump (1), key (2), jump back (3), S (4), jump (5), door (6), down (7), left x4 (11).
        self.assertEqual(shortest_path(g("S1#a1", "####A", "E....")), 11)

    def test_all_states_explored_when_unreachable_is_fast(self):
        rows = [["."] * 30 for _ in range(30)]
        rows[0][0], rows[29][29] = "S", "E"
        rows[28][29], rows[29][28] = "#", "#"
        for i, k in enumerate("abcdef"):
            rows[2 + i][0] = k
        for i, d in enumerate("ABCDF"):                   # no door uses the letter E
            rows[10][20 + i] = d
        start = time.perf_counter()
        self.assertEqual(shortest_path(rows), -1)
        self.assertLess(time.perf_counter() - start, 2)


if __name__ == "__main__":
    unittest.main()
