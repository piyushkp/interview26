from __future__ import annotations

import bisect  # CHANGED (Part 4)
import heapq  # CHANGED (Part 3)

from delivery_models import DeliveryRecord, calculate_delivery_cost_cents, cents_to_usd  # CHANGED (Part 2)

# AI prompt (Part 2):
#   In delivery_dashboard.py, implement add_driver, record_delivery and `get_total_cost(self) -> float` on
#   DeliveryCostSystem. Store each driver's rate; on record_delivery compute calculate_delivery_cost_cents,
#   append a DeliveryRecord, and add the cents to a running integer total. get_total_cost returns
#   cents_to_usd(total) in O(1); never re-sum or keep money as float. Inputs are valid per the spec.

# AI prompt (Part 3):
#   In delivery_dashboard.py, implement `pay_up_to(self, pay_time: int) -> None` and
#   `get_total_cost_unpaid(self) -> float`. Keep a min-heap of unpaid deliveries keyed by (end_time, sequence)
#   and a running unpaid-cents total. record_delivery pushes and adds; pay_up_to pops while the top's
#   end_time <= pay_time, sets paid=True, and subtracts its cents. Each delivery is popped once, so it's
#   paid once; get_total_cost_unpaid is O(1). Records may arrive out of end_time order.

# AI prompt (Part 4):
#   In delivery_dashboard.py, implement `max_simultaneous_drivers_in_past_24_hours(self, now: int) -> int`.
#   A delivery is active on [start, end); the window is [now - 86400, now). Keep deliveries in a list sorted by
#   end_time (bisect.insort). Deliveries last <= 3 h, so bisect for now - 86400 < end < now + 3 h, clip each to
#   the window, merge each driver's intervals so a driver counts once, then sweep +1/-1 events with ends
#   before starts at equal times. Add max_simultaneous_drivers_brute_force as a reference.

SECONDS_PER_DAY = 24 * 3600
MAX_DELIVERY_SECONDS = 3 * 3600   # NEW (Part 4): from the spec; bounds which deliveries can reach the window


class DeliveryCostSystem:
    def __init__(self) -> None:
        self._driver_rates: dict[int, float] = {}
        self._deliveries: list[DeliveryRecord] = []   # NEW (Part 2): kept for payments and peak queries
        self._total_cents = 0                         # NEW (Part 2): running total, so reads are O(1)
        self._unpaid_cents = 0                        # NEW (Part 3): running unpaid total
        self._unpaid_by_end: list[tuple[int, int, DeliveryRecord]] = []  # NEW (Part 3): min-heap on end_time
        self._by_end: list[tuple[int, int, int, int]] = []  # NEW (Part 4): (end, seq, start, driver), sorted

    def add_driver(self, driver_id: int, usd_hourly_rate: float) -> None:
        # FILLED IN (Part 2): ids are unique per the spec.
        self._driver_rates[driver_id] = usd_hourly_rate

    def record_delivery(self, driver_id: int, start_time: int, end_time: int) -> None:
        # FILLED IN (Part 2): price once at record time; add to the running total.
        payout_cents = calculate_delivery_cost_cents(
            self._driver_rates[driver_id],
            start_time,
            end_time,
        )
        record = DeliveryRecord(driver_id, start_time, end_time, payout_cents)
        self._deliveries.append(record)
        self._total_cents += payout_cents
        # CHANGED (Part 3): every new delivery starts unpaid. The sequence number breaks end_time ties, so the
        # heap never compares two DeliveryRecord objects.
        heapq.heappush(self._unpaid_by_end, (end_time, len(self._deliveries), record))
        self._unpaid_cents += payout_cents
        # CHANGED (Part 4): deliveries arrive roughly in end order, so this usually inserts at the end.
        bisect.insort(self._by_end, (end_time, len(self._deliveries), start_time, driver_id))

    def get_total_cost(self) -> float:
        # FILLED IN (Part 2): O(1); the dashboard calls this often.
        return cents_to_usd(self._total_cents)

    def pay_up_to(self, pay_time: int) -> None:
        # FILLED IN (Part 3): pop only what's due. Paid deliveries leave the heap, so they can't be paid again,
        # and a call with nothing due is O(1).
        heap = self._unpaid_by_end
        while heap and heap[0][0] <= pay_time:
            _, _, record = heapq.heappop(heap)
            record.paid = True
            self._unpaid_cents -= record.payout_cents

    def get_total_cost_unpaid(self) -> float:
        # FILLED IN (Part 3): O(1), like get_total_cost.
        return cents_to_usd(self._unpaid_cents)

    def _intervals_in_window(self, now: int) -> dict[int, list[tuple[int, int]]]:
        # NEW (Part 4): each driver's deliveries clipped to [now - 24h, now); empty pieces dropped.
        window_start = now - SECONDS_PER_DAY
        low = bisect.bisect_right(self._by_end, (window_start, float("inf")))      # end > window_start
        high = bisect.bisect_left(self._by_end, (now + MAX_DELIVERY_SECONDS,))     # end < now + 3 h
        by_driver: dict[int, list[tuple[int, int]]] = {}
        for end, _, start, driver in self._by_end[low:high]:
            start, end = max(start, window_start), min(end, now)
            if start < end:
                by_driver.setdefault(driver, []).append((start, end))
        return by_driver

    def max_simultaneous_drivers_in_past_24_hours(self, now: int) -> int:
        # FILLED IN (Part 4): merge per driver (a driver counts once), then sweep the merged intervals.
        events: list[tuple[int, int]] = []
        for intervals in self._intervals_in_window(now).values():
            intervals.sort()
            merged_start, merged_end = intervals[0]
            for start, end in intervals[1:]:
                if start <= merged_end:                 # touching or overlapping: same busy stretch
                    merged_end = max(merged_end, end)
                else:
                    events += [(merged_start, 1), (merged_end, -1)]
                    merged_start, merged_end = start, end
            events += [(merged_start, 1), (merged_end, -1)]
        events.sort()                                   # at equal times -1 sorts first: [start, end) is half-open
        active = peak = 0
        for _, change in events:
            active += change
            peak = max(peak, active)
        return peak

    def max_simultaneous_drivers_brute_force(self, now: int) -> int:
        # NEW (Part 4): reference. The count only changes at a start, so check every start in the window and
        # count distinct drivers active there. O(K^2) for K deliveries in the window.
        window_start = now - SECONDS_PER_DAY
        pieces = [(max(d.start_time, window_start), min(d.end_time, now), d.driver_id) for d in self._deliveries]
        pieces = [(s, e, driver) for s, e, driver in pieces if s < e]
        return max((len({driver for s, e, driver in pieces if s <= t < e}) for t, _, _ in pieces), default=0)
