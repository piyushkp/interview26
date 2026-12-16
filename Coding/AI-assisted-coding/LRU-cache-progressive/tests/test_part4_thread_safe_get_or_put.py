from __future__ import annotations

import random  # NEW: stress test
import threading
import time
import unittest

from lru_cache import ThreadSafeLruCache


class TestPart4ThreadSafeGetOrPut(unittest.TestCase):
    def test_factory_runs_once_for_concurrent_miss(self):
        cache = ThreadSafeLruCache[str, str](capacity=2)
        calls = {"count": 0}
        results: list[str] = []

        def factory() -> str:
            calls["count"] += 1
            time.sleep(0.01)
            return "value"

        def worker() -> None:
            results.append(cache.get_or_put("token", factory))

        threads = [threading.Thread(target=worker) for _ in range(5)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(calls["count"], 1)
        self.assertEqual(results, ["value"] * 5)
        self.assertEqual(cache.keys_mru_to_lru(), ["token"])

    # NEW: a hit returns the cached value, refreshes recency, and skips factory.
    def test_hit_refreshes_recency_without_factory(self):
        cache = ThreadSafeLruCache[str, int](capacity=2)
        cache.put("a", 1)
        cache.put("b", 2)

        def factory() -> int:
            raise AssertionError("factory must not run on a hit")

        self.assertEqual(cache.get_or_put("a", factory), 1)
        self.assertEqual(cache.keys_mru_to_lru(), ["a", "b"])

    # NEW: a slow factory on one key doesn't block other keys or plain hits.
    def test_different_keys_do_not_block_each_other(self):
        cache = ThreadSafeLruCache[str, str](capacity=10)
        cache.put("hot", "cached")
        release = threading.Event()
        started = threading.Event()

        def slow_factory() -> str:
            started.set()
            release.wait(2)
            return "slow"

        slow = threading.Thread(target=lambda: cache.get_or_put("slow", slow_factory))
        slow.start()
        self.assertTrue(started.wait(2))
        t0 = time.perf_counter()
        self.assertEqual(cache.get_or_put("fast", lambda: "fast"), "fast")
        self.assertEqual(cache.get("hot"), "cached")
        self.assertLess(time.perf_counter() - t0, 0.5)
        release.set()
        slow.join()
        self.assertEqual(cache.get("slow"), "slow")

    # NEW: a failing factory raises in every concurrent caller, caches nothing,
    # and the next call retries with a fresh factory.
    def test_factory_error_propagates_and_is_not_cached(self):
        cache = ThreadSafeLruCache[str, str](capacity=2)
        errors: list[BaseException] = []

        def failing() -> str:
            time.sleep(0.01)
            raise RuntimeError("backend down")

        def worker() -> None:
            try:
                cache.get_or_put("k", failing)
            except RuntimeError as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(len(errors), 4)
        self.assertEqual(cache.keys_mru_to_lru(), [])
        self.assertEqual(cache.get_or_put("k", lambda: "ok"), "ok")

    # NEW: a stored miss obeys capacity, evicting the LRU key.
    def test_get_or_put_evicts_lru_at_capacity(self):
        cache = ThreadSafeLruCache[str, int](capacity=2)
        cache.put("a", 1)
        cache.put("b", 2)
        self.assertEqual(cache.get_or_put("c", lambda: 3), 3)
        self.assertEqual(cache.keys_mru_to_lru(), ["c", "b"])

    # NEW: stress: many threads mix get_or_put, put, get and resize. No errors,
    # values stay consistent, size stays within capacity, no in-flight entry leaks.
    def test_mixed_concurrent_operations_stay_consistent(self):
        cache = ThreadSafeLruCache[int, int](capacity=50)
        errors: list[BaseException] = []

        def worker(seed: int) -> None:
            rng = random.Random(seed)
            try:
                for _ in range(2_000):
                    key = rng.randint(0, 80)
                    op = rng.random()
                    if op < 0.6:
                        self.assertEqual(cache.get_or_put(key, lambda: key * 10) % 10, 0)
                    elif op < 0.8:
                        cache.put(key, key * 10)
                    elif op < 0.98:
                        cache.get(key)
                    else:
                        cache.resize(rng.randint(20, 60))
                    self.assertLessEqual(len(cache.keys_mru_to_lru()), 60)
            except BaseException as exc:  # pragma: no cover
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(errors, [])
        self.assertLessEqual(len(cache.keys_mru_to_lru()), cache.capacity)
        self.assertEqual(cache._inflight, {})


if __name__ == "__main__":
    unittest.main()
