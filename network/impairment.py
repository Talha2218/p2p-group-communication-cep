"""Application-level network impairment for controlled experiments.

The packets still travel over a real UDP socket. Before a packet is handed
to sendto() this module may decide to drop, duplicate, delay, reorder or
corrupt it. All of it is OFF by default, every decision uses a seeded random
generator (reproducible experiments) and every simulated event is counted
separately from real network failures (stats: sim_dropped, sim_duplicated...).
"""

import random
import threading
from dataclasses import dataclass, field

ALL_CATEGORIES = ("data", "ack", "chat", "control")


@dataclass
class ImpairmentSettings:
    loss: float = 0.0          # percent
    duplicate: float = 0.0     # percent
    delay_ms: float = 0.0      # fixed extra delay
    reorder: float = 0.0       # percent of packets held back
    corrupt: float = 0.0       # percent of packets with one flipped byte
    categories: set = field(default_factory=lambda: set(ALL_CATEGORIES))

    def active(self) -> bool:
        return any((self.loss, self.duplicate, self.delay_ms, self.reorder, self.corrupt))

    def describe(self) -> str:
        if not self.active():
            return "off"
        return (f"loss={self.loss}% dup={self.duplicate}% delay={self.delay_ms}ms "
                f"reorder={self.reorder}% corrupt={self.corrupt}% on {','.join(sorted(self.categories))}")


class Impairment:
    def __init__(self, stats, seed: int | None = None) -> None:
        self.settings = ImpairmentSettings()
        self.stats = stats
        self._rng = random.Random(seed)
        self._lock = threading.Lock()

    def process(self, data: bytes, category: str) -> list[tuple[float, bytes]]:
        """Return a list of (delay_seconds, datagram) to actually transmit."""
        s = self.settings
        if not s.active() or category not in s.categories:
            return [(0.0, data)]
        with self._lock:
            if s.loss and self._rng.random() * 100 < s.loss:
                self.stats.inc("sim_dropped")
                self.stats.inc(f"sim_dropped_{category}")
                return []
            if s.corrupt and self._rng.random() * 100 < s.corrupt:
                position = self._rng.randrange(len(data))
                data = data[:position] + bytes([data[position] ^ 0xFF]) + data[position + 1:]
                self.stats.inc("sim_corrupted")
            delay = s.delay_ms / 1000.0
            if s.reorder and self._rng.random() * 100 < s.reorder:
                delay += 0.005 + self._rng.random() * 0.020   # held back so later packets overtake it
                self.stats.inc("sim_reordered")
            out = [(delay, data)]
            if s.duplicate and self._rng.random() * 100 < s.duplicate:
                out.append((delay + 0.001, data))
                self.stats.inc("sim_duplicated")
            return out
