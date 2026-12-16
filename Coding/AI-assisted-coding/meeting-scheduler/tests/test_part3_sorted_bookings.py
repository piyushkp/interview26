from __future__ import annotations

import random  # NEW: randomized cross-check
import time  # NEW: scale test
import unittest

from scheduler import Booking, MeetingScheduler


class TestPart3SortedBookings(unittest.TestCase):
    def test_inserts_and_keeps_bookings_sorted(self):
        scheduler = MeetingScheduler([Booking(30, 60), Booking(90, 120)])
        scheduler.add_booking(60, 75)
        scheduler.add_booking(0, 20)
        self.assertEqual(scheduler.bookings, [Booking(0, 20), Booking(
            30, 60), Booking(60, 75), Booking(90, 120)])

    def test_rejects_overlapping_booking(self):
        scheduler = MeetingScheduler([Booking(30, 60)])
        with self.assertRaises(ValueError):
            scheduler.add_booking(50, 80)

    def test_rejects_invalid_interval(self):
        scheduler = MeetingScheduler()
        with self.assertRaises(ValueError):
            scheduler.add_booking(25, 25)

    # NEW: reversed intervals are invalid too.
    def test_rejects_reversed_interval(self):
        with self.assertRaises(ValueError):
            MeetingScheduler().add_booking(40, 10)

    # NEW: back-to-back on both sides fills a gap exactly.
    def test_fills_gap_touching_both_neighbours(self):
        scheduler = MeetingScheduler([Booking(0, 30), Booking(60, 90)])
        scheduler.add_booking(30, 60)
        self.assertEqual(scheduler.bookings, [Booking(0, 30), Booking(30, 60), Booking(60, 90)])

    # NEW: overlap with the previous neighbour, the next one, a same-start
    # booking, or one that swallows a neighbour is rejected and changes nothing.
    def test_rejected_booking_leaves_list_unchanged(self):
        original = [Booking(30, 60), Booking(90, 120)]
        scheduler = MeetingScheduler(original)
        for start, end in [(59, 70), (80, 91), (30, 35), (20, 130), (95, 100)]:
            with self.assertRaises(ValueError, msg=(start, end)):
                scheduler.add_booking(start, end)
        self.assertEqual(scheduler.bookings, original)

    # NEW: randomized cross-check against a linear scan of every booking.
    def test_matches_linear_reference(self):
        rng = random.Random(11)
        for _ in range(300):
            scheduler, reference = MeetingScheduler(), []
            for _ in range(30):
                start = rng.randint(0, 200)
                end = start + rng.randint(-2, 25)
                ok = end > start and not any(start < b.end and b.start < end for b in reference)
                if ok:
                    reference = sorted(reference + [Booking(start, end)], key=lambda b: b.start)
                    scheduler.add_booking(start, end)
                else:
                    with self.assertRaises(ValueError):
                        scheduler.add_booking(start, end)
                self.assertEqual(scheduler.bookings, reference)

    # NEW: scale check, 100k inserts in random order.
    def test_scale_100k_inserts(self):
        starts = list(range(0, 1_000_000, 10))
        random.Random(3).shuffle(starts)
        scheduler = MeetingScheduler()
        t0 = time.perf_counter()
        for start in starts:
            scheduler.add_booking(start, start + 10)
        self.assertLess(time.perf_counter() - t0, 3.0)
        self.assertEqual([b.start for b in scheduler.bookings], sorted(starts))


if __name__ == "__main__":
    unittest.main()
