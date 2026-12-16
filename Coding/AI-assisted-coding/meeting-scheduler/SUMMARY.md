# Meeting Scheduler

## 1. Problem
A small scheduling library over half-open bookings `[start, end)`. Fix the overlap helper, then find, insert and atomically reserve meeting slots.

1. Part 1: fix `overlaps` so back-to-back meetings don't overlap (`test_part1_overlap_bug.py`).
2. Part 2: `earliest_available_start(earliest_start, duration)` on a sorted list (`test_part2_earliest_slot.py`).
3. Part 3: `add_booking(start, end)` rejects bad or overlapping intervals and keeps the list sorted (`test_part3_sorted_bookings.py`).
4. Part 4: `reserve_earliest_slot(earliest_start, duration)` finds and inserts atomically under concurrency (`test_part4_thread_safe_reservation.py`).

Run: `PYTHONPATH=. python3 -m unittest discover -s tests` (27 tests; works on Python 3.9 and 3.13).

## 2. Bugs

| Symptom | Original line | Solution line | Old → new |
|---|---|---|---|
| `overlaps(0, 30, 30, 60)` returns `True`, expected `False` | `booking_utils.py:5` `overlaps` | `booking_utils.py:7` | `a_start <= b_end and b_start <= a_end` → `a_start < b_end and b_start < a_end` |

**Bug 1:** bookings are half-open, so a meeting ending at 30 doesn't use minute 30. `<=` treated the shared endpoint as a clash and blocked `[9:00, 9:30)` then `[9:30, 10:00)`. Both comparisons become strict.

No `????` test values in this problem.

## 3. Brute Force
**Algorithm:** try every start minute, one at a time.
Not implemented; it's the baseline to explain first (it lives only in the tests as a reference check).

**Data structures:**
- list: the bookings, in any order.

**Approach:** I will start at the earliest allowed minute. I check the meeting against every booking. If anything clashes, I move one minute later and check again. It is clearly right, because it tries every start in order, but each try reads every booking. A fully booked day means many minutes times many bookings.

```text
def earliest_brute(bookings, earliest, duration):
    start = earliest
    while any booking clashes with [start, start + duration):   # reads every booking
        start = start + 1                                        # one minute later
    return start
def add_brute(bookings, start, end):
    if end <= start or any booking clashes: raise error          # full scan
    append, then sort bookings by start                          # re-sort every time
```
Time O(T · n) to find, O(n log n) to insert; Space O(1).
*Where:* n = bookings, T = minutes between `earliest_start` and the answer.

## 4. Optimal
**Algorithm:** a greedy sweep to find the slot, a binary search to insert, one lock around both.

**AI prompt:**
```text
In scheduler.py, implement `earliest_available_start(self, earliest_start: int, duration: int) -> int`. Use a greedy sweep over self.bookings, sorted by start, with one candidate start. Apply: 1. Push the candidate to a booking's end when `overlaps` reports a clash. 2. Stop once a booking starts at or after candidate + duration. O(n). Return the candidate; raise ValueError if duration <= 0; keep every public signature unchanged.
```

**Data structures:**
- sorted list: lets me walk bookings in time order and stop early.
- binary search: finds where a new booking goes without reading every one.
- lock: makes "find a slot" and "book it" one step for all threads.

**Approach:** First, I jump the start straight to the end of any booking it hits. Every minute in between would clash with that same booking, so nothing is skipped wrongly. Second, I stop as soon as a booking starts after my meeting would end. The list is sorted, so every later booking starts even later. Third, to insert, I binary search for the spot and only check the booking before and after it. Stored bookings never overlap, so nothing further away can reach the new one. Fourth, a reservation holds one lock while it finds and books, so two callers can't take the same slot. It gives the same answers as the brute force, which the randomized tests check, and one scan of 100,000 bookings takes about 6 ms.

**Key insight:** the next possible start is always the end of a booking, never just the next minute.

```text
def earliest_available_start(earliest, duration):
    start = earliest
    for booking in bookings:                            # sorted by start
        if booking.start >= start + duration: break     # the rest start later
        if clashes(start, booking): start = booking.end # jump past it
    return start
def add_booking(start, end):
    if end <= start: raise error
    index = binary search for first booking starting at or after start
    if the booking before or at index clashes: raise error  # only 2 neighbours
    insert at index
def reserve_earliest_slot(earliest, duration):
    with lock:                                          # find + insert as one step
        start = earliest_available_start(earliest, duration)
        add_booking(start, start + duration)
        return start
```
Time: find O(n), insert O(log n) search + O(n) shift, reserve O(n); Space O(1) extra.
*Where:* n = bookings.

## 5. Complexity

| Version | Time | Space |
|---|---|---|
| Brute force (analytical) | find O(T · n), insert O(n log n) | O(1) |
| Optimal | find O(n), insert O(n) (O(log n) search), reserve O(n) | O(1) extra |

*Where:* n = bookings, T = minutes scanned by the brute force.

Measured (Python 3.13, one script):

| Operation | Size | Time |
|---|---|---|
| `earliest_available_start`, full scan | 100,000 / 1,000,000 bookings | 6.2 ms / 61.7 ms |
| `add_booking`, random order | 100,000 / 200,000 inserts | 540 ms / 1,906 ms (list shifts show up) |
| `reserve_earliest_slot`, one call | 100,000 bookings | 6.3 ms |
| `reserve_earliest_slot`, sequential from 0 | 5,000 calls | 732 ms |
| `reserve_earliest_slot`, 8 threads | 2,000 calls | 118 ms |

## 6. Non-coding answers
- **Why does a reservation take O(n)?** → Each one rescans from the start; a sorted tree or a "first free gap" index would make it close to log n.
- **Main trade-off?** → One lock is simple and correct, but every caller waits in line; fine for one calendar, not for a whole company.
- **Likely contract change?** → Booking on behalf of a room or person: key the scheduler by resource and keep one lock per resource, so old single-calendar callers still work.
- **What does the data imply?** → Bookings are minute integers and half-open, so touching is free and there are no rounding issues; the constructor doesn't check for overlaps, so starting data is trusted.
- **Across many servers?** → A process lock doesn't help; use a database with a unique or exclusion constraint, or one owner per calendar.

## 7. Edge cases
**AI prompt:**
```text
In tests/test_part4_thread_safe_reservation.py, give me edge-case tests for `reserve_earliest_slot(self, earliest_start: int, duration: int) -> int`: a gap that fits exactly between existing bookings, 40 threads with mixed durations racing direct add_booking callers, and a failed call with duration 0 followed by a normal call. Give the expected result for each as a unittest method.
```

| ID | Area | Scenario | Example → expected | Test |
|---|---|---|---|---|
| E1 | `overlaps` | Bug 1: back-to-back | `(0,30,30,60)` → False | `test_touching_intervals_do_not_overlap` |
| E2 | `overlaps` | Touching, arguments swapped | `(30,60,0,30)` → False | `test_touching_in_either_argument_order_do_not_overlap` |
| E3 | `overlaps` | One shared minute at either edge | `(0,31,30,60)` → True | `test_one_minute_overlap_at_either_edge` |
| E4 | `overlaps` | Nested, identical, gapped | `(10,40,20,30)` → True; `(0,10,15,25)` → False | `test_nested_intervals_overlap`, `test_identical_overlap_and_gapped_do_not` |
| E5 | find | Empty schedule | `(17, 45)` → 17 | `test_empty_schedule_returns_earliest_start` |
| E6 | find | Gap fits exactly vs one minute short | `[0,30) [60,90)`, `(0,30)` → 30; `(0,31)` → 90 | `test_exact_fit_gap_and_one_minute_too_short` |
| E7 | find | Start inside a blocked run | `(10, 15)` → 140 | `test_skips_over_blocked_window` |
| E8 | find | Overlapping starting data | `[0,100) [10,20) [100,110)`, `(5,10)` → 110 | `test_nested_existing_bookings` |
| E9 | find | Bad duration; list untouched | `duration 0, -5` → ValueError | `test_query_is_read_only_and_rejects_bad_duration` |
| E10 | find | Randomized cross-check | 500 cases vs minute-by-minute | `test_matches_minute_by_minute_reference` |
| E11 | insert | Empty or reversed interval | `(25,25)`, `(40,10)` → ValueError | `test_rejects_invalid_interval`, `test_rejects_reversed_interval` |
| E12 | insert | Touching both neighbours | `(30,60)` between `[0,30)` and `[60,90)` → accepted | `test_fills_gap_touching_both_neighbours` |
| E13 | insert | Rejected leaves list unchanged | before, after, same start, covers, inside → ValueError | `test_rejected_booking_leaves_list_unchanged` |
| E14 | insert | Randomized cross-check | 300 sequences vs full scan | `test_matches_linear_reference` |
| E15 | reserve | 4 racing threads | starts → `[0, 30, 60, 90]` | `test_reserves_distinct_slots_under_concurrency` |
| E16 | reserve | Mixed threads + direct adds | sorted, no overlaps, all 40 reserved | `test_many_threads_mixed_callers_never_overlap` |
| E17 | reserve | Error releases the lock | `(0,0)` → ValueError, then `(0,10)` → 0 | `test_failed_reservation_releases_lock` |
| E18 | perf | 100k bookings / inserts | scan < 1 s, inserts < 3 s | `test_scale_100k_bookings`, `test_scale_100k_inserts` |

## 8. Gotchas
- Half-open intervals: both comparisons strict. Check that the AI didn't "fix" only one side, or flip back to `<=`.
- `bisect_left(..., key=)` needs Python 3.10+. Reject it if the runtime might be older; use the hand-written lower-bound search.
- `threading.Lock` isn't reentrant. If the locked overrides call each other, it deadlocks; `reserve_earliest_slot` calls the base-class methods directly.
- The two-neighbour check assumes stored bookings never overlap. Say so out loud; the constructor doesn't enforce it.
- Locking only the insert isn't enough. The find must be inside the same lock, or two callers pick the same start (shown: four threads all picked 0 without the lock).
