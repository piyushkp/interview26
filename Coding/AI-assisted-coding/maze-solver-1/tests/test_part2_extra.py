# NEW FILE: adversarial, cross-check and scale tests added for Part 2.
import os
import random
import sys
import time

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "solution", "src"))
import unittest

from maze import Maze, Position
from mazes import get_anywhere_start_end_maze, get_small_maze
from solver import Solver
from helpers import assert_valid_path


def random_maze(rng: random.Random, rows: int, cols: int, wall_chance: float) -> Maze:
    grid = [["#" if rng.random() < wall_chance else "." for _ in range(cols)] for _ in range(rows)]
    cells = rng.sample([(r, c) for r in range(rows) for c in range(cols)], 2)
    (sr, sc), (er, ec) = cells
    grid[sr][sc], grid[er][ec] = "S", "E"
    return Maze(["".join(row) for row in grid])


class Part2SolverExtraTests(unittest.TestCase):
    def test_paths_are_shortest(self) -> None:
        self.assertEqual(len(Solver(get_small_maze()).solve()), 9)
        self.assertEqual(len(Solver(get_anywhere_start_end_maze()).solve()), 5)

    def test_start_next_to_end_and_no_outer_walls(self) -> None:
        self.assertEqual(Solver(Maze(["SE"])).solve(), [Position(0, 0), Position(0, 1)])
        maze = Maze(["E.", ".S"])                      # S and E on the border, no wall frame
        assert_valid_path(self, maze, Solver(maze).solve())
        self.assertEqual(len(Solver(maze).solve()), 3)

    def test_bfs_matches_brute_force_on_random_mazes(self) -> None:
        rng = random.Random(7)
        for _ in range(300):
            maze = random_maze(rng, rng.randint(1, 5), rng.randint(2, 5), 0.3)
            solver = Solver(maze)
            fast, slow = solver.solve(), solver.solve_brute_force()
            self.assertEqual(fast is None, slow is None, maze.render())
            if fast is not None:
                assert_valid_path(self, maze, fast)
                self.assertEqual(len(fast), len(slow), maze.render())

    def test_repeated_calls_and_maze_unchanged(self) -> None:
        maze = get_small_maze()
        before = maze.render()
        solver = Solver(maze)
        first = solver.solve()
        first.clear()                                  # a caller editing the result
        self.assertEqual(len(solver.solve()), 9)
        self.assertEqual(maze.render(), before)

    def test_scale_100k_cells(self) -> None:
        rows, cols = 320, 320                          # 102,400 cells, S and E in opposite corners
        grid = [["."] * cols for _ in range(rows)]
        grid[0][0], grid[-1][-1] = "S", "E"
        maze = Maze(["".join(row) for row in grid])
        start = time.perf_counter()
        path = Solver(maze).solve()
        self.assertLess(time.perf_counter() - start, 5, "generous bound; measured well under 1 s")
        self.assertEqual(len(path), rows + cols - 1)


if __name__ == "__main__":
    unittest.main()
