# Card Hand — Summary

## 1. Problem
Two players' five-card hands in a poker-like game (`"AH"`, `"10D"`, `"QS"`, ...), compared by an ordered set of
hand-strength rules (four of a kind > full house > three of a kind > two pair > one pair > high card). Four
parts: fix card parsing, compare complete hands, compare partially received hands, and make the rules
extensible. **Part 1:** `parse_card` can't read `10`.

1. Part 1: fix `parse_card` (`test_part1_parsing.py` passes). **Done.**
2. Part 2: `compare_hands` for complete hands (`test_part2_complete_hands.py` passes). **Done.**
   **Pattern:** ordered rule list (strategy objects) + lexicographic tuple comparison.
3. Part 3: `compare_partial_hands` (`test_part3_partial_hands.py` passes). **Done.**
   **Pattern:** enumerate completions as rank multisets; min/max bounds first, then a pair scan with early exit.
4. Part 4: extensible rules (`test_part4_extensible_design.py` passes). **Done.**
   **Pattern:** strategy objects in a validated, pre-sorted `RankingRules` + memoized scoring (LRU cache).

Baseline: 1 of 2 Part 1 tests fails: `parse_card("10H")` raises `invalid rank: '10H'`. The original also accepts
`"AKH"` as the ace of hearts.
Part 2: 5 given tests fail with `NotImplementedError`; all pass after. 100,000 comparisons take 1.10 s.
Part 3: 2 given tests fail with `NotImplementedError`; all pass after. Both hands empty: 0.080 s (brute force
would need about 6.7 trillion pairs). A forced case with 1 + 2 cards missing: 0.001 s vs 0.213 s brute force.
Part 4: the given test already passed after Part 2 (rules were objects). After the refactor, 100,000
comparisons over 200 distinct hands: 1.08 s → 0.04 s; all-new hands: 1.10 s → 1.20 s (cache overhead).

## 2. Bugs
| # | Symptom | Original line | Solution line | Old code → New code |
|---|---|---|---|---|
| 1 | `parse_card("10H")` raises `ValueError`, expected rank 10; `"AKH"` is accepted as `AH` | `hand_utils.py:46` | `hand_utils.py:52` (fix comment at 50) | `card_text[0]` → `card_text[:-1]` |

**Bug 1, root cause:** the rank is taken as the first character only. Every rank is one character except `10`,
so `"10H"` becomes rank `"1"`, which isn't in `RANK_TO_VALUE`. The same slice ignores anything between the
first character and the suit, so `"AKH"` or `"100H"` pass as valid cards. The suit is always the last
character; the rank is everything before it, checked against `RANK_TO_VALUE`.

**AI prompt (fix):**
```text
In hand_utils.py, fix `parse_card(card_text: str) -> Card`. rank_text = card_text[0] reads only the first
character, so "10H" fails and "AKH" passes as an ace. Use everything before the last character as the rank,
uppercased, and keep the RANK_TO_VALUE and VALID_SUITS checks. Keep the signature and Card.text format.
```

**Assumptions:** lowercase input is accepted and normalized (`"qs"` → `QS`); `T` is not a valid ten (it isn't
in `RANK_TO_VALUE`).

## 3. Brute Force
### Part 2: compare complete hands
**Algorithm:** ordered rule list (one evaluator object per category) + lexicographic tuple comparison.

**AI prompt:**
```text
In card_hand.py, implement build_default_evaluators, `score_hand(hand: Sequence[str], evaluators:
Sequence[HandCategoryEvaluator] | None = None) -> tuple[int, tuple[int, ...]]`, compare_with_evaluators and
`compare_hands(hand1, hand2) -> str`. Require exactly HAND_SIZE cards; summarize with summarize_hand; try
evaluators from highest category_rank down and return the first match. Compare the (category, tiebreak)
tuples: PLAYER1, PLAYER2 or TIE. Don't reject a card that appears in both hands.
```

**Data structures:**
- `HandSummary` (given): the parsed cards, ranks high to low, and `(rank, count)` pairs.
- evaluator list: one object per category, each with a `category_rank` and an `evaluate(summary)` that returns
  `(category_rank, tiebreak ranks)` or `None`.
- score tuple `(category, (r1, r2, ...))`: Python compares tuples left to right, which is exactly the rule.

**Approach:** I turn each hand into a summary: how many cards of each rank. Then I ask the rules, strongest
first, "does this hand match you?" The first rule that says yes gives the hand's score: its category number
plus the ranks that matter for breaking a tie, most important first (for one pair: the pair's rank, then the
three kickers from high to low). To compare two hands I compare their scores as tuples: category first, and
only if that's equal, the tie-break ranks one by one. Equal tuples are a tie; suits never matter.

```text
def score_hand(hand, rules):
    require 5 cards; summary = summarize_hand(hand)
    for rule in rules sorted by category_rank, high to low:
        if (result := rule.evaluate(summary)): return result
def compare_hands(h1, h2):
    s1, s2 = score_hand(h1), score_hand(h2)
    return player1 if s1 > s2 else player2 if s2 > s1 else tie
```
Time O(R + E log E) per hand, Space O(R).
*Where:* R = cards per hand (5), E = number of rules (6). Effectively constant.

### Part 3: partial hands (brute force)
**Algorithm:** exhaustive enumeration of real-card completions from one deck, with early exit.

**AI prompt:**
```text
In card_hand.py, add `compare_partial_hands_brute_force(hand1: Sequence[str], hand2: Sequence[str], hand_size:
int = HAND_SIZE) -> str`. Unseen = FULL_DECK minus every known card. For each combination fill1 of the
missing count for hand1, and each fill2 from the unseen cards not in fill1, compare with score_hand. Return
UNKNOWN as soon as two different outcomes appear, else the single outcome. Raise ValueError on > hand_size
cards or duplicates.
```

**Approach:** I try every way to finish both hands with cards nobody has shown yet, using one deck, so the
two hands never get the same card. For each pair of finished hands I compare them as in Part 2. If two pairs
give different winners, the missing cards still matter and I return `unknown` immediately; if every pair
gives the same answer, that answer is forced. Exact for any rules, including ones that look at suits, but
the count explodes: one hand missing 1 and the other missing 2 is 42,570 pairs (0.213 s), and two empty hands
are about 6.7 trillion.

```text
def compare_partial_hands_brute_force(h1, h2):
    unseen = deck - known cards
    outcomes = {}
    for fill1 in combinations(unseen, 5 - len(h1)):
        for fill2 in combinations(unseen - fill1, 5 - len(h2)):
            outcomes.add(compare(h1 + fill1, h2 + fill2))
            if len(outcomes) > 1: return unknown
    return the one outcome
```
Time O(C(U, k1) · C(U, k2)), Space O(U).
*Where:* U = unseen cards (42-52), k1, k2 = missing cards per hand.

## 4. Optimal
**Algorithm:** enumerate completions as rank multisets (suits don't matter); decide from each hand's best and
worst possible score; only if those overlap, scan feasible pairs with early exit.

**AI prompt:**
```text
In card_hand.py, implement `compare_partial_hands(hand1: Sequence[str], hand2: Sequence[str], hand_size: int
= HAND_SIZE) -> str`. The bottleneck is enumerating real cards. Rules ignore suits, so enumerate fills as
rank multisets (<= 4 copies minus known; at most 6,188 per hand). Score each with score_hand. If min1 > max2
-> PLAYER1, max1 < min2 -> PLAYER2, all four equal -> TIE; else scan pairs whose combined copies fit and
return UNKNOWN as soon as two outcomes differ.
```

**Data structures:**
- copies left per rank (dict rank → count): 4 minus the cards already shown in either hand.
- rank-multiset fills (dict rank → how many): one entry per *different* way to finish a hand.
- score tuples from Part 2, and each hand's min and max.

**Approach:** The rules only look at ranks, so finishing a hand with `KH` or `KS` gives the same score. I only
try *which ranks* each hand could get, respecting how many copies of each rank are left: at most 6,188 options
for a hand missing all five cards, instead of 2.6 million card combinations. I score every option for each
hand, then look at each hand's best and worst. If player 1's worst still beats player 2's best, player 1 has
won no matter what; the same the other way round; if all four are equal, it's a tie. Otherwise the result is
probably open, so I go through pairs of options (skipping pairs that would need more copies of a rank than
exist) and return `unknown` the moment two pairs disagree. If none disagree, the result was forced after all.
Both hands empty takes 0.080 s.

```text
def compare_partial_hands(h1, h2):
    left = copies left per rank
    fills1 = [(f, score(h1 + f)) for f in rank multisets of size 5 - len(h1) within left]
    fills2 = same for h2
    if min(fills1) > max(fills2): return player1
    if max(fills1) < min(fills2): return player2
    if all four bounds equal: return tie
    for (f1, s1) in fills1, (f2, s2) in fills2 where f1 + f2 fits in left:
        record compare(s1, s2); if two different: return unknown
    return the one outcome
```
Time O(M1 + M2) when bounds decide or outcomes differ early; O(M1 · M2) worst case. Space O(M1 + M2).
*Where:* M1, M2 = rank-multiset fills per hand, at most C(17, 5) = 6,188.

**Assumption:** the rules ignore suits. A suit rule (Part 4's all-red) breaks the rank-multiset shortcut; the
brute force still works for those.

### Part 4: extensible ranking rules
**Algorithm:** strategy pattern (one evaluator object per category) in a `RankingRules` object that sorts and
validates the rules once, plus an LRU cache of hand scores.

**AI prompt:**
```text
In card_hand.py, add `class RankingRules` built from a list of HandCategoryEvaluator. In __init__ sort by
category_rank (high first) once, raise ValueError on duplicate category_rank, and record whether any rule
uses_suits. Add score(hand) cached by the sorted card tuple (lru_cache, bounded) and compare(h1, h2). Make
score_hand, compare_with_evaluators, compare_hands and compare_partial_hands go through it; reuse one
RankingRules per evaluator list. compare_partial_hands takes optional evaluators and falls back to the
brute force when a rule uses suits. Keep every public signature working.
```

**Data structures:**
- `RankingRules.evaluators`: tuple of rules sorted by `category_rank`, high first; built once.
- score cache (`lru_cache`, 100,000 entries, keyed by the sorted card tuple): a repeated hand costs one lookup.
- `uses_suits` flag per rule (default `True`; the six built-ins set `False`): tells Part 3 whether the
  rank-only shortcut is safe.
- `DEFAULT_RULES`, plus a small cache of `RankingRules` per evaluator list, so plain lists also get caching.

**Approach:** Each hand category is its own small class with a rank number and an `evaluate` method. A new
category is one new class; the comparator never changes. `RankingRules` takes the list, sorts it by rank once,
and refuses two rules with the same rank, because then the order between them would be a hidden accident of
list position. Scoring a hand asks the rules strongest first and keeps the first answer, and remembers it: the
same five cards in any order are looked up, not re-scored. Each rule also says whether it looks at suits; if
any rule does, partial comparison can't use the rank-only shortcut and uses the exact brute force instead.

```text
class RankingRules:
    init(rules): check ranks unique; rules = sorted by rank, high first; uses_suits = any(rule.uses_suits)
    score(hand): require 5 cards; return cached(sorted(hand))      # cache miss: first matching rule
    compare(h1, h2): return outcome(score(h1), score(h2))
compare_hands(h1, h2) = DEFAULT_RULES.compare(h1, h2)
compare_partial_hands(h1, h2, rules): brute force if rules.uses_suits, else the Part 3 rank shortcut
```
Time: O(E) per new hand (E rules, each O(1) on 5 cards), O(1) per repeated hand; building rules O(E log E)
once. Space: O(C) for the cache.
*Where:* E = rules, C = cache size (100,000).

## 5. Complexity
| Function | Time | Space |
|---|---|---|
| `parse_card` | O(1) | O(1) |
| `score_hand`, `compare_hands` | O(1) (5 cards, 6 rules) | O(1) |
| `compare_partial_hands_brute_force` | O(C(U, k1) · C(U, k2)) | O(U) |
| `compare_partial_hands` | O(M1 + M2) typical, O(M1 · M2) worst | O(M1 + M2) |
| `RankingRules(...)` | O(E log E), once | O(E) |
| `RankingRules.score` | O(E) new hand, O(1) cached | O(C) cache |

| Case | optimized | brute force |
|---|---|---|
| both hands empty | 0.080 s | ~6.7 × 10¹² pairs, not run |
| empty vs four aces + K | 0.029 s | — |
| 1 + 2 cards missing, forced | 0.001 s | 0.213 s |

| 100,000 comparisons | before Part 4 | after Part 4 |
|---|---|---|
| 200 distinct hands, reused | 1.08 s | 0.04 s |
| all-new hands | 1.10 s | 1.20 s |

## 6. Non-coding answers
**How are hands represented?** Card text → `Card(rank, suit, text)` (Part 1) → `HandSummary`: cards, ranks high
to low, and `(rank, count)` pairs sorted by count then rank. Every rule reads the summary, never the raw strings.

**How is rule precedence enforced?** By each rule's `category_rank` (four of a kind 6 … high card 1).
`RankingRules` sorts the rules by it once (Part 4) and `score_hand` returns the first match, so the order of the list doesn't matter (E19),
and the score's first element is the category, so a stronger category always wins the tuple comparison.

**How are ties broken?** Each rule returns its tie-break ranks in order of importance: four of a kind (quad,
kicker); full house (triple, pair); three of a kind (triple, kickers high to low); two pair (high pair, low pair,
kicker); one pair (pair, kickers); high card (all five, high to low). Tuples compare left to right; if every rank
is equal, it's a tie. Suits never break ties.

**When is a partial result `unknown`?** When two different ways to finish the hands, from one deck, give
different results. A card already shown in either hand can't be drawn: if player 2 holds `AS`, player 1's
three aces can never become four (E33).

**Time complexity?** Scoring a new hand is O(E): at most every rule once, each on 5 cards. A repeated hand is
O(1) from the cache (plus sorting 5 cards for the key). Sorting the rules is O(E log E), paid once per rule set.

**Chain of conditionals vs this design?** An `if quads ... elif full house ...` chain is shorter, easy to read,
and the order is right there on the screen; fine for six fixed rules. But every new category edits the
comparator, the order lives in code position, and custom rule sets (Part 4's "all red") mean copying the
chain. Rule objects cost a little indirection: one class per category and a sort. In return a rule can be
added, removed, tested alone, or ranked differently per game, with the order explicit in `category_rank`
and duplicates rejected. The cache helps when the same hands come back (simulations, leaderboards); for
all-new hands it costs about 9% (1.10 s → 1.20 s).

**Why the `uses_suits` flag?** Part 3's speed-up assumes suits never matter. A rule like "all red" breaks
that. Rather than silently giving wrong partial answers, rules declare it, unknown rules are assumed to use
suits, and partial comparison falls back to the exact brute force (E51).

**Rule design choices:** I kept the six given rules. Straight and flush aren't in this game's rule set; adding
them is one evaluator class each (Part 4). A card may appear in both hands, since the Part 4 test does that.

## 7. Edge cases

**AI prompt:**
```text
In test_part1_extra.py, give me eight tests for `parse_card(card_text: str) -> Card`: all 52 cards round-trip,
10 in every suit, lowercase, extra rank characters ("AKH", "100H", "1H", "01H", "1OH", "11H"), bad suit or too
short, 10 inside summarize_hand, 9 < 10 < J, and a duplicate 10 in different case. Give the expected result
for each.
```
```text
In test_part2_extra.py, give me fourteen tests for `compare_hands(hand1, hand2) -> str`: every category beats
every lower one, two-pair / full-house / quads tie-breaks, tens, kickers to the last card, suits never decide,
the same card in both hands, wrong sizes and duplicates, shuffled evaluator lists, tuples as input, swapping
flips the result, and 8,000 random hands vs an independent scorer. Give the expected result for each.
```
```text
In test_part3_extra.py, give me twelve tests for `compare_partial_hands(hand1, hand2, hand_size=5) -> str`:
complete hands match Part 2, a card held by the other hand can't be drawn, forced wins either way, both
empty, a tie, one missing on each side (forced and unknown), invalid input, no mutation, swapping flips,
and 150 random small gaps vs the brute force. Give the expected result for each.
```
```text
In test_part4_extra.py, give me thirteen tests for `RankingRules` and the public comparators: explicit default
order, a rule appended last still ranked by category_rank, duplicate and empty rule sets, no rule matching,
each hand scored once (counting evaluator), card order sharing a cache entry, plain lists reusing the cache,
rule sets not sharing scores, cache_size=1, uses_suits defaults, a suit rule forcing the exact partial path,
a suit-blind custom rule, and unchanged Part 2/3 results.
```

| ID | Area / method | Scenario | Example → expected | Test |
|---|---|---|---|---|
| E1 | `parse_card` | Bug 1: ten | `"10H"` → rank 10, suit `H` | `test_parses_ten_as_a_two_character_rank` |
| E2 | `parse_card` | face card | `"QS"` → 12, `S` | `test_parses_face_cards` |
| E3 | `parse_card` | all 52 cards | rank, suit, text round-trip | `test_every_card_in_the_deck_parses_back_to_itself` |
| E4 | `parse_card` | ten in every suit | `10H/D/C/S` → 10 | `test_ten_in_every_suit` |
| E5 | `parse_card` | lowercase | `"qs"` → `QS`; `"10h"` → `10H` | `test_lowercase_is_normalized` |
| E6 | `parse_card` | extra rank characters | `AKH`, `100H`, `1H`, `01H`, `1OH`, `11H` → `ValueError` | `test_extra_characters_in_the_rank_are_rejected` |
| E7 | `parse_card` | bad suit, too short | `""`, `H`, `A`, `10`, `AX`, `10X` → `ValueError` | `test_bad_suit_or_too_short_is_rejected` |
| E8 | `summarize_hand` | pair of tens | `rank_counts` starts `(10, 2)` | `test_ten_counts_correctly_in_a_hand_summary` |
| E9 | `parse_card` | ordering | 9 < 10 < J | `test_ten_ranks_between_nine_and_jack` |
| E10 | `summarize_hand` | `10H` and `10h` | duplicate → `ValueError` | `test_duplicate_ten_is_caught_even_with_different_case` |
| E11 | `compare_hands` | trips vs pair | `AAA72` vs `KKQJ9` → player1 | `test_three_of_a_kind_beats_one_pair` |
| E12 | `compare_hands` | pair rank, then kickers | `AAK72` vs `KKQJ9` → player1 | `test_pair_tiebreak_uses_pair_rank_then_kickers` |
| E13 | `compare_hands` | same ranks, other suits | → tie | `test_same_rank_pattern_and_kickers_is_a_tie` |
| E14 | `compare_hands` | full house vs trips | `QQQ22` vs `AAA73` → player1 | `test_full_house_beats_three_of_a_kind` |
| E15 | `compare_hands` | ace-high vs a pair | `AK973` vs `QQ852` → player2 | `test_high_card_can_lose` |
| E16 | `compare_hands` | 6 × 6 category ladder | stronger always wins, both orders | `test_each_category_beats_every_lower_one` |
| E17 | `compare_hands` | two pair | high pair, then low pair, then kicker | `test_two_pair_compares_high_pair_then_low_pair_then_kicker` |
| E18 | `compare_hands` | `33322` vs `222AA` | triple first → player1 | `test_full_house_compares_triple_before_pair` |
| E19 | `score_hand` | shuffled rule lists | same scores | `test_evaluator_list_order_does_not_matter` |
| E20 | `compare_hands` | four 9s, kicker 2 vs 3 | → player2 | `test_four_of_a_kind_uses_the_kicker` |
| E21 | `compare_hands` | pair of 10s vs 9s, vs Js | wins, loses | `test_tens_rank_between_nine_and_jack` |
| E22 | `compare_hands` | differ only in the last kicker | → player1 | `test_kickers_are_compared_down_to_the_last_card` |
| E23 | `compare_hands` | all hearts vs mixed, same ranks | → tie | `test_suits_never_break_a_tie` |
| E24 | `compare_hands` | identical hands | → tie, no error | `test_same_card_may_appear_in_both_hands` |
| E25 | `compare_hands` | 4, 6, 0 cards; duplicate; `1D` | `ValueError` | `test_wrong_hand_size_or_duplicate_raises` |
| E26 | `compare_with_evaluators` | tuple input | works; list unchanged | `test_accepts_tuples_and_does_not_change_the_input` |
| E27 | `compare_hands` | 1,000 random pairs, swapped | result flips | `test_swapping_hands_flips_the_result` |
| E28 | `compare_hands` vs reference | 5,000 random pairs | same result | `test_matches_an_independent_scorer_on_random_hands` |
| E29 | `compare_hands` vs reference | 3,000 pairs from ranks 2, 3, 10, A | same result | `test_matches_on_paired_heavy_hands` |
| E30 | `compare_partial_hands` | four aces missing 1 vs full house | → player1 | `test_returns_winner_when_outcome_is_already_forced` |
| E31 | `compare_partial_hands` | one card missing each | → unknown | `test_returns_unknown_when_missing_cards_can_change_the_result` |
| E32 | `compare_partial_hands` | both complete | same as `compare_hands` | `test_complete_hands_give_the_part_2_answer` |
| E33 | `compare_partial_hands` | `AS` in player 2's hand | three aces can't improve → player2; `AS` unseen → unknown | `test_card_in_the_other_hand_cannot_be_drawn` |
| E34 | `compare_partial_hands` | three aces + K, 1 missing, vs a pair | → player1 | `test_complete_hand_against_a_forced_partial` |
| E35 | `compare_partial_hands` | four aces missing 1 vs empty | → player1 | `test_four_aces_missing_the_kicker_beat_an_empty_hand` |
| E36 | `compare_partial_hands` | empty vs four aces + K | → player2 | `test_empty_hand_cannot_beat_four_aces_with_king` |
| E37 | `compare_partial_hands` | both empty | → unknown | `test_both_hands_empty_is_unknown` |
| E38 | `compare_partial_hands` | same ranks, complete | → tie | `test_identical_complete_ranks_tie` |
| E39 | `compare_partial_hands` | 1 missing each: `2346` vs `AAKK`; `2246` vs `AKQJ` | player2; unknown | `test_one_missing_card_on_each_side` |
| E40 | `compare_partial_hands` | 6 cards, duplicate, `XX`, `hand_size=6` | `ValueError` | `test_invalid_input_raises` |
| E41 | `compare_partial_hands` | no side effects | inputs unchanged | `test_input_is_not_changed` |
| E42 | `compare_partial_hands` | 40 random partial pairs, swapped | result flips | `test_swapping_hands_flips_the_result` |
| E43 | `compare_partial_hands` vs brute force | 150 random cases, ≤ 2 missing, pair-heavy | same result; player1, player2, unknown all seen | `test_matches_brute_force_on_random_small_gaps` |
| E44 | `compare_with_evaluators` | "all red" (rank 100) added in front | red ace-high beats a pair → player1 | `test_custom_evaluator_can_be_added_without_rewriting_comparator` |
| E45 | `DEFAULT_RULES` | rule order | ranks `[6, 5, 4, 3, 2, 1]` | `test_default_order_is_explicit_and_strongest_first` |
| E46 | `compare_with_evaluators` | "all red" appended *last* | still wins; default rules unchanged | `test_new_rule_position_comes_from_its_rank_not_list_position` |
| E47 | `RankingRules` | two rules with rank 1; no rules | `ValueError` | `test_duplicate_or_empty_rule_sets_are_rejected` |
| E48 | `score_hand` | only "all red", black hand | `ValueError` | `test_hand_no_rule_matches_raises` |
| E49 | `RankingRules.compare` | same pair 100 times | 2 evaluations | `test_each_distinct_hand_is_scored_once` |
| E50 | `RankingRules.score` | same cards reversed | 1 evaluation | `test_card_order_does_not_create_a_new_cache_entry` |
| E51 | `compare_partial_hands` | "all red", 4 red cards vs three aces | default player2; with rule unknown; = brute force | `test_partial_hands_with_a_suit_rule_use_real_cards` |
| E52 | `compare_with_evaluators` | same list 50 times | 2 evaluations | `test_plain_evaluator_lists_also_reuse_the_cache` |
| E53 | `score_hand` | default, then "all red", then default | 1, 100, 1 | `test_rule_sets_do_not_share_cached_scores` |
| E54 | `RankingRules` | `cache_size=1` | same answers as default | `test_tiny_cache_still_gives_correct_answers` |
| E55 | `RankingRules.uses_suits` | custom rule without the flag; defaults | `True`; `False` | `test_custom_rules_default_to_using_suits` |
| E56 | `compare_partial_hands` | suit-blind custom rule (rank 7) | matches brute force | `test_rank_shortcut_still_used_for_suit_blind_custom_rules` |
| E57 | public functions | Part 2/3 examples | unchanged | `test_public_functions_keep_their_part_2_and_3_behavior` |

## 8. Gotchas
- Every rank is one character except `10`. Slice from the end: suit = last character, rank = the rest.
- Validate the whole rank string against `RANK_TO_VALUE`: a first-character fix that special-cases `"1"` still
  lets `"AKH"` through (E6).
- `"10"` alone is two characters, so it passes the length check and must fail on the suit (`"0"`).
- E10 passes on the original code for the wrong reason: `"10H"` raises while parsing, before the duplicate check.
  Check *why* a `ValueError` test passes.
- Reviewing the AI's fix: accept `card_text[:-1]` or a regex like `^(10|[2-9JQKA])([HDCS])$`; reject
  `if card_text.startswith("10")` special-casing, which still ignores extra characters.
- Part 2: sort rules by `category_rank`, don't trust list order; Part 4 prepends a custom rule.
- Don't reject a card that appears in both hands: the Part 4 test has `KD` in both.
- Check the hand size before evaluating: with 4 cards, `FourOfAKindEvaluator` calls `max()` on nothing and
  raises an unclear error.
- Random hands rarely produce quads or full houses; a second random test draws from 4 ranks only (E29).
- Reviewing the AI's comparator: reject comparing only the category; reject summing ranks as a tiebreak
  (`A 7 4 3 2` sums to 30 and would lose to `K Q J 9 8`'s 53, yet ace-high wins); reject comparing rank
  strings (`"10" < "9"` as text).
- Part 3: draw from one deck. Remove every card shown in *either* hand, and don't give both hands the same
  unseen card (E33).
- Enumerate ranks, not cards: suits don't matter here, which shrinks 2.6 million fills to 6,188.
- Bounds alone are a shortcut, not the full answer: when they overlap, check real pairs (and their copy
  limits) before saying `unknown`.
- Return `unknown` as soon as two outcomes differ; checking every pair is only needed for forced results.
- My first "unknown" test (`2346` vs `AAKK`) was wrong: two pair already beats any one-card fill of `2346`. The
  brute force confirmed `player2`. Check expected values against the reference, not intuition.
- Reviewing the AI's partial comparison: reject "compare only the known cards" and "best case vs best case"
  (both ignore that the worse hand may still catch up); reject filling from a fresh deck per hand.
- Part 4: the given test already passed after Part 2. The real work is the other two requirements: explicit,
  validated order and no repeated work. Say so instead of claiming the test as Part 4's result.
- Reject duplicate `category_rank`s: with two equal ranks, which rule wins depends on list order.
- Key the cache on `tuple(sorted(hand))`: lists aren't hashable, and card order shouldn't matter.
- Cache per rule set, not globally: the same hand scores 1 under default rules and 100 with "all red" (E53).
- Default `uses_suits` to `True`: a new rule that forgets the flag gets the slow exact path, not a wrong
  answer. Removing the fallback makes E51 fail.
- My first E51 expected `player2` for 4 red cards vs a pair of aces under default rules; it's `unknown` (player 1
  can still draw `AD` with better kickers). Three aces make it forced. Check expected values with the brute force.
- Reviewing the AI's refactor: reject a global `@lru_cache` on `score_hand(hand, evaluators)` (lists aren't
  hashable, and caches leak across rule sets); reject sorting rules on every call.
- Run: `./run.sh` (solution, all parts) or `./run.sh original 1` to see the original failures.
