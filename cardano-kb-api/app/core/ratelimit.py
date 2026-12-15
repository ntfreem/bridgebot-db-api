import time
from threading import Lock


class TokenBucketLimiter:
    """In-process token bucket per API key id. For multi-replica deployments put a shared limiter in front."""

    def __init__(self, per_minute: int, burst: int):
        self.rate = per_minute / 60.0
        self.capacity = max(burst, 1)
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = Lock()

    def check(self, key: str) -> tuple[bool, float]:
        if self.rate <= 0:
            return True, 0.0
        now = time.monotonic()
        with self._lock:
            tokens, last = self._buckets.get(key, (self.capacity, now))
            tokens = min(self.capacity, tokens + (now - last) * self.rate)
            if tokens >= 1:
                self._buckets[key] = (tokens - 1, now)
                return True, 0.0
            self._buckets[key] = (tokens, now)
            return False, (1 - tokens) / self.rate
