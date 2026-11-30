# Card Game 1 — Summary

## 1. Problem
A card-table game: 36 cards (amounts 1-9 in four marks), 16 visible at a time. A legal move takes three visible
cards that sum to 15; the table refills from the reserve. Four parts: fix move validation, implement a basic
chooser, measure strategies by simulation, and improve the strategy. **Part 1:** `is_legal_pick` accepts cards that
aren't on the table.

1. Part 1: fix `is_legal_pick` (`test_part1_legality.py` passes). **Done.**
2. Part 2: baseline chooser `choose_first_valid` (`test_part2_baseline_strategy.py` passes). **Done.**
   **Pattern:** combination search: try every three cards, return the first that sums to 15.
3. Part 3: `count_perfect_finishes` and a success-rate report (`test_part3_evaluation.py` passes). **Done.**
   `python3 solution/strategies.py [games]` prints the rate.
4. Part 4: improved chooser `choose_best_outcome` (`test_part4_improved_strategy.py` passes). **Done**, with an
   exact memoized search of the rest of the game. **Pattern:** dynamic programming over game states.

Baseline: 1 of 3 legality tests fails. The duplicate-card test passes only by luck: `5 + 5 + 6` is 16.
First-found play: 53.8% perfect over 10,000 games (± 1.0% at 95%); 59/100 on the first 100 seeds, which is
within noise. Part 4's strategy: 9,999 perfect out of 10,000 on the same seeds; the one miss can't reach 180.

## 2. Bugs
| # | Symptom | Original line | Solution line | Old code → New code |
|---|---|---|---|---|
| 1 | `[1☀, 5☁, 9★]` with `5☁` not on the table is accepted, expected rejected; the same 5 three times is accepted too | `engine.py:64-71` (`is_legal_pick`) | `engine.py:77` (fix comment at 71) | `return True` → `return not Counter(picked) - Counter(visible)` |

**Bug 1, root cause:** `is_legal_pick` only checks that there are three cards and that they sum to 15. It never
compares the pick with the table, so an invented card, or one card used twice, passes whenever the sum is 15. Treat
both as multisets: the pick may not use any card more times than the table holds it. `Counter` was already imported
in `engine.py` and unused.

## 3. Brute Force
**Algorithm:** combination search over every three table cards, returning the first that sums to 15.

**AI prompt:**
```text
In strategies.py, implement `choose_first_valid(visible: Sequence[Piece], reserve:
Sequence[Piece]) -> Optional[List[Piece]]`. Solve this with combination search over every three
cards in visible, in table order. Return the first three whose amounts sum to TARGET_TOTAL as a
list of the actual Piece objects, and None if the table has fewer than three cards or no triple
sums to 15. Ignore reserve.
```

**Data structures:**
- the table (a sequence of `Piece`): searched in its own order, so the choice is repeatable.

**Approach:** I will try every group of three cards on the table, in table order, and return the first group whose
amounts add up to 15, as the actual card objects. If no group does, or there are fewer than three cards, I return
`None`. Every group is checked, so it finds a move whenever one exists. It's quick at this size: a table holds 16
cards, so at most 560 groups, and 1,000 whole games take 0.72 s.

```text
def choose_first_valid(visible, reserve):
    for each group of three cards in visible:       # in table order, each group once
        if their amounts sum to 15:
            return the three cards
    return none                                      # no move, or under 3 cards
```
Time O(V³), Space O(1).
*Where:* V = cards on the table (16).

**Part 4 brute force:** exhaustive search of the rest of the game over real card triples.

**AI prompt:**
```text
In strategies.py, add `best_total_brute_force(visible: Sequence[Piece], reserve:
Sequence[Piece]) -> int`. Solve this with backtracking over the real cards: try every triple
on the table that sums to 15, remove it, refill the table to 16 from the front of reserve, and
recurse. Return the most points reachable from this state, 0 when no triple sums to 15.
```

**Approach:** I will try every legal triple on the table, apply it (remove it, refill to 16 from the front of the
reserve), and recurse, keeping the most points reachable. It's exact, but it re-solves the same positions again and
again: 15 cards in play take 0.07 s, 18 take 2.2 s, and a full game (36 cards) is far out of reach.

```text
def best_total_brute_force(visible, reserve):
    best = 0
    for each triple on the table that sums to 15:
        table = visible without the triple, refilled to 16 from the reserve's front
        best = max(best, 15 + best_total_brute_force(table, rest of reserve))
    return best
```
Time O(T^d), Space O(d).
*Where:* T = triples per turn (up to 560), d = turns left (at most 12).

## 4. Optimal
**Part 2 note:** `choose_first_valid` needs no speed-up: 560 triples per turn is instant. A pair search with a
lookup of the third amount would make it O(V²) if the table were large.

**Part 4 algorithm:** exact memoized search of the rest of the game (dynamic programming over game states).
`choose_best_outcome` sees the reserve, and the engine refills from its front in order, so the rest of the game is
fully known.

**AI prompt:**
```text
In strategies.py, implement `choose_best_outcome(visible: Sequence[Piece], reserve:
Sequence[Piece]) -> Optional[List[Piece]]`; keep every public signature unchanged. The
bottleneck is the brute force's game tree over card triples, O(560^d); cut it with memoized
search over states of (count of each amount on the table, cards drawn from reserve), using the
19 amount groups that sum to 15 as moves, and refill to 16 from the front of reserve. Return the
real table cards for the move with the most total points (first on ties), None when no move
exists, and match the brute force's best total.
```

**Data structures:**
- amount counts (a tuple of 9 numbers): how many cards of each amount are on the table. Marks never change a sum,
  so cards with the same amount are interchangeable, and many positions collapse into one state.
- cards drawn (an int): how far into the reserve we are; together with the counts, that's the whole state.
- the 19 amount groups that sum to 15 (1+5+9, 5+5+5, ...): the only moves, instead of up to 560 card triples.
- a memo (`lru_cache`), one per decision: each state is solved once.

**Approach:** First, I describe a position by the count of each amount on the table plus how many reserve cards
are drawn; that skips every difference between marks, which can't affect the score. Second, from each state I try
only the 19 amount groups, apply the move, refill to 16 from the reserve's front, and recurse; that skips the 560
card triples. Third, I remember each state's best total, so a position reached by different move orders is solved
once. Fourth, I stop exploring a state once a move uses every remaining card, since nothing beats that. Then I play
the move with the best total. It gives the same best total as the brute force on 150 small random states, and its
predicted total equals the real game's score on 300 seeds.

**Key insight:** the reserve order is known and marks don't matter, so the game is a small, fully known puzzle:
search all of it once per decision instead of guessing.

```text
def choose_best_outcome(visible, reserve):
    start = count of each amount on the table, 0 cards drawn
    play the amount group g with the most 15 + best(after(start, g))
    return the real table cards for g, or none if no group fits

def best(counts, drawn):                             # memoized
    ceiling = 15 per three cards left
    for each of the 19 amount groups that fits counts:
        top = max(top, 15 + best(after(counts, group)))
        stop if top == ceiling                        # every card used
    return top

def after(counts, group):
    remove the group, then refill to 16 from the reserve's front
```
Time O(S · 19) per decision, Space O(S).
*Where:* S = distinct (amount counts, cards drawn) states reached: a median of 143 on a full game's first decision,
965 at most.

**If the reserve were hidden:** the same search runs on expected outcomes instead, by sampling possible reserve
orders from the unseen cards and choosing the move that wins most often (Monte Carlo rollouts).

**Part 3: measuring a strategy.** Play one game per seed, on consecutive seeds, and count perfect scores. Fixed
seeds make every run repeatable, and both strategies in Part 4 can be compared on the same deals.

**AI prompt:**
```text
In strategies.py, implement `count_perfect_finishes(chooser, attempts: int = 100,
first_seed: int = 0) -> int`. Simulate: for each seed from first_seed up to first_seed plus
attempts, call play_round(chooser, seed=seed) once, and count the games whose score equals
PERFECT_SCORE. Return the count, 0 when attempts is 0 or negative, and never call play_round
then.
```

```text
def count_perfect_finishes(chooser, attempts, first_seed):
    perfect = 0
    for seed from first_seed to first_seed + attempts - 1:
        if play_round(chooser, seed=seed) == 180:  # one full game per seed
            perfect += 1
    return perfect                                  # rate = perfect / attempts
```
Time O(A · G), Space O(1).
*Where:* A = attempts, G = the cost of one game.

## 5. Complexity
| Function | Time | Space | Measured |
|---|---|---|---|
| `is_legal_pick` | O(V) | O(V) | microseconds |
| `choose_first_valid` | O(V³) | O(1) | 1,000 full games in 0.72 s |
| `count_perfect_finishes` | O(A · G) | O(1) | 100 games 0.07 s; 1,000 in 0.73 s; 10,000 in 7.2 s |
| `best_total_brute_force` | O(T^d) | O(d) | 15 cards 0.07 s; 18 cards 2.2 s (stopped) |
| `choose_best_outcome` | O(S · 19) per decision | O(S) | first decision 0.86 ms; 18 cards 1.2 ms; 5.6 ms per full game |

**Strategy comparison, same seeds:**

| Strategy | 1,000 games | 10,000 games | Mean score |
|---|---|---|---|
| `choose_first_valid` | 545 perfect (54.5% ± 3.1%) | 5,379 (53.8% ± 1.0%) | 166.0 |
| `choose_best_outcome` | 999 perfect (99.9%) | 9,999 (100.0%) | 180.0 |

The one miss in 1,000 is seed 169, where the exact search proves the best possible is 150. So every game that
can be perfect is.

**How many games?** The rate's 95% margin is about 1.96 · √(p(1 − p) / n): ± 9.6% at 100 games, ± 3.1% at
1,000, ± 1.0% at 10,000. Comparing two strategies needs the gap to be well outside that, so use 1,000+ games
on the same seeds.

*Where:* V = cards on the table (16), A = games, G = the cost of one game, p = the rate, n = games,
T = triples per turn, d = turns left, S = states reached.

## 6. Non-coding answers
- **Why a multiset check and not `all(card in visible ...)`?** `in` would still accept the same card three times.
  Counting catches both an invented card and a reused one.
- **Why do cards with equal amounts still count as different?** A card is its amount *and* mark, so `5☀`, `5☾` and
  `5★` are three real cards, and `Piece` compares both fields.
- **Contract:** the signature and the `True`/`False` result are unchanged. `apply_pick` still raises `illegal pick`.
- **Why return the card objects and not amounts?** Several cards share an amount; `is_legal_pick` and
  `remove_picked_cards` need the actual cards, marks included.
- **What does the baseline score?** 54.5% perfect games and a mean of 166.2 over 1,000 seeds; every non-perfect
  game ends stuck with cards left, mostly at 150. That's what a better strategy has to beat.
- **What's the idea behind the improved strategy?** The reserve order is known, so I search the whole rest of
  the game and play the move that leads to the most total points, not just any legal one.
- **Why is it fast?** Marks don't matter, so a state is just 9 counts plus a reserve position; only 19 amount
  groups are moves; and each state is solved once. A first decision explores about 143 states.
- **How much better is it?** On the same 10,000 seeds: 100.0% perfect against 53.8%, mean 180.0 against 166.0.
  It's exact, so it can't be improved on these games; the one non-perfect seed has no perfect line.
- **Isn't seeing the reserve cheating?** The interface passes it, and the engine draws from its front. If it were
  hidden, I'd sample possible orders of the unseen cards and pick the move that wins most often.
- **Is 100 games enough?** No, not to compare strategies: 59% on 100 games and 53.8% on 10,000 are the same
  strategy. Report the rate with its margin, and compare on the same seeds.
- **Why fixed seeds?** Repeatable runs, and both strategies face the same deals, which removes deal-to-deal luck
  from the comparison.
- **Defense in depth:** `remove_picked_cards` would also raise on a missing card, but later and with a less
  specific error. The legality check is the right place to stop it.

## 7. Edge cases

**AI prompt:**
```text
In test_part4_extra.py, give me five tests for
`choose_best_outcome(visible: Sequence[Piece], reserve: Sequence[Piece]) -> Optional[List[Piece]]`: tables with
no move and with exactly one, 150 small random states checked against `best_total_brute_force`, the predicted
best total equal to play_round's real score on 300 seeds, never scoring below `choose_first_valid` on the same
seeds, and more perfect games than the baseline. Give the expected result for each.
```

| ID | Area / method | Scenario | Example → expected | Test |
|---|---|---|---|---|
| E1 | `is_legal_pick` | Bug 1: a card not on the table | `5☁` not shown → `False` | `test_rejects_card_not_on_table` |
| E2 | `is_legal_pick` | one card twice (sum 16) | → `False` | `test_rejects_using_same_single_card_twice` |
| E3 | `is_legal_pick` | a real triple | `2 + 4 + 9` → `True` | `test_accepts_real_triple_from_table` |
| E4 | `is_legal_pick` | one card three times, sum exactly 15 | `5☀` × 3 → `False` | `test_same_card_three_times_is_rejected_even_when_the_sum_is_15` |
| E5 | `is_legal_pick` | equal amounts, different marks | `5☀, 5☾, 5★` → `True` | `test_equal_amounts_with_different_marks_are_three_real_cards` |
| E6 | `is_legal_pick` | any order; two or four cards | `True`; `False`, `False` | `test_order_does_not_matter_and_size_must_be_three` |
| E7 | `is_legal_pick` | no side effects | inputs unchanged | `test_check_does_not_change_its_inputs` |
| E9 | `choose_first_valid` | no triple sums to 15 | four 1s → `None` | `test_returns_none_when_no_move_exists` |
| E10 | `choose_first_valid` | a move exists | a legal pick | `test_returns_legal_move_when_move_exists` |
| E11 | `choose_first_valid` | the sum | 15 | `test_returned_cards_sum_to_target` |
| E12 | `choose_first_valid` | four 5s, different marks | three different real cards | `test_returns_real_table_cards_when_amounts_repeat` |
| E13 | `choose_first_valid` | zero or two cards | `None` | `test_fewer_than_three_cards` |
| E14 | `choose_first_valid` | no side effects | inputs unchanged | `test_inputs_are_not_changed` |
| E15 | `choose_first_valid` vs a three-loop search | 500 random tables | a move exactly when one exists, always legal | `test_finds_a_move_exactly_when_one_exists_on_random_tables` |
| E16 | `play_round` | 200 full games | scores are multiples of 15, at most 180 | `test_full_games_end_cleanly` |
| E17 | `count_perfect_finishes` | patched scores for seeds 10-13 | 2, called with `seed=` 10..13 | `test_counts_exact_number_of_perfect_finishes` |
| E18 | `count_perfect_finishes` | zero attempts | 0, `play_round` not called | `test_zero_attempts_returns_zero` |
| E19 | `count_perfect_finishes` vs a plain loop | 50 real games | same count | `test_matches_a_plain_loop_over_real_games` |
| E20 | `count_perfect_finishes` | repeat a run | same count | `test_same_seeds_give_the_same_count` |
| E21 | `count_perfect_finishes` | negative attempts | 0, nothing played | `test_negative_attempts_count_zero_and_play_nothing` |
| E22 | `count_perfect_finishes` | a chooser that never moves | 0 | `test_a_chooser_that_never_moves_is_never_perfect` |
| E23 | `perfect_rate`, `report` | 2 of 4 perfect; 0 games | 0.5; 0.0; report text | `test_rate_and_report` |
| E24 | `choose_best_outcome` | a legal move on a small table | a legal pick | `test_improved_strategy_picks_a_legal_move` |
| E25 | `choose_best_outcome` vs baseline | a fixed state | at least the baseline's score | `test_improved_strategy_can_beat_simple_first_choice_on_fixed_state` |
| E26 | `choose_best_outcome` | a small search | every move legal | `test_improved_strategy_never_returns_illegal_move_in_small_search_case` |
| E27 | `choose_best_outcome` | no move; empty table; exactly one move | `None`; `None`; that move | `test_no_move_and_tiny_tables` |
| E28 | `best_total` vs brute force | 150 small random states | same best total, legal moves | `test_matches_brute_force_on_small_random_states` |
| E29 | `best_total` vs the real game | 300 seeds | prediction equals `play_round`'s score | `test_predicted_best_equals_the_real_game_score` |
| E30 | improved vs baseline | 300 seeds | never lower | `test_never_worse_than_the_baseline_on_the_same_seeds` |
| E31 | improved vs baseline | 300 games | more perfect games; under 20 s | `test_more_perfect_games_than_the_baseline_and_fast` |
| E8 | `play_round` | a chooser invents a card | `ValueError: illegal pick` | `test_game_rejects_a_chooser_that_invents_a_card` |

## 8. Gotchas
- The given duplicate test passes on the buggy code only because its sum is 16; test a duplicate that sums to 15.
- `in` checks membership, not counts. Use `Counter`, or remove each picked card from a copy of the table.
- Cards with the same amount and different marks are different cards; don't compare amounts alone.
- Return the cards from the table, not new `Piece` objects built from amounts: equal amounts in different marks
  are different cards.
- The tests patch `strategies.play_round`, so `strategies.py` must import `play_round` itself and call it with
  `seed=` as a keyword. Calling `engine.play_round` directly, or passing the seed by position, fails the tests.
- The search must refill exactly like the engine: up to 16 cards, from the *front* of the reserve. Refill from
  the back, or to a different size, and the plan no longer matches the real game; the prediction test catches it.
- Keep the memo inside each call (`lru_cache` on an inner function). A module-level cache keyed by state would
  grow across thousands of simulated games.
- Reviewing the AI's chooser: check it uses `combinations` (each group once, no card twice), compares with
  `TARGET_TOTAL` rather than a hard-coded 15, and returns `None`, not `[]`, when there's no move.
- Reviewing the AI's fix: accept the `Counter` subtraction or a copy-and-remove loop; reject a set-based check
  (`set(picked) <= set(visible)`), which lets the same card through three times.
