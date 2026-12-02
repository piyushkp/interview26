# Program Optimizer

## 1. Problem
Each program is straight-line code (`res1 = var4 * var1`, ..., `result = res4`). Part 1 prices it: runtime
and memory (temporary variables). Part 2 rewrites it into an equivalent program that is cheaper on both.

1. Part 1: implement `evaluate_operations_cost` (`test_1`, `test_2` pass).
2. Part 2: implement `optimize_instructions` (`test_2_opt` … `test_7_opt` pass).

Run: `./run.sh` (runs from `solution/` so `data/program_N.txt` resolves). Baseline: `test_parse` passes,
`test_1` fails (`0 != 17`); the other 7 given tests were commented out. Now 25/25 pass (9 given + 16 new).

**Cost model (not shown; derived from the expected totals):**

| Fact | Source |
|---|---|
| `+` = 1, each line = 1 | `test_1` 17 vs `test_2` 18 (one extra `+`); `test_2_opt` 14 → 4 fewer lines = 4 |
| `*` = 4, and `x * 2` must become `x + x` | `test_6_opt` (`var2 * var4 * 4` = 9), `test_4_opt` (= 7) |
| `-` + `/` = 7, split `-` = 1, `/` = 6 | `test_1`: `*` + `-` + `/` + `+` + 5 lines = 17 (chosen over `-` 4, `/` 3) |
| `/` is a folding barrier | `test_5_opt` 19 = `var5 * 3000 / 10` kept; folding to `var5 * 300` gives 13 |
| memory = distinct assigned names except `result` | `test_1`: res1..res4 = 4 |

## 2. Bugs
No bugs: both functions were `TODO` stubs. Changes vs the original:

| What | Original | Solution |
|---|---|---|
| Cost stub `return 0, 0` → one pass pricing | `compiler.py:18-19` `evaluate_operations_cost` | `compiler.py:26` |
| Optimizer stub `return instructions` → normal form | `compiler.py:30-31` `optimize_instructions` | `compiler.py:50` |
| 7 commented-out tests | `tests.py:20-79` | `tests/tests.py` (`# UNCOMMENTED`) |

No `????` values.

## 3. Brute Force
**Algorithm:** inline every temporary into `result` (forward substitution), fold number-only operators.

Not implemented in `compiler.py`: only `optimize_instructions` (section 4) is. This is the baseline to explain
first in an interview, and why it isn't enough. The numbers below were measured with a prototype, since removed.

**Data structures:**
- dict env: each name's latest expression tree.
- expression tree: the parsed right-hand side, with temps swapped for their trees.

**Approach:** I will read lines top to bottom and remember each name's latest expression. When a line uses a
temp, I paste that temp's expression in. Only `result` gets printed, so dead lines vanish and memory is 0.
It is correct because pasting a value is what the program does anyway. It is fast on the sample files, but a
temp used twice is copied twice: 20 such lines take 6.9 s and print 8 million characters.

```text
def optimize_naive(lines):
    env = {}
    for line in lines:
        target, expr = split at "="
        env[target] = tree of expr with each known name replaced by env[name]   # shared, not copied
        fold any operator whose two sides are numbers, except x / 0
    if "result" not in env: raise error
    return ["result = " + print env["result"]]                               # printing duplicates shared trees
```
Time O(L·n) to build, O(output) to print, and output doubles per reused temp. Space O(output).
*Where:* L = lines, n = operators per line.

Cost: `program_4` 14 (needs 7), `program_5` 23 (needs 19); the other five already match.

## 4. Optimal
**Algorithm:** forward symbolic pass to a sum-of-products normal form (constant folding + like terms, with
division as a barrier), then cheapest printing.

**AI prompt:**
```text
In compiler.py, implement `optimize_instructions(instructions)`. Use one forward pass that keeps each name
as a sum-of-products dict {sorted factors: Fraction}, O(L·k log k). Apply: 1. Inlining: substitute each
temp's latest form, drop lines result never uses. 2. Algebraic simplification: fold constants, merge and
cancel like terms, fold / only between numbers, never x / 0. 3. Cheapest printing: x * c as additions when
cheaper, pull out common factors, never distribute. Return ["result = <expr>"], raise ValueError if result
is unassigned; keep the signature.
```

**Data structures:**
- dict per name `{sorted factor tuple: Fraction}`: same products merge, so `2*var1*5` is one term `10·var1`.
- `Fraction`: exact constants, so `100 * (x * 30)` folds to `3000·x` and `30 / 4` to `7.5` with no rounding.
- opaque factor string, e.g. `(var5 / 10)`: keeps a division as one piece; its coefficient stays outside.

**Approach:** First, I store each temp as a list of terms, not text, so a reused temp is never copied. Second,
equal terms merge and number-only parts fold, so `var5 * 30` then `100 * res1` becomes `3000·var5`. A
division stays as written unless both sides are numbers; the expected 19 for `program_5` requires that.
Third, I never expand a sum times a sum, because expanding usually adds operators. Fourth, when printing, a
coefficient of 2 to 4 becomes repeated addition, and a shared integer factor is pulled out if cheaper. It gives
the same value as the original on every random test; 100,000 lines take 1.9 s.

**Key insight:** a program is just one expression in its inputs, so I can keep it in a canonical form where
like terms meet and constants combine.

```text
def optimize(lines):
    env = {}
    for line in lines:
        target, expr = split at "="
        env[target] = to_form(expr, env)                    # names already in env reuse their form
    if "result" not in env: raise error
    return ["result = " + emit(env["result"])]

def to_form(node, env):                                 # post-order over one line's tree
    +, -   -> merge term dicts, drop zero coefficients
    *      -> scale if one side is a number, else one product term (sum becomes a "(...)" factor)
    /      -> fold if both sides are numbers (divisor non-zero), else one opaque "(a / b)" factor

def emit(form):
    positives joined by "+", then "- term" for each negative, constant last
    coefficient c <= 5 as c copies added if cheaper than "* c"
    try pulling out the gcd of integer coefficients; keep the cheaper text
```
Time O(L·n·k log k), Space O(V·k). *Where:* L = lines, n = operators per line, k = terms in one form,
V = names assigned.

**Optimizations applied.** Every example is the full program, each line with its cost. A line costs 1, plus
`+` 1, `-` 1, `*` 4, `/` 6. Memory = temps assigned (`result` not counted). All numbers come from running the code.

| # | Optimization | Before: every line (cost) | Before total (ops, mem) | After: every line (cost) | After total | Where |
|---|---|---|---|---|---|---|
| 1 | Inline every temp into `result` | `res1 = var1 + var2` (1 + 1 = 2)<br>`result = res1` (1) | (3, 1) | `result = var1 + var2` (1 + 1 = 2) | (2, 0) | `optimize_instructions` |
| 2 | Drop lines `result` never uses | `res1 = var1 + var2` (1 + 1 = 2)<br>`res2 = var3 * 9` (1 + 4 = 5), never read<br>`result = res1` (1) | (8, 2) | `result = var1 + var2` (1 + 1 = 2) | (2, 0) | `optimize_instructions` |
| 3 | Reassigned temp uses its latest value | `res1 = var1 + var2` (1 + 1 = 2)<br>`res1 = res1 * var3` (1 + 4 = 5)<br>`result = res1` (1) | (8, 1) | `result = (var1 + var2) * var3` (1 + 1 + 4 = 6) | (6, 0) | forward pass in `_to_form` |
| 4 | Fold constants exactly (`Fraction`) | `result = 2 * 3 + 4` (1 + 4 + 1 = 6) | (6, 0) | `result = 10` (1) | (1, 0) | `_add`, `_multiply`, `_divide` |
| 5 | Combine like terms | `res1 = var1 + var2` (1 + 1 = 2)<br>`result = res1 + var1` (1 + 1 = 2) | (4, 1) | `result = var1 + var1 + var2` (1 + 1 + 1 = 3) | (3, 0) | `_add` |
| 6 | Cancel terms that sum to zero | `res1 = var1 + var2` (1 + 1 = 2)<br>`result = res1 - var1` (1 + 1 = 2) | (4, 1) | `result = var2` (1) | (1, 0) | `_add` drops 0 coefficients |
| 7a | Multiply by 0 | `result = var1 * 0 + var2` (1 + 4 + 1 = 6) | (6, 0) | `result = var2` (1) | (1, 0) | `_scale`, `_constant_form` |
| 7b | Multiply by 1, add 0 | `result = var1 * 1 + 0` (1 + 4 + 1 = 6) | (6, 0) | `result = var1` (1) | (1, 0) | `_scale`, `_constant_form` |
| 8 | Merge numbers in a product | `result = 2 * var1 * 5` (1 + 4 + 4 = 9) | (9, 0) | `result = var1 * 10` (1 + 4 = 5) | (5, 0) | `_multiply` |
| 9 | `a * b` and `b * a` are the same term | `result = var2 * var1 + var1 * var2` (1 + 4 + 1 + 4 = 10) | (10, 0) | `result = var1 * var2 * 2` (1 + 4 + 4 = 9) | (9, 0) | sorted factor tuple |
| 10 | `x * c` → repeated `+` when cheaper (c ≤ 4; at 5 it ties, so `*` stays) | `result = var1 * 3` (1 + 4 = 5) | (5, 0) | `result = var1 + var1 + var1` (1 + 1 + 1 = 3) | (3, 0) | `_scaled` |
| 11 | Pull out a shared whole-number factor | `result = var1 * 6 + var2 * 6` (1 + 4 + 1 + 4 = 10) | (10, 0) | `result = (var1 + var2) * 6` (1 + 1 + 4 = 6) | (6, 0) | `_emit_factored` |
| 12 | Never multiply out a sum (distributing would be `var1 * 5 + var2 * 5` = 10) | `res1 = var1 + var2` (1 + 1 = 2)<br>`result = res1 * 5` (1 + 4 = 5) | (7, 1) | `result = (var1 + var2) * 5` (1 + 1 + 4 = 6) | (6, 0) | `_as_product` |
| 13 | Subtract a term instead of multiplying by −1 | `result = var2 - var1 * 2` (1 + 1 + 4 = 6) | (6, 0) | `result = var2 - (var1 + var1)` (1 + 1 + 1 = 3) | (3, 0) | `_emit_terms` |
| 14 | Fold a division only when both sides are numbers (`test_5_opt`) | `res1 = var1 * 30` (1 + 4 = 5)<br>`result = 100 * res1 / 10` (1 + 4 + 6 = 11) | (16, 1) | `result = (var1 / 10) * 3000` (1 + 6 + 4 = 11) | (11, 0) | `_divide` |
| 15 | Never fold division by zero (keeps the runtime error) | `res1 = 5 - 5` (1 + 1 = 2)<br>`result = var1 / res1` (1 + 6 = 7) | (9, 1) | `result = var1 / 0` (1 + 6 = 7) | (7, 0) | `_divide` |

**Not applied (on purpose):** keeping a costly reused temp (memory always wins, see section 6), and pulling
out a common non-constant factor such as `(var1 * var2 / var3) * (var4 + var5)`.

## 5. Complexity
| | Time | Space | Measured |
|---|---|---|---|
| Naive inline (not implemented; prototype) | O(L·n + output), output ×2 per reused temp | O(output) | doubling chain n=18: 1.48 s, n=20: 6.19 s (8.4 M chars); linear chain of 1,000 lines: `RecursionError` |
| Normal form | O(L·n·k log k) | O(V·k) | doubling n=10,000: 0.13 s; 100k lines: 1.88 s; 200k lines: 3.78 s; peak 0.1 MB |

*Where:* L = lines, n = operators per line, k = terms in one form, V = names assigned.

## 6. Non-coding answers
- **Where does it break?** Naive breaks once a temp is reused about 20 times in a chain; the normal form scales
  with lines times terms, about 2 s per 100,000 lines, mostly parsing.
- **Trade-off (memory vs. operations):** when a subexpression is used more than once, keeping it in a temp costs
  1 memory but computes it once, and inlining it costs 0 memory but computes it at every use. The optimizer
  always inlines, so memory always wins:

  | Program | Original (ops, mem) | Optimized (ops, mem) | Effect |
  |---|---|---|---|
  | `res1 = var1 * var2 / var3`<br>`result = res1 * var4 + res1 * var5` | (21, 1) | (30, 0) | −1 memory, **+9 ops**: the costly `* /` (10 ops) is recomputed |
  | `res1 = var1 + var2`<br>`result = res1 + res1` | (4, 1) | (4, 0) | −1 memory, +0 ops: a cheap temp is free to inline |

  Inlining pays when the temp's expression cost × (uses − 1) ≤ 1, the cost of the line it removes. Costly case:
  10 × 1 = 10 > 1, so +9; cheap case: 1 × 1 = 1, so break-even. Two
  fixes, in order: (1) pull out a common non-constant factor, giving `(var1 * var2 / var3) * (var4 + var5)` =
  (16, 0), which beats both; (2) if runtime mattered more than memory, keep a temp when inlining it costs more
  operations. Both cases are pinned by tests (rows 17-18 in section 7), so a policy change shows up as a failure.
- **Contract change:** if weights became inputs, `evaluate_operations_cost(ops, weights=DEFAULT)` keeps old
  callers working; the printing choices (`x + x`, factoring) must read the same weights.
- **The data:** files are tiny (3-5 lines), only `+ - * /`, small integer constants, and temps get reassigned
  (`program_3`, `program_5`), so I must use the latest value, not the first.
- **Test contract:** folding `var5 * 3000 / 10` into `var5 * 300` would make `program_5` 13, better than 19. The
  test pins 19 with `assertEqual`, so I keep division as a barrier and would ask whether "at most 19" is OK.

## 7. Edge cases
**AI prompt:**
```text
In tests/test_extra.py, give me unittest cases for `optimize_instructions(instructions)` and
`evaluate_operations_cost(operations)`: x * 3 vs x * 5, x - x cancelling, (a + b) * 5, 100 * (x * 30) / 10,
division by a constant that folds to 0, a temp doubled 60 times, an empty program, and "-5" vs "-var1". Give
the expected output line and (runtime, memory) for each, using + 1, - 1, * 4, / 6, line 1.
```

| ID | Area | Scenario | Example → expected | Test |
|---|---|---|---|---|
| 1 | cost | each weight | `var1 - var2 * var3 / var4 + var5` → (13, 0) | `test_each_operator_has_its_own_weight` |
| 2 | cost | reassigned temp | `program_3` → (18, 3), `res1` counted once | `test_reassigned_temporary_counts_once_in_memory` |
| 3 | cost | unary minus | `-5` → 1, `-var1` → 2 | `test_negative_literal_is_free_but_negating_a_variable_is_a_subtraction` |
| 4 | both | empty / malformed | `[]` → (0, 0); optimize raises; `**` or no `=` raises | `test_empty_and_malformed_input` |
| 5 | given | Part 1 | `program_1` (17, 4), `program_2` (18, 4) | `test_1`, `test_2` |
| 6 | given | Part 2 | programs 2-7 → 14, 14, 7, 19, 9, 1, memory 0 | `test_2_opt` … `test_7_opt` |
| 7 | emit | small coefficient | `var1 * 3` → `var1 + var1 + var1`; `* 5` stays (tie) | `test_small_coefficient_becomes_additions_only_when_cheaper` |
| 8 | forms | cancel | `res1 = var1 + var2; result = res1 - var1` → `var2` | `test_like_terms_cancel` |
| 9 | emit | don't distribute | `(var1 + var2) * 5` → cost 6, not 10 | `test_common_factor_is_not_distributed` |
| 10 | forms | divide by zero | `res1 = 5 - 5; var1 / res1` → `var1 / 0`, still raises | `test_division_by_zero_is_kept_not_folded` |
| 11 | forms | division barrier | `30 / 4` → `7.5`; `100 * (var1 * 30) / 10` → `(var1 / 10) * 3000`, cost 11 | `test_division_is_a_folding_barrier_unless_both_sides_are_numbers` |
| 12 | both | no mutation | input list unchanged | `test_input_list_is_not_modified` |
| 13 | both | value kept | all 7 files equal on random inputs; optimized cost ≤ original cost | `test_data_programs_keep_their_value` |
| 14 | cross-check | random programs | 400 programs: optimized = original on fixed inputs | `test_random_programs_match_original` |
| 15 | scale | reused temp | doubled 60 times → `var1 * 1152921504606846976` | `test_reused_temporary_does_not_blow_up` |
| 16 | scale | 100k lines | under 5 s, memory 0, same value | `test_scale_100k_lines` |
| 17 | trade-off | costly temp reused | `res1 = var1 * var2 / var3; result = res1 * var4 + res1 * var5` → (21, 1) to (30, 0) | `test_reused_expensive_temp_trades_operations_for_memory` |
| 18 | trade-off | cheap temp reused | `res1 = var1 + var2; result = res1 + res1` → (4, 1) to (4, 0) | `test_reused_cheap_temp_has_no_trade_off` |

## 8. Gotchas
- The weights are inferred, not given; say so out loud and show the equations before coding. `-` 1, `/` 6 vs
  `-` 4, `/` 3 both fit; only the division barrier makes `-` 1 match `test_5_opt`.
- Reassignment: `res1 = res1 / var5` must read the old `res1`. Forward evaluation handles it; a backward
  "last definition" lookup can pick the wrong one.
- Never fold division by a zero constant. `x * 0` → 0 does drop a would-be `ZeroDivisionError` (like fast-math);
  the random cross-check skips programs whose original raises.
- Check the AI's printer: `a - (b + c)` needs the parentheses, and `x / (y * z)` is not `x / y * z`. Exact
  `Fraction` evaluation in the tests catches both.
- Reject AI code that expands `(a + b) * (c + d)` or distributes `5 * (a + b)`: same value, higher cost. An AI
  will also "helpfully" turn `/ 10` into `* 0.1`; that breaks `test_5_opt` (13 ≠ 19).
