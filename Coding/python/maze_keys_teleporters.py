"""Shortest path through a maze with keys, doors and teleporters.

BFS over states (row, col, keys held). Every move costs 1 and a teleport jump costs 0,
so a plain BFS finds the minimum number of moves.
Time O(R * C * 2^K * 4), Space O(R * C * 2^K), with K <= 6 distinct keys.
"""
from collections import deque


def shortest_path(grid):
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

    queue = deque([(start[0], start[1], 0, 0)])  # row, col, key bitmask, moves
    visited = {(start[0], start[1], 0)}
    while queue:
        r, c, keys, moves = queue.popleft()
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nr, nc = r + dr, c + dc
            if not (0 <= nr < rows and 0 <= nc < cols):
                continue
            ch = grid[nr][nc]
            if ch == "#":
                continue
            if ch == "E":
                return moves + 1
            if "A" <= ch <= "F" and not keys & (1 << (ord(ch) - ord("A"))):
                continue                         # locked door acts as a wall
            new_keys = keys
            if "a" <= ch <= "f":
                new_keys |= 1 << (ord(ch) - ord("a"))
            if ch.isdigit():
                nr, nc = twin[(nr, nc)]          # jump; you stand on the twin
            state = (nr, nc, new_keys)
            if state not in visited:             # mark when queued, not when popped
                visited.add(state)
                queue.append((nr, nc, new_keys, moves + 1))
    return -1


if __name__ == "__main__":
    examples = [
        ([list("S..#."), list(".#a#."), list(".#A.."), list("...#E")], 7),
        ([list("S.1#1.E"), list(".#.#.#."), list("...#...")], 4),
        ([list("S1E"), list("###"), list("1..")], 4),
    ]
    for grid, expected in examples:
        print(shortest_path(grid), "expected", expected)
