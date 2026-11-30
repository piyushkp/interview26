from __future__ import annotations

# NEW: (Part 4) lru_cache memoizes the game-tree search.
from functools import lru_cache
# NEW: (Part 2) combinations for the triple search, and the target sum from the engine.
from itertools import combinations
# CHANGED (original strategies.py line 3) (Part 4): added Tuple for the search states.
# Old code:
# from typing import List, Optional, Sequence
from typing import List, Optional, Sequence, Tuple

# CHANGED (Part 3): also import PERFECT_SCORE and play_round; the Part 3 tests patch
# strategies.play_round, so it must be looked up in this module. (Part 4) adds OPENING_SIZE,
# the size the engine refills the table to.
# Old code:
# from engine import TARGET_TOTAL
from engine import OPENING_SIZE, PERFECT_SCORE, TARGET_TOTAL, play_round
from pieces import Piece


# CHANGED (original strategies.py lines 8-12): implemented (Part 2).
# Old code:
#     raise NotImplementedError("choose_first_valid() not implemented yet.")
# AI prompt: "In strategies.py, implement `choose_first_valid(visible: Sequence[Piece], reserve:
# Sequence[Piece]) -> Optional[List[Piece]]`. Solve this with combination search over every three
# cards in visible, in table order. Return the first three whose amounts sum to TARGET_TOTAL as a
# list of the actual Piece objects, and None if the table has fewer than three cards or no triple
# sums to 15. Ignore reserve."
# Brute force: try every triple in table order. Time O(V^3), Space O(1). V = cards on the table.
def choose_first_valid(
    visible: Sequence[Piece],
    reserve: Sequence[Piece],
) -> Optional[List[Piece]]:
    for trio in combinations(visible, 3):            # at most C(16, 3) = 560 triples
        if sum(card.amount for card in trio) == TARGET_TOTAL:
            return list(trio)                        # the real cards from the table
    return None


# CHANGED (original strategies.py lines 15-20): implemented (Part 3).
# Old code:
#     raise NotImplementedError("count_perfect_finishes() not implemented yet.")
# AI prompt: "In strategies.py, implement `count_perfect_finishes(chooser, attempts: int = 100,
# first_seed: int = 0) -> int`. Simulate: for each seed from first_seed up to first_seed plus
# attempts, call play_round(chooser, seed=seed) once, and count the games whose score equals
# PERFECT_SCORE. Return the count, 0 when attempts is 0 or negative, and never call play_round
# then."
# Simulation: one game per seed. Time O(A * G), Space O(1). A = attempts, G = cost of one game.
def count_perfect_finishes(
    chooser,
    attempts: int = 100,
    first_seed: int = 0,
) -> int:
    perfect = 0
    for seed in range(first_seed, first_seed + attempts):     # consecutive seeds: repeatable
        if play_round(chooser, seed=seed) == PERFECT_SCORE:
            perfect += 1
    return perfect


# NEW: (Part 3) the success rate and a one-line report on top of count_perfect_finishes.
def perfect_rate(chooser, attempts: int = 100, first_seed: int = 0) -> float:
    """Share of `attempts` games, on consecutive seeds, that end with the perfect score."""
    if attempts <= 0:
        return 0.0
    return count_perfect_finishes(chooser, attempts, first_seed) / attempts


def report(name: str, chooser, attempts: int = 100, first_seed: int = 0) -> str:
    perfect = count_perfect_finishes(chooser, attempts, first_seed)
    rate = perfect / attempts if attempts > 0 else 0.0
    return (f"{name}: {perfect}/{attempts} perfect games ({rate:.1%}), "
            f"seeds {first_seed}-{first_seed + attempts - 1}")


# NEW: (Part 4) every group of amounts a <= b <= c that sums to 15: 1+5+9, 5+5+5, ... (19 groups).
AMOUNT_TRIPLES: List[Tuple[int, int, int]] = [
    (a, b, TARGET_TOTAL - a - b)
    for a in range(1, 10) for b in range(a, 10)
    if b <= TARGET_TOTAL - a - b <= 9
]


# NEW: (Part 4) brute force, used only to cross-check choose_best_outcome on small states.
# AI prompt: "In strategies.py, add `best_total_brute_force(visible: Sequence[Piece], reserve:
# Sequence[Piece]) -> int`. Solve this with backtracking over the real cards: try every triple
# on the table that sums to 15, remove it, refill the table to 16 from the front of reserve, and
# recurse. Return the most points reachable from this state, 0 when no triple sums to 15."
# Brute force: exhaustive game-tree search over card triples. Time O(T^d), Space O(d).
# T = triples per turn (up to 560), d = turns left (at most 12).
def best_total_brute_force(visible: Sequence[Piece], reserve: Sequence[Piece]) -> int:
    best = 0
    for trio in combinations(visible, 3):
        if sum(card.amount for card in trio) == TARGET_TOTAL:
            table = list(visible)
            for card in trio:
                table.remove(card)
            draw = max(0, OPENING_SIZE - len(table))
            best = max(best, TARGET_TOTAL + best_total_brute_force(
                table + list(reserve[:draw]), reserve[draw:]))
    return best


# NEW: (Part 4) the exact search shared by choose_best_outcome and best_total.
# Returns (the best amount triple to play now or None, the most points reachable from here).
# Time O(S * 19), Space O(S), where S = distinct (amount counts, cards drawn) states reached;
# far fewer than the brute force's tree because marks don't matter and states repeat.
def _plan(visible: Sequence[Piece], reserve: Sequence[Piece]) -> Tuple[Optional[Tuple[int, int, int]], int]:
    upcoming = tuple(card.amount for card in reserve)     # the reserve order is known

    def after(counts: Tuple[int, ...], trio: Tuple[int, int, int], drawn: int) -> Tuple[Tuple[int, ...], int]:
        """Remove an amount triple, then refill to 16 from the front of the reserve."""
        table = list(counts)
        for amount in trio:
            table[amount] -= 1
        draw = min(max(0, OPENING_SIZE - sum(table)), len(upcoming) - drawn)
        for amount in upcoming[drawn:drawn + draw]:
            table[amount] += 1
        return tuple(table), drawn + draw

    def fits(counts: Tuple[int, ...], trio: Tuple[int, int, int]) -> bool:
        need = [0] * 10
        for amount in trio:
            need[amount] += 1
        return all(counts[a] >= need[a] for a in trio)

    @lru_cache(maxsize=None)                              # one cache per call: no memory leak
    def best(counts: Tuple[int, ...], drawn: int) -> int:
        """Most points reachable from here. counts[a] = cards of amount a on the table."""
        ceiling = (sum(counts) + len(upcoming) - drawn) // 3 * TARGET_TOTAL
        top = 0
        for trio in AMOUNT_TRIPLES:                       # at most 19 moves per state
            if fits(counts, trio):
                top = max(top, TARGET_TOTAL + best(*after(counts, trio, drawn)))
                if top == ceiling:
                    break                                 # every card used: can't do better
        return top

    counts = [0] * 10
    for card in visible:
        counts[card.amount] += 1
    start = tuple(counts)

    best_trio, best_points = None, 0
    for trio in AMOUNT_TRIPLES:
        if fits(start, trio):
            points = TARGET_TOTAL + best(*after(start, trio, 0))
            if points > best_points:                      # first on ties
                best_trio, best_points = trio, points
    return best_trio, best_points


# NEW: (Part 4) the most points reachable from a state with best play; used to check the search.
def best_total(visible: Sequence[Piece], reserve: Sequence[Piece]) -> int:
    return _plan(visible, reserve)[1]


# CHANGED (original strategies.py lines 23-27): implemented (Part 4).
# Old code:
#     raise NotImplementedError("choose_best_outcome() not implemented yet.")
# AI prompt: "In strategies.py, implement `choose_best_outcome(visible: Sequence[Piece], reserve:
# Sequence[Piece]) -> Optional[List[Piece]]`; keep every public signature unchanged. The
# bottleneck is the brute force's game tree over card triples, O(560^d); cut it with memoized
# search over states of (count of each amount on the table, cards drawn from reserve), using the
# 19 amount groups that sum to 15 as moves, and refill to 16 from the front of reserve. Return the
# real table cards for the move with the most total points (first on ties), None when no move
# exists, and match the brute force's best total."
# Optimized: exact memoized game-tree search over amount counts (see _plan).
def choose_best_outcome(
    visible: Sequence[Piece],
    reserve: Sequence[Piece],
) -> Optional[List[Piece]]:
    best_trio, _ = _plan(visible, reserve)
    if best_trio is None:
        return None
    picked: List[Piece] = []                              # turn amounts back into real cards
    for amount in best_trio:
        picked.append(next(c for c in visible if c.amount == amount and c not in picked))
    return picked


# NEW: (Part 3) run as a script to print the success rate: python3 strategies.py [games]
if __name__ == "__main__":
    import sys

    games = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    print(report("choose_first_valid", choose_first_valid, games))
    print(report("choose_best_outcome", choose_best_outcome, games))   # NEW: (Part 4)
