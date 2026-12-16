from __future__ import annotations

import threading
import time
import unittest

from scheduler import Booking, ThreadSafeMeetingScheduler


class TestPart4ThreadSafeReservation(unittest.TestCase):
    def test_reserves_distinct_slots_under_concurrency(self):
        scheduler = ThreadSafeMeetingScheduler()
        scheduler._reservation_hook = lambda: time.sleep(0.01)

        results: list[int] = []
        exceptions: list[BaseException] = []

        def worker() -> None:
            try:
                results.append(scheduler.reserve_earliest_slot(0, 30))
            except BaseException as exc:  # pragma: no cover
                exceptions.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(exceptions, [])
        self.assertEqual(sorted(results), [0, 30, 60, 90])
        self.assertEqual(
            scheduler.bookings,
            [Booking(0, 30), Booking(30, 60),
             Booking(60, 90), Booking(90, 120)],
        )

    # NEW: a single reservation fills the first gap that fits around existing bookings.
    def test_reserve_uses_gap_and_returns_start(self):
        scheduler = ThreadSafeMeetingScheduler([Booking(0, 30), Booking(50, 80)])
        self.assertEqual(scheduler.reserve_earliest_slot(0, 20), 30)
        self.assertEqual(scheduler.reserve_earliest_slot(0, 20), 80)
        self.assertEqual(
            scheduler.bookings,
            [Booking(0, 30), Booking(30, 50), Booking(50, 80), Booking(80, 100)])

    # NEW: many threads, mixed durations, plus direct add_booking callers;
    # the result must be sorted, overlap-free and match every returned start.
    def test_many_threads_mixed_callers_never_overlap(self):
        scheduler = ThreadSafeMeetingScheduler([Booking(100, 130)])
        scheduler._reservation_hook = lambda: time.sleep(0.001)
        reserved: list[tuple[int, int]] = []
        errors: list[BaseException] = []
        lock = threading.Lock()

        def reserver(duration: int) -> None:
            try:
                start = scheduler.reserve_earliest_slot(0, duration)
                with lock:
                    reserved.append((start, start + duration))
            except BaseException as exc:  # pragma: no cover
                errors.append(exc)

        def direct_adder(start: int) -> None:
            try:
                scheduler.add_booking(start, start + 5)
            except ValueError:
                pass  # losing a race to a reservation is allowed

        threads = [threading.Thread(target=reserver, args=(5 + i % 4 * 5,)) for i in range(40)]
        threads += [threading.Thread(target=direct_adder, args=(i * 50,)) for i in range(10)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(errors, [])
        self.assertEqual(len(reserved), 40)
        bookings = scheduler.bookings
        self.assertEqual(bookings, sorted(bookings, key=lambda b: b.start))
        for prev, nxt in zip(bookings, bookings[1:]):
            self.assertLessEqual(prev.end, nxt.start)
        self.assertTrue(set(reserved) <= {(b.start, b.end) for b in bookings})

    # NEW: a failed reservation (bad duration) releases the lock for the next caller.
    def test_failed_reservation_releases_lock(self):
        scheduler = ThreadSafeMeetingScheduler()
        with self.assertRaises(ValueError):
            scheduler.reserve_earliest_slot(0, 0)
        self.assertEqual(scheduler.reserve_earliest_slot(0, 10), 0)


if __name__ == "__main__":
    unittest.main()
