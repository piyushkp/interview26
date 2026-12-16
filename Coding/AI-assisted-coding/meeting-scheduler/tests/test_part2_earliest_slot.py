from __future__ import annotations

import random  # NEW: randomized cross-check
import time  # NEW: scale test
import unittest

from scheduler import Booking, MeetingScheduler


class TestPart2EarliestSlot(unittest.TestCase):
    def test_finds_gap_between_existing_meetings(self):
        scheduler = MeetingScheduler(
            [
                Booking(30, 60),
                Booking(90, 120),
            ]
        )
        self.assertEqual(scheduler.earliest_available_start(0, 20), 0)
        self.assertEqual(scheduler.earliest_available_start(35, 20), 60)

    def test_skips_over_blocked_window(self):
        scheduler = MeetingScheduler(
            [
                Booking(0, 45),
                Booking(45, 90),
                Booking(100, 140),
            ]
        )
        self.assertEqual(scheduler.earliest_available_start(10, 15), 140)

    def test_returns_earliest_start_after_last_booking(self):
        scheduler = MeetingScheduler([Booking(0, 15), Booking(20, 40)])
        self.assertEqual(scheduler.earliest_available_start(25, 30), 40)

    # NEW: no bookings means the requested start is free.
    def test_empty_schedule_returns_earliest_start(self):
        self.assertEqual(MeetingScheduler().earliest_available_start(17, 45), 17)

    # NEW: a gap exactly as long as the meeting fits; one minute shorter does not.
    def test_exact_fit_gap_and_one_minute_too_short(self):
        scheduler = MeetingScheduler([Booking(0, 30), Booking(60, 90)])
        self.assertEqual(scheduler.earliest_available_start(0, 30), 30)
        self.assertEqual(scheduler.earliest_available_start(0, 31), 90)

    # NEW: overlapping bookings in the input (one inside another) are all cleared.
    def test_nested_existing_bookings(self):
        scheduler = MeetingScheduler([Booking(0, 100), Booking(10, 20), Booking(100, 110)])
        self.assertEqual(scheduler.earliest_available_start(5, 10), 110)

    # NEW: a query never changes the bookings, and non-positive durations are rejected.
    def test_query_is_read_only_and_rejects_bad_duration(self):
        bookings = [Booking(30, 60)]
        scheduler = MeetingScheduler(bookings)
        scheduler.earliest_available_start(40, 10)
        self.assertEqual(scheduler.bookings, [Booking(30, 60)])
        for bad in (0, -5):
            with self.assertRaises(ValueError):
                scheduler.earliest_available_start(0, bad)

    # NEW: randomized cross-check against trying every start minute one by one.
    def test_matches_minute_by_minute_reference(self):
        rng = random.Random(7)
        for _ in range(500):
            bookings = []
            for _ in range(rng.randint(0, 6)):
                start = rng.randint(0, 100)
                bookings.append(Booking(start, start + rng.randint(1, 30)))
            earliest, duration = rng.randint(0, 120), rng.randint(1, 40)
            expected = earliest
            while any(expected < b.end and b.start < expected + duration for b in bookings):
                expected += 1
            got = MeetingScheduler(bookings).earliest_available_start(earliest, duration)
            self.assertEqual(got, expected, (bookings, earliest, duration))

    # NEW: scale check, 100k back-to-back bookings scanned in one pass.
    def test_scale_100k_bookings(self):
        scheduler = MeetingScheduler([Booking(i * 10, i * 10 + 10) for i in range(100_000)])
        t0 = time.perf_counter()
        self.assertEqual(scheduler.earliest_available_start(0, 5), 1_000_000)
        self.assertLess(time.perf_counter() - t0, 1.0)


if __name__ == "__main__":
    unittest.main()
