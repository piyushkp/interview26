# Compiler Optimization — Summary

## 1. Problem
A straight-line program in three-address code (`a = var1 + var2`, ..., `res = ...`). Compute the optimized runtime
cost (sum of operator costs that remain) and peak temporary memory (most computed values alive at once). Each
`tests/data/instruction*.txt` file holds its own operator costs and expected totals as `#` metadata lines.
Four parts: fix the loader, basic analyzer, dead-code elimination, constant folding. **Part 1:**
`load_instruction_case` reads the metadata wrong.

1. Part 1: fix `load_instruction_case` (`test_part1_case_loading.py` passes). **Done.**
2. Part 2: basic analyzer `extract_time_and_mem_cost` (`test_part2_basic_analyzer.py` passes). **Done.**
   **Pattern:** parse to an expression tree, then liveness analysis (last-use table + live set).
3. Part 3: dead-code elimination (`test_part3_dead_code.py` passes). **Done.**
   **Pattern:** backward reachability from `res` (one reverse pass with a "needed" set).
4. Part 4: constant folding, propagation, simplification (`test_part4_constant_folding.py` passes). **Done.**
   **Pattern:** bottom-up tree rewriting (post-order, explicit stack) + forward constant/copy propagation.

Setup: the data files shipped in `data/`, but `tests/test_helpers.case_path` and the statement use `tests/data/`;
moved them there. Baseline: 2 of 3 Part 1 tests fail (operator costs). The multi-digit bug is hidden behind it:
the cost assertion fails first. The original reads `instruction2` as `(8, 2)` and `instruction6` as `(1, 1)`.
Part 2: 3 given tests fail with `NotImplementedError`; all pass after. Unoptimized totals for cases 4, 6, 7 are
`(24, 2)`, `(20, 2)`, `(81, 3)`; Parts 3-4 bring them to the expected values. 100,000 lines take 0.42 s.
Part 3: `test_eliminates_dead_instruction_chain` fails before (`(24, 2)`, expected `(3, 1)`); `instruction5`
already passed in Part 2 (freeing at last use). After dead-code removal: case 6 `(20, 2)`, case 7 `(62, 2)`;
Part 4 folds the rest. Removing 100,000 dead lines from 200,001 takes 0.051 s.
Part 4: both given tests fail before (`(20, 2)`, `(62, 2)`); after: `(11, 1)`, `(38, 2)`. Full pipeline on
150,001 lines: fold 0.22 s, dead code 0.05 s, analyze 0.12 s.

## 2. Bugs
| # | Symptom | Original line | Solution line | Old code → New code |
|---|---|---|---|---|
| 1 | `instruction2` costs read as `{+:1, -:1, *:5, /:5}`, expected `{+:2, -:2, *:7, /:9}` | `optimizer_utils.py:34-35` | `optimizer_utils.py:34-37` (fix comment at 32) | `# COST` skipped as a comment → `cost_model[op] = int(n)` |
| 2 | `EXPECTED_TIME 18` read as 8; `EXPECTED_MEM 11` would read as 1 | `optimizer_utils.py:26-32` | `optimizer_utils.py:38-41` (fix comment at 33) | `int(line[-1])` → `int(tokens[1])` |

**Bug 1, root cause:** there's no branch for `# COST <op> <n>`, so it falls into the generic "skip comments" branch
and the loader returns `DEFAULT_COSTS` for every file. **Bug 2, root cause:** `line[-1]` is the last *character*,
not the last number, so any value of 10 or more loses its leading digits. **Fix:** for every `#` line, split
after the `#` into tokens and match exact shapes: `COST <op> <n>`, `EXPECTED_TIME <n>`, `EXPECTED_MEM <n>`.
Anything else (including a comment like `# COST of this program...`) stays a comment.

**Assumptions:** an operator without a `COST` line keeps its default; a non-numeric value raises `ValueError`
rather than being silently ignored; metadata can appear anywhere in the file.

**AI prompt (fix):**
```text
In optimizer_utils.py, fix `load_instruction_case(instruction_file: str) -> Tuple[Dict[str, int],
tuple[int, int], List[str]]`. "# COST <op> <n>" lines are skipped as comments, and "# EXPECTED_* <n>"
keeps only the last digit. For each "#" line, split after "#" and match exactly COST <op> <n>,
EXPECTED_TIME <n>, EXPECTED_MEM <n>; parse the whole int; any other "#" line stays a comment. Start
from a copy of DEFAULT_COSTS. Keep the signature.
```

## 3. Brute Force
**Algorithm:** parse each line into an expression tree (precedence climbing), then a liveness scan: record each
variable's last use, walk the lines keeping a set of live computed values.

**Memory model (read off the expected totals):**
- Only assigned variables count; inputs (`var1`), literals, and the hidden result of `b * c` inside a line don't.
  `instruction3` (`res1 = var1 + var2 * var3`) expects 1.
- A value whose last use is this line is freed *before* the line's result is stored. `instruction5`'s chain
  `a → b → c → d → res` expects 1, not 2.
- A value that's never read later is dropped right after its line; `res` is the output and is kept.

**AI prompt:**
```text
In compiler_optimizer.py, implement `extract_time_and_mem_cost(instruction_file: str) -> tuple[int, int]`. Load
with load_instruction_case. Parse each "target = expr" into a tree (int/str leaves, (op, l, r) nodes) with * /
above + -, left to right, parentheses allowed. Time: sum cost_model[op] over all nodes. Memory: precompute each
name's last-use line; per line free operands at their last use, then add the target; peak = max live size.
Inputs and literals never count. Walk trees iteratively.
```

**Data structures:**
- expression tree (nested tuples): keeps precedence explicit, and Parts 3-4 can rewrite it.
- last-use table (dict: name → last line that reads it): one pass up front.
- live set (set of names): computed values still needed; its largest size is the memory answer.

**Approach:** First I turn each line into a small tree, so `a + b * c` becomes "add `a` to (`b` times `c`)":
multiply and divide group before add and subtract, and same-level operators go left to right. The runtime cost
is just the price of every operator node in every tree. For memory, I first note the last line where each
variable is read. Then I go line by line: free any computed value this line reads for the last time, add this
line's result, and record how many values are alive. Never-read results are dropped right away. The biggest
count seen is the answer. Both are one pass over the program; 100,000 lines take 0.42 s.

```text
def analyze(program, costs):
    last_use = {name: last line reading it}
    live, time, peak = {}, 0, 0
    for i, (target, tree) in enumerate(program):
        time += sum(costs[op] for each operator node in tree)
        free every computed name in tree whose last_use == i
        live.add(target); peak = max(peak, len(live))
        if target != "res" and nobody reads target later: live.remove(target)
    return time, peak
```
Time O(N), Space O(N).
*Where:* N = total tokens in the program.

### Part 3: dead-code elimination
**Algorithm:** backward reachability from `res`: one reverse pass with a "needed" set.

**AI prompt:**
```text
In compiler_optimizer.py, add `eliminate_dead_code(program: List[Tuple[str, Expr]]) -> List[Tuple[str,
Expr]]`. Walk the program backwards with a "needed" set starting at {"res"}; keep a line only if its
target is needed, then add the names its tree reads. Return kept lines in original order. Raise
ValueError if res is never assigned. One pass, O(N). Call it before analyze in extract_time_and_mem_cost.
```

**Data structures:**
- "needed" set (set of names): everything `res` still depends on, seen from the bottom up.
- kept list: surviving lines, reversed once at the end to restore order.

**Approach:** I start from the answer and work backwards. At the bottom, only `res` is needed. Going up line by
line, if a line assigns something needed, I keep it and mark everything it reads as needed too; otherwise I
drop it. Because each variable is assigned only once, by the time I reach a line I already know every later
reader, so one pass is enough. Then I run the Part 2 analyzer on what's left, so both time and memory only see
live code. Dropping a whole chain (`dead1 → dead2`) falls out naturally: `dead2` is never needed, so `dead1`
never becomes needed either.

```text
def eliminate_dead_code(program):
    needed, kept = {"res"}, []
    for target, tree in reversed(program):
        if target in needed:
            kept.append((target, tree)); needed |= names read by tree
    return reversed(kept)
```
Time O(N), Space O(N).
*Where:* N = total tokens in the program.

## 4. Optimal
**Algorithm:** bottom-up tree rewriting (post-order with an explicit stack) plus forward constant and copy
propagation; then Part 3's dead-code pass and Part 2's analyzer. Pipeline:
`parse → fold_constants → eliminate_dead_code → analyze`.

**AI prompt:**
```text
In compiler_optimizer.py, add `fold_constants(program: List[Tuple[str, Expr]]) -> List[Tuple[str, Expr]]`.
Go forward keeping env: name -> literal or variable it equals. For each tree, bottom-up with an explicit
stack: replace leaves from env, fold int op int (/ is //, skip / 0), and simplify x+0, 0+x, x-0, x*1,
1*x, x/1, x*0, 0*x. If a line becomes a leaf, record it in env. Then run eliminate_dead_code and analyze.
```

**Data structures:**
- env (dict: name → literal or variable): what each folded variable equals, so later lines use it directly.
- explicit stack + value stack: post-order walk; children are simplified before their parent, no recursion.

**Approach:** I go through the program top to bottom. For each line, I first swap in anything I already know:
if `tmp1` was folded to `10`, every later `tmp1` becomes `10`; if `tmp3` is just a copy of `tmp2`, it becomes
`tmp2`. Then I simplify the tree from the leaves up: two literals become one (`8 + 2` → `10`), and the listed
identities drop the operator (`x + 0` → `x`, `x * 0` → `0`). Simplifying children first means one change can
unlock the next: `res2 + res3 + 0` → `res2 + res1 + 0` → `res2 + res1`. If a whole line becomes a literal or a
plain name, I remember it for later lines. Folded lines are now unread, so Part 3's pass removes them, and
Part 2's analyzer measures what's left. Each step is one pass; 150,001 lines take 0.39 s in total.

```text
def fold_constants(program):
    env, out = {}, []
    for target, tree in program:
        new = post-order over tree:
            leaf: env.get(leaf, leaf)
            node: simplify(op, new_left, new_right)    # int op int, x+0, x*1, x*0, x/1, ...
        if new is a literal or a name: env[target] = new
        out.append((target, new))
    return out
```
Time O(N), Space O(N).
*Where:* N = total tokens in the program.

**Assumptions:**
- `/` folds with Python `//` (floors: `-7 / 2` → `-4`). If the interviewer means C-style truncation (`-3`),
  it's one line in `_simplify`.
- `x / 0` with literal 0 is left in place (cost charged); it would fail at runtime, not at compile time.
- `x * 0` → `0` even if `x` has operators; expressions are pure, so nothing is lost.
- Only the listed rules: `0 / x` (x may be 0), `x - x`, and reordering `x + 2 + 3` are not applied.
- `res` still takes one memory slot when it folds to a literal or copy (`res = 2 + 3` → `(0, 1)`).

## 5. Complexity
| Function | Time | Space |
|---|---|---|
| `load_instruction_case` | O(L) | O(L) |
| `parse_program` | O(N) | O(N) |
| `analyze` | O(N) | O(N) |
| `eliminate_dead_code` | O(N) | O(N) |
| `fold_constants` | O(N) | O(N) |

*Where:* L = file characters, N = total tokens. Big integers from folding (`*` chains) grow, which is the only
non-constant arithmetic.

| Pipeline step (150,001 lines) | Time |
|---|---|
| fold | 0.22 s |
| dead code | 0.05 s |
| analyze | 0.12 s |

## 6. Non-coding answers
**Why fold before removing dead code?** Folding is what *creates* dead code: once `tmp1` is replaced by `10`
everywhere, the `tmp1 = 8 + 2` line has no readers. The other order leaves it in.

**Why one forward pass is enough for propagation?** Each variable is assigned once, before it's read, so by the
time a line is folded everything it reads is already final.

**Is the result still correct?** On 600 random programs × 3 random inputs (1,000+ runs), the optimized program
computes the same `res` as the original (E55). And no foldable node is left behind (E56).

**What would you add next?** Reassociation (`x + 2 + 3` → `x + 5`), `x - x` → `0`, common-subexpression
elimination (`a * b` computed twice), and strength reduction (`x * 2` → `x + x` when `+` is cheaper).

## 7. Edge cases

**AI prompt:**
```text
In test_part1_extra.py, give me nine tests for `load_instruction_case(instruction_file: str) -> Tuple[Dict[str,
int], tuple[int, int], List[str]]`: all 7 shipped files, values like 21/101/11 that share a last digit, zeros,
metadata in any order with extra spaces, a missing COST line, a comment that starts with "COST", CRLF and no
final newline, two loads not sharing state, and a non-numeric cost. Give the expected result for each.
```
```text
In test_part2_extra.py, give me thirteen tests for `analyze(program, cost_model) -> Tuple[int, int]` and
`parse_expression(text: str) -> Expr`: unoptimized totals for cases 4-7, precedence and left-to-right trees,
300 random expressions evaluated vs Python eval, cost = operator count x price on random programs, peak vs an
O(N^2) reference on 300 random programs, inputs/literals not counted, copies, a value read twice in one line, an
unused value, a value held for a late use, per-file costs, a 5,000-term line, and malformed lines.
```
```text
In test_part3_extra.py, give me twelve tests for `eliminate_dead_code(program: List[Tuple[str, Expr]]) ->
List[Tuple[str, Expr]]`: the instruction4 chain, nothing to remove, a dead line after res, a value read only by
dead code, a value shared by dead and live code, lower peak memory, res reading only literals, missing res, 500
random programs vs an O(N^2) fixed-point reference, never worse than before, a 50,000-line chain, cases 1-5.
```
```text
In test_part4_extra.py, give me thirteen tests for `fold_constants(program: List[Tuple[str, Expr]]) ->
List[Tuple[str, Expr]]`: the folded instruction6/7 programs, each listed rule, precedence (2 + 3 * x), floor
division, literal / 0, a copy chain, x * 0 on a subtree, a fully constant program, rules not in the list, 600
random programs evaluated before/after, nothing foldable left, 5,000-term lines, and no mutation.
```

| ID | Area / method | Scenario | Example → expected | Test |
|---|---|---|---|---|
| E1 | `load_instruction_case` | Bug 1: per-file costs | `instruction2` → `{+:2, -:2, *:7, /:9}`, `(18, 2)` | `test_reads_per_file_operator_costs` |
| E2 | `load_instruction_case` | Bug 2: multi-digit | `instruction6` → `*:11, /:17` | `test_reads_multi_digit_metadata_values` |
| E3 | `load_instruction_case` | comments and blanks in the body | `instruction7` → 5 program lines | `test_ignores_comments_and_blank_lines_in_program_body` |
| E4 | `load_instruction_case` | all 7 shipped files | each file's own costs, totals, line count | `test_every_shipped_case_reads_its_own_costs_and_expected_totals` |
| E5 | `load_instruction_case` | same last digit | `21`, `101`, `11` → 21, 101, 11 | `test_multi_digit_values_both_ending_in_the_same_digit` |
| E6 | `load_instruction_case` | zeros | cost 0, `(0, 0)` | `test_zero_cost_and_zero_totals` |
| E7 | `load_instruction_case` | order, spaces, tabs, `#COST` | parsed anywhere | `test_metadata_order_and_extra_spaces_do_not_matter` |
| E8 | `load_instruction_case` | missing `COST` line | default kept | `test_missing_cost_line_keeps_the_default` |
| E9 | `load_instruction_case` | comment starting with "COST" | stays a comment | `test_comment_that_mentions_cost_is_not_metadata` |
| E10 | `load_instruction_case` | CRLF, padding, no final newline | stripped lines | `test_program_lines_are_stripped_and_last_line_needs_no_newline` |
| E11 | `load_instruction_case` | two loads | no shared state; `DEFAULT_COSTS` unchanged | `test_loading_twice_gives_fresh_results` |
| E12 | `load_instruction_case` | `# COST + two` | `ValueError` | `test_bad_number_raises` |
| E13 | `extract_time_and_mem_cost` | 4 ops, one freed early | `instruction1` → `(4, 2)` | `test_instruction1` |
| E14 | `extract_time_and_mem_cost` | per-file costs | `instruction2` → `(18, 2)` | `test_instruction2` |
| E15 | `extract_time_and_mem_cost` | precedence, literal | `instruction3` → `(16, 1)` | `test_instruction3` |
| E16 | `analyze` | no optimizations | cases 4-7 → `(24,2)`, `(20,1)`, `(20,2)`, `(81,3)` | `test_unoptimized_totals_for_cases_4_to_7` |
| E17 | `parse_expression` | precedence, `a - b - c`, `a / b * c`, `( )`, no spaces | expected trees | `test_precedence_and_left_to_right` |
| E18 | `parse_expression` vs Python `eval` | 300 random `+ - *` expressions | same value | `test_tree_evaluates_like_python_on_random_expressions` |
| E19 | `analyze` vs operator count | 200 random programs | same time | `test_cost_is_operator_count_times_its_price` |
| E20 | `analyze` vs O(N²) reference | 300 random programs | same peak | `test_peak_matches_quadratic_reference_on_random_programs` |
| E21 | `analyze` | inputs and literals | `res = var1 + var2 + var3 + 9` → `(3, 1)` | `test_inputs_and_literals_never_count` |
| E22 | `analyze` | copies `b = a`, `res = b` | cost 0, memory 1 | `test_copy_costs_nothing_and_reuses_the_slot` |
| E23 | `analyze` | `res = a * a` | `a` freed once → `(6, 1)` | `test_value_read_twice_in_one_line_is_freed_once` |
| E24 | `analyze` | a never-read value | counts on its line only → peak 2 | `test_unused_value_takes_memory_only_on_its_own_line` |
| E25 | `analyze` | three values held to the end | peak 3 | `test_value_kept_for_a_late_use_raises_the_peak` |
| E26 | `extract_time_and_mem_cost` | same program, two cost files | `(6, 1)`, `(103, 1)` | `test_uses_the_costs_in_the_file` |
| E27 | `analyze` | one line with 5,000 terms | `(4999, 1)`, no `RecursionError` | `test_long_single_line_does_not_hit_the_recursion_limit` |
| E28 | `parse_program` | `var1 +`, no `=`, open `(`, `var1 var2`, `1x =`, `%`, empty | `ValueError` | `test_malformed_lines_raise` |
| E29 | `extract_time_and_mem_cost` | dead chain `dead1 → dead2` | `instruction4` → `(3, 1)` | `test_eliminates_dead_instruction_chain` |
| E30 | `extract_time_and_mem_cost` | free at last use | `instruction5` → `(20, 1)` | `test_releases_temporaries_after_last_use` |
| E31 | `eliminate_dead_code` | `instruction4` | keeps `keep`, `res`, in order | `test_dead_chain_is_removed_and_live_lines_keep_their_order` |
| E32 | `eliminate_dead_code` | everything feeds `res` | nothing removed | `test_nothing_is_removed_when_everything_feeds_res` |
| E33 | `eliminate_dead_code` | dead line after `res` | removed | `test_dead_line_after_res_is_removed` |
| E34 | `eliminate_dead_code` | `a → b → c`, `res` reads none | only `res` | `test_value_used_only_by_dead_code_is_dead_too` |
| E35 | `eliminate_dead_code` | `a` read by dead and live lines | `a` kept | `test_shared_value_survives_when_one_reader_is_dead` |
| E36 | `analyze` after DCE | three dead temporaries | `(13, 3)` → `(2, 1)` | `test_dead_code_lowers_peak_memory` |
| E37 | `eliminate_dead_code` | `res = 4` | only `res` | `test_res_that_reads_only_inputs_or_literals` |
| E38 | `eliminate_dead_code` | no `res` | `ValueError` | `test_missing_res_raises` |
| E39 | `eliminate_dead_code` vs fixed-point | 500 random programs | same kept lines | `test_matches_fixed_point_reference_on_random_programs` |
| E40 | `analyze` before/after DCE | 300 random programs | time and memory never go up | `test_dead_code_never_increases_time_or_memory` |
| E41 | `eliminate_dead_code` | 50,000-line live chain | all kept | `test_long_chain_runs_fast_and_keeps_everything` |
| E42 | `extract_time_and_mem_cost` | cases 1-5 | expected totals | `test_given_cases_1_to_5_are_unchanged_or_improved` |
| E43 | `extract_time_and_mem_cost` | fold, propagate, `+ 0` | `instruction6` → `(11, 1)` | `test_constant_folding_and_propagation` |
| E44 | `extract_time_and_mem_cost` | `/ 1`, dead `9 / 3`, `+ 0` | `instruction7` → `(38, 2)` | `test_mixed_precedence_and_simplification` |
| E45 | `fold_constants` + DCE | given cases | `[tmp2, res = tmp2]`; `[res1, res2, res = res2 + res1]` | `test_given_cases_fold_to_the_expected_programs` |
| E46 | `fold_constants` | each listed rule | `var1` or `0` | `test_each_listed_simplification` |
| E47 | `fold_constants` | `2 + 3 * x`, `2 * 3 + x`, `(2 + 3) * x` | not folded; `6 + x`; `5 * x` | `test_precedence_decides_what_can_fold` |
| E48 | `fold_constants` | `7 / 2`, `-7 / 2` | `3`, `-4` (floor) | `test_integer_division_floors` |
| E49 | `fold_constants` | `4 / 0`, `var1 / (3 - 3)` | left in place, cost 7 | `test_division_by_literal_zero_is_left_for_runtime` |
| E50 | `fold_constants` | `b = a`, `c = b * 1`, `d = c + 0` | `res = a` → `(5, 1)` | `test_copies_propagate_through_a_chain` |
| E51 | `fold_constants` | `(var1 + var2 * var3) * 0` | `(0, 1)` | `test_times_zero_removes_a_whole_subtree` |
| E52 | `fold_constants` | all literals | `res = 0` | `test_fully_constant_program` |
| E53 | `fold_constants` | `0 / x`, `x - x`, `x + 2 + 3` | unchanged | `test_rules_outside_the_list_are_not_applied` |
| E54 | `fold_constants` | 5,000-term `1 + 1 + ...`, `var1 * 1 * ...` | `5000`, `var1`; no `RecursionError` | `test_long_lines_fold_without_recursion_errors` |
| E55 | optimized vs original | 600 random programs × 3 inputs | same `res` | `test_same_result_as_the_original_on_random_programs` |
| E56 | `fold_constants` | 400 random programs | nothing foldable left; never worse than DCE only | `test_nothing_foldable_is_left_and_never_worse_than_dead_code_only` |
| E57 | `fold_constants` | no side effects | input program unchanged | `test_input_program_is_not_changed` |

## 8. Gotchas
- Fix order matters for the story: the given multi-digit test fails on the *cost* assertion first, so bug 2 only
  shows after bug 1 is fixed. Print what the loader returns for every file, not just the failing assertion.
- `line[-1]` is a character. Use `split()` and parse the whole token; values like 18 and 11 look right only in
  their last digit.
- Copy `DEFAULT_COSTS` (`dict(...)`) before writing to it; otherwise one file's costs leak into the next.
- Match exact token shapes, not `startswith("# COST")`: a plain comment can start with the same word.
- Reviewing the AI's fix: accept a token split or a strict regex; reject `line.split()[-1]` for COST lines
  without checking the operator, and reject dropping the default fallback without saying so.
- Part 2: free a value *before* storing the line's result. Freeing after gives 2 on `instruction5`, not 1.
- Don't count the hidden result of `b * c` inside `a + b * c`; `instruction3` expects 1.
- Build a tree even though cost is just "count the operators": Part 4's folding needs precedence (`2 + 3 * x`
  can't fold `2 + 3`).
- A long `a + a + ... + a` line is a tree thousands of levels deep. The first version walked it recursively and
  hit `RecursionError` at 5,000 terms; `_ops_and_names` walks with a stack (E27). Deep parentheses still recurse in the parser.
- Reviewing the AI's analyzer: reject `eval` or Python's `ast` with `/` (true division, and runs code); reject
  counting operators with `line.count("-")` once negative literals appear; check freeing order against
  `instruction5`.
- Part 3: one backward pass works only because each variable is assigned once. With reassignment you'd need
  per-definition liveness, not per-name.
- Remove dead code *before* measuring memory; a dead value still takes a slot on its own line (E36: 3 → 1).
- A forward pass ("is this read later?") misses chains: `dead1` *is* read, by `dead2`, which is itself dead.
  Go backwards from `res`, or repeat until nothing changes (the O(N²) reference).
- Keep the original order of kept lines; the memory analysis depends on it.
- Reviewing the AI's code: reject "remove lines whose target is never read" done once (misses chains); check it
  raises or handles a missing `res` instead of returning an empty program silently.
- Part 4: fold *before* dead-code removal; folding is what makes `tmp1 = 8 + 2` and `dead = 9 / 3` unread.
- Simplify bottom-up: `res2 + res3 + 0` parses as `(res2 + res3) + 0`, so the `+ 0` sits at the top.
- Propagate copies, not just literals: `res3 = res1 / 1` makes `res3` a copy of `res1`. Without that, `res3`
  stays alive and `instruction7` has an extra slot.
- Check for `int` with `type(x) is int`; a tree node compared with `== 0` is simply `False`, but don't rely on
  truthiness (`if not x`) for literals, since `0` is falsy.
- `//` floors and C truncates: they differ only for negative results (`-7 / 2`). Say which one you chose.
- Reviewing the AI's folder: reject `eval` on literal subtrees (true division with `/`, runs code); reject
  folding `x / 0` (crashes the optimizer); check `x * 0` is `0`, not `x`; check it walks iteratively.
- Data lives in `tests/data/` (moved from `data/`). Run: `./run.sh` (solution, all parts) or `./run.sh original 1`.
