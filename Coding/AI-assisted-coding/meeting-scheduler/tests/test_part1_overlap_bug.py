from __future__ import annotations

import unittest

from booking_utils import overlaps


class TestPart1OverlapBug(unittest.TestCase):
    def test_touching_intervals_do_not_overlap(self):
        self.assertFalse(overlaps(0, 30, 30, 60))

    def test_nested_intervals_overlap(self):
        self.assertTrue(overlaps(10, 40, 20, 30))

    def test_partial_overlap_is_detected(self):
        self.assertTrue(overlaps(0, 30, 20, 50))

    # NEW: touching must be symmetric; the later meeting may be passed first.
    def test_touching_in_either_argument_order_do_not_overlap(self):
        self.assertFalse(overlaps(30, 60, 0, 30))

    # NEW: one shared minute at either edge is still an overlap (off-by-one guard).
    def test_one_minute_overlap_at_either_edge(self):
        self.assertTrue(overlaps(0, 31, 30, 60))
        self.assertTrue(overlaps(30, 60, 0, 31))

    # NEW: identical intervals and disjoint intervals with a gap.
    def test_identical_overlap_and_gapped_do_not(self):
        self.assertTrue(overlaps(10, 20, 10, 20))
        self.assertFalse(overlaps(0, 10, 15, 25))


if __name__ == "__main__":
    unittest.main()
