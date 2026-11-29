"""Tests for Solver."""

import unittest

from card_game import CardGame
# NEW: cards for the no-triple test.
from deck import Card, Suit
from solver import Solver


class SolverTest(unittest.TestCase):

    def test_find_triple(self) -> None:
        game = CardGame(seed=42)
        solver = Solver(game)
        # UNCOMMENTED (original test_solver.py lines 14-17)
        triple = solver.find_triple()
        self.assertIsNotNone(triple, "should find a triple")
        cards = [game.get_grid()[p] for p in triple]
        self.assertEqual(sum(c.value for c in cards), 15)

    def test_play_game(self) -> None:
        game = CardGame(seed=42)
        solver = Solver(game)
        # UNCOMMENTED (original test_solver.py lines 22-24)
        turns = solver.play_game()
        self.assertGreater(turns, 0, "should play at least one turn")
        self.assertFalse(game.has_valid_move(), "game should end with no valid moves")

    def test_play_game_optimized(self) -> None:
        # UNCOMMENTED (original test_solver.py lines 26-34)
        total_turns = 0
        trials = 30
        for seed in range(trials):
            game = CardGame(grid_rows=10, grid_cols=10, max_value=25, target_sum=39, seed=seed)
            solver = Solver(game)
            total_turns += solver.play_game_optimized()
        average = total_turns / trials
        self.assertGreaterEqual(average, 32, "optimized should average at least 32 turns")

    def test_no_triple(self) -> None:
        # NEW: no valid group leaves a settled game.
        game = CardGame(grid_rows=1, grid_cols=3, deck=[
            Card(1, Suit.CLUBS),
            Card(1, Suit.DIAMONDS),
            Card(1, Suit.HEARTS),
        ])
        solver = Solver(game)
        self.assertIsNone(solver.find_triple())
        self.assertEqual(solver.play_game(), 0)


if __name__ == "__main__":
    unittest.main()
