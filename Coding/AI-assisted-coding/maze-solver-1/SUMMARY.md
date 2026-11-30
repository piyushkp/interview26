# Maze Solver 1 — Summary

## 1. Problem
A grid maze with a start `S` and an exit `E`. Over four parts: fix path rendering, repair the solver, then
handle one-way passages, keys and locked doors. **Part 1:** `Maze.render_with_path` draws the path wrongly.

1. Part 1: fix rendering (`test_part1_rendering.py` passes). **Done.**
2. Part 2: repair the solver. Not given yet.
3. Part 3: one-way passages. Not given yet.
4. Part 4: keys and locked doors. Not given yet.

Baseline: 2 rendering failures, plus 9 errors in Parts 2-4, where `Solver` isn't implemented.

## 2. Bugs
| # | Symptom | Original line | Solution line | Old code → New code |
|---|---|---|---|---|
| 1 | Path `(1,1)…(3,3)` renders `#***#` and `#..*#`, expected `#S**#` and `#..E#` | `maze.py:112-114` (`render_with_path`) | `maze.py:118-119` (fix comment at 113) | `if cell != WALL:` → `if cell == OPEN:` |

**Bug 1, root cause:** the path is drawn over every non-wall cell, so `S` and `E` become `*`. Only open
cells should be marked. Allowing just `.` also keeps the arrows, keys and doors that Parts 3 and 4 add.

## 3. Brute Force
Not applicable to Part 1: it's a one-line rendering fix. The solver parts come later.

## 4. Optimal
Not applicable to Part 1.

## 5. Complexity
`render_with_path`: Time O(R·C + P), Space O(R·C) for the copy of the grid.
*Where:* R = rows, C = columns, P = cells on the path.

## 6. Non-coding answers
- **Why `== OPEN` and not `not in (S, E)`?** An allow-list stays right when new cell types arrive, such as
  arrows, keys and doors. A deny-list would draw over each new type until someone remembers to add it.
- **Contract:** the signature and return type are unchanged. Only which cells get a `*` changes.
- **Does rendering change the maze?** No. It draws on a copy, and a test checks that.

## 7. Edge cases

**AI prompt:**
```text
In test_part1_extra.py, give me three edge-case tests for
`Maze.render_with_path(self, path: List[Position]) -> List[str]`: an empty path, a path over
one-way arrows, a key and a door, and a check that the maze itself is unchanged afterwards.
Give the expected rendered rows for each as a unittest method.
```

| ID | Area / method | Scenario | Example → expected | Test |
|---|---|---|---|---|
| E1 | `render_with_path` | Bug 1: S and E keep their letters | path over S and E → `S`, `E` | `test_render_with_path_preserves_start_and_end` |
| E2 | `render_with_path` | open cells become `*` | → `#S**#`, `#.#*#`, `#..E#` | `test_render_with_path_marks_open_cells` |
| E3 | `render_with_path` | empty path | → same as `render()` | `test_empty_path_leaves_maze_unchanged` |
| E4 | `render_with_path` | arrows, keys and doors | `S>aA.E` → `S>aA*E` | `test_special_cells_keep_their_characters` |
| E5 | `render_with_path` | no side effects | `render()` unchanged afterwards | `test_render_does_not_change_the_maze` |

## 8. Gotchas
- Mark cells by allow-list (`== OPEN`), not by excluding walls. Otherwise every new cell type gets drawn over.
- The grid copy is a list of row copies (`row[:]`), so drawing never touches the real maze.
- Reviewing the AI's fix: accept `== OPEN`; reject a version that special-cases only `S` and `E`, since
  Parts 3 and 4 add more cell types that it would draw over.
