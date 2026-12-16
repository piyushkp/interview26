from __future__ import annotations

import time  # NEW: scale test
import unittest

from lru_cache import LruCache


class TestPart3Resize(unittest.TestCase):
    def test_shrinking_cache_keeps_most_recent_entries(self):
        cache = LruCache[str, int](capacity=4)
        cache.put("a", 1)
        cache.put("b", 2)
        cache.put("c", 3)
        cache.put("d", 4)
        cache.get("b")
        cache.get("d")

        cache.resize(2)

        self.assertEqual(cache.keys_mru_to_lru(), ["d", "b"])
        self.assertIsNone(cache.get("a"))
        self.assertIsNone(cache.get("c"))

    def test_rejects_invalid_capacity(self):
        cache = LruCache[str, int](capacity=2)
        with self.assertRaises(ValueError):
            cache.resize(0)

    # NEW: a rejected resize (0 or negative) changes neither capacity nor entries.
    def test_rejected_resize_changes_nothing(self):
        cache = LruCache[str, int](capacity=2)
        cache.put("a", 1)
        cache.put("b", 2)
        for bad in (0, -3):
            with self.assertRaises(ValueError):
                cache.resize(bad)
        self.assertEqual(cache.capacity, 2)
        self.assertEqual(cache.keys_mru_to_lru(), ["b", "a"])

    # NEW: growing evicts nothing, and later puts use the larger capacity.
    def test_growing_keeps_entries_and_allows_more(self):
        cache = LruCache[str, int](capacity=2)
        cache.put("a", 1)
        cache.put("b", 2)
        cache.resize(3)
        cache.put("c", 3)
        self.assertEqual(cache.keys_mru_to_lru(), ["c", "b", "a"])
        cache.put("d", 4)
        self.assertEqual(cache.keys_mru_to_lru(), ["d", "c", "b"])

    # NEW: resizing to the current size is a no-op.
    def test_resize_to_same_size_is_noop(self):
        cache = LruCache[str, int](capacity=2)
        cache.put("a", 1)
        cache.put("b", 2)
        cache.resize(2)
        self.assertEqual(cache.keys_mru_to_lru(), ["b", "a"])

    # NEW: shrink to 1 keeps only the MRU key; later puts obey the new capacity.
    def test_shrink_to_one_then_put(self):
        cache = LruCache[str, int](capacity=4)
        for i, key in enumerate("abcd"):
            cache.put(key, i)
        cache.get("b")
        cache.resize(1)
        self.assertEqual(cache.keys_mru_to_lru(), ["b"])
        cache.put("e", 5)
        self.assertEqual(cache.keys_mru_to_lru(), ["e"])

    # NEW: scale check, shrinking 200k entries to 1k.
    def test_scale_shrink_200k_to_1k(self):
        cache = LruCache[int, int](capacity=200_000)
        for i in range(200_000):
            cache.put(i, i)
        t0 = time.perf_counter()
        cache.resize(1_000)
        self.assertLess(time.perf_counter() - t0, 1.0)
        self.assertEqual(cache.keys_mru_to_lru(), list(range(199_999, 198_999, -1)))


if __name__ == "__main__":
    unittest.main()
