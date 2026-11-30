# Friend Recommendation — Summary

## 1. Problem
A small social graph: users and two-way friendships (`Network`, `Person.connections`). Four parts: validate
recommendation lists, generate a valid recommendation, score candidates by mutual friends, and choose the best one.
**Part 1:** `is_valid_suggestion` accepts lists that should be rejected.

1. Part 1: fix `is_valid_suggestion` (`test_part1_validation.py` passes). **Done.**
2. Part 2: baseline `pick_random_suggestion` (`test_part2_baseline.py` passes). **Done.**
   **Pattern:** filter and pick: list every allowed user, choose one at random.
3. Part 3: `recommendation_score` (`test_part3_scoring.py` passes). **Done.**
   **Pattern:** set intersection: mutual friends = A's friends ∩ B's friends.
4. Part 4: `pick_best_suggestion` (`test_part4_best.py` passes). **Done.**
   **Pattern:** counting with a hash map over friends-of-friends, then max with a tie-break.

Baseline: 1 of 4 Part 1 tests fails (`test_rejects_self_recommendation`). The other three rules (friends, duplicates,
unknown users) were already enforced.
Part 2: 3 given tests fail with `NotImplementedError`; all pass after. Same for Part 3's and Part 4's 3 tests each.
Part 4: best pick averages 2.33 mutual friends vs. 0.29 for the random baseline (4,000 targets); 100K users
take 0.0002 s vs. 0.088 s for scoring every user.

## 2. Bugs
| # | Symptom | Original line | Solution line | Old code → New code |
|---|---|---|---|---|
| 1 | `is_valid_suggestion(g, "alice", ["alice"])` returns `True`, expected `False` | `recommenders.py:16-23` (loop) | `recommenders.py:18-19` (fix comment at 17) | no self check → `if candidate == target_user: return False` |

**Bug 1, root cause:** the loop rejects unknown users, duplicates, and users in `target.connections`. The target is
a known user, appears once, and is never in their own `connections` (`add_friendship` forbids self-friendship), so
it passed all three checks. Add an explicit self check, placed first in the loop.

**Assumptions:** an empty list is valid (it contains nothing invalid); an unknown target makes any list invalid;
user IDs are case-sensitive.

## 3. Brute Force
**Algorithm:** filter and pick: scan every user, keep the allowed ones, choose one at random.

**AI prompt:**
```text
In recommenders.py, implement `pick_random_suggestion(network: Network, target_user: str, rng: random.Random |
None = None) -> Optional[str]`. Solve this by filtering network.all_user_ids(): drop target_user and everyone
in target's connections. Return rng.choice of what's left (new Random() if rng is None), and None if nothing
is left or target_user is unknown. Don't change the graph.
```

**Data structures:**
- the target's friend set (`Person.connections`, a hash set): "is this user a friend?" in O(1).
- a candidate list, in sorted user order, so the same seed gives the same answer.

**Approach:** I go through every user in the network and keep the ones who are neither the target nor already a
friend. If nobody is left, I return `None`; otherwise I pick one at random with the RNG I was given. Any valid
user is acceptable, so I don't limit it to friends-of-friends (the test expects `frank`, who shares no friend
with `alice`). Fast enough: 100,000 users take 0.003 s.

```text
def pick_random_suggestion(network, target, rng):
    if target is unknown: return none
    friends = target's friend set
    candidates = [u for u in all users (sorted) if u != target and u not in friends]
    return rng.choice(candidates) if candidates else none
```
Time O(U), Space O(U).
*Where:* U = users in the network (the sort inside `all_user_ids` adds O(U log U)).

### Part 3: scoring
**Algorithm:** set intersection of the two users' friend sets.

**AI prompt:**
```text
In recommenders.py, implement `recommendation_score(network: Network, target_user: str, candidate_user: str)
-> int`. Return 0 unless is_valid_suggestion(network, target_user, [candidate_user]) is True; otherwise return
the size of the intersection of the two users' connections sets. Don't change the graph.
```

**Data structures:**
- the two friend sets (`Person.connections`, hash sets): `&` keeps only the users in both.

**Approach:** First I check the recommendation is valid with the Part 1 validator, so self, an existing friend, or
an unknown user scores 0, using exactly the same rules. Then I take both users' friend lists and count the people
who appear in both. Python's set `&` walks the smaller set and looks each user up in the larger one.

```text
def recommendation_score(network, a, b):
    if not is_valid_suggestion(network, a, [b]): return 0
    return size of (friends(a) ∩ friends(b))
```
Time O(min(F_A, F_B)), Space O(min(F_A, F_B)).
*Where:* F_A, F_B = friend counts of A and B.

### Part 4: best pick (brute force)
**Algorithm:** score every user with Part 3, keep the highest; users are scanned in sorted order, so the first
highest is the smallest ID.

**AI prompt:**
```text
In recommenders.py, add `pick_best_suggestion_brute_force(network: Network, target_user: str) -> Optional[str]`.
Loop over network.all_user_ids() (sorted), skip users failing is_valid_suggestion(network, target_user, [u]),
and keep the one with the highest recommendation_score; replace only on a strictly higher score so ties keep
the smallest ID. Return None if no valid user or target_user is unknown.
```

**Approach:** I check every user: skip invalid ones, score the rest with Part 3, and remember the best. Because
users come in alphabetical order and I only replace on a *strictly* higher score, a tie keeps the earlier,
smaller ID. Simple and obviously correct, and it's the reference the faster version is tested against. But it
scores everyone, even users who can't share a friend: 100,000 users take 0.088 s.

```text
def pick_best_suggestion_brute_force(network, target):
    best, best_score = none, -1
    for u in all users (sorted):
        if u is valid for target and score(target, u) > best_score:
            best, best_score = u, score(target, u)
    return best
```
Time O(U · F + U log U), Space O(U).
*Where:* U = users, F = friends per user.

## 4. Optimal
**Algorithm:** counting with a hash map over friends-of-friends, then pick the max with a tie-break.

**AI prompt:**
```text
In recommenders.py, implement `pick_best_suggestion(network: Network, target_user: str) -> Optional[str]`. The
bottleneck in pick_best_suggestion_brute_force is scoring all U users; only friends-of-friends can score above
0. Walk each friend's connections and count, in a dict, every user who isn't target_user or a friend. Return the
max by (-count, user_id). If the dict is empty, return the smallest valid user ID, or None. Target
O(sum of friends' degrees).
```

**Data structures:**
- the target's friend set (hash set): skip existing friends in O(1).
- a count map (dict: user → mutual friends): one entry per friend-of-friend.

**Approach:** A user's score is how many of my friends they're also friends with. So instead of scoring everyone,
I visit each of my friends, look at *their* friends, and add 1 for each person I find (skipping me and my own
friends). When I'm done, each person's count is exactly their Part 3 score, and anyone I never reached scores 0.
I pick the highest count, breaking ties by the smaller ID. If nobody was reached, everyone valid scores 0, so the
answer is just the smallest valid ID (or `None`). It only touches users two steps away: 100,000 users take
0.0002 s, about 440× faster than brute force.

```text
def pick_best_suggestion(network, target):
    if target is unknown: return none
    counts = {}
    for f in friends(target):
        for x in friends(f):
            if x != target and x not in friends(target):
                counts[x] += 1
    if counts: return user with max count (smallest ID on a tie)
    return smallest user that isn't target or a friend, else none
```
Time O(Σ deg(f) for f in friends(T)), Space O(number of friends-of-friends).
*Where:* T = target; the zero-score fallback adds O(U log U), only when no friend-of-friend exists.

## 5. Complexity
| Function | Time | Space |
|---|---|---|
| `is_valid_suggestion` | O(K) | O(K) |
| `pick_random_suggestion` | O(U log U) | O(U) |
| `recommendation_score` | O(min(F_A, F_B)) | O(min(F_A, F_B)) |
| `pick_best_suggestion_brute_force` | O(U · F + U log U) | O(U) |
| `pick_best_suggestion` | O(F · F) typical; + O(U log U) fallback | O(F · F) |

*Where:* K = suggested users, U = users, F = friends per user. `all_user_ids()` sorts, which adds the `log U`.

| U (≈20 friends each) | optimized | brute force |
|---|---|---|
| 1,000 | < 0.0001 s | 0.0006 s |
| 10,000 | 0.0001 s | 0.0092 s |
| 100,000 | 0.0002 s | 0.088 s |

## 6. Non-coding answers
**Why is it correct?** Score(T, B) counts friends shared by T and B. Every shared friend f is one of T's friends,
and B is in f's friend list, so the double loop adds exactly 1 to B for each shared friend; nothing else adds to
B. Users never reached share no friend and score 0. Self and existing friends are skipped, matching Part 1. Ties:
`min` by `(-count, id)` picks the highest count, then the smallest ID. It also matches brute force on 300 random
graphs, every target (E46).

**Time complexity?** O(sum of the target's friends' degrees), about F², independent of the total user count.
Brute force is O(U · F). Fallback is O(U log U) because `all_user_ids()` sorts; it only runs when no
friend-of-friend exists.

**How does it improve on Part 2?** Part 2 returns any valid user; Part 4 returns the one with the most mutual
friends. Over 4,000 targets (200-user graphs, ~8 friends each): best averages 2.33 mutual friends, random 0.29;
random picks a stranger with zero mutual friends 75.1% of the time, best 0.0%. It's never worse (E47), it's
deterministic, and it's faster at scale because it doesn't list all users.

**At larger scale?** Precompute friend-of-friend counts offline (batch job), cap very high-degree friends
(celebrities) so one friend doesn't dominate, and keep top-K per user in a cache.

## 7. Edge cases

**AI prompt:**
```text
In test_part1_extra.py, give me nine tests for `is_valid_suggestion(network: Network, target_user: str,
suggested_users: list[str]) -> bool`: the target hidden among valid candidates, unknown candidate (including a
case variant), unknown target, a friend late in the list, a non-adjacent duplicate, an empty list, a user with
no friends on both sides, friendship from both sides, and no side effects. Give the expected result for each.
```
```text
In test_part2_extra.py, give me nine tests for `pick_random_suggestion(network: Network, target_user: str, rng:
random.Random | None = None) -> Optional[str]`: unknown target, a one-user graph, exactly one candidate, a user
with no friends, every candidate reachable over 200 seeds, same seed same answer, no rng passed, 300 random
graphs checked against is_valid_suggestion, and no side effects. Give the expected result for each.
```
```text
In test_part3_extra.py, give me eight tests for `recommendation_score(network: Network, target_user: str,
candidate_user: str) -> int`: one mutual friend, symmetry, three hops away, existing friends with mutuals,
unknown users either side, a user with no friends, 200 random graphs checked pair by pair against a plain
count, and no side effects. Give the expected result for each.
```
```text
In test_part4_extra.py, give me nine tests for `pick_best_suggestion(network: Network, target_user: str) ->
Optional[str]`: unknown target, higher score beating alphabetical order, tie-break by string order ("Bob" <
"amy"), no mutual friends anywhere, a target with no friends, an existing friend with more mutuals, 300 random
graphs vs pick_best_suggestion_brute_force, never below pick_random_suggestion's score, and no side effects.
```

| ID | Area / method | Scenario | Example → expected | Test |
|---|---|---|---|---|
| E1 | `is_valid_suggestion` | Bug 1: self | `alice` → `["alice"]` → `False` | `test_rejects_self_recommendation` |
| E2 | `is_valid_suggestion` | self among valid candidates | `["dave", "erin", "alice"]` → `False` | `test_self_hidden_among_valid_candidates_is_rejected` |
| E3 | `is_valid_suggestion` | existing friend | `["bob"]` → `False` | `test_rejects_existing_friend` |
| E4 | `is_valid_suggestion` | friend late in the list | `["dave", "erin", "carol"]` → `False` | `test_friend_later_in_the_list_is_rejected` |
| E5 | `is_valid_suggestion` | friendship from both sides | `dave`→`frank`, `frank`→`dave` → `False` | `test_friendship_counts_from_both_sides` |
| E6 | `is_valid_suggestion` | duplicates | `["dave", "dave"]` → `False` | `test_rejects_duplicates` |
| E7 | `is_valid_suggestion` | non-adjacent duplicate | `["dave", "erin", "dave"]` → `False` | `test_duplicate_that_is_not_adjacent_is_rejected` |
| E8 | `is_valid_suggestion` | unknown candidate; case variant | `["zoe"]`, `["dave", "Dave"]` → `False` | `test_unknown_candidate_is_rejected` |
| E9 | `is_valid_suggestion` | unknown target | `zoe` → `["dave"]` or `[]` → `False` | `test_unknown_target_is_rejected` |
| E10 | `is_valid_suggestion` | empty list | `[]` → `True` | `test_empty_list_is_valid` |
| E11 | `is_valid_suggestion` | user with no friends | suggested and suggested-to → `True`; self → `False` | `test_user_with_no_friends_can_give_and_receive_suggestions` |
| E12 | `is_valid_suggestion` | clean list | `["dave", "erin", "frank"]` → `True` | `test_accepts_clean_candidate_list` |
| E13 | `is_valid_suggestion` | no side effects | graph and list unchanged | `test_check_does_not_change_its_inputs` |
| E14 | `pick_random_suggestion` | everyone is a friend | triangle `u1,u2,u3` → `None` | `test_returns_none_when_no_candidate_exists` |
| E15 | `pick_random_suggestion` | candidates exist | `alice` → one of `dave, erin, frank` | `test_returns_valid_candidate` |
| E16 | `pick_random_suggestion` | 10 seeds | never self or a friend | `test_never_returns_self_or_existing_friend` |
| E17 | `pick_random_suggestion` | unknown target | `zoe` → `None` | `test_unknown_target_returns_none` |
| E18 | `pick_random_suggestion` | only user in the graph | `solo` → `None` | `test_only_user_in_the_graph_returns_none` |
| E19 | `pick_random_suggestion` | exactly one candidate | 20 seeds → always `c` | `test_exactly_one_candidate_is_always_returned` |
| E20 | `pick_random_suggestion` | target with no friends | 200 seeds → all 6 others seen | `test_user_with_no_friends_can_get_anyone_else` |
| E21 | `pick_random_suggestion` | coverage | 200 seeds → all of `dave, erin, frank` | `test_every_valid_candidate_can_be_returned` |
| E22 | `pick_random_suggestion` | repeatable | same seed → same answer | `test_same_seed_gives_the_same_answer` |
| E23 | `pick_random_suggestion` | `rng=None` | a valid candidate | `test_works_without_an_rng` |
| E24 | `pick_random_suggestion` vs validator | 300 random graphs | `None` exactly when no valid user; else valid | `test_matches_validator_on_random_graphs` |
| E25 | `pick_random_suggestion` | no side effects | graph unchanged | `test_does_not_change_the_graph` |
| E26 | `recommendation_score` | two mutual friends | `alice`, `dave` → 2 | `test_mutual_connection_count` |
| E27 | `recommendation_score` | friend; self | `bob` → 0; `alice` → 0 | `test_invalid_candidate_scores_zero` |
| E28 | `recommendation_score` | no mutual friend | `erin`, `frank` → 0 | `test_zero_when_no_mutual_connection` |
| E29 | `recommendation_score` | one mutual friend | `alice`, `erin` → 1 | `test_one_mutual_friend` |
| E30 | `recommendation_score` | swap the users | `dave`, `alice` → 2 | `test_score_is_symmetric` |
| E31 | `recommendation_score` | three hops away | `alice`, `frank` → 0 | `test_friend_of_friend_of_friend_scores_zero` |
| E32 | `recommendation_score` | already friends, 3 mutuals | → 0, not 3 | `test_friends_with_many_mutuals_still_score_zero` |
| E33 | `recommendation_score` | unknown user either side | → 0, no `KeyError` | `test_unknown_users_score_zero` |
| E34 | `recommendation_score` | user with no friends | → 0 both ways | `test_user_with_no_friends_scores_zero` |
| E35 | `recommendation_score` vs plain count | 200 random graphs, every pair | same score | `test_matches_a_plain_count_on_random_graphs` |
| E36 | `recommendation_score` | no side effects | graph unchanged | `test_does_not_change_the_graph` |
| E37 | `pick_best_suggestion` | highest score | `alice` → `dave` (2) | `test_picks_highest_mutual_score` |
| E38 | `pick_best_suggestion` | tie at 1 | `mona`, `luca` → `luca` | `test_uses_lexicographic_tiebreak` |
| E39 | `pick_best_suggestion` | everyone is a friend | → `None` | `test_returns_none_if_no_valid_recommendation` |
| E40 | `pick_best_suggestion` | unknown target | `zoe` → `None` | `test_unknown_target_returns_none` |
| E41 | `pick_best_suggestion` | score vs. alphabet | `zed` (2) beats `amy` (1) | `test_score_beats_alphabetical_order` |
| E42 | `pick_best_suggestion` | tie, mixed case | `zed, Bob, amy` → `Bob` | `test_tie_break_is_string_order_not_insertion_order` |
| E43 | `pick_best_suggestion` | no friend-of-friend | smallest valid ID `c` (score 0) | `test_no_mutual_friends_returns_smallest_valid_user` |
| E44 | `pick_best_suggestion` | target with no friends | `aaron` → `alice` | `test_target_with_no_friends_gets_smallest_other_user` |
| E45 | `pick_best_suggestion` | friend with 3 mutuals | → `c`, not friend `b` | `test_never_returns_self_or_a_friend_with_many_mutuals` |
| E46 | `pick_best_suggestion` vs brute force | 300 random graphs, every target | same answer | `test_matches_brute_force_on_random_graphs` |
| E47 | `pick_best_suggestion` vs Part 2 | 100 graphs, every target | score ≥ random pick's | `test_never_scores_below_the_random_baseline` |
| E48 | `pick_best_suggestion` | no side effects | graph unchanged | `test_does_not_change_the_graph` |

## 8. Gotchas
- Self isn't caught by the friend check: `connections` never contains the user, because self-friendship is rejected.
- Check self first. Then `["alice"]` fails for the right reason, not because of some later rule.
- Test self *among* valid candidates, not only alone: a fix that only checks `suggested_users == [target_user]`
  passes the given test and fails E2.
- Reviewing the AI's fix: accept a self check inside the loop, or `target_user in suggested_users` before it;
  reject adding the target to `connections`. That changes the graph and breaks mutual-friend counts later.
- Part 2 wants *any* non-friend, not friends-of-friends: `frank` is a valid answer for `alice` with no mutual friend.
- Pick from a sorted list, not a set: set order changes between runs (string hashing), so the same seed could give
  a different user.
- Use the `rng` passed in, not the module-level `random`; otherwise seeded tests aren't repeatable.
- Reviewing the AI's code: reject a retry loop (`while True: u = rng.choice(all); if valid: return u`); it never
  ends when there's no candidate. Accept `is_valid_suggestion(g, target, [u])` as the filter; it's the same rules.
- Part 3: check validity *before* counting. Existing friends often share many friends (E32: 3), so counting
  first gives them a high score.
- Unknown users must score 0, not raise: `get_person` raises `KeyError`, so validate first.
- Reuse `is_valid_suggestion` rather than re-listing the rules, so Parts 1 and 3 can't disagree.
- Reviewing the AI's scorer: accept `len(a & b)`; reject a nested loop over all users or friends-of-friends;
  it's slower and easy to get wrong, for nothing.
- Part 4: a valid user with score 0 is still a valid recommendation. Returning `None` when nobody shares a friend
  breaks the "None only if no valid recommendation" rule (E43, E44). This is my reading of the spec; confirm it.
- Tie-break with `min` on `(-count, id)`, or a strict `>` over sorted IDs. `max(..., key=count)` returns the
  *first* max in dict order, which is insertion order, not alphabetical.
- "Lexicographically smallest" is Python string order: uppercase sorts before lowercase (`"Bob" < "amy"`).
- Don't call `recommendation_score` per candidate in the fast version: that's another set intersection each.
  The count map already holds the score.
- Reviewing the AI's code: check it skips the target *and* existing friends while counting (the target is a
  friend of every friend, so it would win otherwise), and that it handles the empty-count case.
- Run: `./run.sh` (solution, parts 1 2 3 4) or `./run.sh original 1` to see the original failures.
