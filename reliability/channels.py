"""Reliable message channels for streams 1 (group chat), 2 (private chat) and
3 (control). One independent Selective Repeat sender/receiver exists for every
(remote peer, stream) pair, which isolates streams from each other.

Large messages are fragmented into <= 1160-byte pieces with consecutive
sequence numbers (flag MORE_FRAGMENTS on all but the last); because the
stream is delivered in order, reassembly is a simple concatenation.
"""

import threading
import time

from network.packet import PacketError, decode_ack_payload, encode_ack_payload
from network.protocol import MAX_PAYLOAD, Flags, MsgType
from reliability.selective_repeat import SRReceiver, SRSender

MAX_MESSAGE = 256 * 1024


class _RxState:
    def __init__(self, window: int) -> None:
        self.receiver = SRReceiver(window=window)
        self.fragments: list[bytes] = []
        self.fragment_bytes = 0


class ChannelManager:
    def __init__(self, config, stats, logger, send_fn, rto_fn, deliver_fn, broken_fn) -> None:
        self.cfg = config
        self.stats = stats
        self.log = logger
        self._send = send_fn            # send_fn(peer_id, msg_type, stream, seq, ack, flags, payload)
        self._rto_for = rto_fn          # rto_fn(peer_id) -> RTOEstimator
        self._deliver = deliver_fn      # deliver_fn(peer_id, stream, msg_type, payload)
        self._broken = broken_fn        # broken_fn(peer_id, stream, undelivered_count)
        self._tx: dict[tuple[str, int], SRSender] = {}
        self._rx: dict[tuple[str, int], _RxState] = {}
        self._lock = threading.Lock()

    # ---- sending -----------------------------------------------------------
    def send_message(self, peer_id: str, stream: int, msg_type: int, payload: bytes) -> None:
        pieces = [payload[i:i + MAX_PAYLOAD] for i in range(0, len(payload), MAX_PAYLOAD)] or [b""]
        key = (peer_id, stream)
        with self._lock:
            sender = self._tx.get(key)
            if sender is None:
                sender = SRSender(self._rto_for(peer_id), window=self.cfg.window_size,
                                  max_retries=self.cfg.max_retries, max_backoff=self.cfg.max_backoff,
                                  fast_threshold=self.cfg.fast_retransmit_sacks)
                self._tx[key] = sender
        for index, piece in enumerate(pieces):
            flags = Flags.RELIABLE | (Flags.MORE_FRAGMENTS if index < len(pieces) - 1 else 0)
            sender.enqueue(msg_type, flags, piece)
        self._pump(key, sender)

    def _pump(self, key, sender: SRSender) -> None:
        peer_id, stream = key
        for seq, slot, is_retx in sender.poll(time.monotonic()):
            flags = slot.flags | (Flags.RETRANSMISSION if is_retx else 0)
            if is_retx:
                self.stats.inc("retransmissions")
                self.stats.inc("chat_retransmissions" if stream in (1, 2) else "control_retransmissions")
            self._send(peer_id, slot.msg_type, stream, seq, 0, flags, slot.payload)

    def tick(self) -> None:
        """Called every ~20 ms by the node's timer thread: drives retransmissions."""
        with self._lock:
            items = list(self._tx.items())
        for key, sender in items:
            self._pump(key, sender)
            if sender.failed:
                lost = len(sender.drain_unsent())
                with self._lock:
                    if self._tx.get(key) is sender:
                        del self._tx[key]
                self.stats.inc("streams_broken")
                self._broken(key[0], key[1], lost)

    def pending_count(self, peer_id: str | None = None) -> int:
        with self._lock:
            items = list(self._tx.items())
        return sum(s.unacked() for (pid, _), s in items if peer_id is None or pid == peer_id)

    # ---- receiving ---------------------------------------------------------
    def on_data(self, peer_id: str, pkt) -> None:
        key = (peer_id, pkt.stream_id)
        with self._lock:
            state = self._rx.get(key)
            if state is None:
                state = _RxState(self.cfg.window_size)
                self._rx[key] = state
        delivered, status = state.receiver.on_data(pkt.seq, pkt.msg_type, pkt.flags, pkt.payload)
        if status == "duplicate":
            self.stats.inc("duplicates")
        elif status == "out_of_window":
            self.stats.inc("out_of_window")
        cumulative, rwnd, sacks = state.receiver.ack_info()
        # Always ACK, even duplicates: the earlier ACK may have been lost.
        self._send(peer_id, MsgType.ACK, pkt.stream_id, 0, cumulative, 0, encode_ack_payload(rwnd, sacks))
        for _seq, msg_type, flags, payload in delivered:
            message = self._reassemble(state, flags, payload)
            if message is not None:
                self._deliver(peer_id, pkt.stream_id, msg_type, message)

    def _reassemble(self, state: _RxState, flags: int, payload: bytes) -> bytes | None:
        state.fragments.append(payload)
        state.fragment_bytes += len(payload)
        if state.fragment_bytes > MAX_MESSAGE:
            self.log.warning("reassembled message too large; discarded")
            state.fragments, state.fragment_bytes = [], 0
            return None
        if flags & Flags.MORE_FRAGMENTS:
            return None
        message = b"".join(state.fragments)
        state.fragments, state.fragment_bytes = [], 0
        return message

    def on_ack(self, peer_id: str, pkt) -> None:
        key = (peer_id, pkt.stream_id)
        with self._lock:
            sender = self._tx.get(key)
        if sender is None:
            return
        try:
            rwnd, sacks = decode_ack_payload(pkt.payload)
        except PacketError:
            self.stats.inc("malformed")
            return
        self.stats.inc("acks_received")
        _newly, samples = sender.on_ack(pkt.ack, sacks, rwnd, time.monotonic())
        for rtt in samples:
            self.stats.add_rtt(rtt)
        self._pump(key, sender)

    # ---- peer lifecycle ----------------------------------------------------
    def reset_peer(self, peer_id: str) -> int:
        """Forget all stream state for a peer (it died, left or restarted).
        Returns how many unacknowledged messages were discarded."""
        lost = 0
        with self._lock:
            for key in [k for k in self._tx if k[0] == peer_id]:
                lost += len(self._tx.pop(key).drain_unsent())
            for key in [k for k in self._rx if k[0] == peer_id]:
                del self._rx[key]
        return lost
