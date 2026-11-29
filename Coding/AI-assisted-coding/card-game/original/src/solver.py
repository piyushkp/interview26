"""You'll implement this."""

from typing import List, Optional

from card_game import CardGame


class Solver:
    """Plays the card game, maximizing the number of turns."""

    def __init__(self, game: CardGame):
        self.game = game

    def find_triple(self) -> Optional[List[int]]:
        pass

    def play_game(self) -> int:
        pass

    def play_game_optimized(self) -> int:
        pass
