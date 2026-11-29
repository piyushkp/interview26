# NEW FILE: not in the original. Tests the solution-only method (solve_brute_force), scale, concurrency
# and adversarial cases.
"""Solution-only checks: BFS must match the brute force, scale, be thread-safe, and survive adversarial input."""

import os
import sys

# NEW: lets this file run directly (python3 test_x.py); run.sh's PYTHONPATH still takes priority.
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "solution", "src"))
import random
import threading
import time
import unittest

from maze import Maze, Position
from mazes import get_directional_maze, get_directional_maze_blocked, get_huge_maze, get_small_maze
from solver import Solver
from test_solver import assert_valid_path


def random_maze(rng: random.Random) -> Maze:
    rows, cols = rng.randint(1, 5), rng.randint(2, 5)
    cells = [rng.choices("#.><", weights=(30, 50, 10, 10))[0] for _ in range(rows * cols)]
    s, e = rng.sample(range(rows * cols), 2)
    cells[s], cells[e] = "S", "E"
    return Maze(["".join(cells[r * cols:(r + 1) * cols]) for r in range(rows)])


# NEW: open rows joined by one gap that alternates between the right and left ends, so the only path
# from S (top-left) to E (far end of the last row) walks every open cell. `rows` must be odd.
def winding_maze(rows: int, cols: int) -> Maze:
    grid = []
    for r in range(rows):
        if r % 2 == 0:
            grid.append("." * cols)
        else:
            gap = cols - 1 if r % 4 == 1 else 0
            grid.append("#" * gap + "." + "#" * (cols - gap - 1))
    grid[0] = "S" + grid[0][1:]
    grid[-1] = grid[-1][:-1] + "E" if (rows // 2) % 2 == 0 else "E" + grid[-1][1:]
    return Maze(grid)


class SolutionOnlyTest(unittest.TestCase):
    def test_bfs_matches_brute_force(self) -> None:  # X1
        rng = random.Random(11)
        reachable = 0
        for _ in range(1500):
            maze = random_maze(rng)
            solver = Solver(maze)
            fast, brute = solver.solve(), solver.solve_brute_force()
            self.assertEqual(fast is None, brute is None, maze.render())
            if fast is not None:
                reachable += 1
                assert_valid_path(self, maze, fast)
                assert_valid_path(self, maze, brute)
                self.assertEqual(len(fast), len(brute), maze.render())
        self.assertGreater(reachable, 300)  # both branches are well exercised

    def test_brute_force_edge_cases(self) -> None:  # X2
        self.assertIsNone(Solver(get_directional_maze_blocked()).solve_brute_force())
        self.assertEqual(len(Solver(get_directional_maze()).solve_brute_force()), 9)
        self.assertEqual(len(Solver(get_small_maze()).solve_brute_force()), 9)
        self.assertEqual(Solver(Maze(["SE"])).solve_brute_force(), [Position(0, 0), Position(0, 1)])
        self.assertIsNone(Solver(Maze(["S#E"])).solve_brute_force())

    def test_scale_300x300(self) -> None:  # X3
        maze = get_huge_maze(300, seed=7)
        start = time.time()
        path = Solver(maze).solve()
        elapsed = time.time() - start
        assert_valid_path(self, maze, path)
        self.assertLess(elapsed, 2.0, f"took {elapsed:.2f}s")

    def test_concurrent_solves_are_consistent(self) -> None:  # X4
        maze = get_huge_maze(100, seed=42)
        expected = Solver(maze).solve()
        results = []

        def worker() -> None:
            for _ in range(5):
                results.append(Solver(maze).solve())

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(results), 40)
        self.assertTrue(all(r == expected for r in results))
        self.assertEqual(maze.render(), get_huge_maze(100, seed=42).render())  # the shared maze is untouched

    # NEW: a second S or E is plain floor; the first one in reading order is the real one.
    def test_duplicate_start_or_end_uses_first_in_reading_order(self) -> None:  # X5
        solver = Solver(Maze(["E..S.E"]))  # the later E is closer, but it is not the end
        expected = [Position(0, 3), Position(0, 2), Position(0, 1), Position(0, 0)]
        self.assertEqual(solver.solve(), expected)
        self.assertEqual(solver.solve_brute_force(), expected)
        self.assertEqual(Solver(Maze(["S.S.E"])).solve(), [Position(0, c) for c in range(5)])

    # NEW: S and E on the edge of a grid with no wall frame.
    def test_border_cells_without_a_wall_frame(self) -> None:  # X6
        self.assertEqual(Solver(Maze(["ES"])).solve(), [Position(0, 1), Position(0, 0)])  # one step left
        self.assertIsNone(Solver(Maze(["S#", "#E"])).solve())  # a diagonal step is not a move
        self.assertEqual(Solver(Maze(["S.", "#E"])).solve(), [Position(0, 0), Position(0, 1), Position(1, 1)])
        self.assertIsNone(Solver(Maze(["S.>", "##E"])).solve())  # ">" on the right edge is a dead end

    # NEW: repeated calls on one Solver give the same fresh answer and never change the input grid.
    def test_repeated_calls_give_equal_fresh_paths(self) -> None:  # X7
        grid = ["#######", "#S.>..#", "#.###.#", "#.<...#", "#.###.#", "#....E#", "#######"]
        snapshot = list(grid)
        maze = Maze(grid)
        solver = Solver(maze)
        solver.solve().clear()  # a caller editing the returned list must not affect later calls
        brute = solver.solve_brute_force()
        first, second = solver.solve(), solver.solve()
        self.assertEqual(first, second)
        self.assertIsNot(first, second)
        assert_valid_path(self, maze, first)
        self.assertEqual(len(first), 9)
        self.assertEqual(solver.solve_brute_force(), brute)
        self.assertEqual(len(brute), 9)
        self.assertEqual(grid, snapshot)
        self.assertEqual(maze.render(), snapshot)

    # NEW: 100k+ cells, the two worst cases: every cell explored, and the longest possible path.
    def test_scale_100k_cells_worst_cases(self) -> None:  # X8
        n = 320
        sealed = ["S" + "." * (n - 1)] + ["." * n] * (n - 3) + ["." * (n - 1) + "#", "." * (n - 2) + "#E"]
        maze = Maze(sealed)  # 102,400-cell open room; walls cut E off
        start = time.perf_counter()
        path = Solver(maze).solve()
        elapsed = time.perf_counter() - start
        self.assertIsNone(path)
        self.assertLess(elapsed, 3.0, f"open room took {elapsed:.2f}s")

        maze = winding_maze(319, 320)  # 102,080 cells; the path is longer than Python's recursion limit
        start = time.perf_counter()
        path = Solver(maze).solve()
        elapsed = time.perf_counter() - start
        assert_valid_path(self, maze, path)
        self.assertEqual(len(path), 160 * 320 + 159)  # 160 open rows plus the 159 gaps between them
        self.assertLess(elapsed, 3.0, f"winding maze took {elapsed:.2f}s")


if __name__ == "__main__":
    unittest.main()
