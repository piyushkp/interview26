# Maze Solver 1 — Summary

## 1. Problem
A grid maze with a start `S` and an exit `E`. Over four parts: fix path rendering, repair the solver, then
handle one-way passages, keys and locked doors. **Part 1:** `Maze.render_with_path` draws the path wrongly.

1. Part 1: fix rendering (`test_part1_rendering.py` passes). **Done.**
2. Part 2: implement `Solver.solve()` (`test_part2_solver.py` passes). **Done.** **Pattern:** graph search.
   Each open cell is a node, each legal step an edge, and every step costs 1, so BFS gives the shortest path.
3. Part 3: one-way cells `>` and `<` (`test_part3_directional.py` passes). **Done.** The rule lives in
   `Maze.is_valid_move`, so the solver needed no change.
4. Part 4: keys and doors (`test_part4_keys_and_doors.py` passes). **Done.** Doors are blocked in
   `Maze.is_valid_move`; the solver now searches over (cell, keys held), so a cell can be revisited with a new key.

Baseline: 2 rendering failures, plus 9 errors in Parts 2-4, where `Solver` isn't implemented. All 29 tests pass after Part 4.

## 2. Bugs
| # | Symptom | Original line | Solution line | Old code → New code |
|---|---|---|---|---|
| 1 | Path `(1,1)…(3,3)` renders `#***#` and `#..*#`, expected `#S**#` and `#..E#` | `maze.py:112-114` (`render_with_path`) | `maze.py:118-119` (fix comment at 113) | `if cell != WALL:` → `if cell == OPEN:` |

**Part 3 change (a new rule, not a bug):** `is_valid_move` took `from_pos` but never used it. It now checks the
step's direction against both the cell being left and the cell being entered (`maze.py:98-102`, comment at 93).
A `>` may only be entered and left moving right; a `<` only moving left.

**Part 4 change:** `is_valid_move` now refuses a door unless its lowercase key is held (`maze.py:105-106`,
comment at 104). The solver's state became (cell, keys held), because after picking up a key, a cell already
visited can lead somewhere new.

**Bug 1, root cause:** the path is drawn over every non-wall cell, so `S` and `E` become `*`. Only open
cells should be marked. Allowing just `.` also keeps the arrows, keys and doors that Parts 3 and 4 add.

## 3. Brute Force
**Algorithm:** backtracking over every path of distinct (cell, keys) states, keeping the shortest that reaches E.

**AI prompt:**
```text
In solver.py, add `solve_brute_force(self) -> Optional[List[Position]]`
to Solver. Solve this with backtracking over states of position and keys held, using
maze.get_neighbors(pos, keys) and maze.collect_key. Skip states already on the current
path, so a cell can be revisited only after picking up a new key, and undo each step
after exploring it. Return the shortest path of positions from start to end, or None.
```

**Data structures:**
- path list: the (cell, keys) states on the route I'm walking now.
- on-path set: the same states, so "already on my path?" is one lookup.

**Approach:** I will walk every route from S, stepping back after each one. A route may pass a cell again only if
it holds more keys than last time, which is what lets it go back for a key. When a route reaches E, I keep it if
it's the shortest so far. Trying every route makes it correct, but the routes explode: a 5x5 open room takes 0.32 s,
and a 6x6 room takes 71 s.

```text
def solve_brute_force():
    best = none
    explore((start, keys at start), path = [that state])
    return best

def explore(state, path):
    cell, keys = state
    if cell == end:
        keep the path's cells if shorter than best
        return
    for each neighbor allowed with keys:           # walls, one-way cells, locked doors
        next = (neighbor, keys plus any key on it)
        if next not on path:                       # revisit a cell only with new keys
            add next to path
            explore(next, path)
            remove next from path                  # undo
```
Time O(4^(V·2^K)) worst case, Space O(V·2^K).
*Where:* V = open cells, K = distinct keys.

## 4. Optimal
**Algorithm:** BFS over (cell, key bitmask) states, because every step costs the same.

**Two functions:** `solve()` keeps Part 2's BFS over cells. Its first line hands mazes that contain keys to
`solve4()`, the Part 4 BFS over (cell, key bitmask), because the given Part 4 tests call `solve()`. On mazes
without keys both give the same length (a test checks 200 random mazes).

**AI prompt:**
```text
In solver.py, add `solve4(self) -> Optional[List[Position]]`; keep every
public signature unchanged. Replace the brute force's exponential walk with BFS over
states of position and a bitmask of keys held, in O((V + E) * 2^K): a deque from
maze.get_start(), one bit per key letter, maze.get_neighbors(pos, keys) with the mask
turned into a cached frozenset, and a parents dict keyed by state, marked when queued.
Rebuild the positions with _reconstruct_path, return None if the end is unreachable,
and match the brute force's path length.
```

**Data structures:**
- queue (a deque): hands me states in order of distance from S.
- key bitmask (an int): one bit per key letter, so a state is a cell plus a small number that hashes fast.
- parents map, keyed by (cell, mask): marks a state as seen, and remembers where it came from.
- mask-to-set cache: `Maze.get_neighbors` takes a set of letters, so each mask is turned into one once.

**Approach:** First, I treat "this cell with these keys" as one state. The same cell with a new key is a new
state, so going back for a key is allowed, while walking in circles with the same keys is not. Second, I visit
states in rings of distance from S, so the first time I reach E is by the fewest steps; that skips every longer
route the brute force tries. Third, I mark a state when I queue it and rebuild the path from the parents map. It
gives the same length as the brute force on 500 random mazes, and solves a 102,400-cell room in 0.34 s.

**Key insight:** keys only ever add up, so (cell, keys held) is the whole state, and BFS over those states is
an ordinary shortest path.

```text
def solve():
    first = (start, bit of any key at start)
    parents = {first: none}
    queue = [first]
    while queue:
        cell, mask = take from front of queue
        if cell == end:
            return the cells, walking parents back
        for each neighbor allowed with the keys in mask:
            next = (neighbor, mask or the neighbor's key bit)
            if next not in parents:                # mark when queued, not when popped
                parents[next] = (cell, mask)
                add next to back of queue
    return none
```
Time O((V + E)·2^K), Space O(V·2^K).
*Where:* V = open cells, E = moves between them (at most 4V), K = distinct keys.

## 5. Complexity
| Version | Time | Space | Measured (Part 4 code) |
|---|---|---|---|
| Brute force (`solve_brute_force`) | O(4^(V·2^K)) worst case | O(V·2^K) | Open rooms: 5x5 in 0.32 s, 6x6 in 71 s (stopped) |
| BFS (`solve`) | O((V + E)·2^K) | O(V·2^K) | 320x320 (102,400 cells) in 0.34 s, 0.38 s with keys; 1,000x1,000 in 3.6 s |

`render_with_path` (Part 1): Time O(R·C + P), Space O(R·C).
*Where:* V = open cells, E = moves between them, K = distinct keys, R = rows, C = columns, P = cells on the path.

Adding keys to the state made BFS about 3 times slower than in Part 2 (0.16 s to 0.50 s on 102,400 cells). Storing
keys as a bitmask instead of a set brought it to 0.34 s. Most of what's left is `get_neighbors` building small
`Position` objects for every move, not the key state.

## 6. Non-coding answers
- **Why `== OPEN` and not `not in (S, E)`?** An allow-list stays right when new cell types arrive, such as
  arrows, keys and doors. A deny-list would draw over each new type until someone remembers to add it.
- **Contract:** the signature and return type are unchanged. Only which cells get a `*` changes.
- **Does rendering change the maze?** No. It draws on a copy, and a test checks that.
- **Why BFS, not DFS?** Every step costs the same, so BFS finds the shortest path. DFS finds *a* path, often a long
  one, and finding the shortest with DFS means trying everything, which is the brute force.
- **Where does a new move rule go?** In `Maze.is_valid_move`, the one place that decides legal steps. The solver
  asks `get_neighbors`, so BFS, the brute force and rendering all follow the rule without changes.
- **Why does the state need the keys?** With keys, the same cell can be worth revisiting: you walk to a key and
  back. Marking cells alone would refuse the way back. Keys only add up, so (cell, keys) is the whole state.
- **How big can it get?** Each key doubles the states. With 10 keys a 320x320 maze has up to 100M states, so a
  large key count would call for a different approach, such as shortest paths between keys first.

## 7. Edge cases

**AI prompt:**
```text
In test_part4_extra.py, give me five edge-case tests for
`Solver.solve(self) -> Optional[List[Position]]` with keys and doors: the wrong key in front of a door, two
doors needing their keys in order, a key behind its own door, a one-way cell next to a door, and a maze where
you must walk back past S to fetch a key. Give the expected path length or None for each as a unittest method.
```

| ID | Area / method | Scenario | Example → expected | Test |
|---|---|---|---|---|
| E1 | `render_with_path` | Bug 1: S and E keep their letters | path over S and E → `S`, `E` | `test_render_with_path_preserves_start_and_end` |
| E2 | `render_with_path` | open cells become `*` | → `#S**#`, `#.#*#`, `#..E#` | `test_render_with_path_marks_open_cells` |
| E3 | `render_with_path` | empty path | → same as `render()` | `test_empty_path_leaves_maze_unchanged` |
| E4 | `render_with_path` | arrows, keys and doors | `S>aA.E` → `S>aA*E` | `test_special_cells_keep_their_characters` |
| E5 | `render_with_path` | no side effects | `render()` unchanged afterwards | `test_render_does_not_change_the_maze` |
| E6 | `solve` | a valid path in the small maze | legal steps from S to E | `test_solver_finds_a_valid_path_in_small_maze` |
| E7 | `solve` | E walled off | → `None` | `test_solver_returns_none_when_no_path_exists` |
| E8 | `solve` | S and E not in the usual corners | uses the real S and E | `test_solver_uses_the_actual_start_and_end_positions` |
| E9 | `solve` | the path is shortest | small maze 9, other maze 5 | `test_paths_are_shortest` |
| E10 | `solve` | S next to E; border cells, no wall frame | `SE` → 2 cells; 2x2 → 3 cells | `test_start_next_to_end_and_no_outer_walls` |
| E11 | `solve` vs brute force | 300 random mazes up to 5x5 | same reachability and length | `test_bfs_matches_brute_force_on_random_mazes` |
| E12 | `solve` | two calls; caller edits the result | same answer; maze unchanged | `test_repeated_calls_and_maze_unchanged` |
| E14 | one-way cells | a valid passage through `>` | legal path from S to E | `test_solver_handles_a_valid_directional_passage` |
| E15 | one-way cells | entering `<` from the left | → `None` | `test_solver_rejects_wrong_entry_into_left_only_cell` |
| E16 | one-way cells | leaving `>` downwards | → `None` | `test_solver_rejects_wrong_exit_from_right_only_cell` |
| E17 | `is_valid_move` | up into `>`, or out of it sideways | refused; only right is allowed | `test_arrow_cannot_be_entered_or_left_sideways` |
| E18 | one-way cells | `<` mirrors `>` | `E<S` → 3 cells; `S<E` → `None` | `test_left_arrow_mirrors_right_arrow` |
| E19 | `solve` | the short way is one-way against you | detour, 6 cells | `test_detour_when_the_short_way_is_one_way_against_you` |
| E20 | `solve` vs helper | 300 random mazes with arrows | every step legal by the test helper's own rules; same length as brute force | `test_random_mazes_with_arrows_follow_the_helper_rules` |
| E21 | doors | a door without its key | → `None` | `test_solver_cannot_walk_through_a_locked_door_without_key` |
| E22 | keys and doors | key before its door | legal path from S to E | `test_solver_collects_the_key_before_opening_the_door` |
| E23 | keys and doors | must revisit cells after a key | legal path from S to E | `test_solver_can_revisit_positions_after_collecting_a_key` |
| E24 | keys and doors | the revisit path is shortest | 10 cells, through S twice | `test_backtrack_path_is_shortest` |
| E25 | doors | the wrong key | `SbAE` → `None` | `test_wrong_key_does_not_open_the_door` |
| E26 | keys and doors | two keys in order; a key behind its own door | 6 cells; `None` | `test_keys_in_order_and_a_key_behind_its_own_door` |
| E27 | all rules | one-way cell next to a door | `S>aAE` legal; `Sa<AE` → `None` | `test_one_way_cell_and_door_together` |
| E28 | `solve` vs brute force | 200 random mazes with keys, doors and arrows | legal by the helper's rules; same length | `test_random_mazes_with_keys_match_brute_force` |
| E30 | `solve4` vs `solve` | 200 random mazes without keys | same reachability and length | `test_solve4_matches_part2_solve_without_keys` |
| E29 | `solve` | scale with keys | 102,400 cells; key behind the door → `None`, key on S's side → legal path | `test_scale_100k_cells_with_keys` |
| E13 | `solve` | scale | 102,400 cells → 639 cells long, well under 1 s | `test_scale_100k_cells` |

## 8. Gotchas
- Mark cells by allow-list (`== OPEN`), not by excluding walls. Otherwise every new cell type gets drawn over.
- The grid copy is a list of row copies (`row[:]`), so drawing never touches the real maze.
- Reviewing the AI's fix: accept `== OPEN`; reject a version that special-cases only `S` and `E`, since
  Parts 3 and 4 add more cell types that it would draw over.
- One-way cells need two checks: the cell you enter *and* the cell you leave. Checking only the entered cell lets
  a path step into `>` from the left and then leave it downwards.
- With keys, mark (cell, keys), not the cell. Marking the cell alone refuses the walk back from a key, so the
  backtrack maze comes out unsolvable.
- BFS must mark a cell when it's queued, not when it's popped. Marking on pop queues cells many times over.
- Reviewing the AI's BFS: check it uses a deque (not a list popped from the front, or a stack, which is DFS),
  passes the keys to `maze.get_neighbors` instead of re-implementing doors, keys parents by (cell, mask), and
  returns only the cells, not the states. Check the bit for a key is `1 << (letter - "a")`, and that a door
  checks its lowercase letter.
