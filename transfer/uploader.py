"""Serving chunks to other peers (the "server" half of every peer).

On CHUNK_REQUEST the chunk is read and verified, cut into 1024-byte
packets and handed to a Selective Repeat sender. One "upload pump" thread
serves all active upload streams round-robin (one packet per stream per
turn = fair scheduling) and enforces the optional rate limit with a token
bucket. Chat and control traffic do not go through this pump: they are
sent immediately by their own threads, so bulk data cannot delay them.
"""

import threading
import time
from dataclasses import dataclass, field

from network.packet import PacketError, decode_ack_payload
from network.protocol import DATA_PER_PACKET, Flags, MsgType
from reliability.selective_repeat import SRSender

UPLOAD_IDLE_TIMEOUT = 10.0


class TokenBucket:
    """Rate limiter: tokens (bytes) refill at `rate` bytes/s up to `burst`."""

    def __init__(self) -> None:
        self.rate = 0.0
        self.tokens = 0.0
        self.last = time.monotonic()

    def set_rate_kib(self, kib_per_s: float) -> None:
        self.rate = max(0.0, kib_per_s) * 1024
        self.tokens = 0.0

    def wait_for(self, nbytes: int, running) -> None:
        while running():
            rate = self.rate                  # read once: /ratelimit may change it concurrently
            if rate <= 0:
                return
            now = time.monotonic()
            self.tokens = min(rate * 0.25 + nbytes, self.tokens + (now - self.last) * rate)
            self.last = now
            if self.tokens >= nbytes:
                self.tokens -= nbytes
                return
            time.sleep(min(0.1, (nbytes - self.tokens) / rate))


@dataclass
class UploadStream:
    peer_id: str
    stream_id: int
    fid: str
    index: int
    total_packets: int
    sender: SRSender
    started: float = field(default_factory=time.monotonic)
    last_progress: float = field(default_factory=time.monotonic)


class Uploader:
    def __init__(self, node) -> None:
        self.node = node
        self.cfg = node.cfg
        self.stats = node.stats
        self.streams: dict[tuple[str, int], UploadStream] = {}
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.bucket = TokenBucket()
        self.bucket.set_rate_kib(self.cfg.rate_limit_kib)
        self.served_chunks = 0
        self._thread = threading.Thread(target=self._pump_loop, name="upload-pump", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def active_count(self) -> int:
        with self.lock:
            return len(self.streams)

    # ---- requests ---------------------------------------------------------------
    def on_request(self, peer, data: dict) -> None:
        fid, index, stream_id = data.get("fid"), data.get("c"), data.get("s")
        start = data.get("start", 0)
        source = data.get("src", "have")
        if not isinstance(index, int) or not isinstance(stream_id, int) or not isinstance(start, int) \
                or stream_id < 1024:
            return
        meta = self.node.catalog.get(fid) if isinstance(fid, str) else None
        nack = {"ref": "CHUNK_REQUEST", "fid": fid, "c": index, "s": stream_id}
        if meta is None or not 0 <= index < meta.nc:
            self.node.send_control(peer.peer_id, MsgType.NACK, {**nack, "why": "unknown_file"})
            return
        with self.lock:
            busy = len(self.streams) >= self.cfg.max_uploads
        if busy:
            self.node.send_control(peer.peer_id, MsgType.NACK, {**nack, "why": "busy"})
            return
        if source == "seed":
            chunk = self.node.store.read_seed(fid, index)
        else:
            had = self.node.store.has(fid, index)
            chunk = self.node.store.read(fid, index)
            if chunk is None and had:
                self.node.emit("warning", text=f"Local chunk {index} of {meta.name} failed SHA-256 "
                                               f"check; deleted, will be re-replicated")
                self.node.send_control(peer.peer_id, MsgType.NACK, {**nack, "why": "corrupt"})
                self.node.announce_inventory()
                return
        if chunk is None:
            self.node.send_control(peer.peer_id, MsgType.NACK, {**nack, "why": "not_held"})
            return
        total = (len(chunk) + DATA_PER_PACKET - 1) // DATA_PER_PACKET
        start = max(0, min(start, total - 1))
        sender = SRSender(peer.rto, window=self.cfg.window_size, start_seq=start,
                          max_retries=1000, max_backoff=1.0, fast_threshold=self.cfg.fast_retransmit_sacks)
        for packet_index in range(start, total):
            piece = chunk[packet_index * DATA_PER_PACKET:(packet_index + 1) * DATA_PER_PACKET]
            flags = Flags.RELIABLE | (Flags.LAST_PACKET if packet_index == total - 1 else 0)
            sender.enqueue(MsgType.CHUNK_DATA, flags, piece)
        stream = UploadStream(peer.peer_id, stream_id, fid, index, total, sender)
        with self.lock:
            self.streams[(peer.peer_id, stream_id)] = stream
        self.node.log.info("upload start %s chunk %d -> %s stream %d from packet %d",
                           meta.name, index, peer.nick, stream_id, start)
        self.wake.set()

    def on_ack(self, peer_id: str, pkt) -> None:
        with self.lock:
            stream = self.streams.get((peer_id, pkt.stream_id))
        if stream is None:
            return
        try:
            rwnd, sacks = decode_ack_payload(pkt.payload)
        except PacketError:
            self.stats.inc("malformed")
            return
        self.stats.inc("acks_received")
        newly, samples = stream.sender.on_ack(pkt.ack, sacks, rwnd, time.monotonic())
        for rtt in samples:
            self.stats.add_rtt(rtt)
        if newly:
            stream.last_progress = time.monotonic()
        self.wake.set()

    def on_complete(self, peer_id: str, data: dict) -> None:
        stream_id = data.get("s")
        with self.lock:
            stream = self.streams.pop((peer_id, stream_id), None)
        if stream is not None:
            self.node.log.info("upload of chunk %d closed by peer (ok=%s)", stream.index, data.get("ok"))

    def drop_peer(self, peer_id: str) -> None:
        with self.lock:
            for key in [k for k in self.streams if k[0] == peer_id]:
                del self.streams[key]

    # ---- the pump ------------------------------------------------------------------
    def _pump_loop(self) -> None:
        while self.node.running:
            try:
                self._pump_once()
            except Exception:                 # never let the pump thread die silently
                self.node.log.exception("upload pump error")
                time.sleep(0.05)

    def _pump_once(self) -> None:
        """One round-robin pass over all active upload streams."""
        with self.lock:
            streams = list(self.streams.values())
        if not streams:
            self.wake.wait(0.5)
            self.wake.clear()
            return
        sent_any = False
        now = time.monotonic()
        for stream in streams:                      # round-robin: 1 packet per stream per turn
            for seq, slot, is_retx in stream.sender.poll(now, limit=1):
                self.bucket.wait_for(len(slot.payload) + 40, lambda: self.node.running)
                flags = slot.flags | (Flags.RETRANSMISSION if is_retx else 0)
                if is_retx:
                    self.stats.inc("retransmissions")
                    self.stats.inc("data_retransmissions")
                self.node.send_to_peer(stream.peer_id, MsgType.CHUNK_DATA, stream.stream_id,
                                       seq, 0, flags, slot.payload)
                sent_any = True
            finished = stream.sender.done()
            idle = now - stream.last_progress > UPLOAD_IDLE_TIMEOUT
            if finished or idle or stream.sender.failed:
                if finished:
                    self.served_chunks += 1
                with self.lock:
                    self.streams.pop((stream.peer_id, stream.stream_id), None)
        if not sent_any:
            self.wake.wait(0.005)
            self.wake.clear()
