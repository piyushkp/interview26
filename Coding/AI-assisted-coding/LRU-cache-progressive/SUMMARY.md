# LRU Cache (Progressive)

## 1. Problem
An in-memory LRU cache: fix recency on reads, evict when over capacity, resize at runtime, and add an atomic `get_or_put` for concurrent callers.

1. Part 1: `get` must refresh recency (`test_part1_recency_bug.py`).
2. Part 2: `put` inserts or updates and evicts exactly one LRU key when over capacity (`test_part2_capacity_eviction.py`).
3. Part 3: `resize(new_capacity)` rejects < 1 and evicts LRU keys until the size fits (`test_part3_resize.py`).
4. Part 4: `ThreadSafeLruCache.get_or_put(key, factory)` calls `factory` once across concurrent misses (`test_part4_thread_safe_get_or_put.py`).

Run: `PYTHONPATH=. python3 -m unittest discover -s tests` (25 tests; works on Python 3.9 and 3.13).

## 2. Bugs

| Symptom | Original line | Solution line | Old → new |
|---|---|---|---|
| put a, b, c; `get("a")` → order `['c','b','a']`, expected `['a','c','b']` | `lru_cache.py:26` `get` | `lru_cache.py:39` | `return self._values[key]` → `self._touch(key)` then `return self._values[key]` |

**Bug 1:** only `put` marked a key as used, so a key read a moment ago still looked oldest and would be evicted first. `get` now touches the key on a hit; a miss still returns the default without adding anything to the order.

No `????` test values in this problem.

## 3. Brute Force
**Algorithm:** keep a plain list of keys in use order, and search it on every access.
Not implemented in the final code; it's the starter design and the baseline to explain first.

**Data structures:**
- dict: key to value.
- list: keys from oldest to newest use.

**Approach:** I will keep the values in a dict and the use order in a list. On every read or write I find the key in the list, take it out and put it at the end. When the cache is too full I drop the first key in the list. It's clearly right, but finding and removing a key walks the whole list, so a big cache gets slow on every call.

```text
def touch(key):
    if key in order: remove key from order        # walks the list
    append key to order
def put(key, value):
    values[key] = value
    touch(key)
    if len(values) > capacity: delete values[order.pop(0)]   # pop(0) shifts the list
def get(key, default):
    if key not in values: return default
    touch(key)
    return values[key]
```
Time O(n) per get, put and eviction; Space O(n).
*Where:* n = keys in the cache.

## 4. Optimal
**Algorithm:** an LRU cache on an ordered hash map, plus single-flight per key for `get_or_put`.

**AI prompt:**
```text
In lru_cache.py, implement `ThreadSafeLruCache.get_or_put(self, key: K, factory: Callable[[], V]) -> V`. Use single-flight with a dict of key -> concurrent.futures.Future, guarded by self._lock (non-reentrant). Apply: 1. Under the lock, return a hit after refreshing recency, else join or register the in-flight Future. 2. The owner calls factory() outside the lock, then stores via LruCache.put under the lock. 3. On factory error, remove the Future, set the exception, and re-raise; cache nothing. O(1) besides factory. Return the value; keep every public signature unchanged.
```

**Data structures:**
- OrderedDict: holds values in use order, so moving a key to the newest end and dropping the oldest are both instant.
- lock: stops two threads from changing the cache at the same time.
- dict of futures: remembers which keys are being built right now, so other callers wait for that one result.

**Approach:** First, I keep values and use order in one ordered map, so marking a key as used is one step instead of a walk through a list. Second, when the cache is too full, I drop the oldest entry from the front, which is also one step. Third, a resize drops oldest entries until the size fits, checking the new size first so a bad value changes nothing. Fourth, for `get_or_put`, the first thread to miss a key builds the value outside the lock, and later threads asking for that key wait for its result. A slow build then only holds up callers of the same key. It gives the same answers as the list version, which a randomized test checks, and a million mixed calls take about 160 ms.

**Key insight:** let the map's own order be the recency list, and let only one thread build each missing value.

```text
def put(key, value):
    values[key] = value; move key to newest end
    if size > capacity: drop the oldest entry                # one step
def resize(new_capacity):
    if new_capacity < 1: raise error                         # before changing anything
    capacity = new_capacity
    while size > capacity: drop the oldest entry
def get_or_put(key, factory):
    with lock:
        if key cached: move key to newest end; return value
        if someone is building key: remember their future
        else: register my own future for key
    if waiting: return the future's result                   # re-raises their error
    value = factory()                                        # outside the lock
    with lock: put(key, value); forget the future
    hand value to waiters; return value
```
Time O(1) per get, put and eviction; resize O(n - k); get_or_put O(1) plus one factory call per miss. Space O(n + m).
*Where:* n = keys in the cache, k = new capacity, m = keys being built right now.

## 5. Complexity

| Version | Time | Space |
|---|---|---|
| Brute force (analytical) | get/put O(n), resize O(n · (n - k)) | O(n) |
| Optimal | get/put O(1), resize O(n - k), get_or_put O(1) + factory | O(n + m) |

*Where:* n = keys in the cache, k = new capacity, m = keys being built right now.

Measured (Python 3.13, one script):

| Operation | Size | Time |
|---|---|---|
| `LruCache` mixed get/put | 1M calls, capacity 100k / 2M calls, capacity 1M | 160 ms / 225 ms |
| `resize` shrink to 1,000 | 200k / 1M entries | 12.2 ms / 61.7 ms |
| `ThreadSafeLruCache.get_or_put`, 1 thread | 1M calls, almost all misses (keys cycle over 1.5× capacity) | 1,322 ms |
| `ThreadSafeLruCache.get_or_put`, 8 threads | 1M calls, different miss-heavy pattern | 614 ms (not a speedup comparison: patterns differ, and the GIL limits threads) |

## 6. Non-coding answers
- **Why is `get_or_put` slower than plain `get`/`put`?** → Each miss takes the lock twice and creates a future; with a hit it's one lock and a move.
- **Main trade-off?** → One lock keeps it simple and correct, but every caller lines up; splitting the cache into lock-striped shards would spread that out.
- **What if the factory fails?** → Every waiting caller gets the same error, nothing is cached, and the next call tries again. Caching failures for a short time is a possible contract change.
- **Likely contract change?** → Time-based expiry: store an expiry time per entry and treat expired entries as misses; old callers still work if the default is "never expires".
- **Across many servers?** → A process lock can't stop two servers building the same value; use a shared cache with a short lease per key.

## 7. Edge cases
**AI prompt:**
```text
In tests/test_part4_thread_safe_get_or_put.py, give me edge-case tests for `get_or_put(self, key: K, factory: Callable[[], V]) -> V`: a hit that must not call factory, a slow factory on one key while another key is requested, a factory that raises for four concurrent callers, and a miss when the cache is full. Give the expected result for each as a unittest method.
```

| ID | Area | Scenario | Example → expected | Test |
|---|---|---|---|---|
| E1 | `get` | Bug 1: read refreshes recency | put a,b,c; get a → `[a,c,b]` | `test_get_refreshes_recently_used_key` |
| E2 | `get` | LRU end moves after a read | put a,b; get a → LRU `b` | `test_get_moves_key_off_lru_end` |
| E3 | `get` | Miss leaves order alone | get "zzz" → default, order unchanged | `test_miss_does_not_change_order` |
| E4 | `get` | Stored `None` and `0` are hits | → `None`, `0`, both refreshed | `test_falsy_values_are_hits` |
| E5 | `get` | Repeated reads, no duplicates | get a ×3 → `[a]` | `test_repeated_gets_do_not_duplicate_keys` |
| E6 | `put` | Evict LRU after a read | cap 2; put a,b; get a; put c → b gone | `test_evicts_least_recently_used_key` |
| E7 | `put` | Update doesn't evict | cap 2; put a,b; put a=10 → a=10, b=2, nothing evicted | `test_updating_existing_key_does_not_evict_other_entries` |
| E8 | `put` | Capacity 1 | put a,b → `[b]` | `test_capacity_one_keeps_only_newest` |
| E9 | `put` | Exactly one eviction; a miss doesn't count | → `[d,a,c]` | `test_evicts_exactly_one_lru_key` |
| E10 | `put` | Updating the LRU key saves it | → `[c,a]` | `test_update_rescues_lru_key` |
| E11 | `put`/`get` | Randomized cross-check | 200 sequences vs list model | `test_matches_reference_model` |
| E12 | `resize` | Shrink keeps newest | cap 4 → 2 → `[d,b]` | `test_shrinking_cache_keeps_most_recent_entries` |
| E13 | `resize` | 0 or negative | → ValueError, nothing changed | `test_rejects_invalid_capacity`, `test_rejected_resize_changes_nothing` |
| E14 | `resize` | Grow, same size, shrink to 1 | no eviction / no-op / `[b]` then `[e]` | `test_growing_keeps_entries_and_allows_more`, `test_resize_to_same_size_is_noop`, `test_shrink_to_one_then_put` |
| E15 | `get_or_put` | 5 threads miss the same key | factory runs once, all get "value" | `test_factory_runs_once_for_concurrent_miss` |
| E16 | `get_or_put` | Hit | value returned, refreshed, factory not called | `test_hit_refreshes_recency_without_factory` |
| E17 | `get_or_put` | Slow key doesn't block others | other key + hit finish < 0.5 s | `test_different_keys_do_not_block_each_other` |
| E18 | `get_or_put` | Factory raises | all 4 callers get it, nothing cached, retry works | `test_factory_error_propagates_and_is_not_cached` |
| E19 | `get_or_put` | Miss at capacity | → `[c,b]` | `test_get_or_put_evicts_lru_at_capacity` |
| E20 | all | 8-thread mixed stress with resize | no errors, size ≤ capacity, no leftover futures | `test_mixed_concurrent_operations_stay_consistent` |
| E21 | perf | 1M ops / shrink 200k → 1k | < 5 s / < 1 s | `test_scale_one_million_operations`, `test_scale_shrink_200k_to_1k` |

## 8. Gotchas
- Check hits with `key in values`, never with the returned value; stored `None` or `0` would otherwise look like a miss.
- `put` must evict after writing, and only when the size grew; evicting first wrongly drops an entry when updating an existing key.
- Don't call `factory()` while holding the lock. It works, but one slow key then blocks every caller. If the AI suggests it, say so and use the per-key future.
- `threading.Lock` isn't reentrant: `get_or_put` calls `LruCache.put` (the base version), not the locked override, or it freezes.
- A factory that calls `get_or_put` for its own key waits on itself forever; say this out loud as a known limit.
