"""Selective Repeat ARQ (PROTOCOL.md section 5).

SRSender and SRReceiver contain *only* the ARQ logic; they never touch the
socket. The caller asks the sender which packets to transmit (poll) and
feeds it ACKs (on_ack). This keeps the algorithm easy to unit-test and lets
the same code serve chat, control and file-chunk streams.

Sender window example (W = 4):

    seq:   0   1   2   3   4   5   6
          [A] [ ] [A] [ ] | [ ] [ ]      A = acked
           ^base           ^ base + W
    Packets 1 and 3 each have their own timer; only they are resent.
"""

import threading
from collections import deque
from dataclasses import dataclass


@dataclass
class Slot:
    msg_type: int
    flags: int
    payload: bytes
    first_sent: float = 0.0
    deadline: float = 0.0
    retries: int = 0
    acked: bool = False
    retransmitted: bool = False
    fast_pending: bool = False
    fast_done: bool = False


class SRSender:
    def __init__(self, rto, window: int = 32, start_seq: int = 0, max_retries: int = 12,
                 max_backoff: float = 4.0, fast_threshold: int = 3) -> None:
        self.rto = rto                          # RTOEstimator shared per peer
        self.window = window
        self.max_retries = max_retries
        self.max_backoff = max_backoff
        self.fast_threshold = fast_threshold
        self.base = start_seq                   # oldest unacknowledged seq
        self.next_seq = start_seq               # next new seq to assign
        self.rwnd = window                      # receiver's advertised window
        self.pending: deque = deque()           # messages waiting for a seq number
        self.inflight: dict[int, Slot] = {}
        self.failed = False
        self.lock = threading.Lock()

    # ---- application side --------------------------------------------------
    def enqueue(self, msg_type: int, flags: int, payload: bytes) -> None:
        with self.lock:
            self.pending.append((msg_type, flags, payload))

    def done(self) -> bool:
        with self.lock:
            return not self.pending and not self.inflight

    def unacked(self) -> int:
        with self.lock:
            return len(self.inflight) + len(self.pending)

    def drain_unsent(self) -> list:
        """Return every message not yet acknowledged (used when a stream is reset)."""
        with self.lock:
            items = [(s.msg_type, s.flags, s.payload) for _, s in sorted(self.inflight.items()) if not s.acked]
            items.extend(self.pending)
            self.inflight.clear()
            self.pending.clear()
            return items

    # ---- transmission ------------------------------------------------------
    def poll(self, now: float, limit: int | None = None) -> list[tuple[int, Slot, bool]]:
        """Return packets that should be sent now as (seq, slot, is_retransmission).
        Retransmissions (timer expired or fast retransmit) come first."""
        out: list[tuple[int, Slot, bool]] = []
        with self.lock:
            if self.failed:
                return out
            for seq in sorted(self.inflight):
                slot = self.inflight[seq]
                if slot.acked or not (slot.fast_pending or slot.deadline <= now):
                    continue
                if not slot.fast_pending and slot.retries >= self.max_retries:
                    self.failed = True                 # retry exhaustion
                    return []
                slot.retries += 1
                slot.retransmitted = True
                slot.fast_pending = False
                slot.deadline = now + min(self.rto.current() * (2 ** slot.retries), self.max_backoff)
                out.append((seq, slot, True))
                if limit and len(out) >= limit:
                    return out
            usable = min(self.window, max(self.rwnd, 1))
            while self.pending and self.next_seq < self.base + usable:
                msg_type, flags, payload = self.pending.popleft()
                slot = Slot(msg_type, flags, payload, first_sent=now,
                            deadline=now + self.rto.current())
                seq = self.next_seq
                self.inflight[seq] = slot
                self.next_seq += 1
                out.append((seq, slot, False))
                if limit and len(out) >= limit:
                    break
        return out

    def next_deadline(self) -> float | None:
        with self.lock:
            deadlines = [s.deadline for s in self.inflight.values() if not s.acked]
            return min(deadlines) if deadlines else None

    # ---- acknowledgements -----------------------------------------------------
    def on_ack(self, cumulative: int, sacks: list[int], rwnd: int, now: float) -> tuple[int, list[float]]:
        """Process an ACK. Returns (number of newly acked packets, RTT samples)."""
        newly = 0
        samples: list[float] = []
        with self.lock:
            if cumulative > self.next_seq:              # acknowledges data never sent: ignore
                return 0, samples
            self.rwnd = rwnd
            sack_set = set(sacks)
            for seq, slot in self.inflight.items():
                if not slot.acked and (seq < cumulative or seq in sack_set):
                    slot.acked = True
                    newly += 1
                    if not slot.retransmitted:          # Karn's rule
                        samples.append(now - slot.first_sent)
            # fast retransmit: a hole with >= threshold later packets SACKed
            if sack_set:
                for seq, slot in self.inflight.items():
                    if slot.acked or slot.fast_done:
                        continue
                    later = sum(1 for s in sack_set if s > seq)
                    if later >= self.fast_threshold:
                        slot.fast_pending = True
                        slot.fast_done = True
            for seq in [s for s, slot in self.inflight.items() if slot.acked]:
                del self.inflight[seq]
            self.base = min(self.inflight) if self.inflight else self.next_seq
        for rtt in samples:
            self.rto.sample(rtt)
        return newly, samples


class SRReceiver:
    """Buffers out-of-order packets and delivers them in order, exactly once."""

    def __init__(self, window: int = 32, start_seq: int = 0) -> None:
        self.window = window
        self.expected = start_seq
        self.buffer: dict[int, tuple[int, int, bytes]] = {}
        self.lock = threading.Lock()

    def on_data(self, seq: int, msg_type: int, flags: int, payload: bytes):
        """Returns (in-order list of delivered (seq, type, flags, payload), status)
        where status is 'new', 'duplicate' or 'out_of_window'."""
        delivered = []
        with self.lock:
            if seq < self.expected or seq in self.buffer:
                return delivered, "duplicate"
            if seq >= self.expected + self.window:
                return delivered, "out_of_window"
            self.buffer[seq] = (msg_type, flags, payload)
            while self.expected in self.buffer:
                item = self.buffer.pop(self.expected)
                delivered.append((self.expected, *item))
                self.expected += 1
        return delivered, "new"

    def ack_info(self) -> tuple[int, int, list[int]]:
        """(cumulative ack, free window slots, sorted SACK list)."""
        with self.lock:
            return self.expected, self.window - len(self.buffer), sorted(self.buffer)
