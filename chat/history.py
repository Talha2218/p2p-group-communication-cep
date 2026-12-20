"""Bounded chat history (a deque drops the oldest entry when full)."""

import threading
from collections import deque


class ChatHistory:
    def __init__(self, limit: int = 500) -> None:
        self._items: deque = deque(maxlen=limit)
        self._lock = threading.Lock()

    def add(self, entry: dict) -> None:
        with self._lock:
            self._items.append(entry)

    def last(self, count: int = 30) -> list[dict]:
        with self._lock:
            return list(self._items)[-count:]

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)
