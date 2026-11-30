# Expense Rule Engine — Summary

## 1. Problem
A rules engine for a corporate card: employees submit expenses (amounts as strings like `"49.99"`), managers pick
policies, and the engine flags individual expenses and whole trips that break them. Four parts: fix numeric
comparison, per-expense rules, per-trip aggregation rules, and composite rules at larger scale.
**Part 1:** `amount_exceeds` compares amounts as text.

1. Part 1: fix `amount_exceeds` (`test_part1_amounts.py` passes). **Done.**
2. Part 2: per-expense rules in `evaluate_rules` (`test_part2_basic_rules.py` passes). **Done.**
   **Pattern:** rule objects with a shared `matches` interface; nested loop expenses × rules.
3. Part 3: per-trip rules (`test_part3_trip_rules.py` passes). **Done.**
   **Pattern:** group by key (trip id), then run aggregate rules once per group.
4. Part 4: composite rules (`test_part4_composite_rules.py` passes). **Done.**
   **Pattern:** composite pattern (predicate tree) with short-circuit evaluation, cheapest child first.

Baseline: 1 of 2 Part 1 tests fails: `amount_exceeds("100.00", 75)` is `False`. The other passes by luck:
`"7.00" > "75"` is `False` only because `"."` sorts before `"5"`. The original also says `"75.00"` exceeds 75.
Part 2: the given test fails with `NotImplementedError`; passes after. 100,000 expenses × 4 rules: 0.20 s.
Part 3: the given test fails with `NotImplementedError`; passes after. 100,000 expenses in 1,000 trips with
4 expense rules + 2 trip rules: 0.26 s.
Part 4: the given test fails with `ImportError` (predicates missing); passes after. 50,000 expenses × 20
composite rules: 0.37 s with cheapest-first ordering vs 0.98 s in written order (same results).

## 2. Bugs
| # | Symptom | Original line | Solution line | Old code → New code |
|---|---|---|---|---|
| 1 | `amount_exceeds("100.00", 75)` → `False`, expected `True`; `("75.00", 75)` → `True`, expected `False` | `expense_rules.py:14` | `expense_rules.py:20` (fix comment at 19) | `amount_text > str(threshold_usd)` → `amount_to_cents(amount_text) > amount_to_cents(str(threshold_usd))` |

**Bug 1, root cause:** `>` on two strings compares character by character, so `"100.00" < "75"` (`"1" < "7"`),
`"1996.00" < "250"`, and `"75.00" > "75"` (longer wins when the start is equal). Large expenses slip under
limits, and exactly-at-limit expenses get flagged. Convert both sides to integer cents with the existing
`amount_to_cents`, the same way the trip rules already compare totals, so every rule uses one number format.

**AI prompt (fix):**
```text
In expense_rules.py, fix `amount_exceeds(amount_text: str, threshold_usd: float) -> bool`. It compares
strings ("100.00" > "75" is False, "75.00" > "75" is True). Convert both to integer cents with the
existing amount_to_cents (threshold via str(threshold_usd)) and return amount > threshold, strictly.
Keep the signature; trip rules already use cents, so all rules agree.
```

**Assumptions:** "exceeds" is strict (`75.00` doesn't exceed 75); amounts are money with at most 2 decimals, so
comparing rounded cents is exact (`"100.004"` would round to `100.00`); `str(threshold)` avoids float noise
(`str(0.1)` is `"0.1"`); bad text like `"$100"` raises `InvalidOperation` rather than being guessed.

## 3. Brute Force
### Part 2: per-expense rules
**Algorithm:** rule objects behind one `matches(expense)` interface; a nested loop over expenses × rules.

**Return type (chosen before coding):**
```python
{
    "expense_violations": {expense_id: [rule_id, ...]},   # only expenses that broke something
    "trip_violations":    {trip_id: [rule_id, ...]},      # filled in Part 3
}
```
- Keyed by id: "what's wrong with expense 004?" is one lookup, and it serializes to JSON as is.
- Rule ids in the order the rules were given; expenses in input order: the same output every run.
- Clean expenses are left out: the report is the list of problems, not a row per expense.
- Two sections: expense findings and trip findings never mix.
- Rejected alternatives: a list of `(expense_id, rule_id)` pairs (needs grouping to read), and a flat
  `{rule_id: [expense_ids]}` (good for "who broke rule X?", worse for reviewing one expense; easy to derive).

**AI prompt:**
```text
In expense_engine.py, implement `evaluate_rules(rules: list[object], expenses: list[dict[str, str]]) ->
dict[str, dict[str, list[str]]]`. Return {"expense_violations": {expense_id: [rule_id, ...]},
"trip_violations": {}}: only expenses with at least one violation, expenses in input order, rule ids in
rule order. Run every rule whose scope is "expense" via rule.matches(expense). Raise ValueError on a
duplicate expense_id or rule_id, or a rule scope this part doesn't support. Don't mutate the inputs.
```

**Data structures:**
- rules (list of rule objects): each has `rule_id`, `scope`, and `matches(expense) -> bool`.
- result dicts (expense id → list of rule ids): insertion order keeps the input order.

**Approach:** Each policy is a small object that answers one question: "does this expense break me?" The engine
doesn't know what the rules check; it just asks every rule about every expense and writes down the ids of the
rules that say yes. Expenses with no violations are dropped from the report. Before starting, I check that rule
ids and expense ids are unique (otherwise the report would be ambiguous) and that every rule is one this part
knows how to run, so a trip rule can't be silently skipped.

```text
def evaluate_rules(rules, expenses):
    check unique rule ids, unique expense ids, every rule.scope == "expense"
    violations = {}
    for expense in expenses:
        hits = [rule.rule_id for rule in rules if rule.matches(expense)]
        if hits: violations[expense["expense_id"]] = hits
    return {"expense_violations": violations, "trip_violations": {}}
```
Time O(E · R), Space O(E · R) worst case for the output.
*Where:* E = expenses, R = rules.

**Assumptions:** field matches are exact and case-sensitive (`"Airfare"` isn't `"airfare"`); an expense missing
`vendor_type` or `expense_type` simply doesn't match rules on that field; a missing `amount_usd` raises.

### Part 3: per-trip rules
**Algorithm:** group expenses by trip id (hash map, first-seen order), then run each trip rule once per trip.

**Return type (discussed before the change):** same shape; Part 3 fills the second section.
```python
{"expense_violations": {expense_id: [rule_id, ...]},
 "trip_violations":    {trip_id:    [rule_id, ...]}}
```
- Two sections, not one merged dict: trip ids and expense ids can be the same string (`"001"` is both an
  expense and a trip in the sample), so one dict would mix them up.
- Each section has the same shape, so a UI renders both the same way; existing callers that only read
  `expense_violations` keep working.
- Alternative considered: a list of `{"scope", "id", "rule_id"}` records. Easier to extend with new scopes
  (per employee, per month), harder to look up one expense. The two-section dict is right for two scopes.

**AI prompt:**
```text
In expense_engine.py, extend evaluate_rules to run rules with scope "trip". Group expenses with
group_expenses_by_trip (trips in first-seen order) and, for each trip, list the rule_ids whose
matches_trip(trip_id, trip_expenses) is True, in rule order. Put them in "trip_violations" keyed by trip_id,
only trips with a violation. Keep the expense section unchanged; still raise ValueError on other scopes.
```

**Data structures:**
- trips (dict: trip id → list of expenses): one pass to build; keeps the order trips first appear.
- trip rules (list): each has `matches_trip(trip_id, expenses) -> bool` and sums in integer cents.

**Approach:** Expense rules work exactly as in Part 2. For trip rules, I first sort the expenses into piles, one
per trip, in one pass. Then for each trip I ask each trip rule "does this trip break you?", giving it the whole
pile; a total rule adds up every amount, a category rule adds up only, say, the meals. Amounts are added in
integer cents, so 2,000 expenses of $0.10 are exactly $200.00 (E29). Trips with no violations are left out, as
with expenses. Any rule that's neither per-expense nor per-trip still raises.

```text
def evaluate_rules(rules, expenses):
    split rules by scope; reject anything else; check unique ids
    expense_violations = as in Part 2
    for trip_id, trip_expenses in group_by_trip(expenses):
        hits = [rule.rule_id for rule in trip_rules if rule.matches_trip(trip_id, trip_expenses)]
        if hits: trip_violations[trip_id] = hits
    return {"expense_violations": ..., "trip_violations": trip_violations}
```
Time O(E · R_e + E · R_t), Space O(E).
*Where:* E = expenses, R_e = expense rules, R_t = trip rules (each trip rule scans each trip's expenses once).

**Assumptions:** trip limits are strict like expense limits ($2,000.00 is fine, $2,000.01 isn't); every expense
has a `trip_id` when trip rules run (a missing one raises `KeyError`); a trip with no meals has a meal total of 0.

## 4. Optimal
### Part 4: composite rules
**Algorithm:** composite pattern: a tree of predicates (`Field`, `Amount`, `And`, `Or`, `Not`), evaluated with
short-circuiting; `And`/`Or` try their children cheapest first, sorted once when the rule is built.

**AI prompt:**
```text
In expense_rules.py, add composable predicates: a Predicate base with `test(expense) -> bool` and a `cost`
estimate; FieldEqualsPredicate(field, value) (exact, missing field is False), AmountGreaterThanPredicate(limit)
via amount_exceeds, AndPredicate(*children), OrPredicate(*children) (raise ValueError if empty), and
NotPredicate(child). And/Or short-circuit and try children cheapest-first (predicates are pure, so order
can't change the answer). Add PredicateExpenseRule(rule_id, predicate) with scope "expense", so the engine
needs no change.
```

**Data structures:**
- predicate tree: leaves ask one question (`vendor_type == "restaurant"`, `amount > 50`); inner nodes combine.
- `cost` on every node: leaf estimates (field 1, amount 3), inner node = sum of children.
- children tuple per `And`/`Or`, sorted by cost once at construction.

**Approach:** Each condition is a small object that answers yes or no for one expense. `And` says yes only if
all its parts do, `Or` if any does, `Not` flips its part. Because they all answer the same question the same
way, they nest freely, and `PredicateExpenseRule` turns any tree into an ordinary rule, so the engine didn't
change at all. To save work, `And` stops at the first "no" and `Or` at the first "yes", and both try their
cheapest parts first: checking a field is a dictionary lookup, parsing an amount is more. Predicates have no
side effects, so the order can't change the answer, only the speed: 0.37 s instead of 0.98 s here.

```text
class AndPredicate:  init(*children): require one or more; children = sorted by cost; cost = sum
                     test(e): return all(child.test(e) for child in children)     # stops at first False
class OrPredicate:   same, with any(...)                                          # stops at first True
class NotPredicate:  test(e): return not child.test(e)
class PredicateExpenseRule(ExpenseRule): matches(e) = predicate.test(e)
```
Time O(P) per expense per rule worst case, often far less; Space O(P) per rule.
*Where:* P = predicate nodes in the rule.

**Assumptions:** predicates are pure (no side effects), which makes reordering safe; empty `And()`/`Or()` raise
rather than pick a vacuous answer; because of short-circuiting, an expense missing `amount_usd` raises only if
the amount check actually runs.

## 5. Complexity
| Function | Time | Space |
|---|---|---|
| `amount_exceeds` | O(1) | O(1) |
| `evaluate_rules`, expense rules | O(E · Σ P_r) worst case | O(E + output) |
| `evaluate_rules`, trip rules | O(E · R_t) | O(E) |
| `AndPredicate`/`OrPredicate` build | O(k log k) once | O(k) |

*Where:* E = expenses, P_r = nodes in rule r, R_t = trip rules, k = children of one node.

| Measurement | Time |
|---|---|
| 100,000 expenses × 4 basic rules | 0.20 s |
| 100,000 expenses, 1,000 trips, 4 + 2 rules | 0.26 s |
| 50,000 expenses × 20 composite rules, cheapest first | 0.37 s |
| same, in written order | 0.98 s |

## 6. Non-coding answers
**Some predicates are much slower than others.** Give each a cost (measured, not guessed: keep a running
average per predicate type) and evaluate `And`/`Or` children cheapest first, or better, by cost divided by the
chance of deciding the result (a check that's false 90% of the time goes first in an `And`). Cache results of
shared sub-predicates per expense: many rules ask `expense_type == "meals"`; compute it once per expense.

**Some rules need database access.** Don't query per expense per rule. Run all cheap predicates first so most
expenses never need the database; collect the keys the remaining ones need (employee ids, vendor ids) and
fetch them in one batched query per batch of expenses; keep a cache with a TTL for slow-changing data (vendor
categories, employee level); and make DB-backed predicates async so other work continues. If the database is
down, mark those rules "not evaluated" instead of "passed".

**Millions of expenses per day, tens of thousands of rules.**
- *Index rules, don't loop over all of them.* Most rules start with an equality (`vendor_type == "restaurant"`).
  Index rules by those fields, so an expense only meets rules that could apply (Rete-style discrimination);
  with 10,000 rules, each expense typically touches a few dozen.
- *Share work.* Compile all rules into one structure; identical sub-predicates across rules are evaluated once.
- *Expense rules are independent:* partition the stream by expense id and scale workers horizontally.
- *Trip rules are aggregations:* partition by trip id, keep running totals per trip (and per category) in a
  key-value store, and update them as each expense arrives, so a trip check is O(1), not a re-sum.
- *Stream, don't batch the whole day:* evaluate on submission (Kafka or similar), write violations to a store,
  and re-evaluate affected expenses when a manager changes a rule (version rules; record which version flagged).
- *Rules are data:* store them as JSON trees, validate on save, and compile to predicate objects in the workers.

**Return type with composite rules?** Unchanged. A composite rule has one `rule_id`, so it shows up like any
other. If reviewers need to know *why*, add an optional explanation (the leaf predicates that decided it).

## 7. Edge cases

**AI prompt:**
```text
In test_part1_extra.py, give me eight tests for `amount_exceeds(amount_text: str, threshold_usd: float) ->
bool`: amounts with more or fewer digits than the limit, equal amounts, one cent over and under, fractional
and float-noisy limits, zero and a million, whitespace and bad text, the rules that call it, and 5,000 random
amounts vs Decimal comparison. Give the expected result for each.
```
```text
In test_part2_extra.py, give me eleven tests for `evaluate_rules(rules, expenses) -> dict`: no rules or no
expenses, clean expenses left out, rule order, expense order, strict limits at 75.00 and 250.00, one expense
breaking three rules, case-sensitive fields and missing fields, duplicate ids, an unknown rule scope, no
mutation, and 100,000 expenses under 3 s. Give the expected result for each.
```
```text
In test_part3_extra.py, give me ten tests for evaluate_rules with TripTotalLimitRule and
TripCategoryLimitRule: strict trip limits, the category rule counting only its category, 2,000 x $0.10 adding
to exactly $200, trip ids equal to expense ids, interleaved trips, trip and rule order, only one kind of rule,
a missing trip_id, 300 random datasets vs a Decimal reference, and 100,000 expenses under 3 s.
```
```text
In test_part4_extra.py, give me eight tests for AndPredicate, OrPredicate, NotPredicate and
PredicateExpenseRule: truth tables, one child and no children, a slow predicate skipped when a cheap one
decides, a slow predicate still run when needed, strict amount and missing fields, composite + simple + trip
rules together, 500 random trees vs plain Python boolean logic, and 50,000 expenses x 20 rules under 5 s.
```

| ID | Area / method | Scenario | Example → expected | Test |
|---|---|---|---|---|
| E1 | `amount_exceeds` | Bug 1: more digits | `"100.00"` vs 75 → `True` | `test_amounts_are_compared_numerically` |
| E2 | `amount_exceeds` | fewer digits | `"7.00"` vs 75 → `False` | `test_small_amounts_do_not_exceed_large_thresholds` |
| E3 | `amount_exceeds` | `153.00`/75, `1996.00`/250, `9.99`/75, `80`/100 | T, T, F, F | `test_more_digits_is_not_automatically_bigger_or_smaller` |
| E4 | `amount_exceeds` | equal | `"75.00"`, `"75"`, `"75.0"` vs 75 → `False` | `test_equal_amount_does_not_exceed` |
| E5 | `amount_exceeds` | ±1 cent | `75.01` → `True`; `74.99` → `False` | `test_one_cent_over_and_under` |
| E6 | `amount_exceeds` | fractional, float-noisy limit | `49.99` vs 49.98 → `True`; vs 49.99 → `False` | `test_fractional_thresholds` |
| E7 | `amount_exceeds` | zero, a million | `0.00`/0 → `False`; `0.01`/0 → `True` | `test_zero_and_large_amounts` |
| E8 | `amount_exceeds` | `" 100.00 "`; `""`, `"$100"`, `"abc"`, `"1,000.00"` | `True`; `InvalidOperation` | `test_whitespace_and_bad_text` |
| E9 | `VendorTypeAmountLimitRule`, `ExpenseAmountLimitRule` | `153.00` restaurant | flagged over 75 and 100; not over 153 | `test_rules_that_use_it_now_flag_large_expenses` |
| E10 | `amount_exceeds` vs `Decimal` | 5,000 random 2-decimal amounts and limits | same answer | `test_matches_decimal_comparison_on_random_amounts` |
| E11 | `evaluate_rules` | the four basic rules on the sample | `003`, `004` (two rules), `007` | `test_flags_expected_expenses_for_basic_rules` |
| E12 | `evaluate_rules` | no rules; no expenses | both sections empty | `test_no_rules_or_no_expenses` |
| E13 | `evaluate_rules` | a clean expense | left out | `test_clean_expenses_are_left_out` |
| E14 | `evaluate_rules` | rules reversed | `004` → `["over_250", "no_airfare"]` | `test_rule_ids_follow_rule_order` |
| E15 | `evaluate_rules` | expenses reversed | keys `007, 004, 003` | `test_expenses_follow_input_order` |
| E16 | `evaluate_rules` | `75.00`/`75.01` restaurant, `250.00`/`250.01` hotel | only the `.01` ones flagged | `test_limits_are_strict` |
| E17 | `evaluate_rules` | $300 restaurant airfare | three rule ids | `test_one_expense_can_break_every_rule_that_applies` |
| E18 | `evaluate_rules` | `"Airfare"`, `"Restaurant"`; no type fields | not flagged | `test_field_matching_is_exact_and_missing_fields_do_not_match` |
| E19 | `evaluate_rules` | duplicate expense id; duplicate rule id | `ValueError` | `test_duplicate_expense_or_rule_ids_raise` |
| E20 | `evaluate_rules` | rule with scope `"fleet"` | `ValueError` | `test_unknown_rule_scope_raises` |
| E21 | `evaluate_rules` | no side effects | expenses unchanged | `test_inputs_are_not_changed` |
| E22 | `evaluate_rules` | 100,000 expenses × 4 rules | < 3 s; every airfare flagged | `test_large_batch` |
| E23 | `evaluate_rules` | all six rules on the sample | expense section as Part 2; trip `002` → both trip rules | `test_reports_trip_level_violations_alongside_expense_violations` |
| E24 | `TripTotalLimitRule` | trip at 2,000.00 vs 2,000.01 | only `over` flagged | `test_trip_limits_are_strict` |
| E25 | `TripCategoryLimitRule` | meals 200.00 + supplies 500; then + 0.01 meal | not flagged; then flagged | `test_category_limit_only_counts_its_category` |
| E26 | `evaluate_rules` | expense `001` in trip `001` | both sections report `001` separately | `test_trip_ids_and_expense_ids_can_be_the_same` |
| E27 | `evaluate_rules` | trip `a` split around trip `b` | `a` summed across the split | `test_interleaved_trips_are_grouped` |
| E28 | `evaluate_rules` | trips `z`, `a`; rules reversed | keys `z, a`; ids in rule order | `test_trip_order_and_rule_order` |
| E29 | `TripCategoryLimitRule` | 2,000 × `0.10` meals; then + `0.01` | exactly 200.00 not flagged; then flagged | `test_many_small_amounts_add_up_exactly` |
| E30 | `evaluate_rules` | only trip rules; only expense rules | the other section empty | `test_only_trip_rules_or_only_expense_rules` |
| E31 | `evaluate_rules` | no `trip_id` with trip rules | `KeyError` | `test_expense_without_trip_id_raises_when_trip_rules_run` |
| E32 | `evaluate_rules` vs `Decimal` | 300 random datasets, 5 trips | same trip violations | `test_matches_a_decimal_reference_on_random_trips` |
| E33 | `evaluate_rules` | 100,000 expenses, 1,000 trips | < 3 s; exactly the 500 even trips flagged | `test_large_batch` |
| E34 | `PredicateExpenseRule` | three composite rules on 5 expenses | `101`, `102` (two), `103`, `105` | `test_supports_and_or_and_not_rule_composition` |
| E35 | `And`/`Or`/`Not` | all four input combinations; double `Not` | matches `and`/`or`/`not` | `test_truth_tables` |
| E36 | `And`/`Or` | one child; none | child's value; `ValueError` | `test_single_child_and_empty_combinations` |
| E37 | `And`/`Or` | slow predicate written first, cheap one decides | slow never runs; cheap runs once | `test_slow_predicate_is_skipped_when_a_cheap_one_decides` |
| E38 | `And` | cheap one is true | slow one runs once | `test_slow_predicate_still_runs_when_needed` |
| E39 | `AmountGreaterThanPredicate`, `FieldEqualsPredicate` | `50.00` vs 50; missing `vendor_name` | `False`; `Not` of it `True` | `test_amount_predicate_is_strict_and_missing_fields_do_not_match` |
| E40 | `evaluate_rules` | composite + simple + trip rules | all three report correctly | `test_composite_rules_mix_with_simple_and_trip_rules` |
| E41 | predicate trees vs Python booleans | 500 random trees × 10 expenses | same answer | `test_reordering_never_changes_the_answer_on_random_trees` |
| E42 | `evaluate_rules` | 50,000 expenses × 20 composite rules | < 5 s (measured 0.37 s) | `test_many_composite_rules_on_many_expenses` |

## 8. Gotchas
- String `>` is dictionary order: it looks right for same-length numbers and wrong otherwise. The given "small
  amount" test passes on the buggy code by luck; test equal amounts and longer numbers too (E3, E4).
- Don't fix it with `float(amount_text) > threshold`: floats can't hold most cents exactly. Integer cents (or
  `Decimal`) match how trip totals are already computed.
- Use `str(threshold)` before `Decimal`: `Decimal(0.1)` is `0.1000000000000000055…`.
- Reviewing the AI's fix: accept cents or `Decimal(amount_text) > Decimal(str(threshold))`; reject `float()`
  and reject `>=` (changes "exceeds" to "at least").
- Part 2: choose and say the return type *before* coding; the test fixes the shape, but explain why (lookup
  by id, only violators, stable order, two sections).
- Keep rule order inside each list; the test compares lists, so `["no_airfare", "over_250"]` must stay in rule order.
- Fail loudly on rules the engine can't run yet (unknown scope) instead of skipping them silently.
- Reviewing the AI's engine: reject `isinstance` checks for each rule class (every new rule edits the engine);
  reject including clean expenses with empty lists; check it doesn't mutate the expense dicts.
- Part 3: keep trip and expense results in separate sections; `"001"` is both an expense and a trip (E26).
- Group in one pass, then evaluate; don't filter all expenses once per trip (O(T · E)).
- Sum cents, not floats: adding 0.10 two thousand times as floats gives 199.99999999999292, not 200, so totals
  right at a limit can land on the wrong side. Integer cents give exactly 20,000 (E29).
- My first large-batch test expected 1,000 flagged trips; it's 500, because `i % 1000` and `i % 2` share parity
  (even trips are all meals, odd trips all supplies). Work the expected value out, don't guess it.
- Reviewing the AI's change: reject making trip rules a special case inside the expense loop; reject one merged
  dict for both scopes; check trips without violations are left out.
- Part 4: reordering `And`/`Or` children is only safe because predicates are pure. A predicate with side effects
  (logging a charge, calling an API that rate-limits) must not be reordered or skipped silently.
- Sort children once when the rule is built, not on every `test` call.
- Reuse `amount_exceeds` in the amount predicate, so composite and simple rules agree on money (strict, cents).
- Decide empty `And()`/`Or()`: Python's `all([])` is `True` and `any([])` is `False`; a policy with no conditions
  that flags everything is almost certainly a mistake, so raise.
- Reviewing the AI's design: reject string rules parsed with `eval` (code injection from manager input); reject
  `isinstance` chains in the engine; check `And` uses `all(generator)` (stops early), not `all([list])`.
- Run: `./run.sh` (solution, all parts) or `./run.sh original 1` to see the original failures.
