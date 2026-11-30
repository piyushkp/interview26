# Service Dependency Impact — Summary

## 1. Problem
A service catalog: each service declares the filesystem paths it reads from and writes to. When paths are
deleted, find which services break. Four parts: normalize paths, find directly affected services, extend to
deleted subtrees, and propagate impact through downstream dependencies. **Part 1:** `normalize_path` turns the
root `/` into an empty string.

1. Part 1: fix `normalize_path` (`test_part1_path_normalization.py` passes). **Done.**
2. Part 2: `find_directly_affected_services` (`test_part2_direct_impact.py` passes). **Done.**
   **Pattern:** hash-set membership: normalize once, then one O(1) lookup per declared path.
3. Part 3: `find_tree_affected_services` (`test_part3_tree_impact.py` passes). **Done.**
   **Pattern:** ancestor walk: check each path's prefixes (by whole segments) against a hash set.
4. Part 4: `build_impact_chains` (`test_part4_propagation.py` passes). **Done.**
   **Pattern:** multi-source BFS by layers on the writer → reader graph, each layer sorted.

Baseline: 1 of 3 Part 1 tests fails: `normalize_path("/")` returns `""`. `"//"` and `"///"` do too. The two
ancestor tests pass by accident: with root as `""`, the check `path.startswith("" + "/")` still matches every path.
Part 2: all 3 given tests fail with `NotImplementedError`; pass after. 20,000 services, 10,000 deleted paths:
0.028 s.
Part 3: all 3 given tests fail with `NotImplementedError`; pass after. 20,000 services with 6-level paths,
10,050 deleted paths: 0.044 s; pairwise `is_same_or_ancestor` takes 0.34 s for just 100 services.
Part 4: both given tests fail with `NotImplementedError`; pass after. 10,000 services in a random graph, 3
deleted paths each reaching all 10,000: 0.071 s; a 3,000-service chain with 10 deleted paths: 0.024 s.

## 2. Bugs
| # | Symptom | Original line | Solution line | Old code → New code |
|---|---|---|---|---|
| 1 | `normalize_path("/")` → `""`, expected `"/"`; same for `"//"` | `path_utils.py:5-14` | `path_utils.py:14-15` (fix comment at 12) | collapse `//` in a loop, then strip one trailing `/` → `"/" + "/".join(s for s in path.strip().split("/") if s)` |

**Bug 1, root cause:** after collapsing repeated slashes, the code strips a trailing `/` from every path, and the
root *is* a trailing slash, so it becomes `""`. Splitting on `/` and keeping only non-empty segments handles
everything at once: repeated slashes give empty segments, a trailing slash gives an empty last segment, and the
root has no segments, so the result is `"/"`. It also replaces the `while "//" in raw` loop, which rescanned
the string once per pass. The root branch of `is_same_or_ancestor` now returns `True` directly instead of
relying on `"" + "/"`.

**AI prompt (fix):**
```text
In path_utils.py, fix `normalize_path(path: str) -> str` and check `is_same_or_ancestor(ancestor: str,
path: str) -> bool`. "/" becomes "" because the trailing-slash strip runs on the root. Strip whitespace,
split on "/", drop empty segments, return "/" + "/".join(segments) (so "", "/", "//" all give "/").
Keep relative input made absolute. Ancestor: equal, or ancestor is "/", or path starts with ancestor + "/"
(so "/a" is not an ancestor of "/ab"). Don't resolve "." or "..".
```

**Assumptions:** relative paths are made absolute (the Part 2 test passes `"warehouse/trash/"`); an empty or blank
path means `/` (existing behavior; flag it, since deleting `""` would then delete everything); `.` and `..` are
kept as names, not resolved (resolving `..` without the real filesystem is wrong with symlinks); case and inner
spaces are kept.

## 3. Brute Force
### Part 2: direct impact
**Algorithm (brute force):** compare every declared path of every service with every deleted path. O(S · P · D).

**Approach:** for each service, for each path it reads or writes, check it against each deleted path after
normalizing both. Correct, but the work multiplies: 20,000 services × 2 paths × 10,000 deleted paths is up to
400 million comparisons.

### Part 3: subtree impact
**Algorithm (brute force):** `is_same_or_ancestor(deleted, path)` for every deleted path and every declared path.
O(S · P · D · L).

**Approach:** same as Part 2's pairwise check, but with "is this deleted path the same as or above my path?"
instead of "equal?". Correct, since `is_same_or_ancestor` already handles segment boundaries, but every service
path is compared against every deleted path: 0.34 s for 100 services against 10,050 deleted paths.

## 4. Optimal
### Part 2: direct impact
**Algorithm:** hash-set membership: put the normalized deleted paths in a set, then check each declared path
once.

**AI prompt:**
```text
In service_dependency.py, implement `find_directly_affected_services(spec: dict[str, dict[str, list[str]]],
deleted_paths: list[str]) -> list[str]`. Normalize deleted paths into a set; use load_services (already
normalized, sorted by id). A service is affected if any reads_from or writes_to path is in the set (exact
match only, no descendants). Return sorted service ids, each once. Don't mutate spec.
```

**Data structures:**
- deleted set (set of normalized paths): "was this exact path deleted?" in O(1).
- services (list of `ServiceConfig`, from `load_services`): paths already normalized, sorted by service id.

**Approach:** I normalize the deleted paths once and put them in a set, so `"warehouse/trash/"` and
`"/warehouse/trash"` become the same entry. `load_services` already normalizes every service's paths and
returns the services sorted by id. Then for each service I check its read and write paths against the set and
stop at the first hit, so a service is listed once even if it touches several deleted paths. Only exact
matches count here: deleting `/warehouse/raw/orders` doesn't affect a service on `/warehouse/raw/orders/archive`
(that's Part 3). 20,000 services and 10,000 deleted paths take 0.028 s.

```text
def find_directly_affected_services(spec, deleted_paths):
    deleted = {normalize_path(p) for p in deleted_paths}
    return [svc.id for svc in load_services(spec)            # sorted by id
            if any(path in deleted for path in svc.reads_from + svc.writes_to)]
```
Time O(S · P + D + S log S), Space O(D + S · P).
*Where:* S = services, P = paths per service, D = deleted paths.

**Assumptions:** paths are case-sensitive; a service with missing `reads_from` or `writes_to` keys has none;
deleting `/` exactly affects only services that declare `/` itself (subtrees are Part 3).

### Part 3: subtree impact
**Algorithm:** ancestor walk: for each declared path, generate itself and its ancestors segment by segment and
look each up in the deleted set.

**AI prompt:**
```text
In service_dependency.py, implement `find_tree_affected_services(spec: dict[str, dict[str, list[str]]],
deleted_paths: list[str]) -> list[str]`. A service is affected if a path equals a deleted path or lies
under one. Normalize deleted paths into a set; for each declared path, walk its ancestors ("/", "/a",
"/a/b", ...) and check each against the set, so the cost is O(depth) per path, not O(deleted). Siblings
("/a/b" vs "/a/c") and shared prefixes ("/a" vs "/ab") must not match. Return sorted ids, each once.
```

**Data structures:**
- deleted set (set of normalized paths), as in Part 2.
- ancestors of a path (list): `"/a/b/c"` → `["/", "/a", "/a/b", "/a/b/c"]`, built from whole segments.

**Approach:** A path is inside a deleted subtree exactly when one of its ancestors (or the path itself) was
deleted. A path has only a few ancestors, one per folder level, while there may be thousands of deleted paths.
So instead of comparing against every deleted path, I list the path's ancestors and look each one up in the
deleted set. Because ancestors are built from whole segments, `/warehouse/raw` is never treated as an ancestor
of `/warehouse/raw_backup`, and siblings like `/warehouse/raw/users` never match `/warehouse/raw/orders`.
Deleting `/` hits every service that declares any path. 20,000 services take 0.044 s.

```text
def find_tree_affected_services(spec, deleted_paths):
    deleted = {normalize_path(p) for p in deleted_paths}
    return [svc.id for svc in load_services(spec)
            if any(anc in deleted for path in svc.paths for anc in ["/", "/a", "/a/b", ..., path])]
```
Time O(S · P · L² + D) (L ancestors per path, each built in O(L)), Space O(D + L).
*Where:* S = services, P = paths per service, D = deleted paths, L = segments per path.

**Alternative:** a trie of deleted paths (one node per segment, marked where a deletion ends). Walking a
path down the trie stops at the first marked node: O(L) per path with no string building. Worth it for very
deep paths; for typical depths the set of strings is simpler and fast enough.

### Part 4: propagate through the service graph
**Algorithm:** multi-source breadth-first search by layers on the dependency graph (writer → readers), starting
from the Part 3 set; each whole layer is sorted before it's added.

**AI prompt:**
```text
In service_dependency.py, implement `build_impact_chains(spec: dict[str, dict[str, list[str]]],
deleted_paths: list[str]) -> dict[str, list[str]]`. Load services and build_dependency_graph once. For each
normalized deleted path (first-seen order, duplicates merged): start with the Part 3 affected services,
sorted; then BFS layer by layer, where the next layer is every unseen downstream service of the current
layer, sorted. Each service once per path; cycles must terminate. Return {path: [ids in that order]}.
```

**Data structures:**
- dependency graph (dict: service → sorted readers of anything it writes), from the given
  `build_dependency_graph`; built once for all deleted paths.
- current layer (sorted list) and seen set: each service enters the order once, so cycles stop.
- report (dict: normalized deleted path → ordered list), in the order paths were first given.

**Approach:** For one deleted path, the first services to break are the ones Part 3 finds; they're layer 0,
sorted. Anything that reads what a broken service writes breaks next. So I take every reader of every service
in the current layer, drop the ones already listed, sort what's left, and that's the next layer. I repeat until
a layer comes out empty. Sorting the *whole* layer matters: a normal queue would list services in the order
their parents were processed, which isn't the rule (E41). The seen set means a service reached two ways, or
through a cycle, appears once. Each deleted path gets its own report, and the graph is built once and reused.

```text
def build_impact_chains(spec, deleted_paths):
    services = load_services(spec); graph = build_dependency_graph(services)
    for path in normalized deleted paths, first-seen order, no repeats:
        layer = tree_affected(services, {path})                   # sorted
        seen = set(layer); order = []
        while layer:
            order += layer
            layer = sorted({r for s in layer for r in graph[s]} - seen); seen |= set(layer)
        report[path] = order
    return report
```
Time O(S · P · L² + E) to load and build once, then O(S · P · L + S log S + E) per deleted path.
Space O(S + E).
*Where:* S = services, P = paths per service, L = path depth, E = dependency edges.

**Assumptions:** dependencies use exact paths, as the given `build_dependency_graph` does (writing `/out` doesn't
feed a reader of `/out/part1`, E51); a service reading its own output isn't its own dependent; a deleted path no
service touches gets an empty list; the same path spelled twice gets one report.

## 5. Complexity
| Function | Time | Space |
|---|---|---|
| `normalize_path` | O(n) | O(n) |
| `is_same_or_ancestor` | O(n) | O(n) |
| `find_directly_affected_services` | O(S · P + D + S log S) | O(D + S · P) |
| `find_tree_affected_services` | O(S · P · L² + D) | O(D + L) |
| `build_impact_chains` | O(S · P · L² + E) once + O(S · P · L + S log S + E) per deleted path | O(S + E) |

*Where:* n = path length, S = services, P = paths per service, D = deleted paths, L = path depth, E = edges.

| Measurement | Time |
|---|---|
| direct impact, 20,000 services, 10,000 deleted | 0.028 s |
| subtree impact, 20,000 services, 10,050 deleted | 0.044 s (pairwise: 0.34 s per 100 services) |
| propagation, 10,000 services, 3 deleted paths reaching all | 0.071 s |
| propagation, 3,000-service chain, 10 deleted paths | 0.024 s |

## 6. Non-coding answers
**Why sort whole layers instead of using a queue?** The rule is "same layer, sorted order". A FIFO queue with
sorted neighbors orders by parent first: `a → z`, `b → c` gives `a, b, z, c`; the rule wants `a, b, c, z` (E41).

**Why does a service appear only once?** The seen set: the first layer that reaches a service wins, which is
also its shortest distance from the deletion. The random test checks the order is exactly "sort by (hops, id)"
against an independent hop count (E52).

**Should dependencies be hierarchical too?** If A writes the folder `/out` and B reads `/out/part1`, B arguably
depends on A. The given graph builder uses exact paths, so I kept it; to change it, index writers by path and
look up each read path's ancestors, the same trick as Part 3.

**At larger scale?** Many deleted paths share downstream work. Compute each service's downstream set once
(reverse topological order on the condensed graph, since cycles exist) and union them per deletion; or keep a
trie of declared paths so each deleted path finds its affected services by walking its subtree instead of
scanning all services.

## 7. Edge cases

**AI prompt:**
```text
In test_part1_extra.py, give me eleven tests for `normalize_path(path: str) -> str` and
`is_same_or_ancestor(ancestor: str, path: str) -> bool`: every spelling of root, relative input, normalizing
twice, "." and ".." kept, root as ancestor, root's ancestors, shared prefix "/a" vs "/ab", child vs parent,
two spellings of one path, 3,000 random paths vs posixpath.normpath, and 3,000 random pairs vs a segment-prefix
check. Give the expected result for each.
```
```text
In test_part2_extra.py, give me eleven tests for `find_directly_affected_services(spec, deleted_paths) ->
list[str]`: nothing deleted or no services, a parent of a declared path, odd spellings on both sides, a
shared path (reader and writer), a service reading and writing one path, deleting root, missing keys and
sorted output, case sensitivity, no mutation, 500 random catalogs vs pairwise comparison, and 20,000
services under 2 s. Give the expected result for each.
```
```text
In test_part3_extra.py, give me nine tests for `find_tree_affected_services(spec, deleted_paths) ->
list[str]`: a grandparent deletion, deleting root, a shared name prefix (raw vs raw_backup), deleting a child
vs the parent, write paths, overlapping deleted paths, tree result includes the direct result, 500 random
catalogs vs pairwise is_same_or_ancestor, and 20,000 services under 2 s. Give the expected result for each.
```
```text
In test_part4_extra.py, give me eleven tests for `build_impact_chains(spec, deleted_paths) -> dict[str,
list[str]]`: a layer sorted as a whole (FIFO would differ), a cycle, a diamond, a service hit directly and
downstream, an unused path and no paths, normalized deduplicated keys in input order, independent reports, a
self-loop, exact-path dependencies, 300 random graphs vs an independent hop count, and a 3,000-service chain.
```

| ID | Area / method | Scenario | Example → expected | Test |
|---|---|---|---|---|
| E1 | `normalize_path` | repeated and trailing slashes | `"//warehouse///raw/orders/"` → `"/warehouse/raw/orders"` | `test_collapses_repeated_slashes_and_trailing_slash` |
| E2 | `normalize_path` | Bug 1: root | `"/"` → `"/"` | `test_preserves_root_path` |
| E3 | `is_same_or_ancestor` | ancestor with extra slashes; siblings | `True`; `False` | `test_ancestor_check_uses_normalized_paths` |
| E4 | `normalize_path` | `/`, `//`, `///`, `""`, blanks, `" / "` | `"/"` | `test_every_spelling_of_root_is_root` |
| E5 | `normalize_path` | relative | `"warehouse/trash/"` → `"/warehouse/trash"` | `test_relative_paths_become_absolute` |
| E6 | `normalize_path` | applied twice | unchanged | `test_normalizing_twice_changes_nothing` |
| E7 | `normalize_path` | `.`, `..`, inner spaces | kept as names | `test_dots_and_inner_spaces_are_kept_as_names` |
| E8 | `is_same_or_ancestor` | root (`/` or `//`) vs anything | `True` | `test_root_is_ancestor_of_everything_including_itself` |
| E9 | `is_same_or_ancestor` | `/a` vs `/` | `False` | `test_nothing_but_root_is_an_ancestor_of_root` |
| E10 | `is_same_or_ancestor` | `/warehouse/raw` vs `/warehouse/raw_backup`; `/a` vs `/ab/c` | `False` | `test_shared_prefix_is_not_an_ancestor` |
| E11 | `is_same_or_ancestor` | `/a/b` vs `/a` | `False` | `test_child_is_not_ancestor_of_parent` |
| E12 | `is_same_or_ancestor` | `"a/b//"` vs `"//a/b"` | `True` | `test_same_path_in_different_spellings` |
| E13 | `normalize_path` vs `posixpath.normpath` | 3,000 random paths | same (one leading slash) | `test_matches_posixpath_on_random_paths` |
| E14 | `is_same_or_ancestor` vs segment prefix | 3,000 random pairs | same | `test_ancestor_matches_segment_prefix_on_random_paths` |
| E15 | `find_directly_affected_services` | delete a read path | `["extract"]` | `test_matches_exact_deleted_read_path` |
| E16 | `find_directly_affected_services` | delete a write path, spelled `"warehouse/trash/"` | `["cleanup"]` | `test_matches_exact_deleted_write_path` |
| E17 | `find_directly_affected_services` | `audit` reads a descendant | not listed | `test_does_not_treat_descendant_as_exact_match` |
| E18 | `find_directly_affected_services` | nothing deleted; empty spec | `[]` | `test_nothing_deleted_or_no_services` |
| E19 | `find_directly_affected_services` | delete `/warehouse/raw` (a parent) | `[]` | `test_parent_of_a_declared_path_is_not_an_exact_match` |
| E20 | `find_directly_affected_services` | `"//data///in/"` vs `"data/in//"` | match | `test_differently_spelled_paths_on_both_sides` |
| E21 | `find_directly_affected_services` | stage path, deleted twice in two spellings | writer and reader, once each | `test_shared_path_affects_reader_and_writer_once_each` |
| E22 | `find_directly_affected_services` | reads and writes `/x` | listed once | `test_service_reading_and_writing_the_same_path_is_listed_once` |
| E23 | `find_directly_affected_services` | delete `//` | only the service declaring `/` | `test_deleting_root_only_hits_services_that_declare_root` |
| E24 | `find_directly_affected_services` | missing keys; ids `zeta`, `alpha` | `["alpha", "zeta"]` | `test_missing_keys_and_sorted_output` |
| E25 | `find_directly_affected_services` | `/Warehouse/...` | `[]` | `test_paths_are_case_sensitive` |
| E26 | `find_directly_affected_services` | no side effects | spec unchanged | `test_spec_is_not_changed` |
| E27 | `find_directly_affected_services` vs pairwise | 500 random catalogs | same list | `test_matches_pairwise_comparison_on_random_catalogs` |
| E28 | `find_directly_affected_services` | 20,000 services, 10,000 deleted | < 2 s (measured 0.028 s); 10,000 hit | `test_large_catalog` |
| E29 | `find_tree_affected_services` | delete `/warehouse/raw/orders` | `["audit", "extract"]` | `test_deleted_parent_path_affects_descendants` |
| E30 | `find_tree_affected_services` | sibling `/warehouse/raw/users` | not listed | `test_sibling_subtree_is_not_affected` |
| E31 | `find_tree_affected_services` | two deleted roots | union, sorted | `test_multiple_deleted_roots_union_results` |
| E32 | `find_tree_affected_services` | delete `/warehouse` | all three | `test_grandparent_deletion_reaches_deep_paths` |
| E33 | `find_tree_affected_services` | delete `/`, plus a service with no paths | every service with a path | `test_deleting_root_affects_every_service_with_a_path` |
| E34 | `find_tree_affected_services` | delete `/warehouse/raw`, path `/warehouse/raw_backup/...` | `[]` | `test_shared_name_prefix_is_not_a_subtree` |
| E35 | `find_tree_affected_services` | delete below a declared path; delete the path itself | `[]`; `["audit"]` | `test_deleting_a_child_does_not_affect_the_parent` |
| E36 | `find_tree_affected_services` | delete `/warehouse/stage`, `/warehouse/reports` (write paths) | all three | `test_write_paths_count_too` |
| E37 | `find_tree_affected_services` | `/warehouse`, `/warehouse/raw`, `//warehouse/raw/` | each once | `test_overlapping_deleted_paths_list_each_service_once` |
| E38 | tree vs direct | 300 random catalogs | direct ⊆ tree | `test_tree_result_always_includes_the_direct_result` |
| E39 | `find_tree_affected_services` vs pairwise | 500 random catalogs (segments `a`, `b`, `ab`) | same list | `test_matches_pairwise_ancestor_checks_on_random_catalogs` |
| E40 | `find_tree_affected_services` | 20,000 services, 10,050 deleted | < 2 s (measured 0.044 s); 10,000 hit | `test_large_catalog_with_deep_paths` |
| E41 | `build_impact_chains` | `a → z`, `b → c` | `a, b, c, z` (a queue gives `a, b, z, c`) | `test_each_layer_is_sorted_as_a_whole_not_by_parent` |
| E42 | `build_impact_chains` | full sample, delete `/warehouse/raw/orders` | `audit, extract, features, ranker, notifications` | `test_propagates_through_downstream_services` |
| E43 | `build_impact_chains` | delete `/warehouse/output/rankings` | `notifications, ranker` | `test_each_deleted_root_gets_its_own_report` |
| E44 | `build_impact_chains` | `a ⇄ b` cycle | `a, b`, terminates | `test_cycle_terminates_and_lists_each_service_once` |
| E45 | `build_impact_chains` | diamond `a → b, c → d` | `d` once | `test_diamond_reaches_the_join_once` |
| E46 | `build_impact_chains` | `b` reads `/del/sub` and `a`'s output | `b` in layer 0 only | `test_service_hit_directly_and_downstream_stays_in_the_first_layer` |
| E47 | `build_impact_chains` | path nobody uses; no paths | `{"/nothing": []}`; `{}` | `test_unused_path_and_empty_input` |
| E48 | `build_impact_chains` | `"y/"`, `"//x"`, `"/y"` | keys `/y`, `/x` | `test_keys_are_normalized_deduplicated_and_in_input_order` |
| E49 | `build_impact_chains` | `/p` and `/q`, `a` writes `/q` | each report complete on its own | `test_reports_are_independent_per_deleted_path` |
| E50 | `build_impact_chains` | reads its own output | listed once | `test_service_reading_its_own_output_is_not_its_own_dependent` |
| E51 | `build_impact_chains` | writes `/out`, reader of `/out/part1` | no edge | `test_dependencies_use_exact_paths` |
| E52 | `build_impact_chains` vs hop count | 300 random graphs | sorted by (hops, id) | `test_matches_an_independent_hop_count_on_random_graphs` |
| E53 | `build_impact_chains` | 3,000-service chain, 10 deleted paths | < 3 s (measured 0.024 s); full chain in order | `test_long_chain_and_many_deleted_paths` |

## 8. Gotchas
- The root is the one path where "remove the trailing slash" is wrong. Handle it by construction (split and
  rejoin), not with a special case after the fact.
- The given ancestor test passes on the buggy code by accident; check `"/"` and `"//"` as ancestors directly (E8).
- Ancestor checks need a segment boundary: `"/a"` is not an ancestor of `"/ab"`; compare with `ancestor + "/"`.
- `posixpath.normpath("//a")` returns `"//a"` (POSIX keeps exactly two leading slashes); it also resolves `..`.
  Don't use it as the implementation; my first reference forgot the `//` case.
- Reviewing the AI's fix: reject `raw.rstrip("/") or "/"` without collapsing repeats; reject `os.path.normpath`
  (platform-dependent, resolves `..`); check the result is idempotent.
- Part 2: normalize *both* sides: the deleted paths and the declared paths (`load_services` does the latter).
- Exact match only: the descendant test (E17) and the parent test (E19) both must return nothing.
- Return each service once and sorted; `any()` stops at the first hit, and `load_services` sorts by id.
- Reviewing the AI's code: reject `is_same_or_ancestor` here (that's Part 3's rule); reject a list for the
  deleted paths (O(D) per lookup); check it doesn't return duplicates.
- Part 3: direction matters: deleting a *parent* affects the child's readers, not the other way round (E35).
- Build ancestors from whole segments; `path.startswith(deleted)` alone says `/warehouse/raw` contains
  `/warehouse/raw_backup` (E34). The random test uses segments `a`, `b`, `ab` to hit this on purpose.
- Walk the path's ancestors (few) instead of scanning deleted paths (many).
- Reviewing the AI's code: reject `startswith` without the `"/"` boundary; reject a nested loop calling
  `is_same_or_ancestor` for every pair at scale; check root deletion and duplicate deleted paths.
- Part 4: sort the *whole* next layer; a FIFO queue with sorted neighbors orders by parent (E41).
- Mark services seen when they join a layer, not when they're processed, or a diamond adds `d` twice (E45).
- Build the graph and load services once, not per deleted path.
- The writer of a deleted path is affected too (Part 3 counts write paths): `ranker` appears for
  `/warehouse/output/rankings` (E43).
- Reviewing the AI's code: reject recursion (DFS order is wrong and deep chains hit the recursion limit); reject
  `deque` BFS without per-layer sorting; check cycles terminate.
- Run: `./run.sh` (solution, all parts) or `./run.sh original 1` to see the original failures.
