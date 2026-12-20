"""The Node: one running peer. It owns every subsystem and connects them.

    UDP socket --> UDPTransport (receiver thread) --> Node._on_packet (dispatcher)
        |-- membership types ...........> Membership
        |-- ACK ........................> ChannelManager (chat/control senders)
        |-- CHAT/PRIVATE/CONTROL data ..> ChannelManager -> in-order message -> _on_message
        |-- CHUNK_DATA .................> FetchManager   (downloads + replication pulls)
        |-- CHUNK_ACK / CHUNK_COMPLETE .> Uploader

Threads: udp-recv, udp-delay, upload-pump, timer (retransmissions, heartbeats,
failure detection, replication), one coordinator per download, a small pool
for chunk verification, and the CLI main thread.
"""

import os
import random
import threading
import time

from chat.chat_service import ChatService
from network.membership import Membership
from network.packet import Packet, PacketError, decode_json, encode_json
from network.protocol import MsgType, Stream
from network.udp_transport import UDPTransport
from reliability.channels import ChannelManager
from storage.chunk_manager import ChunkStore
from storage.metadata import Catalog, FileMeta, InventoryTable, meta_from_file
from storage.replication import ReplicationManager
from transfer.downloader import DownloadManager
from transfer.fetcher import FetchManager
from transfer.uploader import Uploader
from utils.helpers import atomic_write_json, detect_lan_ip, read_json
from utils.logger import setup_logger
from utils.statistics import Statistics

MEMBERSHIP_TYPES = {MsgType.DISCOVER, MsgType.DISCOVER_REPLY, MsgType.JOIN, MsgType.JOIN_ACK,
                    MsgType.PEER_LIST, MsgType.HEARTBEAT, MsgType.LEAVE}
RELIABLE_STREAMS = {Stream.GROUP_CHAT, Stream.PRIVATE_CHAT, Stream.CONTROL}


class Node:
    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self.root = os.path.join(cfg.runtime_root, cfg.name)
        for sub in ("chunks", "downloads", "metadata", "logs", "shared"):
            os.makedirs(os.path.join(self.root, sub), exist_ok=True)
        self.log = setup_logger(cfg.name, os.path.join(self.root, "logs"))
        self.stats = Statistics()
        self._load_identity()
        self.running = False
        self._listeners: list = []
        self._events_path = os.path.join(self.root, "logs", "events.jsonl")

        self.transport = UDPTransport(cfg.bind_ip, cfg.port, self.stats, self.log, cfg.seed)
        self.port = self.transport.port
        self.advertise_ip = self._choose_advertise_ip()

        self.membership = Membership(self)
        self.channels = ChannelManager(cfg, self.stats, self.log, self._send_channel_packet,
                                       self._rto_for, self._on_message, self._on_stream_broken)
        self.chat = ChatService(self)
        self.catalog = Catalog(os.path.join(self.root, "metadata", "catalog.json"))
        self.store = ChunkStore(self.root, self.catalog)
        self.inventory = InventoryTable()
        self.uploader = Uploader(self)
        self.fetches = FetchManager(self)
        self.downloads = DownloadManager(self)
        self.replication = ReplicationManager(self)

        self._inv_lock = threading.Lock()
        self._announced: set = set()
        self._announce_ver = 0
        self._pings: dict[int, tuple[float, str]] = {}
        self._join_hint: dict[tuple, float] = {}
        self._share_tracking: dict = {}
        self._timer_thread = threading.Thread(target=self._timer_loop, name="timer", daemon=True)
        self.started_at = time.monotonic()

    # ---- identity ----------------------------------------------------------------------
    def _load_identity(self) -> None:
        path = os.path.join(self.root, "identity.json")
        identity = read_json(path, {})
        peer_id = identity.get("peer_id")
        if not (isinstance(peer_id, str) and len(peer_id) == 16):
            peer_id = os.urandom(8).hex()
        launches = int(identity.get("launches", 0)) + 1
        atomic_write_json(path, {"peer_id": peer_id, "nick": self.cfg.name, "launches": launches})
        self.peer_id = peer_id
        self.peer_bytes = bytes.fromhex(peer_id)
        # Session ID: upper 24 bits = launch counter (newer launch = larger), lower 8 bits random
        self.session = ((launches & 0xFFFFFF) << 8) | random.randint(0, 255)

    def _choose_advertise_ip(self) -> str:
        if self.cfg.advertise_ip:
            return self.cfg.advertise_ip
        if self.cfg.bootstrap and all(b.startswith("127.") or b.startswith("localhost") for b in self.cfg.bootstrap):
            return "127.0.0.1"
        return detect_lan_ip()

    def advertise_ip_for_gossip(self, _peer) -> str:
        return self.advertise_ip

    # ---- lifecycle -----------------------------------------------------------------------
    def start(self) -> None:
        good, bad = self.store.load_and_verify()
        if good or bad:
            self.emit("info", text=f"Loaded {good} verified chunk(s) from disk"
                                   + (f", discarded {bad} corrupt/unknown" if bad else ""))
        with self._inv_lock:
            self._announced = self.store.snapshot()[1]
        self.running = True
        self.transport.start(self._on_packet)
        self.uploader.start()
        self._timer_thread.start()
        self.membership.start_joining()
        self.log.info("started %s id=%s session=%d port=%d ip=%s", self.cfg.name, self.peer_id,
                      self.session, self.port, self.advertise_ip)

    def shutdown(self, graceful: bool = True) -> None:
        if not self.running:
            return
        if graceful:
            self.membership.leave()
        for download in self.downloads.all():
            download.cancel()
        self.running = False
        self.uploader.wake.set()
        self.fetches.shutdown()
        self.transport.stop()
        self._timer_thread.join(timeout=1.0)
        self.log.info("stopped")

    # ---- events (consumed by the CLI / test harness) --------------------------------------
    def add_listener(self, callback) -> None:
        self._listeners.append(callback)

    def emit(self, event_name: str, /, **data) -> None:
        data["event"] = event_name
        data["t"] = round(time.time(), 4)
        self.log.info("EVENT %s %s", event_name, {k: v for k, v in data.items() if k not in ("event", "t")})
        for callback in list(self._listeners):
            try:
                callback(data)
            except Exception:
                self.log.exception("listener failed")

    # ---- sending --------------------------------------------------------------------------
    def send_to_peer(self, peer_id: str, msg_type: int, stream: int, seq: int, ack: int, flags: int,
                     payload) -> bool:
        peer = self.membership.get(peer_id)
        if peer is None:
            return False
        if isinstance(payload, dict):
            payload = encode_json(payload)
        pkt = Packet(msg_type=msg_type, sender_id=self.peer_bytes, sender_session=self.session,
                     dest_session=peer.session, stream_id=stream, seq=seq, ack=ack, flags=flags,
                     payload=payload)
        self.transport.send(pkt, peer.addr)
        return True

    def _send_channel_packet(self, peer_id, msg_type, stream, seq, ack, flags, payload) -> None:
        self.send_to_peer(peer_id, msg_type, stream, seq, ack, flags, payload)

    def send_control(self, peer_id: str, msg_type: int, data: dict) -> None:
        """Reliable, ordered, fragmented control message on stream 3."""
        self.channels.send_message(peer_id, Stream.CONTROL, msg_type, encode_json(data))

    def broadcast_control(self, msg_type: int, data: dict) -> None:
        payload = encode_json(data)
        for peer in self.membership.alive_peers():
            self.channels.send_message(peer.peer_id, Stream.CONTROL, msg_type, payload)

    def _rto_for(self, peer_id: str):
        peer = self.membership.get(peer_id)
        if peer is None:
            from reliability.retransmission import RTOEstimator
            return RTOEstimator(self.cfg.initial_rto, self.cfg.min_rto, self.cfg.max_rto)
        return peer.rto

    def rtt_of(self, peer_id: str) -> float:
        peer = self.membership.get(peer_id)
        return peer.rto.srtt if peer and peer.rto.srtt is not None else 1.0

    # ---- packet dispatcher ---------------------------------------------------------------
    def _on_packet(self, pkt: Packet, addr) -> None:
        if pkt.sender_id == self.peer_bytes:
            return                                       # our own broadcast echoed back
        if pkt.dest_session and pkt.dest_session != self.session:
            self.stats.inc("stale")                      # addressed to an older incarnation of me
            return
        status = self.membership.check_session(pkt, addr)
        if status == "stale":
            self.stats.inc("stale")
            return
        if status in ("unknown", "restarted"):
            if pkt.msg_type in MEMBERSHIP_TYPES and (status == "unknown" or pkt.msg_type in
                                                     (MsgType.JOIN, MsgType.JOIN_ACK)):
                self.membership.handle(pkt, addr)
            else:
                self._hint_join(addr)                    # learn who this is; packet will be resent
            return
        self.membership.touch(pkt, addr)
        mtype = pkt.msg_type
        sender = pkt.sender_hex
        if mtype in MEMBERSHIP_TYPES:
            self.membership.handle(pkt, addr)
        elif mtype == MsgType.ACK:
            self.channels.on_ack(sender, pkt)
        elif mtype == MsgType.CHUNK_DATA:
            self.fetches.on_data(sender, pkt)
        elif mtype == MsgType.CHUNK_ACK:
            self.uploader.on_ack(sender, pkt)
        elif mtype == MsgType.CHUNK_COMPLETE:
            self._with_json(pkt, lambda d: self.uploader.on_complete(sender, d))
        elif mtype == MsgType.PING:
            self.send_to_peer(sender, MsgType.PONG, 0, 0, 0, 0, pkt.payload)
        elif mtype == MsgType.PONG:
            self._with_json(pkt, lambda d: self._on_pong(sender, d))
        elif pkt.stream_id in RELIABLE_STREAMS:
            self.channels.on_data(sender, pkt)
        else:
            self.stats.inc("unexpected")

    def _with_json(self, pkt: Packet, handler) -> None:
        try:
            handler(pkt.json())
        except PacketError:
            self.stats.inc("malformed")

    def _hint_join(self, addr) -> None:
        now = time.monotonic()
        if now - self._join_hint.get(addr, 0.0) > 2.0:
            self._join_hint[addr] = now
            self.membership.send_join(addr)

    # ---- reliable message delivery (in order) -----------------------------------------
    def _on_message(self, peer_id: str, stream: int, msg_type: int, payload: bytes) -> None:
        if msg_type in (MsgType.CHAT, MsgType.PRIVATE_CHAT):
            self.chat.on_message(peer_id, msg_type, payload)
            return
        try:
            data = decode_json(payload)
        except PacketError:
            self.stats.inc("malformed")
            self.send_control(peer_id, MsgType.ERROR, {"code": 1, "msg": "malformed JSON"})
            return
        handler = {
            MsgType.FILE_ANNOUNCE: self._on_file_announce,
            MsgType.FILE_LIST_REQUEST: self._on_file_list_request,
            MsgType.FILE_LIST_RESPONSE: self._on_file_list_response,
            MsgType.METADATA_REQUEST: self._on_metadata_request,
            MsgType.METADATA_RESPONSE: self._on_metadata_response,
            MsgType.CHUNK_OFFER: self._on_chunk_offer,
            MsgType.INVENTORY_REQUEST: lambda pid, d: self.send_offer(pid),
            MsgType.CHUNK_AVAILABLE: self._on_chunk_available,
            MsgType.CHUNK_REQUEST: self._on_chunk_request,
            MsgType.NACK: lambda pid, d: self.fetches.on_nack(pid, d),
            MsgType.REPLICATE_REQUEST: lambda pid, d: self.replication.on_replicate_request(pid, d),
            MsgType.REPLICATE_COMPLETE: self._on_replicate_complete,
            MsgType.ERROR: lambda pid, d: self.log.warning("ERROR from %s: %s", pid, d),
        }.get(msg_type)
        if handler is None:
            self.send_control(peer_id, MsgType.ERROR, {"code": 2, "msg": f"unsupported type {msg_type}"})
            return
        try:
            handler(peer_id, data)
        except (KeyError, TypeError, ValueError) as exc:
            self.log.warning("bad control message %s from %s: %s", msg_type, peer_id, exc)
            self.stats.inc("malformed")

    def _on_stream_broken(self, peer_id: str, stream: int, lost: int) -> None:
        self.emit("warning", text=f"Reliable stream {stream} to {self.membership.nick_of(peer_id)} gave up "
                                  f"after {self.cfg.max_retries} retries ({lost} message(s) undelivered)")

    # ---- catalog synchronisation -------------------------------------------------------
    def _add_meta(self, raw: dict, source: str) -> FileMeta | None:
        try:
            meta = FileMeta.from_dict(raw)
        except ValueError as exc:
            self.log.warning("rejected metadata from %s: %s", source, exc)
            return None
        if self.catalog.add(meta):
            self.emit("file_added", file=meta.name, fid=meta.fid, size=meta.size, chunks=meta.nc,
                      owner=meta.oname, via=self.membership.nick_of(source))
            self.replication._last_run = 0.0
        return meta

    def _on_file_announce(self, peer_id: str, data: dict) -> None:
        self._add_meta(data["meta"], peer_id)

    def _on_file_list_request(self, peer_id: str, _data: dict) -> None:
        files = [[m.fid, m.name, m.size] for m in self.catalog.all()]
        self.send_control(peer_id, MsgType.FILE_LIST_RESPONSE, {"files": files})

    def _on_file_list_response(self, peer_id: str, data: dict) -> None:
        missing = [entry[0] for entry in data.get("files", [])
                   if isinstance(entry, list) and entry and self.catalog.get(str(entry[0])) is None]
        if missing:
            self.send_control(peer_id, MsgType.METADATA_REQUEST, {"fids": missing[:200]})

    def _on_metadata_request(self, peer_id: str, data: dict) -> None:
        metas = [m.to_dict() for fid in data.get("fids", []) if (m := self.catalog.get(str(fid)))]
        if metas:
            self.send_control(peer_id, MsgType.METADATA_RESPONSE, {"metas": metas})

    def _on_metadata_response(self, peer_id: str, data: dict) -> None:
        for raw in data.get("metas", []):
            if isinstance(raw, dict):
                self._add_meta(raw, peer_id)

    # ---- inventory (who has which chunk) -------------------------------------------------
    def _offer_payload(self) -> dict:
        def group(items):
            out: dict[str, list] = {}
            for fid, index in sorted(items):
                out.setdefault(fid, []).append(index)
            return out
        with self._inv_lock:
            have, ver = set(self._announced), self._announce_ver
        return {"ver": ver, "have": group(have), "seed": group(self.store.seed_chunks())}

    def send_offer(self, peer_id: str) -> None:
        self.send_control(peer_id, MsgType.CHUNK_OFFER, self._offer_payload())

    def _on_chunk_offer(self, peer_id: str, data: dict) -> None:
        def ungroup(mapping):
            items = set()
            for fid, indexes in (mapping or {}).items():
                for index in indexes:
                    if isinstance(index, int):
                        items.add((str(fid), index))
            return items
        self.inventory.replace(peer_id, int(data["ver"]), ungroup(data.get("have")), ungroup(data.get("seed")))
        self.downloads.wake_all()

    def _on_chunk_available(self, peer_id: str, data: dict) -> None:
        add = [(str(f), int(i)) for f, i in data.get("add", [])]
        rem = [(str(f), int(i)) for f, i in data.get("rem", [])]
        if not self.inventory.apply_delta(peer_id, int(data["ver"]), add, rem):
            self.send_control(peer_id, MsgType.INVENTORY_REQUEST, {})
        self.downloads.wake_all()

    def announce_inventory(self) -> None:
        """Send CHUNK_AVAILABLE with what changed in my managed storage since the
        last announcement. Version numbers increase by exactly one per message."""
        with self._inv_lock:
            current = self.store.snapshot()[1]
            add, rem = current - self._announced, self._announced - current
            if not add and not rem:
                return
            self._announce_ver += 1
            self._announced = current
            message = {"ver": self._announce_ver, "add": [list(x) for x in sorted(add)],
                       "rem": [list(x) for x in sorted(rem)]}
        self.broadcast_control(MsgType.CHUNK_AVAILABLE, message)

    def alive_holders(self, fid: str, index: int, kind: str = "have", include_self: bool = False) -> list[str]:
        holders = [pid for pid in self.inventory.holders(fid, index, kind)
                   if (p := self.membership.get(pid)) is not None and p.usable]
        if include_self and kind == "have" and self.store.has(fid, index):
            holders.append(self.peer_id)
        return holders

    def _on_chunk_request(self, peer_id: str, data: dict) -> None:
        peer = self.membership.get(peer_id)
        if peer is not None:
            self.uploader.on_request(peer, data)

    # ---- heartbeats and membership callbacks --------------------------------------------
    def heartbeat_payload(self) -> dict:
        with self._inv_lock:
            version = self._announce_ver
        return {"n": self.cfg.name, "iv": version, "cd": self.catalog.digest(),
                "pc": len(self.membership.alive_peers())}

    def on_heartbeat(self, peer, data: dict) -> None:
        now = time.monotonic()
        if data.get("cd") != self.catalog.digest() and now - peer.last_file_list_req > 4.0:
            peer.last_file_list_req = now
            self.send_control(peer.peer_id, MsgType.FILE_LIST_REQUEST, {})
        version = data.get("iv")
        if isinstance(version, int) and version != self.inventory.version(peer.peer_id) \
                and now - peer.last_inventory_req > 2.0:
            peer.last_inventory_req = now
            self.send_control(peer.peer_id, MsgType.INVENTORY_REQUEST, {})

    def on_peer_up(self, peer, restarted: bool) -> None:
        if restarted:
            lost = self.channels.reset_peer(peer.peer_id)
            self.inventory.forget(peer.peer_id)
            self.uploader.drop_peer(peer.peer_id)
            self.fetches.fail_peer(peer.peer_id, "peer_restarted")
            self.emit("peer_restarted", peer=peer.nick, pid=peer.peer_id, discarded=lost)
        else:
            self.emit("peer_joined", peer=peer.nick, pid=peer.peer_id, ip=peer.ip, port=peer.port)
        # synchronise catalog and inventory with the new/returning peer
        self.send_control(peer.peer_id, MsgType.FILE_LIST_REQUEST, {})
        self.send_control(peer.peer_id, MsgType.INVENTORY_REQUEST, {})

    def on_peer_down(self, peer, status: str, reason: str) -> None:
        lost = self.channels.reset_peer(peer.peer_id)
        self.uploader.drop_peer(peer.peer_id)
        self.fetches.fail_peer(peer.peer_id, "peer_down")
        self.emit("peer_left" if status == "LEFT" else "peer_failed", peer=peer.nick, pid=peer.peer_id,
                  reason=reason, undelivered=lost)
        self.downloads.wake_all()

    # ---- file sharing ------------------------------------------------------------------
    def share_file(self, path: str) -> FileMeta:
        path = os.path.abspath(path)
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        meta = meta_from_file(path, self.peer_id, self.cfg.name)
        self.store.add_seed(meta.fid, path)
        new = self.catalog.add(meta)
        self.broadcast_control(MsgType.FILE_ANNOUNCE, {"meta": meta.to_dict()})
        for peer in self.membership.alive_peers():
            self.send_offer(peer.peer_id)
        placement, degraded = self.replication.placement(meta)
        per_peer: dict[str, list[int]] = {}
        for index, holders in enumerate(placement):
            for pid in holders:
                per_peer.setdefault(pid, []).append(index)
                if pid == self.peer_id:
                    self.store_seed_locally(meta, index)
        for pid, chunks in per_peer.items():
            if pid != self.peer_id:
                self.send_control(pid, MsgType.REPLICATE_REQUEST, {"fid": meta.fid, "chunks": chunks})
        self._share_tracking[meta.fid] = {pid: set(c) for pid, c in per_peer.items() if pid != self.peer_id}
        self.emit("file_shared", file=meta.name, fid=meta.fid, size=meta.size, chunks=meta.nc, new=new,
                  degraded=degraded, holders={self.membership.nick_of(p): c for p, c in per_peer.items()})
        return meta

    def _on_replicate_complete(self, peer_id: str, data: dict) -> None:
        fid = data.get("fid")
        meta = self.catalog.get(fid) if isinstance(fid, str) else None
        tracking = self._share_tracking.get(fid)
        if tracking is not None:
            tracking.pop(peer_id, None)
        if meta:
            self.emit("replicate_complete", file=meta.name, peer=self.membership.nick_of(peer_id),
                      chunks=data.get("chunks", []), remaining_holders=len(tracking or {}))

    def store_seed_locally(self, meta: FileMeta, index: int) -> bool:
        """The owner copies a chunk from its own original file into managed storage."""
        if self.store.has(meta.fid, index):
            return True
        data = self.store.read_seed(meta.fid, index)
        if data is None or not self.store.store(meta.fid, index, data):
            return False
        self.announce_inventory()
        return True

    # ---- misc -----------------------------------------------------------------------------
    def ping(self, peer) -> None:
        nonce = random.getrandbits(31)
        self._pings[nonce] = (time.monotonic(), peer.peer_id)
        self.send_to_peer(peer.peer_id, MsgType.PING, 0, 0, 0, 0, {"t": nonce})

    def _on_pong(self, peer_id: str, data: dict) -> None:
        entry = self._pings.pop(data.get("t"), None)
        if entry is None:
            return
        rtt = time.monotonic() - entry[0]
        self.stats.add_rtt(rtt)
        self.emit("pong", peer=self.membership.nick_of(peer_id), rtt_ms=round(rtt * 1000, 3))

    # ---- timer thread -------------------------------------------------------------------
    def _timer_loop(self) -> None:
        tick = 0
        while self.running:
            time.sleep(0.02)
            tick += 1
            try:
                self.channels.tick()                     # every 20 ms: retransmissions
                if tick % 5 == 0:
                    self.fetches.tick()                  # every 100 ms: transfer stall detection
                if tick % 10 == 0:
                    self.membership.tick()               # every 200 ms: heartbeats, failure detection
                    self.replication.tick()              # runs every replication_interval or when nudged
                if tick % 50 == 0:
                    self.announce_inventory()            # every 1 s
            except Exception:
                self.log.exception("timer loop error")
