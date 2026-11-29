"""You'll implement this."""

# NEW: imports for the histogram lookahead.
from collections import defaultdict
# CHANGED (original solver.py line 3): added Dict and Tuple for the helpers.
# Old code:
# from typing import List, Optional
from typing import Dict, List, Optional, Tuple

from card_game import CardGame
# NEW: Card type for the helper signatures.
from deck import Card

# Variables used in the complexity comments below:
# n = cards on the grid, t = turns played,
# V = largest card value on the grid, T = value triples that sum to the target (T <= V^2).


class Solver:
    """Plays the card game, maximizing the number of turns."""

    def __init__(self, game: CardGame):
        self.game = game

    # CHANGED (original solver.py line 12): implemented brute-force triple search.
    # AI prompt: "In solver.py, implement `find_triple(self) -> Optional[List[int]]`. Solve
    # this with combination search over every three positions in the grid. Return the first
    # three positions whose card values sum to the target sum; equal values are fine, but each
    # position is used once. Return None when fewer than three cards remain or none match."
    # Brute force: try every group of three positions. Time O(n^3), Space O(n).
    def find_triple(self) -> Optional[List[int]]:
        grid = self.game.get_grid()
        positions = list(grid)

        # O(n^3) groups of three positions
        for i in range(len(positions)):
            for j in range(i + 1, len(positions)):
                for k in range(j + 1, len(positions)):
                    first = positions[i]
                    second = positions[j]
                    third = positions[k]
                    if (grid[first].value + grid[second].value +
                            grid[third].value == self.game.TARGET_SUM):
                        return [first, second, third]
        return None

    # CHANGED (original solver.py line 15): implemented first-found play.
    # Brute force: play the first triple found, refill, repeat. Time O(t*n^3), Space O(n).
    def play_game(self) -> int:
        turns = 0
        while True:
            triple = self.find_triple()
            if triple is None:
                return turns
            self.game.play_move(triple)
            turns += 1

    # CHANGED (original solver.py line 18): implemented histogram lookahead.
    # AI prompt: "In solver.py, implement `play_game_optimized(self) -> int`; keep every public
    # signature unchanged. The bottleneck is checking every three positions, O(n^3) per turn;
    # work on a count of cards per value instead, O(n + T*V^2) per turn. Each turn, try every
    # possible value triple and play the one that leaves the most triples on the grid. Return
    # the turn count, 0 if no triple exists. It is a greedy heuristic, not an exact maximum."
    # Optimized: greedy one-step histogram lookahead. Time O(t*(n + T*V^2)), Space O(n + V).
    def play_game_optimized(self) -> int:
        turns = 0
        while True:
            grid = self.game.get_grid()
            histogram, positions_by_value = self._build_histogram(grid)  # O(n)
            value_triples = self._value_triples(histogram)               # O(V^2)
            if not value_triples:
                return turns
            best_triple = value_triples[0]
            best_future_triples = -1
            for value_triple in value_triples:                           # T candidate moves
                for value in value_triple:
                    histogram[value] -= 1
                future_triples = self._count_value_triples(histogram)    # O(V^2) each
                for value in value_triple:
                    histogram[value] += 1
                if future_triples > best_future_triples:
                    best_future_triples = future_triples
                    best_triple = value_triple

            self.game.play_move(self._positions_for(best_triple, positions_by_value))
            turns += 1

    # NEW: count cards per value, sized by the largest value on the grid.
    # Time O(n), Space O(n + V).
    def _build_histogram(self, grid: Dict[int, Card]) -> Tuple[List[int], Dict[int, List[int]]]:
        max_value = max((card.value for card in grid.values()), default=0)
        histogram = [0] * (max_value + 1)
        positions_by_value: Dict[int, List[int]] = defaultdict(list)
        for position, card in grid.items():
            histogram[card.value] += 1
            positions_by_value[card.value].append(position)
        return histogram, positions_by_value

    # NEW: every value triple (smallest first) that the histogram can still play.
    # Time O(V^2), Space O(T).
    def _value_triples(self, histogram: List[int]) -> List[Tuple[int, int, int]]:
        triples = []
        for first, second, third in self._sum_triples(histogram):
            if first == second == third and histogram[first] < 3:
                continue
            if first == second != third and histogram[first] < 2:
                continue
            if first != second == third and histogram[second] < 2:
                continue
            triples.append((first, second, third))
        return triples

    # NEW: number of position triples the histogram can still play.
    # Time O(V^2), Space O(1).
    def _count_value_triples(self, histogram: List[int]) -> int:
        count = 0
        for first, second, third in self._sum_triples(histogram):
            if first == second == third:
                count += histogram[first] * (histogram[first] - 1) * (histogram[first] - 2) // 6
            elif first == second:
                count += histogram[first] * (histogram[first] - 1) // 2 * histogram[third]
            elif second == third:
                count += histogram[first] * histogram[second] * (histogram[second] - 1) // 2
            else:
                count += histogram[first] * histogram[second] * histogram[third]
        return count

    # NEW: value triples first <= second <= third that sum to the target, all present.
    # Time O(V^2), Space O(1).
    def _sum_triples(self, histogram: List[int]):
        max_value = len(histogram) - 1
        for first in range(1, max_value + 1):
            if histogram[first] == 0:
                continue
            for second in range(first, max_value + 1):
                if histogram[second] == 0:
                    continue
                third = self.game.TARGET_SUM - first - second
                if second <= third <= max_value and histogram[third] > 0:
                    yield first, second, third

    # NEW: map a value triple back to three distinct grid positions.
    # Time O(n), Space O(1).
    def _positions_for(self, values: Tuple[int, int, int],
                       positions_by_value: Dict[int, List[int]]) -> List[int]:
        used = set()
        positions = []
        for value in values:
            for position in positions_by_value[value]:
                if position not in used:
                    used.add(position)
                    positions.append(position)
                    break
        return positions
