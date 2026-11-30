# NEW FILE: adversarial, cross-check and scale tests added for Part 4.
import os
import random
import sys
import time

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "solution", "src"))
import unittest

from maze import Maze
from mazes import get_key_backtrack_maze
from solver import Solver
from helpers import assert_valid_path


class Part4KeysExtraTests(unittest.TestCase):
    def test_backtrack_path_is_shortest(self) -> None:
        # S, down twice to the key, back up twice through S, then right through the door to E:
        # 10 cells, with (2, 1) and S each visited twice.
        self.assertEqual(len(Solver(get_key_backtrack_maze()).solve()), 10)

    def test_wrong_key_does_not_open_the_door(self) -> None:
        self.assertIsNone(Solver(Maze(["SbAE"])).solve())

    def test_keys_in_order_and_a_key_behind_its_own_door(self) -> None:
        self.assertEqual(len(Solver(Maze(["SaAbBE"])).solve()), 6)
        self.assertIsNone(Solver(Maze(["SAaE"])).solve())

    def test_one_way_cell_and_door_together(self) -> None:
        maze = Maze(["S>aAE"])
        path = Solver(maze).solve()
        assert_valid_path(self, maze, path)
        self.assertIsNone(Solver(Maze(["Sa<AE"])).solve())          # "<" blocks moving right

    def test_solve4_matches_part2_solve_without_keys(self) -> None:
        rng = random.Random(31)
        for _ in range(200):
            rows, cols = rng.randint(1, 6), rng.randint(2, 6)
            grid = [[rng.choice("...#><") for _ in range(cols)] for _ in range(rows)]
            (sr, sc), (er, ec) = rng.sample([(r, c) for r in range(rows) for c in range(cols)], 2)
            grid[sr][sc], grid[er][ec] = "S", "E"
            solver = Solver(Maze(["".join(row) for row in grid]))
            part2, part4 = solver.solve(), solver.solve4()   # no keys, so solve() is Part 2's BFS
            self.assertEqual(None if part2 is None else len(part2),
                             None if part4 is None else len(part4))

    def test_random_mazes_with_keys_match_brute_force(self) -> None:
        rng = random.Random(23)
        cells = "....#ab>AB"
        for _ in range(200):
            rows, cols = rng.randint(1, 3), rng.randint(2, 4)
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

    def test_scale_100k_cells_with_keys(self) -> None:
        rows, cols = 320, 320
        grid = [["."] * cols for _ in range(rows)]
        grid[0][0], grid[-1][-1] = "S", "E"
        for i, key in enumerate("abc"):
            grid[rows - 1][i * 10] = key                             # keys along the far edge
        for c in range(cols):
            grid[rows // 2][c] = "#"
        grid[rows // 2][cols - 1] = "A"                              # one door across the middle
        maze = Maze(["".join(row) for row in grid])
        start = time.perf_counter()
        path = Solver(maze).solve()
        self.assertLess(time.perf_counter() - start, 10, "generous bound")
        self.assertIsNone(path)                                       # key a is behind the door
        grid[0][5] = "a"                                              # now a key on S's side
        maze = Maze(["".join(row) for row in grid])
        path = Solver(maze).solve()
        assert_valid_path(self, maze, path)


if __name__ == "__main__":
    unittest.main()
