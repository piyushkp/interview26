# NEW FILE: adversarial rendering tests added for Part 1.
import os
import sys

# NEW: lets this file run directly (python3 tests/test_x.py); run.sh's PYTHONPATH still takes priority.
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "solution", "src"))
import unittest

from maze import Maze, Position
from mazes import get_render_maze


class Part1RenderingExtraTests(unittest.TestCase):
    def test_empty_path_leaves_maze_unchanged(self) -> None:
        maze = get_render_maze()
        self.assertEqual(maze.render_with_path([]), maze.render())

    def test_special_cells_keep_their_characters(self) -> None:
        # One-way arrows, keys and doors (used in Parts 3 and 4) are not overwritten.
        maze = Maze(["S>aA.E"])
        path = [Position(0, c) for c in range(6)]
        self.assertEqual(maze.render_with_path(path), ["S>aA*E"])

    def test_render_does_not_change_the_maze(self) -> None:
        maze = get_render_maze()
        before = maze.render()
        maze.render_with_path([Position(1, 2), Position(1, 3)])
        self.assertEqual(maze.render(), before)


if __name__ == "__main__":
    unittest.main()
