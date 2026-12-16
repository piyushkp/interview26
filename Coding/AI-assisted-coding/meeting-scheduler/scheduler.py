from __future__ import annotations

import threading
from dataclasses import dataclass

from booking_utils import overlaps


@dataclass(frozen=True)
class Booking:
    start: int
    end: int


class MeetingScheduler:
    def __init__(self, bookings: list[Booking] | None = None) -> None:
        self.bookings: list[Booking] = sorted(
            bookings or [], key=lambda booking: booking.start)

    # CHANGED (original scheduler.py lines 21-22): implemented the stub.
    # Old code:
    # raise NotImplementedError(
    #     "earliest_available_start() not implemented yet.")
    # AI prompt: "In scheduler.py, implement `earliest_available_start(self, earliest_start: int, duration: int) -> int`. Use a greedy sweep over self.bookings, sorted by start, with one candidate start. Apply: 1. Push the candidate to a booking's end when `overlaps` reports a clash. 2. Stop once a booking starts at or after candidate + duration. O(n). Return the candidate; raise ValueError if duration <= 0; keep every public signature unchanged."
    # Greedy sweep over bookings sorted by start. Time O(n), Space O(1).
    # n = number of bookings.
    def earliest_available_start(self, earliest_start: int, duration: int) -> int:
        if duration <= 0:
            raise ValueError("duration must be positive")
        candidate = earliest_start
        for booking in self.bookings:  # O(n), sorted by start
            if booking.start >= candidate + duration:
                break  # later bookings start even later, so the slot is free
            if overlaps(candidate, candidate + duration, booking.start, booking.end):
                candidate = booking.end  # earliest start that clears this booking
        return candidate

    # CHANGED (original scheduler.py line 25): implemented the stub.
    # Old code:
    # raise NotImplementedError("add_booking() not implemented yet.")
    # AI prompt: "In scheduler.py, implement `add_booking(self, start: int, end: int) -> None`. Use a hand-written binary search (lo/hi, no bisect key=) on self.bookings by start to find the first index whose start >= start. Apply: 1. Check only the neighbours at index-1 and index with `overlaps`. 2. Insert with list.insert, O(log n) search + O(n) shift. Raise ValueError if end <= start or on any overlap, leaving the list unchanged; allow back-to-back; keep every public signature unchanged."
    # Binary search for the slot, then a neighbour-only overlap check.
    # Time O(log n) search + O(n) list shift, Space O(1). n = number of bookings.
    # Relies on the invariant that existing bookings don't overlap each other.
    def add_booking(self, start: int, end: int) -> None:
        if end <= start:
            raise ValueError(f"invalid interval [{start}, {end})")
        # Lower-bound binary search, O(log n). Written by hand because
        # bisect's key= argument needs Python 3.10+.
        lo, hi = 0, len(self.bookings)
        while lo < hi:
            mid = (lo + hi) // 2
            if self.bookings[mid].start < start:
                lo = mid + 1
            else:
                hi = mid
        index = lo  # first booking starting at or after `start`
        for neighbour in self.bookings[max(index - 1, 0):index + 1]:  # at most 2
            if overlaps(start, end, neighbour.start, neighbour.end):
                raise ValueError(
                    f"[{start}, {end}) overlaps [{neighbour.start}, {neighbour.end})")
        self.bookings.insert(index, Booking(start, end))  # O(n) shift


class ThreadSafeMeetingScheduler(MeetingScheduler):
    def __init__(self, bookings: list[Booking] | None = None) -> None:
        super().__init__(bookings)
        self._lock = threading.Lock()
        self._reservation_hook = lambda: None

    # CHANGED (original scheduler.py lines 35-36): implemented the stub.
    # Old code:
    # raise NotImplementedError(
    #     "reserve_earliest_slot() not implemented yet.")
    # AI prompt: "In scheduler.py, implement `ThreadSafeMeetingScheduler.reserve_earliest_slot(self, earliest_start: int, duration: int) -> int`. Use one mutex (self._lock, a non-reentrant threading.Lock) held across the whole check-then-act. Apply: 1. Find the start with MeetingScheduler.earliest_available_start. 2. Call self._reservation_hook(). 3. Insert with MeetingScheduler.add_booking. O(n). Return the start; keep every public signature unchanged."
    # Check-then-act under one lock, so find + insert is atomic.
    # Time O(n) per call (O(n) find + O(n) insert), Space O(1); callers run one at a time.
    def reserve_earliest_slot(self, earliest_start: int, duration: int) -> int:
        with self._lock:
            # Call the base methods directly: self._lock is not reentrant, and the
            # locked overrides below would deadlock trying to take it again.
            start = MeetingScheduler.earliest_available_start(
                self, earliest_start, duration)
            self._reservation_hook()  # tests sleep here to widen the race window
            MeetingScheduler.add_booking(self, start, start + duration)
            return start

    # NEW: the inherited methods read and write the same list, so they take the
    # lock too; otherwise a direct add_booking could slip between find and insert.
    def earliest_available_start(self, earliest_start: int, duration: int) -> int:
        with self._lock:
            return super().earliest_available_start(earliest_start, duration)

    # NEW: see above.
    def add_booking(self, start: int, end: int) -> None:
        with self._lock:
            super().add_booking(start, end)
