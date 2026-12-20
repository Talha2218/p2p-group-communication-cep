"""Receiving ONE chunk from ONE source over ONE transfer stream.

Used both by user downloads (/get) and by background replication.
A ChunkFetch:
  1. picks a fresh random stream ID (>= 1024),
  2. sends CHUNK_REQUEST over the reliable control stream,
  3. receives CHUNK_DATA packets with a Selective Repeat receiver and
     answers every packet with a CHUNK_ACK (cumulative + SACK + rwnd),
  4. when all packets are present, joins them, checks the SHA-256 and
     reports success or failure to its callback.

Transfer-specific failure detection: if no packet arrives for
`transfer_stall_timeout` seconds (2.5 s by default) the fetch fails with
reason 'timeout'. This is much faster than the 8 s membership timeout, so a
downloader switches replica promptly when a source is killed.
"""

import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from network.packet import encode_ack_payload
from network.protocol import DATA_PER_PACKET, Flags, MsgType
from reliability.selective_repeat import SRReceiver
from storage.hashing import sha256_hex


class ChunkFetch:
    def __init__(self, meta, index: int, source_id: str, stream_id: int, purpose: str,
                 src_kind: str, prefill: dict, window: int, callback) -> None:
        self.meta = meta
        self.index = index
        self.source_id = source_id
        self.stream_id = stream_id
        self.purpose = purpose
        self.src_kind = src_kind
        self.callback = callback
        self.total = (meta.chunk_len(index) + DATA_PER_PACKET - 1) // DATA_PER_PACKET
        self.packets: dict[int, bytes] = dict(prefill)
        start = 0
        while start in self.packets:            # resume after the contiguous prefix we already have
            start += 1
        self.start = min(start, self.total - 1)
        self.receiver = SRReceiver(window=window, start_seq=self.start)
        self.started = time.perf_counter()
        self.last_activity = self.started
        self.finished = False
        self.retransmitted_seen = 0
        self.lock = threading.Lock()


class FetchManager:
    def __init__(self, node) -> None:
        self.node = node
        self.cfg = node.cfg
        self.stats = node.stats
        self.fetches: dict[tuple[str, int], ChunkFetch] = {}
        self.lock = threading.Lock()
        self.executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="chunk-verify")

    def start(self, meta, index: int, source_id: str, purpose: str, callback,
              src_kind: str = "have", prefill: dict | None = None) -> ChunkFetch:
        with self.lock:
            stream_id = random.randint(1024, 0xFFFFFFFF)
            while (source_id, stream_id) in self.fetches:
                stream_id = random.randint(1024, 0xFFFFFFFF)
            fetch = ChunkFetch(meta, index, source_id, stream_id, purpose, src_kind,
                               prefill or {}, self.cfg.window_size, callback)
            self.fetches[(source_id, stream_id)] = fetch
        self.node.send_control(source_id, MsgType.CHUNK_REQUEST, {
            "fid": meta.fid, "c": index, "s": stream_id, "start": fetch.start,
            "why": purpose, "src": src_kind})
        return fetch

    def active_count(self, purpose: str | None = None) -> int:
        with self.lock:
            return sum(1 for f in self.fetches.values() if purpose is None or f.purpose == purpose)

    # ---- packets ------------------------------------------------------------------
    def on_data(self, peer_id: str, pkt) -> None:
        with self.lock:
            fetch = self.fetches.get((peer_id, pkt.stream_id))
        if fetch is None:
            return            # stream already closed (late or duplicate packet)
        if pkt.seq >= fetch.total or len(pkt.payload) > DATA_PER_PACKET:
            self.stats.inc("malformed")
            return
        delivered, status = fetch.receiver.on_data(pkt.seq, pkt.msg_type, pkt.flags, pkt.payload)
        with fetch.lock:
            fetch.last_activity = time.perf_counter()
            if pkt.flags & Flags.RETRANSMISSION:
                fetch.retransmitted_seen += 1
            for seq, _type, _flags, payload in delivered:
                fetch.packets[seq] = payload
            complete = len(fetch.packets) >= fetch.total and not fetch.finished
            if complete:
                fetch.finished = True
        if status == "duplicate":
            self.stats.inc("duplicates")
        cumulative, rwnd, sacks = fetch.receiver.ack_info()
        self.node.send_to_peer(peer_id, MsgType.CHUNK_ACK, pkt.stream_id, 0, cumulative, 0,
                               encode_ack_payload(rwnd, sacks))
        if complete:
            self.executor.submit(self._finish, fetch)

    def _finish(self, fetch: ChunkFetch) -> None:
        data = b"".join(fetch.packets[i] for i in range(fetch.total))
        ok = len(data) == fetch.meta.chunk_len(fetch.index) and sha256_hex(data) == fetch.meta.hashes[fetch.index]
        self.node.send_to_peer(fetch.source_id, MsgType.CHUNK_COMPLETE, 0, 0, 0, 0,
                               {"s": fetch.stream_id, "fid": fetch.meta.fid, "c": fetch.index, "ok": ok})
        self._remove(fetch)
        if not ok:
            self.stats.inc("chunk_hash_failures")
            fetch.packets.clear()             # corrupt data must not be reused
        self._safe_callback(fetch, ok, "verified" if ok else "hash_mismatch", data if ok else None)

    def _remove(self, fetch: ChunkFetch) -> None:
        with self.lock:
            self.fetches.pop((fetch.source_id, fetch.stream_id), None)

    def _safe_callback(self, fetch, ok, reason, data) -> None:
        try:
            fetch.callback(fetch, ok, reason, data)
        except Exception:
            self.node.log.exception("fetch callback failed")

    # ---- failures --------------------------------------------------------------------
    def fail(self, fetch: ChunkFetch, reason: str) -> None:
        with fetch.lock:
            if fetch.finished:
                return
            fetch.finished = True
        self._remove(fetch)
        # tell the source to stop sending (frees its upload slot immediately)
        self.node.send_to_peer(fetch.source_id, MsgType.CHUNK_COMPLETE, 0, 0, 0, 0,
                               {"s": fetch.stream_id, "fid": fetch.meta.fid, "c": fetch.index, "ok": False})
        self.executor.submit(self._safe_callback, fetch, False, reason, None)

    def on_nack(self, peer_id: str, data: dict) -> None:
        with self.lock:
            fetch = self.fetches.get((peer_id, data.get("s")))
        if fetch is not None:
            self.fail(fetch, f"nack:{data.get('why', '?')}")

    def fail_peer(self, peer_id: str, reason: str) -> None:
        with self.lock:
            victims = [f for (pid, _), f in self.fetches.items() if pid == peer_id]
        for fetch in victims:
            self.fail(fetch, reason)

    def cancel_where(self, predicate) -> None:
        with self.lock:
            victims = [f for f in self.fetches.values() if predicate(f)]
        for fetch in victims:
            self.fail(fetch, "cancelled")

    def tick(self) -> None:
        now = time.perf_counter()
        with self.lock:
            fetches = list(self.fetches.values())
        for fetch in fetches:
            if now - fetch.last_activity > self.cfg.transfer_stall_timeout:
                self.fail(fetch, "timeout")

    def shutdown(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)
