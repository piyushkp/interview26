# Delivery Cost Dashboard — Summary

## 1. Problem
An in-memory payout service for a food-delivery company. Drivers have hourly rates; deliveries are recorded
when they finish; accounting needs a live total cost. Four parts: fix payout precision, a live total,
incremental payments up to a cutoff time, and peak simultaneous drivers over the past 24 hours.
**Part 1:** `calculate_delivery_cost_cents` pays whole hours only.

`payout = hourly_rate * (end_time - start_time) / 3600`, stored as integer cents.

1. Part 1: fix `calculate_delivery_cost_cents` (`test_part1_precision.py` passes). **Done.**
2. Part 2: live total (`test_part2_live_total.py` passes). **Done.**
   **Pattern:** running aggregate: update the total on write, read it in O(1).
3. Part 3: `pay_up_to` and unpaid total (`test_part3_payments.py` passes). **Done.**
   **Pattern:** min-heap keyed by end time + running unpaid total; each delivery popped (paid) once.
4. Part 4: peak simultaneous drivers in 24 hours (`test_part4_peak.py` passes). **Done.**
   **Pattern:** binary search on an end-time-sorted list, merge intervals per driver, then a sweep line.

Baseline: both Part 1 tests fail: 90 minutes at $10/h pays 1000 cents (expected 1500); 30 minutes at $12.50/h
pays 0 (expected 625). A 59 min 59 s delivery also pays 0.
Part 2: both given tests fail with `NotImplementedError`; all pass after. 100,000 `record_delivery` calls take
0.072 s; 100,000 `get_total_cost` calls take 0.0044 s (re-summing 100,000 deliveries on every read would take
0.0011 s each, about 110 s for the same reads).
Part 3: both given tests fail with `NotImplementedError`; all pass after. Paying 100,000 deliveries across
100,060 rising cutoffs: 0.037 s; 100,000 calls with nothing due: 0.0029 s. One full scan of 100,000
deliveries (the brute force) takes 0.0034 s per call, about 340 s for 100,000 calls.
Part 4: both given tests fail with `NotImplementedError`; all pass after. 200,000 deliveries over ~60 days
(3,537 in the window): optimized query 0.0006 s, brute force 0.20 s; recording all 200,000 takes 0.34 s.

## 2. Bugs
| # | Symptom | Original line | Solution line | Old code → New code |
|---|---|---|---|---|
| 1 | 90 min at $10/h → 1000 cents, expected 1500; 30 min → 0 | `delivery_models.py:17-18` | `delivery_models.py:23` (fix comment at 22) | `duration_seconds // 3600` → `rate_cents * duration_seconds / 3600` |
| 2 | 100 s at $10/h = 27.78 cents → 27, expected 28 | `delivery_models.py:18` | `delivery_models.py:25` (fix comment at 24) | `int(x)` → `int(x.quantize(Decimal("1"), ROUND_HALF_UP))` |

**Bug 1, root cause:** `//` is integer division, so the duration is cut to whole hours *before* multiplying by the
rate: 5,400 s → 1 h, 1,800 s → 0 h. Multiply first, divide by 3,600 last, all in `Decimal`, so nothing is lost.
**Bug 2, root cause:** once the duration is exact, the result has fractional cents, and `int()` always drops them
(rounds down). Round once, at the end, to the nearest cent.

**AI prompt (fix):**
```text
In delivery_models.py, fix `calculate_delivery_cost_cents(hourly_rate_usd: float, start_time: int,
end_time: int) -> int`. duration // 3600 drops partial hours (90 min pays 1 h, 30 min pays 0), and int()
floors fractional cents. Compute rate_cents * duration_seconds / 3600 in Decimal and round once to the
nearest cent, half up. Keep the ValueError for end < start and the int-cents return.
```

**Assumptions:** each delivery is rounded to the nearest cent, half up (2.5 cents → 3). The return type is int
cents, so per-delivery rounding is part of the contract; totals in Part 2 add exact cents, never floats.
`Decimal(str(rate))` keeps `0.1` and `19.99` exact.

## 3. Brute Force
**Algorithm (Part 2):** re-sum every stored delivery on each `get_total_cost()` call: O(N) per read.

**Approach:** store every delivery with its payout and add them all up whenever the dashboard asks. Simple and
always right, but the dashboard reads often: with 100,000 deliveries one re-sum takes 0.0011 s, so 100,000
reads cost about 110 s. The optimal version keeps the same list (later parts need it) and adds a running total.

**Algorithm (Part 3):** on every `pay_up_to(T)`, scan all deliveries and mark the unpaid ones with
`end_time <= T`; on every `get_total_cost_unpaid()`, sum the unpaid ones. O(N) per call.

**Approach:** go through the whole list each time: anything finished by the cutoff and not yet paid becomes
paid, and the unpaid total is the sum of what's left. Correct and can't double-pay (the paid flag is checked),
but every call touches every delivery, including the ones paid long ago: 0.0034 s per call at 100,000
deliveries, about 340 s for 100,000 calls.

**Algorithm (Part 4):** check every candidate instant: the active-driver count only goes up at a delivery's
start, so for each start in the window count the distinct drivers active there. O(K²).

**Approach:** clip every delivery to the window and drop the ones that miss it. The number of busy drivers can
only rise when some delivery starts, so the peak happens at one of those start times. For each start time, I
count how many *different* drivers have a delivery covering that second; the biggest count is the answer.
Simple and clearly right, which makes it the reference for tests, but each check looks at every delivery:
0.20 s for 3,537 deliveries in the window.

```text
def max_simultaneous_drivers_brute_force(now):
    pieces = [(max(s, now - 24h), min(e, now), driver) for each delivery] keeping only s < e
    return max(len({driver for (s, e, driver) in pieces if s <= t < e}) for each piece start t), or 0
```
Time O(N + K²), Space O(N).
*Where:* N = all deliveries, K = deliveries in the window.

## 4. Optimal
### Part 2: live total
**Algorithm:** running aggregate: price each delivery once when it's recorded and add it to an integer total.

**AI prompt:**
```text
In delivery_dashboard.py, implement add_driver, record_delivery and `get_total_cost(self) -> float` on
DeliveryCostSystem. Store each driver's rate; on record_delivery compute calculate_delivery_cost_cents,
append a DeliveryRecord, and add the cents to a running integer total. get_total_cost returns
cents_to_usd(total) in O(1); never re-sum or keep money as float. Inputs are valid per the spec.
```

**Data structures:**
- rates (dict: driver id → hourly rate): looked up once per delivery.
- deliveries (list of `DeliveryRecord`): start, end, payout cents, paid flag; Parts 3 and 4 use it.
- total (int cents): the live number the dashboard shows.

**Approach:** When a delivery comes in, I look up the driver's rate, work out the payout in whole cents with the
Part 1 function, save the delivery, and add its cents to a running total. The dashboard just reads that total:
no adding up, however many deliveries there are. Money stays in integer cents the whole time and is turned
into dollars only when it's shown, so a thousand 10-cent payouts are exactly $100.00, not $99.9999999999986.

```text
record_delivery(driver, start, end):
    cents = calculate_delivery_cost_cents(rates[driver], start, end)
    deliveries.append(DeliveryRecord(driver, start, end, cents)); total_cents += cents
get_total_cost(): return total_cents / 100
```
Time: `add_driver` O(1), `record_delivery` O(1), `get_total_cost` O(1). Space O(N).
*Where:* N = deliveries recorded.

**Assumptions:** inputs are valid as the spec says (unique driver ids, known drivers, end ≥ start, ≤ 3 hours),
so no extra checks. Each delivery is rounded to a cent on its own, so two 9-second deliveries at $10/h pay 3 + 3
= 6 cents, not the 5 cents an 18-second one would (E17).

### Part 3: pay up to a cutoff
**Algorithm:** min-heap of unpaid deliveries keyed by `end_time`, plus a running unpaid total in cents.

**AI prompt:**
```text
In delivery_dashboard.py, implement `pay_up_to(self, pay_time: int) -> None` and
`get_total_cost_unpaid(self) -> float`. Keep a min-heap of unpaid deliveries keyed by (end_time, sequence)
and a running unpaid-cents total. record_delivery pushes and adds; pay_up_to pops while the top's
end_time <= pay_time, sets paid=True, and subtracts its cents. Each delivery is popped once, so it's
paid once; get_total_cost_unpaid is O(1). Records may arrive out of end_time order.
```

**Data structures:**
- unpaid heap (min-heap of `(end_time, sequence, record)`): the earliest-finishing unpaid delivery on top.
  The sequence number breaks ties, so Python never compares two records.
- unpaid total (int cents): what the dashboard shows.

**Approach:** Every new delivery goes into a "to pay" pile kept in order of when it finished, and its cost is
added to the unpaid total. To pay up to a time, I take deliveries off the top of the pile while they finished
by then, mark each one paid, and subtract its cost. I stop at the first one that finished later, so I never
look at the rest. A paid delivery has left the pile, so it can't be paid twice, and calling again with nothing
due checks one item and stops. A heap rather than a plain queue, because deliveries from different drivers
may be recorded slightly out of finishing order.

```text
record_delivery(...): ...; heap.push((end, seq, record)); unpaid_cents += cents
pay_up_to(T):
    while heap and heap.top.end <= T:
        record = heap.pop(); record.paid = True; unpaid_cents -= record.cents
get_total_cost_unpaid(): return unpaid_cents / 100
```
Time: `record_delivery` O(log N); `pay_up_to` O((k + 1) log N) for k deliveries paid, so O(log N) amortized per
delivery over all calls; `get_total_cost_unpaid` O(1). Space O(N).
*Where:* N = deliveries, k = deliveries that become paid in this call.

**Assumptions:** the cutoff is inclusive (`end_time <= pay_time`); a delivery still running at the cutoff isn't
partly paid; a delivery recorded *after* a payment, with an end time before that cutoff, stays unpaid until the
next `pay_up_to` (E31); an earlier cutoff never un-pays anything.

### Part 4: peak simultaneous drivers in the past 24 hours
**Algorithm:** binary search on a list sorted by end time to find the window's deliveries; merge each driver's
intervals so a driver counts once; sweep line over +1/−1 events.

**AI prompt:**
```text
In delivery_dashboard.py, implement `max_simultaneous_drivers_in_past_24_hours(self, now: int) -> int`.
A delivery is active on [start, end); the window is [now - 86400, now). Keep deliveries in a list sorted by
end_time (bisect.insort). Deliveries last <= 3 h, so bisect for now - 86400 < end < now + 3 h, clip each to
the window, merge each driver's intervals so a driver counts once, then sweep +1/-1 events with ends
before starts at equal times. Add max_simultaneous_drivers_brute_force as a reference.
```

**Data structures:**
- deliveries sorted by end time (list of `(end, seq, start, driver)`, kept with `bisect.insort`): two binary
  searches find exactly the deliveries that can touch the window.
- per-driver interval lists (dict: driver → `[(start, end)]`): merged so one driver is one busy stretch.
- event list (`(time, +1 or −1)`): sorted; at equal times −1 comes first.

**Approach:** First I find the deliveries that can matter. A delivery touches the window only if it ends after
the window starts, and since no delivery lasts more than 3 hours, it must also end before `now + 3h`. With the
deliveries sorted by end time, two binary searches give exactly that slice; everything older is never looked at.
I clip each one to the window. Then, so a driver with overlapping deliveries counts once, I merge each driver's
pieces into continuous busy stretches. Finally I sweep through time: +1 when a stretch starts, −1 when it ends,
and keep the highest running count. If one stretch ends at the same second another starts, the end goes first,
because a delivery isn't active at its end time.

```text
def max_simultaneous_drivers_in_past_24_hours(now):
    slice = by_end entries with now - 24h < end < now + 3h          # two binary searches
    per driver: clip to [now - 24h, now), drop empty, sort, merge overlapping or touching
    events = (start, +1) and (end, -1) for each merged stretch; sort  # -1 before +1 at equal times
    running, peak = 0, 0; for each event: running += change; peak = max(peak, running)
    return peak
```
Time O(log N + K log K) per query; `record_delivery` O(log N) search + O(1) amortized insert when deliveries
arrive in end order (O(N) shift worst case). Space O(N).
*Where:* N = all deliveries, K = deliveries in the window.

**Assumptions:** active means `start <= t < end`; the window is `[now - 24h, now)`, so a delivery ending at the
window start or starting at `now` doesn't count; a delivery still running at `now` counts (clipped). The 3-hour
limit is from the spec; if it could be broken, drop the upper bound and filter by start instead.

## 5. Complexity
| Function | Time | Space |
|---|---|---|
| `calculate_delivery_cost_cents` | O(1) | O(1) |
| `add_driver` | O(1) | O(1) |
| `record_delivery` | O(log N) heap + insort (O(1) amortized shift if in end order) | O(1) |
| `get_total_cost`, `get_total_cost_unpaid` | O(1) | O(1) |
| `pay_up_to` | O((k + 1) log N), O(log N) amortized per delivery | O(1) |
| `max_simultaneous_drivers_in_past_24_hours` | O(log N + K log K) | O(K) |
| `max_simultaneous_drivers_brute_force` | O(N + K²) | O(N) |

| Measurement | Time |
|---|---|
| 100,000 `get_total_cost` | 0.0044 s |
| pay 100,000 deliveries over 100,060 cutoffs | 0.037 s |
| peak query, 200,000 deliveries (3,537 in window) | 0.0006 s (brute force 0.20 s) |
| record 200,000 deliveries (heap + sorted list) | 0.34 s |

## 6. Non-coding answers
**Why merge per driver before sweeping?** Counting deliveries instead of drivers over-counts a driver with
overlapping deliveries (the given test: driver 1 has `[0, 10)` and `[5, 15)`). Merging turns each driver into
non-overlapping stretches, so each driver adds at most 1 at any moment.

**Why ends before starts at the same time?** Intervals are half-open: a delivery ending at 10 and one starting at
10 never overlap. Sorting `(10, -1)` before `(10, +1)` gives 1, not 2 (E37).

**What if queries are very frequent?** Each query is O(log N + K log K); K is one day of deliveries. For a
dashboard refreshing every second, keep a sliding window: add new deliveries, expire ones that leave the window,
and maintain a sorted multiset of per-driver busy stretches, or precompute per-minute buckets of distinct
active drivers and take the max over 1,440 buckets (approximate to a minute).

**Memory over time?** Everything is kept forever. In production, archive paid deliveries older than 24h + 3h:
the totals are running sums, and peak queries never look further back.

## 7. Edge cases

**AI prompt:**
```text
In test_part1_extra.py, give me nine tests for `calculate_delivery_cost_cents(hourly_rate_usd: float,
start_time: int, end_time: int) -> int`: 3,599 seconds, one second, fractional cents (27.78 and exactly 2.5),
zero duration, end before start, rates like 0.1 / 33.3 / 19.99, Unix-epoch timestamps, a 2,400-hour delivery,
and 5,000 random cases vs exact Fraction arithmetic. Give the expected result for each.
```
```text
In test_part2_extra.py, give me nine tests for DeliveryCostSystem.get_total_cost(self) -> float: empty system
and idle driver, zero-length delivery, identical deliveries, a 3-hour delivery, 1,000 ten-cent payouts with no
drift, per-delivery rounding, the total after each delivery, 3,000 random deliveries vs a full recount, and
100,000 reads after 100,000 deliveries under 0.5 s. Give the expected result for each.
```
```text
In test_part3_extra.py, give me ten tests for `pay_up_to(self, pay_time: int) -> None` and
`get_total_cost_unpaid(self) -> float`: inclusive cutoff, a delivery running at the cutoff, paying before
any delivery, a delivery recorded after the cutoff it falls under, out-of-order recording, an earlier cutoff,
total unchanged, equal end times, 3,000 random record/pay operations vs a full-scan model, and 200,000 calls
under 1 s. Give the expected result for each.
```
```text
In test_part4_extra.py, give me nine tests for `max_simultaneous_drivers_in_past_24_hours(self, now: int) ->
int`: empty and zero-length, end and start at the same second, one driver with 200 overlapping deliveries,
window edges (ends at now - 24h, starts at now, crosses the start, runs past now), a bigger peak before the
window, out-of-order recording, no side effects, 200 random histories vs the brute force, and 200,000
deliveries under 0.5 s. Give the expected result for each.
```

| ID | Area / method | Scenario | Example → expected | Test |
|---|---|---|---|---|
| E1 | `calculate_delivery_cost_cents` | Bug 1: 90 minutes | $10/h, 5,400 s → 1500 | `test_ninety_minutes_is_not_truncated_to_one_hour` |
| E2 | `calculate_delivery_cost_cents` | Bug 1: 30 minutes | $12.50/h, 1,800 s → 625 | `test_half_hour_uses_second_precision` |
| E3 | `calculate_delivery_cost_cents` | just under an hour | $10/h, 3,599 s → 1000 (999.72) | `test_just_under_an_hour_is_not_zero` |
| E4 | `calculate_delivery_cost_cents` | one second | $36/h → 1; $10/h → 0 (0.28) | `test_one_second` |
| E5 | `calculate_delivery_cost_cents` | Bug 2: fractional cents | 27.78 → 28; 2.5 → 3 | `test_fractional_cents_round_to_nearest_not_down` |
| E6 | `calculate_delivery_cost_cents` | zero duration | → 0 | `test_zero_duration_costs_nothing` |
| E7 | `calculate_delivery_cost_cents` | end before start | `ValueError` | `test_end_before_start_raises` |
| E8 | `calculate_delivery_cost_cents` | `0.1`, `33.3`, `19.99` per hour | 100 (10 h), 3330, 1999 | `test_rates_that_are_not_exact_in_binary` |
| E9 | `calculate_delivery_cost_cents` | Unix timestamps | 1,700,000,000 + 5,400 → 1500 | `test_large_absolute_times` |
| E10 | `calculate_delivery_cost_cents` | 2,400 hours, int rate | $36/h → 8,640,000 | `test_long_delivery_and_integer_rate` |
| E11 | `calculate_delivery_cost_cents` vs `Fraction` | 5,000 random rates and durations | same cents | `test_matches_exact_fraction_reference` |
| E12 | `get_total_cost` | two drivers | 15 + 6 → 21.0 | `test_tracks_total_cost_across_multiple_drivers` |
| E13 | `get_total_cost` | overlapping, same driver | 20 + 20 → 40.0 | `test_overlapping_deliveries_are_paid_independently` |
| E14 | `get_total_cost` | empty; idle driver | 0.0 | `test_empty_system_and_idle_driver_cost_nothing` |
| E15 | `get_total_cost` | zero-length delivery | 0.0 | `test_zero_length_delivery_adds_nothing` |
| E16 | `get_total_cost` | same delivery twice | both paid → 20.0 | `test_identical_deliveries_are_both_paid` |
| E17 | `get_total_cost` | two 9 s deliveries at $10/h | 0.06 (each rounded) | `test_each_delivery_is_rounded_on_its_own` |
| E18 | `get_total_cost` | 3-hour delivery at $25/h | 75.0 | `test_three_hour_delivery` |
| E19 | `get_total_cost` | 1,000 × 10 cents | exactly 100.0 | `test_many_small_payouts_do_not_drift` |
| E20 | `get_total_cost` | after each of 3 deliveries | 10.0, 16.0, 21.0 | `test_total_is_visible_right_after_each_delivery` |
| E21 | `get_total_cost` vs recount | 3,000 random deliveries, 20 drivers | equal after every delivery | `test_matches_a_full_recount_on_random_deliveries` |
| E22 | `get_total_cost` | 100,000 reads, 100,000 deliveries | < 0.5 s (measured 0.0044 s) | `test_reading_the_total_does_not_depend_on_history_size` |
| E23 | `pay_up_to` | three deliveries, cutoffs 1800 then 4000 | unpaid 28 → 22 → 12 | `test_pay_up_to_moves_completed_deliveries_out_of_unpaid_total` |
| E24 | `pay_up_to` | same cutoff twice | 0, then still 0 | `test_repeated_pay_up_to_does_not_double_pay` |
| E25 | `pay_up_to` | ends at 100 vs 101, cutoff 100 | first paid only (inclusive) | `test_cutoff_is_inclusive` |
| E26 | `pay_up_to` | running 50-150, cutoff 100 | not paid, not split | `test_delivery_still_running_at_cutoff_is_not_partly_paid` |
| E27 | `pay_up_to` | before any delivery | no-op | `test_paying_before_any_delivery_is_a_no_op` |
| E28 | `pay_up_to` | recorded end 5000, then end 1000; cutoff 2000 | only the second paid | `test_out_of_order_recording` |
| E29 | `pay_up_to` | cutoff 500, then 50 | stays paid | `test_earlier_cutoff_never_unpays` |
| E30 | `get_total_cost` | after paying | unchanged | `test_paying_does_not_change_the_total` |
| E31 | `pay_up_to` | recorded after a cutoff it falls under | unpaid until the next call | `test_late_recorded_delivery_waits_for_the_next_payment` |
| E32 | `pay_up_to` | 10 deliveries ending at 100 | all paid | `test_same_end_time_deliveries_are_paid_together` |
| E33 | `pay_up_to` vs model | 3,000 random record/pay operations | same unpaid total each step; same paid flags | `test_matches_a_full_scan_model_on_random_operations` |
| E34 | `pay_up_to` | 100,000 deliveries, 200,060 calls | < 1 s (measured 0.04 s) | `test_many_payment_calls_stay_fast` |
| E35 | `max_simultaneous_...` | driver 1 overlaps itself, drivers 2 and 3 | 2 | `test_counts_each_driver_once_even_with_overlapping_deliveries` |
| E36 | `max_simultaneous_...` | delivery older than 24 h | ignored → 2 | `test_only_considers_the_last_24_hours` |
| E37 | `max_simultaneous_...` | `[0, 10)` and `[10, 20)`, two drivers | 1 (half-open) | `test_end_and_start_at_the_same_second_do_not_overlap` |
| E38 | `max_simultaneous_...` | empty; zero-length delivery | 0 | `test_empty_and_zero_length` |
| E39 | `max_simultaneous_...` | one driver, 200 overlapping deliveries, plus one other | 2 | `test_one_driver_with_many_overlapping_deliveries_counts_once` |
| E40 | `max_simultaneous_...` | ends at `now - 24h`; starts at `now`; crosses start; runs past `now` | 1, then 2 | `test_window_edges` |
| E41 | `max_simultaneous_...` | 3 drivers 25 h ago, 1 now | 1 | `test_a_bigger_peak_before_the_window_is_ignored` |
| E42 | `max_simultaneous_...` | recorded out of end order | 2 | `test_out_of_order_recording` |
| E43 | `max_simultaneous_...` | no side effects | totals unchanged | `test_query_does_not_change_costs_or_payments` |
| E44 | `max_simultaneous_...` vs brute force | 200 random histories × 7 `now` values | same peak | `test_matches_brute_force_on_random_histories` |
| E45 | `max_simultaneous_...` | 200,000 deliveries | < 0.5 s (measured 0.0006 s) | `test_query_only_touches_the_window` |

## 8. Gotchas
- Multiply before dividing: `rate * seconds / 3600`, never `rate * (seconds // 3600)`.
- Fixing only bug 1 leaves `int()` rounding down; the given tests still pass (1500 and 625 are whole cents),
  so test a fractional case (E5).
- Use `Decimal(str(rate))`, not `Decimal(rate)`: `Decimal(0.1)` is 0.1000000000000000055…
- Keep money in integer cents and round once per delivery; summing floats in dollars drifts.
- I got two expected values wrong at first ($0.10/h × 10 h is 100 cents, not 1; $36/h × 2,400 h is 8,640,000
  cents). Check expected values against the Fraction reference, not mental math.
- Reviewing the AI's fix: accept `Decimal` or exact integer math (`(rate_cents * seconds * 2 + 3600) // 7200`);
  reject float math with `round()` (banker's rounding and binary error: `round(2.5)` is 2).
- Part 2: update the total when writing, not when reading; the dashboard reads far more often than drivers deliver.
- Keep the total in integer cents. A float `total += 0.10` loop gives 99.9999999999986 after 1,000 adds. Note:
  Python 3.12+ `sum()` uses compensated summation, so `sum([0.1] * 1000)` hides the drift; `+=` shows it.
- Still keep the delivery list: Part 3 pays by cutoff time and Part 4 needs start and end times.
- Reviewing the AI's code: reject `get_total_cost` that loops over deliveries; reject a float dollars total;
  check it calls the Part 1 function rather than re-implementing the formula.
- Part 3: "efficient repeated calls" means don't touch paid deliveries again. Pop them off a heap (or advance a
  pointer if records were guaranteed in end-time order); a scan with a `paid` check is correct but O(N) per call.
- Put a sequence number in the heap tuple: `(end_time, record)` compares records on ties and raises `TypeError`
  for dataclasses without ordering.
- Keep `get_total_cost` and the unpaid total separate; paying never changes the total cost (E30).
- Decide and state the late-record case (E31): a delivery that ended before a past cutoff isn't paid until the
  next call. Retroactively paying it would need the last cutoff stored.
- Reviewing the AI's code: reject sorting the list on every call; reject a pointer over the list unless records
  are sorted by end time (out-of-order records get skipped, E28).
- Part 4: count drivers, not deliveries; merge each driver's intervals first (E35, E39).
- Half-open everywhere: `[start, end)` for deliveries and `[now - 24h, now)` for the window. Sort ends before
  starts at equal times (E37); a delivery ending exactly at `now - 24h` is out (E40).
- Clip to the window before sweeping; a delivery crossing the window start still counts, but only its inside part.
- Don't scan all deliveries per query: binary search an end-sorted list, using the 3-hour limit for the upper
  bound (0.0006 s vs 0.0039 s just to filter 200,000).
- Reviewing the AI's code: reject counting deliveries with a set of driver ids only at event times without
  merging (a driver's second delivery ending removes them while the first is still running); reject closed
  intervals; check it ignores the peak before the window (E41).
- Run: `./run.sh` (solution, all parts) or `./run.sh original 1` to see the original failures.
