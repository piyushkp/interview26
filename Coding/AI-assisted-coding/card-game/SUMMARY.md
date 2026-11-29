# Card Game — Summary

## 1. Problem
`CardGame` deals a deck into a grid. Each turn removes three cards whose values sum to a target, and the grid refills
from the deck. `validate_move` has one bug. Implement `Solver.find_triple()`, `play_game()` and `play_game_optimized()`;
the last must average at least 32 turns on 10x10 grids of values 1-25 with target 39.
**Pattern:** combination search to find a triple, then a greedy one-step histogram lookahead to choose which triple to play.

1. Run main and the tests; uncomment the given tests (baseline: 5 pass).
2. Fix `validate_move` and fill in the two `????` values (`test_card_game.py` passes).
3. Implement `find_triple()` and `play_game()` (the two solver tests pass).
4. Optimize: `test_play_game_optimized` passes (33.0 turns on average; first-found play gets 31.3).

## 2. Bugs
| # | Symptom | Original line | Solution line | Old code → New code |
|---|---|---|---|---|
| 1 | `[3♦, 3♠, 9♥]` sums to 15 but raises "Duplicate card selected", expected a legal move | `card_game.py:83-85` (`validate_move`) | `card_game.py:89-91` (fix comment at 83) | `if card.value in selected` / `selected.add(card.value)` → `if pos in selected` / `selected.add(pos)` |

**Bug 1, root cause:** the check treats equal values as the same card. Two 3s are different cards, so 3 + 3 + 9 is a
legal move; only picking the same position twice is not. Track positions, not values.

`????` values:
| Original line | Old | New |
|---|---|---|
| `test_card_game.py:38` | `self.assertEqual(total, "????")` | `self.assertEqual(total, 15)` |
| `test_card_game.py:44` | `self.assertEqual(len(picked), "????")` | `self.assertEqual(len(picked), 3)` |

## 3. Brute Force
**Algorithm:** combination search over every three grid positions; play the first triple found.

**AI prompt:**
```text
In solver.py, implement `find_triple(self) -> Optional[List[int]]`. Solve
this with combination search over every three positions in the grid. Return the first
three positions whose card values sum to the target sum; equal values are fine, but each
position is used once. Return None when fewer than three cards remain or none match.
```

**Data structures:**
- grid map: each position and its card.
- position list: the positions in a fixed order, so each group of three is tried once.

**Approach:** I will try every group of three positions and return the first one whose values add up to the target.
Equal values are fine, but each position is used once. To play, I take the first group found, let the grid refill, and
repeat until no group is left. Every move is legal, but first-found play is not the best play: it averages 31.3 turns
on the big grid, below the bar. It is also slow: 400 cards with no answer take 0.69 s, and 600 take 2.4 s.

```text
def find_triple():
    positions = list of grid positions
    for i, j, k in every group of three positions:   # i < j < k, each group once
        if value[i] + value[j] + value[k] == target:
            return [i, j, k]
    return none                                      # also when under 3 cards

def play_game():
    turns = 0
    while find_triple() gives a triple:
        play_move(triple)                            # removes, then refills the grid
        turns += 1
    return turns
```

`find_triple`: Time O(n³), Space O(n). `play_game`: Time O(t·n³), Space O(n).
*Where:* n = cards on the grid, t = turns played.

## 4. Optimal
**Algorithm:** greedy one-step histogram lookahead over card values. It is a heuristic, not an exact maximum.

**AI prompt:**
```text
In solver.py, implement `play_game_optimized(self) -> int`; keep every public
signature unchanged. The bottleneck is checking every three positions, O(n^3) per turn;
work on a count of cards per value instead, O(n + T*V^2) per turn. Each turn, try every
possible value triple and play the one that leaves the most triples on the grid. Return
the turn count, 0 if no triple exists. It is a greedy heuristic, not an exact maximum.
```

**Data structures:**
- value histogram: how many cards of each value are on the grid, so I can count triples without positions.
- position map: which positions hold each value, so I can turn a value triple back into a move.
- value triple list: the moves possible right now, by value, at most a few dozen.

**Approach:** First, I count cards by value, because suits never change a sum; that skips every position triple.
Second, I list only the value triples the counts can still play. Third, for each one I take it out of the counts,
count the triples left, and put it back. I play the move that leaves the most triples, so I don't spend cards the grid
still needs. It is a heuristic, so it doesn't match the brute force move for move: it averages 33.0 turns against
31.3, and 30 games take 0.8 s.

**Key insight:** suits never affect a sum, so a count of cards per value is enough to score every possible move, and
that count is tiny compared with the grid.

```text
def play_game_optimized():
    turns = 0
    loop:
        counts, positions = histogram of grid values     # one pass over the grid
        moves = value triples the counts can play        # v1 <= v2 <= v3, sum = target
        if no moves: return turns
        for each move in moves:
            take move out of counts
            score = triples left in counts               # from counts, not positions
            put move back into counts
        play the best-scoring move at distinct positions
        turns += 1
```

Time O(t·(n + T·V²)), Space O(n + V).
*Where:* t = turns played, n = cards on the grid, V = largest card value, T = value triples that sum to the target (T ≤ V²).

## 5. Complexity
| Version | Time | Space | Measured |
|---|---|---|---|
| Brute force: `find_triple` + first-found `play_game` | O(n³) per search, O(t·n³) per game | O(n) | `find_triple` with no answer: 400 cards 0.69 s, 500 cards 1.35 s, 600 cards 2.44 s (stopped) |
| Histogram lookahead: `play_game_optimized` | O(t·(n + T·V²)) | O(n + V) | 30 games of 100 cards: 33.0 turns, 0.8 s. A 400-card grid: 0.03 s. A 100,000-card deck: 12,729 turns, 0.71 s |

*Where:* n = cards on the grid, t = turns played, V = largest card value, T = value triples that sum to the target.

Against the true maximum (exhaustive search, 2x3 grids, 50 games each): values 1-9 with target 15 total 215 turns at
best, 181 with lookahead and 162 with first-found play. Values 1-6 with target 10 total 216 at best and 199 for both.

## 6. Non-coding answers
- **Where does it break?** The brute force dies on the scan of every group of three, around 600 cards. The lookahead
  depends on how many distinct values there are, not on grid size, so 100,000 cards take under a second.
- **Why lookahead over first-found?** It spends a little work per turn to avoid using up cards the grid still needs.
  It looks only one move ahead, so on a tiny grid it can still lose to first-found play.
- **Why not the exact maximum?** That means searching every sequence of moves, which is exponential. It only
  finishes on 2x3 grids, which is where I use it to check the heuristics.
- **Contract change:** if all three cards had to differ in suit, `validate_move` would gain a check and the histogram
  would count by value and suit. The signatures stay the same.
- **What the data says:** each value appears four times, so repeated values are common. That is why the bug matters,
  and why counting by value works.

## 7. Edge cases

**AI prompt:**
```text
In test_solution_only.py, give me five edge-case tests for `play_game_optimized(self) -> int`:
an empty deck, a two-card grid, card values above 25, a grid with no triple, and a second
call after the game ends. Give the expected turn count for each as a unittest method.
```

| ID | Area / method | Scenario | Example → expected | Test |
|---|---|---|---|---|
| E1 | `validate_move` | distinct values | `[9, 5, 1]` → legal move | `test_valid_move_distinct_values` |
| E2 | `validate_move` | Bug 1 and `????` 1: equal values | `[3, 3, 9]` → total 15 | `test_duplicate_value_move` |
| E3 | `validate_move` | `????` 2: three equal values | `[5, 5, 5]` → 3 cards picked | `test_triple_same_value_move` |
| E4 | `validate_move` | same position twice | `[0, 0, 1]` → `ValueError` | `test_duplicate_position_rejected` |
| E5 | `validate_move` | wrong sum | `[3, 2, 1]` → `ValueError` | `test_invalid_sum_rejected` |
| E6 | `play_move` | grid refills | play 3 of 6 cards → 3 on the grid, deck empty | `test_grid_refills_after_move` |
| E7 | `find_triple` | normal grid | seed 42 → 3 positions summing to 15 | `test_find_triple` |
| E8 | `find_triple`, `play_game` | no triple exists | three 1s → `None`, 0 turns | `test_no_triple` |
| E9 | all three methods | empty and 2-card grids | → `None` or 0 | `test_empty_and_two_card_grids` |
| E10 | `play_game` | plays until stuck | seed 42 → turns > 0, no move left | `test_play_game` |
| E11 | `play_game_optimized` | values above 25 | values 1-30, target 46 → plays and ends stuck (crashed before the fix) | `test_values_above_25_do_not_crash` |
| E12 | `play_game_optimized` | legal moves, no card reused | 100-card game → every move sums to 39; all 100 cards accounted for | `test_moves_are_legal_and_cards_conserved` |
| E13 | both players | second call after game over | → 0, state unchanged | `test_second_call_after_game_over_is_a_no_op` |
| E14 | `find_triple` | leaves the game unchanged | grid, deck and turns equal before and after | `test_find_triple_does_not_mutate_the_game` |
| E15 | both players | cross-check against exhaustive search | 100 games on 2x3 grids → never above the true maximum, always end stuck | `test_heuristics_never_beat_exhaustive_on_small_grids` |
| E16 | `play_game_optimized` | the target bar | 30 games of 100 cards → average at least 32 (33.0) | `test_play_game_optimized` |
| E17 | `play_game_optimized` | scale | 100,000-card deck → under 10 s (0.7 s measured), turns × 3 + cards left = 100,000 | `test_scale_100k_card_deck` |

## 8. Gotchas
- The bug is about positions, not values: three 5s are a legal move. Keep the error type and message; only change what
  counts as a duplicate.
- The lookahead counts only the cards left on the grid and ignores the refill. On a 6-card grid that count is nearly
  always 0, so it picks almost at random: one game got 3 turns where first-found got 10 and the best was 12.
- Don't size the histogram with a fixed 25, because `CardGame` takes `max_value`. An adversarial test with values up
  to 30 crashed the first version; size it from the largest value on the grid.
- Reviewing the AI's lookahead: accept value triples ordered v1 ≤ v2 ≤ v3. Check repeated values are counted as
  "choose 2" and "choose 3", not squared. Reject any version that reads `self.game._deck` or edits `CardGame`.
- Call it a heuristic out loud. "Optimal" needs an exhaustive search over move sequences, which only finishes on tiny grids.
