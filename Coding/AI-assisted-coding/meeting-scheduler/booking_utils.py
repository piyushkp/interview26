from __future__ import annotations


# Half-open interval test: [a_start, a_end) and [b_start, b_end) share a minute
# only if each starts before the other ends. Time O(1), Space O(1).
def overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    # BUG FIX 1 (original booking_utils.py line 5): intervals are half-open, so a
    # meeting ending at 30 and one starting at 30 only touch; `<=` called that an overlap.
    # Old code:
    # return a_start <= b_end and b_start <= a_end
    return a_start < b_end and b_start < a_end
