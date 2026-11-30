# NEW FILE: adversarial and cross-check tests added for Part 3.
import os
import random
import sys

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "solution", "src"))
import unittest

from maze import Maze, Position
from solver import Solver
from helpers import assert_valid_path


class Part3DirectionalExtraTests(unittest.TestCase):
    def test_arrow_cannot_be_entered_or_left_sideways(self) -> None:
        maze = Maze(["S#.", ".>E", "..#"])
        neighbors = set(maze.get_neighbors(Position(1, 1)))
        self.assertEqual(neighbors, {Position(1, 2)})              # only right out of ">"
        self.assertFalse(maze.is_valid_move(Position(2, 1), Position(1, 1)))  # not up into it
        self.assertTrue(maze.is_valid_move(Position(1, 0), Position(1, 1)))   # right into it

    def test_left_arrow_mirrors_right_arrow(self) -> None:
        self.assertEqual(len(Solver(Maze(["E<S"])).solve()), 3)
        self.assertIsNone(Solver(Maze(["S<E"])).solve())

    def test_detour_when_the_short_way_is_one_way_against_you(self) -> None:
        maze = Maze(["S<.E", "....",])
        path = Solver(maze).solve()
        assert_valid_path(self, maze, path)
        self.assertEqual(len(path), 6)                              # down, right x3, up

    def test_random_mazes_with_arrows_follow_the_helper_rules(self) -> None:
        rng = random.Random(11)
        cells = "....##><"
        for _ in range(300):
            rows, cols = rng.randint(2, 5), rng.randint(2, 5)
            grid = [[rng.choice(cells) for _ in range(cols)] for _ in range(rows)]
            (sr, sc), (er, ec) = rng.sample([(r, c) for r in range(rows) for c in range(cols)], 2)
            grid[sr][sc], grid[er][ec] = "S", "E"
            maze = Maze(["".join(row) for row in grid])
            solver = Solver(maze)
            fast, slow = solver.solve(), solver.solve_brute_force()
            self.assertEqual(fast is None, slow is None, maze.render())
            if fast is not None:
                assert_valid_path(self, maze, fast)                 # independent step checker
                self.assertEqual(len(fast), len(slow), maze.render())


if __name__ == "__main__":
    unittest.main()
