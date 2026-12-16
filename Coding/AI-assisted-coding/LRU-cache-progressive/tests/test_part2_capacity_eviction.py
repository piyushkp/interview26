from __future__ import annotations

import random  # NEW: randomized cross-check
import time  # NEW: scale test
import unittest

from lru_cache import LruCache


class TestPart2CapacityEviction(unittest.TestCase):
    def test_evicts_least_recently_used_key(self):
        cache = LruCache[str, int](capacity=2)
        cache.put("a", 1)
        cache.put("b", 2)
        cache.get("a")
        cache.put("c", 3)

        self.assertIsNone(cache.get("b"))
        self.assertEqual(cache.get("a"), 1)
        self.assertEqual(cache.get("c"), 3)

    def test_updating_existing_key_does_not_evict_other_entries(self):
        cache = LruCache[str, int](capacity=2)
        cache.put("a", 1)
        cache.put("b", 2)
        cache.put("a", 10)

        self.assertEqual(cache.get("a"), 10)
        self.assertEqual(cache.get("b"), 2)
        self.assertEqual(cache.keys_mru_to_lru(), ["b", "a"])

    # NEW: capacity 1 keeps only the newest key.
    def test_capacity_one_keeps_only_newest(self):
        cache = LruCache[str, int](capacity=1)
        cache.put("a", 1)
        cache.put("b", 2)
        self.assertEqual(cache.keys_mru_to_lru(), ["b"])
        self.assertIsNone(cache.get("a"))

    # NEW: one put over capacity evicts exactly one key, the LRU one, and a
    # miss in between doesn't change who is evicted.
    def test_evicts_exactly_one_lru_key(self):
        cache = LruCache[str, int](capacity=3)
        for i, key in enumerate("abc"):
            cache.put(key, i)
        cache.get("a")
        cache.get("missing")
        cache.put("d", 4)
        self.assertEqual(cache.keys_mru_to_lru(), ["d", "a", "c"])
        self.assertEqual(cache.peek_lru_key(), "c")

    # NEW: updating the LRU key at capacity saves it; the next insert evicts the other.
    def test_update_rescues_lru_key(self):
        cache = LruCache[str, int](capacity=2)
        cache.put("a", 1)
        cache.put("b", 2)
        cache.put("a", 3)
        cache.put("c", 4)
        self.assertEqual(cache.keys_mru_to_lru(), ["c", "a"])
        self.assertEqual(cache.get("a"), 3)

    # NEW: randomized cross-check against a plain list-based reference model.
    def test_matches_reference_model(self):
        rng = random.Random(5)
        for _ in range(200):
            capacity = rng.randint(1, 5)
            cache = LruCache[int, int](capacity=capacity)
            order: list[int] = []  # oldest first
            values: dict[int, int] = {}
            for step in range(60):
                key = rng.randint(0, 7)
                if rng.random() < 0.5:
                    expected = values.get(key)
                    if key in values:
                        order.remove(key)
                        order.append(key)
                    self.assertEqual(cache.get(key), expected)
                else:
                    values[key] = step
                    if key in order:
                        order.remove(key)
                    order.append(key)
                    if len(order) > capacity:
                        del values[order.pop(0)]
                    cache.put(key, step)
                self.assertEqual(cache.keys_mru_to_lru(), order[::-1])

    # NEW: scale check, 1M mixed operations on a 100k-entry cache.
    def test_scale_one_million_operations(self):
        cache = LruCache[int, int](capacity=100_000)
        t0 = time.perf_counter()
        for i in range(500_000):
            cache.put(i % 150_000, i)
            cache.get((i * 7) % 150_000)
        self.assertLess(time.perf_counter() - t0, 5.0)
        self.assertEqual(len(cache.keys_mru_to_lru()), 100_000)


if __name__ == "__main__":
    unittest.main()
