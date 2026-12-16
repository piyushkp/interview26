from __future__ import annotations

import threading
from collections import OrderedDict  # NEW: O(1) recency moves and LRU eviction
from concurrent.futures import Future  # NEW: hand one factory result to waiters
from typing import Callable, Generic, TypeVar

K = TypeVar("K")
V = TypeVar("V")
# n = number of keys in the cache (used in the complexity comments below).


class LruCache(Generic[K, V]):
    def __init__(self, capacity: int) -> None:
        if capacity < 1:
            raise ValueError("capacity must be positive")
        self.capacity = capacity
        # CHANGED (original lru_cache.py lines 15-16): one OrderedDict holds the
        # values in recency order (oldest first), replacing a dict plus a list
        # whose remove() made every touch O(n).
        # Old code:
        # self._values: dict[K, V] = {}
        # self._order: list[K] = []
        self._values: OrderedDict[K, V] = OrderedDict()

    # CHANGED (original lru_cache.py lines 19-21): move to the most-recent end.
    # Old code:
    # if key in self._order:
    #     self._order.remove(key)
    # self._order.append(key)
    # Time O(1), Space O(1).
    def _touch(self, key: K) -> None:
        self._values.move_to_end(key)

    # Lookup, then move the key to the most-recent end. Time O(1), Space O(1).
    def get(self, key: K, default: V | None = None) -> V | None:
        if key not in self._values:
            return default  # a miss must not add the key to the recency order
        # BUG FIX 1 (original lru_cache.py line 26): a read is a use, so it must
        # refresh recency; without it, a just-read key is still evicted first.
        # Old code:
        # return self._values[key]
        self._touch(key)
        return self._values[key]

    # CHANGED (original lru_cache.py lines 29-30): added capacity eviction.
    # Old code:
    # self._values[key] = value
    # self._touch(key)
    # AI prompt: "In lru_cache.py, implement `put(self, key: K, value: V) -> None` on LruCache, whose self._values is an OrderedDict kept oldest-first. Use an LRU cache on OrderedDict. Apply: 1. Write the value, then move_to_end(key). 2. If len exceeds self.capacity, popitem(last=False) exactly once. O(1). Updating an existing key must not evict anything; keep every public signature unchanged."
    # LRU on an ordered hash map: insert or update, mark most recent, evict
    # the oldest once if over capacity. Time O(1), Space O(1) extra.
    def put(self, key: K, value: V) -> None:
        self._values[key] = value
        self._touch(key)  # new keys land at the end already; updates must move
        if len(self._values) > self.capacity:
            self._values.popitem(last=False)  # exactly one LRU key, O(1)

    # CHANGED (original lru_cache.py line 33): implemented the stub.
    # Old code:
    # raise NotImplementedError("resize() not implemented yet.")
    # AI prompt: "In lru_cache.py, implement `resize(self, new_capacity: int) -> None` on LruCache, whose self._values is an OrderedDict kept oldest-first. Use LRU eviction with popitem(last=False). Apply: 1. Validate first: raise ValueError if new_capacity < 1, changing nothing. 2. Set self.capacity. 3. Pop the oldest entry while len exceeds it, O(n - k). Keep survivors' order; keep every public signature unchanged."
    # Validate, set capacity, then evict oldest-first until the size fits.
    # Time O(n - k) evictions at O(1) each, Space O(1). k = new_capacity.
    def resize(self, new_capacity: int) -> None:
        if new_capacity < 1:
            raise ValueError("capacity must be positive")  # nothing changed yet
        self.capacity = new_capacity
        while len(self._values) > self.capacity:  # runs n - k times when shrinking
            self._values.popitem(last=False)

    # CHANGED (original lru_cache.py line 36): read order from the OrderedDict.
    # Old code:
    # return list(reversed(self._order))
    # Time O(n), Space O(n).
    def keys_mru_to_lru(self) -> list[K]:
        return list(reversed(self._values))

    # CHANGED (original lru_cache.py lines 39-41): the oldest key is first.
    # Old code:
    # if not self._order:
    #     return None
    # return self._order[0]
    # Time O(1), Space O(1).
    def peek_lru_key(self) -> K | None:
        return next(iter(self._values), None)


class ThreadSafeLruCache(LruCache[K, V]):
    def __init__(self, capacity: int) -> None:
        super().__init__(capacity)
        self._lock = threading.Lock()
        # NEW: one Future per key whose factory is running, so concurrent
        # misses on the same key wait for it instead of calling factory again.
        self._inflight: dict[K, Future[V]] = {}

    # CHANGED (original lru_cache.py line 50): implemented the stub.
    # Old code:
    # raise NotImplementedError("get_or_put() not implemented yet.")
    # AI prompt: "In lru_cache.py, implement `ThreadSafeLruCache.get_or_put(self, key: K, factory: Callable[[], V]) -> V`. Use single-flight with a dict of key -> concurrent.futures.Future, guarded by self._lock (non-reentrant). Apply: 1. Under the lock, return a hit after refreshing recency, else join or register the in-flight Future. 2. The owner calls factory() outside the lock, then stores via LruCache.put under the lock. 3. On factory error, remove the Future, set the exception, and re-raise; cache nothing. O(1) besides factory. Return the value; keep every public signature unchanged."
    # Single-flight per key: the lock covers only O(1) dict work, and factory()
    # runs outside it, so a slow factory blocks only callers of the same key.
    # Time O(1) plus one factory() call per miss, Space O(m). m = keys in flight.
    def get_or_put(self, key: K, factory: Callable[[], V]) -> V:
        with self._lock:
            if key in self._values:
                self._touch(key)  # hit: refresh recency
                return self._values[key]
            future = self._inflight.get(key)
            is_owner = future is None
            if is_owner:
                future = Future()
                self._inflight[key] = future
        if not is_owner:
            return future.result()  # waits; re-raises the owner's exception

        try:
            value = factory()  # outside the lock: other keys keep moving
        except BaseException as exc:
            with self._lock:
                del self._inflight[key]  # next caller retries; nothing cached
            future.set_exception(exc)
            raise
        with self._lock:
            LruCache.put(self, key, value)  # base method: we already hold the lock
            del self._inflight[key]
        future.set_result(value)
        return value

    # NEW: every inherited method touches the same OrderedDict, so each takes the
    # lock; get_or_put calls the base versions because the lock isn't reentrant.
    def get(self, key: K, default: V | None = None) -> V | None:
        with self._lock:
            return super().get(key, default)

    # NEW: see above.
    def put(self, key: K, value: V) -> None:
        with self._lock:
            super().put(key, value)

    # NEW: see above.
    def resize(self, new_capacity: int) -> None:
        with self._lock:
            super().resize(new_capacity)

    # NEW: see above (iterating while another thread mutates would raise).
    def keys_mru_to_lru(self) -> list[K]:
        with self._lock:
            return super().keys_mru_to_lru()

    # NEW: see above.
    def peek_lru_key(self) -> K | None:
        with self._lock:
            return super().peek_lru_key()
