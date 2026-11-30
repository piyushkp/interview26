"""Shortest path through a maze with keys, doors and teleporters.

Approach: BFS over states (row, col, keys held).
- A cell alone isn't enough state: standing on a cell with key "a" can pass door "A",
  standing there without it can't. Keys are never used up, so a 6-bit mask records them.
- Every move costs 1, and a teleport adds nothing to the step onto it, so the graph is
  unweighted and BFS finds the fewest moves. The first time E is reached is the answer.
- Stepping onto a teleporter puts you on its twin; landing there doesn't fire it again.
- A state is marked visited when it's queued, not when it's popped, so it's queued once.
Path: each state remembers its parent and the cell stepped onto; walking back from E gives the route.
Time O(R * C * 2^K), Space O(R * C * 2^K): at most 30 * 30 * 64 = 57,600 states.
Where: R = rows, C = cols, K = distinct keys (at most 6).

Alternatives considered:
- BFS on position only: wrong. It can never revisit a cell after picking up a key,
  so a path that goes back for a key is missed.
- Dijkstra's with a min-heap: correct, but adds a log factor for nothing, since every
  move costs exactly 1.
- A* with Manhattan distance: the heuristic can overestimate, because a free teleport
  can cross the grid, so A* could return a longer path.
- DFS or backtracking over paths: exponential, and finds a path, not the shortest one.

AI prompt:
"In maze_keys_teleporters.py, implement `shortest_path(grid)`, which returns an int.
Solve this with BFS over states of row, col and a bitmask of keys held, using a deque
and a visited set marked when a state is queued. Walls and doors without their key
block; stepping on a key adds it to the mask; stepping on a teleporter moves you to its
twin in the same move. Return the move count when you step onto E, or -1 if the queue
empties."
"""
from collections import deque


def shortest_path(grid):
    return shortest_route(grid)[0]


def shortest_route(grid):
    """Returns (moves, route). Each route step is (cell stepped onto, cell you stand on);
    the two differ only when the step lands on a teleporter. Returns (-1, []) if E is
    unreachable."""
    rows, cols = len(grid), len(grid[0])
    twin = {}                                   # teleporter cell -> its pair
    seen_digit = {}
    for r in range(rows):
        for c in range(cols):
            ch = grid[r][c]
            if ch == "S":
                start = (r, c)
            elif ch.isdigit():
                if ch in seen_digit:
                    other = seen_digit[ch]
                    twin[other], twin[(r, c)] = (r, c), other
                else:
                    seen_digit[ch] = (r, c)

    first = (start[0], start[1], 0)
    queue = deque([(first, 0)])                 # (row, col, key bitmask), moves
    parent = {first: None}                      # state -> (previous state, cell stepped onto)
    while queue:
        state, moves = queue.popleft()
        r, c, keys = state
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nr, nc = r + dr, c + dc
            if not (0 <= nr < rows and 0 <= nc < cols):
                continue
            ch = grid[nr][nc]
            if ch == "#":
                continue
            if ch == "E":
                route = [((nr, nc), (nr, nc))]
                while parent[state] is not None:    # walk back to the start
                    prev, stepped = parent[state]
                    route.append((stepped, state[:2]))
                    state = prev
                return moves + 1, route[::-1]
            if "A" <= ch <= "F" and not keys & (1 << (ord(ch) - ord("A"))):
                continue                         # locked door acts as a wall
            new_keys = keys
            if "a" <= ch <= "f":
                new_keys |= 1 << (ord(ch) - ord("a"))
            stepped = (nr, nc)
            if ch.isdigit():
                nr, nc = twin[(nr, nc)]          # jump; you stand on the twin
            nxt = (nr, nc, new_keys)
            if nxt not in parent:                # mark when queued, not when popped
                parent[nxt] = (state, stepped)
                queue.append((nxt, moves + 1))
    return -1, []


def format_route(grid, route):
    lines = []
    for i, (stepped, landed) in enumerate(route, 1):
        line = f"{i}. {stepped} {grid[stepped[0]][stepped[1]]}"
        if stepped != landed:
            line += f" -> teleport to {landed}"
        lines.append(line)
    return "\n".join(lines)


if __name__ == "__main__":
    examples = [
        ([list("S..#."), list(".#a#."), list(".#A.."), list("...#E")], 7),
        ([list("S.1#1.E"), list(".#.#.#."), list("...#...")], 4),
        ([list("S1E"), list("###"), list("1..")], 4),
    ]
    for grid, expected in examples:
        moves, route = shortest_route(grid)
        print(f"moves {moves} (expected {expected})")
        print(format_route(grid, route))
        print()
