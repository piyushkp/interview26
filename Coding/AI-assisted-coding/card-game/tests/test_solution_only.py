# NEW FILE: adversarial, cross-check and scale tests added for the Staff-level prompt.
"""Solution-only tests: boundaries, legality, repeated calls, exhaustive cross-check and scale."""

import random
import time
import unittest
from functools import lru_cache
from itertools import combinations
from typing import List

from card_game import CardGame
from deck import Card, Suit, create_deck, shuffle_deck
from solver import Solver


def exhaustive_max_turns(deck: List[Card], rows: int, cols: int, target: int) -> int:
    """Backtracking over every move sequence: the true maximum number of turns.

    Mirrors CardGame: the grid fills positions in order, popping from the end of the deck.
    """
    values = [card.value for card in deck]
    size = rows * cols

    def refill(grid: List[int], deck_len: int):
        for pos in range(size):
            if grid[pos] == 0 and deck_len:
                deck_len -= 1
                grid[pos] = values[deck_len]
        return grid, deck_len

    @lru_cache(maxsize=None)
    def best(grid: tuple, deck_len: int) -> int:
        cells = [(pos, value) for pos, value in enumerate(grid) if value]
        top = 0
        for a, b, c in combinations(cells, 3):
            if a[1] + b[1] + c[1] != target:
                continue
            after = list(grid)
            for pos, _ in (a, b, c):
                after[pos] = 0
            after, left = refill(after, deck_len)
            top = max(top, 1 + best(tuple(after), left))
        return top

    start, left = refill([0] * size, len(values))
    return best(tuple(start), left)


class SolutionOnlyTest(unittest.TestCase):

    def test_values_above_25_do_not_crash(self) -> None:
        # Adversarial: the histogram used to be sized for values up to 25 only.
        game = CardGame(grid_rows=3, grid_cols=4, max_value=30, target_sum=46, seed=1)
        self.assertGreater(Solver(game).play_game_optimized(), 0)
        self.assertFalse(game.has_valid_move())

    def test_empty_and_two_card_grids(self) -> None:
        for deck in ([], [Card(7, Suit.CLUBS), Card(8, Suit.HEARTS)]):
            for play in ("find_triple", "play_game", "play_game_optimized"):
                game = CardGame(grid_rows=1, grid_cols=3, deck=deck)
                result = getattr(Solver(game), play)()
                self.assertIn(result, (None, 0), f"{play} on {len(deck)} cards")

    def test_moves_are_legal_and_cards_conserved(self) -> None:
        game = CardGame(grid_rows=10, grid_cols=10, max_value=25, target_sum=39, seed=3)
        turns = Solver(game).play_game_optimized()
        self.assertEqual(len(game.history), turns)
        for move in game.history:
            self.assertEqual(len(move), 3)
            self.assertEqual(sum(card.value for card in move), 39)
        played = [card for move in game.history for card in move]
        on_board = game.get_grid_cards()
        self.assertEqual(len(set(played + on_board)), len(played) + len(on_board), "a card was reused")
        self.assertEqual(len(played) + len(on_board) + game.cards_remaining_in_deck(), 100)

    def test_second_call_after_game_over_is_a_no_op(self) -> None:
        game = CardGame(seed=42)
        solver = Solver(game)
        solver.play_game_optimized()
        grid, history = game.get_grid(), game.history
        self.assertEqual(solver.play_game_optimized(), 0)
        self.assertEqual(solver.play_game(), 0)
        self.assertEqual((game.get_grid(), game.history), (grid, history))

    def test_find_triple_does_not_mutate_the_game(self) -> None:
        game = CardGame(seed=42)
        before = (game.get_grid(), game.cards_remaining_in_deck(), game.turns_played)
        Solver(game).find_triple()
        after = (game.get_grid(), game.cards_remaining_in_deck(), game.turns_played)
        self.assertEqual(before, after)

    def test_heuristics_never_beat_exhaustive_on_small_grids(self) -> None:
        # Cross-check: both players are legal, end stuck, and never exceed the true maximum.
        for max_value, target in ((6, 10), (9, 15)):
            for seed in range(50):
                deck = shuffle_deck(create_deck(max_value), seed=seed)
                best = exhaustive_max_turns(deck, 2, 3, target)
                for play in ("play_game", "play_game_optimized"):
                    game = CardGame(grid_rows=2, grid_cols=3, deck=deck, target_sum=target)
                    turns = getattr(Solver(game), play)()
                    self.assertLessEqual(turns, best, f"{play} seed {seed}")
                    self.assertFalse(game.has_valid_move(), f"{play} seed {seed}")

    def test_scale_100k_card_deck(self) -> None:
        rng = random.Random(7)
        deck = [Card(rng.randint(1, 25), rng.choice(list(Suit))) for _ in range(100_000)]
        game = CardGame(grid_rows=10, grid_cols=10, deck=deck, target_sum=39)
        start = time.perf_counter()
        turns = Solver(game).play_game_optimized()
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 10, "generous bound; measured about 0.7 s")
        self.assertFalse(game.has_valid_move())
        left = len(game.get_grid()) + game.cards_remaining_in_deck()
        self.assertEqual(3 * turns + left, 100_000)


if __name__ == "__main__":
    unittest.main()
