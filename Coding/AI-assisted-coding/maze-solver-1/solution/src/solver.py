from __future__ import annotations

# NEW: deque for the BFS queue.
from collections import deque
# CHANGED (original solver.py line 3) (Part 4): added FrozenSet and Tuple for key states.
# Old code:
# from typing import Dict, List, Optional
from typing import Dict, FrozenSet, List, Optional, Tuple

from maze import Maze, Position


class Solver:
    def __init__(self, maze: Maze) -> None:
        self.maze = maze

    @staticmethod
    def _reconstruct_path(
        parents: Dict[Position, Optional[Position]],
        end: Position,
    ) -> List[Position]:
        path: List[Position] = []
        current: Optional[Position] = end

        while current is not None:
            path.append(current)
            current = parents[current]

        path.reverse()
        return path

    # NEW: brute force, used only to cross-check solve() in tests.
    # Part 4: the state became (cell, keys held as a set of letters), so a cell can be revisited
    # after picking up a key. Keeping sets here (BFS uses a bitmask) makes the cross-check
    # compare two different key representations.
    # AI prompt: "In solver.py, add `solve_brute_force(self) -> Optional[List[Position]]`
    # to Solver. Solve this with backtracking over states of position and keys held, using
    # maze.get_neighbors(pos, keys) and maze.collect_key. Skip states already on the current
    # path, so a cell can be revisited only after picking up a new key, and undo each step
    # after exploring it. Return the shortest path of positions from start to end, or None."
    # Brute force: backtracking over every path of distinct (cell, keys) states.
    # Time O(4^(V*2^K)) worst case, Space O(V*2^K). V = open cells, K = distinct keys.
    def solve_brute_force(self) -> Optional[List[Position]]:
        start, end = self.maze.get_start(), self.maze.get_end()
        first = (start, self.maze.collect_key(frozenset(), start))   # Part 4: keys in the state
        best: List[Optional[List[Position]]] = [None]
        path, on_path = [first], {first}

        def explore(state: Tuple[Position, FrozenSet[str]]) -> None:
            pos, keys = state
            if pos == end:
                if best[0] is None or len(path) < len(best[0]):
                    best[0] = [p for p, _ in path]               # Part 4: cells only, not keys
                return
            for nxt in self.maze.get_neighbors(pos, keys):        # Part 4: doors need keys
                nxt_state = (nxt, self.maze.collect_key(keys, nxt))   # Part 4: pick up a key
                if nxt_state not in on_path:                      # Part 4: same cell, new keys is OK
                    path.append(nxt_state)
                    on_path.add(nxt_state)
                    explore(nxt_state)
                    on_path.discard(nxt_state)   # undo
                    path.pop()

        explore(first)
        return best[0]

    # CHANGED (original solver.py lines 27-28): implemented with BFS (Part 2).
    # Old code:
    # def solve(self) -> Optional[List[Position]]:
    #     raise NotImplementedError("Solver.solve() not implemented yet.")
    # AI prompt: "In solver.py, implement `solve(self) -> Optional[List[Position]]`; keep every
    # public signature unchanged. Every step costs one, so replace the brute force's
    # exponential walk with BFS in O(V + E): a deque from maze.get_start(), neighbors from
    # maze.get_neighbors, and a parents dict marked when a cell is queued. Rebuild the path
    # with _reconstruct_path, return None if the end is unreachable, and match the brute
    # force's path length."
    # Optimized: BFS. Time O(V + E), Space O(V). V = open cells, E = moves between them (<= 4V).
    def solve(self) -> Optional[List[Position]]:
        # NEW: (Part 4) a maze with keys needs (cell, keys) states, which solve4() handles.
        # Without keys, the Part 2 search below is exact and cheaper.
        if any(self.maze.is_key_cell(cell) for row in self.maze.render() for cell in row):
            return self.solve4()

        start, end = self.maze.get_start(), self.maze.get_end()
        parents: Dict[Position, Optional[Position]] = {start: None}
        queue = deque([start])
        while queue:                                  # each cell queued once: O(V)
            pos = queue.popleft()
            if pos == end:
                return self._reconstruct_path(parents, end)
            for nxt in self.maze.get_neighbors(pos):  # at most 4 per cell: O(E)
                if nxt not in parents:                # mark when queued, not when popped
                    parents[nxt] = pos
                    queue.append(nxt)
        return None

    # NEW: (Part 4) BFS over (cell, key bitmask) states, kept separate from Part 2's solve().
    # AI prompt: "In solver.py, add `solve4(self) -> Optional[List[Position]]`; keep every
    # public signature unchanged. Replace the brute force's exponential walk with BFS over
    # states of position and a bitmask of keys held, in O((V + E) * 2^K): a deque from
    # maze.get_start(), one bit per key letter, maze.get_neighbors(pos, keys) with the mask
    # turned into a cached frozenset, and a parents dict keyed by state, marked when queued.
    # Rebuild the positions with _reconstruct_path, return None if the end is unreachable,
    # and match the brute force's path length."
    # Optimized: BFS over (cell, key bitmask) states. Time O((V + E) * 2^K), Space O(V * 2^K).
    # V = open cells, E = moves between them (<= 4V), K = distinct keys.
    def solve4(self) -> Optional[List[Position]]:
        start, end = self.maze.get_start(), self.maze.get_end()

        # Part 4: keys as a bitmask, bit i for letter "a" + i. An int hashes far faster than
        # a frozenset, and the state (cell, mask) is a small tuple.
        def key_bit(pos: Position) -> int:
            cell = self.maze.get_cell(pos)
            return 1 << (ord(cell) - ord("a")) if self.maze.is_key_cell(cell) else 0

        # Part 4: Maze.get_neighbors still takes a set of letters, so each mask is turned into
        # one once and cached; there are at most 2^K masks.
        key_sets: Dict[int, FrozenSet[str]] = {}

        def keys_of(mask: int) -> FrozenSet[str]:
            if mask not in key_sets:
                key_sets[mask] = frozenset(chr(ord("a") + i) for i in range(26) if mask >> i & 1)
            return key_sets[mask]

        first = (start, key_bit(start))
        # Part 4: keyed by (cell, mask), not cell: after picking up a key, an old cell is a
        # new state, so the path may walk back past cells it already crossed.
        parents: Dict[Tuple[Position, int], Optional[Tuple[Position, int]]] = {first: None}
        queue = deque([first])
        while queue:                                  # each state queued once: O(V * 2^K)
            state = queue.popleft()
            pos, mask = state
            if pos == end:
                states = self._reconstruct_path(parents, state)   # works for any hashable key
                return [p for p, _ in states]                     # Part 4: cells only
            for nxt in self.maze.get_neighbors(pos, keys_of(mask)):  # Part 4: doors need keys
                nxt_state = (nxt, mask | key_bit(nxt))           # Part 4: pick up a key
                if nxt_state not in parents:          # mark when queued, not when popped
                    parents[nxt_state] = state
                    queue.append(nxt_state)
        return None
