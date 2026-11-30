# Max Unique Characters 1 — Summary

## 1. Problem
Given a list of strings, choose a subset whose concatenation repeats no character, covering as many distinct
characters as possible. Four parts: fix validation, then build and optimize the solver. **Part 1:**
`validate_selection` (used by the tests to check a subset and score it) rejects everything.

1. Part 1: fix `validate_selection` (`test_part1_validation.py` passes). **Done.**
2. Part 2: implement `maximize_unique_characters` (`test_part2_solver_basic.py` passes). **Done**, with
   backtracking. **Pattern:** backtracking over subsets: take or skip each word, never taking a clashing one.
3. Part 3: scale to larger inputs (`test_part3_solver_optimized.py` passes). **Done**, with branch and bound
   over word bitmasks. Every Part 4 test passes too, including the 84-word one the brute force can't finish.
4. Part 4: full solver. Not given yet.

Baseline: 7 of 8 validation tests fail (only the empty selection passes), plus 12 errors in Parts 2-4, where
`maximize_unique_characters` isn't implemented. With the Part 2 brute force, every Part 3 test and two of three
Part 4 tests pass too; only `test_full_alphanumeric_coverage` (84 words) runs past 30 s.

## 2. Bugs
| # | Symptom | Original line | Solution line | Old code → New code |
|---|---|---|---|---|
| 1 | `{"ab", "cd"}` is rejected, expected `(True, 4)`; every non-empty selection is rejected | `subset_utils.py:24-32` (`validate_selection`) | `subset_utils.py:40-47` (fix comment at 21) | `if ch in set(w):` → `if ch in taken:`, then `taken.add(ch)`; return `len(taken)` |

**Bug 1, root cause:** each character was checked against its own word, `ch in set(w)`, which is always true. It
must be checked against the characters already taken. Adding each character to `taken` as it's checked catches a
repeat inside one word (`"aa"`) as well as across words (`"ab"`, `"bc"`). The score is then the number of distinct
characters taken.

## 3. Brute Force
**Algorithm:** backtracking over every subset: skip each word, or take it if it shares no character with the picks.

**AI prompt:**
```text
In max_unique.py, add `maximize_unique_characters_brute_force(words:
Sequence[str]) -> Set[str]`. Solve this with backtracking: for each word, try skipping it,
then taking it only if it has no repeated character and shares none with the words picked so
far, and undo the pick after exploring. Return the picked set with the most distinct
characters, an empty set for no words, and raise TypeError if any word isn't a string.
```

**Data structures:**
- candidates list: the words with no repeated character of their own.
- chosen list: the words picked on the current branch.
- taken set: the characters those words use, so "does this word clash?" is one check per character.

**Approach:** I will first raise `TypeError` if any item isn't a string, and drop words that repeat a character of
their own, since they can never be picked. Then, for each word in turn, I try skipping it, and also taking it if
none of its characters are already taken, undoing the pick afterwards. At the end of each branch I keep the picks
if they cover more characters than the best so far. Every subset that could be valid is tried, so the answer is
optimal. The clash check prunes a lot: 66 two-letter words take 0.24 s, but 91 take 4.7 s.

```text
def brute_force(words):
    raise TypeError if any word isn't a string
    candidates = words with no repeated character of their own
    explore(0, chosen = [], taken = empty set)
    return best

def explore(i, chosen, taken):
    if i == number of candidates:
        keep chosen if it covers more than best
        return
    explore(i + 1, chosen, taken)                # skip word i
    if word i shares nothing with taken:
        add word i to chosen and its letters to taken
        explore(i + 1, chosen, taken)            # take word i
        remove word i again                      # undo
```
Time O(2^n · L), Space O(n + L).
*Where:* n = words, L = characters in the longest word.

## 4. Optimal
**Algorithm:** branch and bound over one bitmask per distinct letter set, largest first. It's exact: it proves
the best answer, but set packing is NP-hard, so the worst case is still exponential (see 5).

**AI prompt:**
```text
In max_unique.py, add `maximize_unique_characters_optimized(words: Sequence[str])
-> Set[str]`; keep every public signature unchanged. The bottleneck is trying all 2^n subsets;
cut it with branch-and-bound backtracking over one bitmask per distinct letter set, sorted
largest first. Loop over the remaining masks and recurse only when taking one, prune when the
letters covered plus all letters left can't beat the best, and stop once every letter is
covered. Return an empty set for no words, raise TypeError for a non-string, and match the
brute force's score.
```

**Data structures:**
- bitmask per word (an int): one bit per character, so "do these words clash?" is one `&`.
- mask-to-word map: one word per letter set, so duplicates and anagrams like "ab" and "ba" count once.
- reach list: `reach[i]` is every letter in the masks from `i` on, for the bound.

**Approach:** First, I turn each usable word into a bitmask and keep one word per mask, which skips duplicates
and anagrams; that's safe because they cover the same letters. Second, I sort masks largest first, so a strong
answer appears early and makes the bound bite. Third, before trying a mask I check whether the letters I have
plus every letter still reachable can beat the best; if not, I stop, because later masks reach even less.
Fourth, I stop the whole search once every letter is covered. Each call loops over the remaining masks and
recurses only when it takes one, so recursion depth is at most the number of distinct characters. It returns
the same best score as the brute force on 500 random inputs, and the 84-word test in 0.0001 s.

**Key insight:** the answer only depends on which letters each word covers, so words become bitmasks, and
"letters covered plus letters still reachable" is a cheap upper bound that prunes most branches.

```text
def optimized(words):
    raise TypeError if any word isn't a string
    masks = one bitmask per distinct letter set, from words with no repeated letter
    sort masks by size, largest first
    reach[i] = every letter in masks[i:]
    explore(0, used = 0, score = 0)
    return the words for the best picks

def explore(i, used, score):
    record picks if score beats the best
    for j from i to the end:
        if best covers every letter: return              # can't do better
        if score + letters in reach[j] not in used <= best: return   # bound
        if masks[j] clashes with used: continue
        take masks[j], explore(j + 1, ...), then undo    # depth <= letters
```
Time O(2^m) worst case, far less with pruning; Space O(m + C).
*Where:* m = distinct letter sets, C = distinct characters.

## 5. Complexity
| Version | Time | Space | Measured |
|---|---|---|---|
| Brute force | O(2^n · L) | O(n + L) | 66 two-letter words in 0.24 s, 91 in 4.7 s (stopped); the 84-word Part 4 test runs past 30 s |
| Branch and bound | O(2^m) worst case | O(m + C) | The 84-word test in 0.0001 s; all 630 two-character words in 0.0005 s; 1,000,000 random words in 0.63 s |

`validate_selection`: Time O(W + L), Space O(W + L).
*Where:* n = words, L = characters in the longest word, m = distinct letter sets, C = distinct characters,
W = words in the input.

**The hard case:** when no subset can cover every letter, the "everything covered" stop never fires and the
bound stays loose. Three-letter words over 20 letters (20 isn't a multiple of 3, so the best is 18): 100 words
take 0.36 s, 200 take 18 s. Remembering explored (index, letters used) states only halved that (9.6 s), so I left
it out. This is maximum set packing, which is NP-hard; past this size you'd want a DP over letter masks when there
are few letters, or an approximate answer.

## 6. Non-coding answers
- **Why one set for both checks?** A character seen twice is a repeat whether the two copies are in the same word or
  in different words, so one "already taken" set covers both rules.
- **Why `len(taken)` and not the sum of word lengths?** For a valid subset they're equal; `len(taken)` states the
  definition directly, so it stays right if the rules change.
- **Contract:** signature and return values unchanged: `(False, 0)` when invalid, `(True, distinct count)` when valid.
- **Why does the 84-word test hang when 91 pairs don't?** Its words overlap far less: many one-letter words
  rarely clash, so the clash check prunes little, and the subsets left to try explode.
- **Why branch and bound and not DP over letters?** With 36 possible characters, a DP over every set of letters
  has 2^36 states. Branch and bound only visits combinations that could still win, which is tiny on the given data.
- **Is it exact?** Yes. The bound only prunes branches that provably can't beat the best, so it returns an optimum.
  Only its running time depends on the data.
- **What does the data say?** Words can repeat characters inside themselves ("aa", "1001"), so the inner-word
  check isn't optional.

## 7. Edge cases

**AI prompt:**
```text
In test_part3_extra.py, give me four tests for
`maximize_unique_characters_optimized(words: Sequence[str]) -> Set[str]`: anagrams and duplicates counted once,
500 random inputs checked against `maximize_unique_characters_brute_force`, 100,000 random words that must not
hit Python's recursion limit, and every two-character word over letters and digits. Give the expected score for each.
```

| ID | Area / method | Scenario | Example → expected | Test |
|---|---|---|---|---|
| E1 | `validate_selection` | Bug 1: disjoint words accepted | `{"ab", "cd"}` → `(True, 4)` | `test_accepts_legal_but_suboptimal_selection` |
| E2 | `validate_selection` | one word | `{"abc"}` → `(True, 3)` | `test_accepts_single_word` |
| E3 | `validate_selection` | one-letter words | `{"a", "b"}` → `(True, 2)` | `test_accepts_single_character_words` |
| E4 | `validate_selection` | every word, all disjoint | → `(True, 7)` | `test_accepts_all_words_when_disjoint` |
| E5 | `validate_selection` | repeat inside a word | `{"aa"}` → `(False, 0)` | `test_rejects_internal_duplicate_word_accepts_clean_word` |
| E6 | `validate_selection` | repeat across words | `{"ab", "bc"}` → `(False, 0)` | `test_rejects_global_character_overlap_accepts_disjoint_words` |
| E7 | `validate_selection` | word not in the input | `{"ab", "xy"}` → `(False, 0)` | `test_rejects_words_not_in_input_accepts_listed_words` |
| E8 | `validate_selection` | empty selection | → `(True, 0)` | `test_empty_selection_is_valid` |
| E9 | `validate_selection` | empty word | `{""}` → `(True, 0)` | `test_empty_word_is_valid_and_covers_nothing` |
| E10 | `validate_selection` | case and digits | `{"aA", "1b"}` → `(True, 4)` | `test_case_and_digits_are_distinct_characters` |
| E11 | `validate_selection` | long-word repeat; overlap between words 1 and 3 | `(False, 0)` both | `test_repeat_inside_a_long_word_and_three_way_overlap` |
| E12 | `validate_selection` | no side effects | inputs unchanged | `test_inputs_are_not_changed` |
| E14 | solver | the unique optimum | `{"ab", "cd", "efg"}`, 7 | `test_unique_optimum_basic` |
| E15 | solver | words that repeat a letter are skipped | `{"bc", "def"}`, 5 | `test_reject_internal_duplicate_words` |
| E16 | solver | digits | `{"2357", "19", "04"}`, 8 | `test_digits_supported` |
| E17 | solver | no words | `set()` | `test_empty_input` |
| E18 | solver | a non-string | `TypeError` | `test_non_string_raises_type_error` |
| E19 | solver | two optimal subsets | either one, score 4 | `test_ties_return_any_optimal_subset` |
| E20 | solver | every word repeats a letter | `set()` | `test_every_word_has_a_repeat` |
| E21 | solver | duplicate and empty strings | valid, score 4 | `test_duplicates_and_empty_strings` |
| E22 | solver | non-string as the last item | `TypeError` before any search | `test_type_error_even_when_the_bad_item_comes_last` |
| E23 | solver | no side effects | input list unchanged | `test_input_list_is_not_changed` |
| E24 | solver vs every combination | 300 random inputs | same best score | `test_matches_every_combination_on_random_inputs` |
| E25 | optimized | medium letters dataset | covers 26 | `test_medium_letters_dataset` |
| E26 | optimized | month names | covers 12 | `test_month_style_dataset` |
| E27 | optimized | an empty string in the input | covers 6 | `test_empty_string_is_allowed` |
| E28 | optimized | every pair of 12 letters | covers 12 | `test_large_pairwise_dataset` |
| E29 | optimized | the public function uses it | same result | `test_public_function_uses_the_optimized_version` |
| E30 | optimized | anagrams and duplicates | `["ab", "ba", "ab", "cd", "dc"]` covers 4 | `test_anagrams_and_duplicates_count_once` |
| E31 | optimized vs brute force | 500 random inputs | same best score | `test_matches_brute_force_on_random_inputs` |
| E32 | optimized | 100,000 random words | covers 36, no `RecursionError` | `test_scale_100k_words_needs_no_deep_recursion` |
| E33 | optimized | all 630 two-character words | covers 36 | `test_scale_every_pair_of_letters_and_digits` |
| E13 | `validate_selection` vs reference | 2,000 random selections | identical results | `test_matches_an_independent_check_on_random_selections` |

## 8. Gotchas
- The original bug checks a character against its own word: always true. Check against what's already taken.
- Add each character to `taken` inside the inner loop, not after the word. Adding after the word misses `"aa"`.
- An empty selection and an empty word are both valid with a score of 0.
- Check every item's type before searching, so `TypeError` doesn't depend on where the bad item sits.
- Recurse only when taking a word. A "skip" branch that recurses once per word reaches depth m and crashed
  with `RecursionError` on 10,000 random words; the loop form keeps depth at most C.
- Reviewing the AI's branch and bound: check the bound uses letters not yet used (`reach & ~used`), that it
  returns rather than continues once the bound fails (later masks reach less), and that anagrams map to one word.
- Reviewing the AI's backtracking: check it skips words with a repeated letter of their own, explores both
  skip and take, undoes the pick, and copies the chosen list when it records a new best.
- Reviewing the AI's fix: accept one shared `taken` set updated per character; reject a fix that only swaps
  `set(w)` for `taken` but still adds the whole word afterwards, since it accepts `"aa"` with a score of 2.
