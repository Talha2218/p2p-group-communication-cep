"""Thread-safe counters and measurements. Every number shown by /stats or
written to results/ comes from here and is incremented by real network
operations only."""

import threading
from collections import defaultdict, deque


class Statistics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[str, int] = defaultdict(int)
        self._rtt_samples: deque[float] = deque(maxlen=200)

    def inc(self, name: str, amount: int = 1) -> None:
        with self._lock:
            self._counters[name] += amount

    def get(self, name: str) -> int:
        with self._lock:
            return self._counters.get(name, 0)

    def add_rtt(self, seconds: float) -> None:
        with self._lock:
            self._rtt_samples.append(seconds)

    def rtt_summary(self) -> dict:
        with self._lock:
            samples = list(self._rtt_samples)
        if not samples:
            return {"count": 0, "avg_ms": 0.0, "min_ms": 0.0, "max_ms": 0.0}
        return {
            "count": len(samples),
            "avg_ms": 1000 * sum(samples) / len(samples),
            "min_ms": 1000 * min(samples),
            "max_ms": 1000 * max(samples),
        }

    def snapshot(self) -> dict:
        with self._lock:
            data = dict(self._counters)
        data["rtt"] = self.rtt_summary()
        return data

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._rtt_samples.clear()
