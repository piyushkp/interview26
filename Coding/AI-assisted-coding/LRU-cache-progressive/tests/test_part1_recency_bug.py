from __future__ import annotations

import unittest

from lru_cache import LruCache


class TestPart1RecencyBug(unittest.TestCase):
    def test_get_refreshes_recently_used_key(self):
        cache = LruCache[str, int](capacity=3)
        cache.put("a", 1)
        cache.put("b", 2)
        cache.put("c", 3)

        self.assertEqual(cache.get("a"), 1)
        self.assertEqual(cache.keys_mru_to_lru(), ["a", "c", "b"])

    # NEW: the least recently used key moves off the LRU end after a read.
    def test_get_moves_key_off_lru_end(self):
        cache = LruCache[str, int](capacity=3)
        cache.put("a", 1)
        cache.put("b", 2)
        self.assertEqual(cache.peek_lru_key(), "a")
        cache.get("a")
        self.assertEqual(cache.peek_lru_key(), "b")

    # NEW: a miss returns the default and leaves the order alone (no phantom key).
    def test_miss_does_not_change_order(self):
        cache = LruCache[str, int](capacity=3)
        cache.put("a", 1)
        cache.put("b", 2)
        self.assertEqual(cache.get("zzz", -1), -1)
        self.assertEqual(cache.keys_mru_to_lru(), ["b", "a"])

    # NEW: stored falsy values (None, 0) are hits, refresh recency, and aren't
    # replaced by the default.
    def test_falsy_values_are_hits(self):
        cache = LruCache[str, object](capacity=3)
        cache.put("none", None)
        cache.put("zero", 0)
        cache.put("x", 1)
        self.assertIsNone(cache.get("none", "default"))
        self.assertEqual(cache.get("zero", "default"), 0)
        self.assertEqual(cache.keys_mru_to_lru(), ["zero", "none", "x"])

    # NEW: repeated reads keep exactly one entry per key.
    def test_repeated_gets_do_not_duplicate_keys(self):
        cache = LruCache[str, int](capacity=3)
        cache.put("a", 1)
        for _ in range(3):
            cache.get("a")
        self.assertEqual(cache.keys_mru_to_lru(), ["a"])


if __name__ == "__main__":
    unittest.main()
