"""Membership: the table of known peers, heartbeats, failure detection,
gossip of peer lists, joining and leaving (PROTOCOL.md section 6).

State machine of one remote peer:

    (unknown) --packet from the peer itself--> ALIVE
    ALIVE   --suspect_timeout silence--> SUSPECT --dead_timeout silence--> DEAD
    SUSPECT --any packet--> ALIVE
    any     --LEAVE--> LEFT
    DEAD/LEFT --packet with a NEWER session (restart)--> ALIVE
"""

import threading
import time
from dataclasses import dataclass, field

from network.discovery import discovery_targets
from network.packet import Packet, PacketError, encode_json
from network.protocol import MsgType, Stream
from reliability.retransmission import RTOEstimator
from utils.helpers import is_hex

ALIVE, SUSPECT, DEAD, LEFT = "ALIVE", "SUSPECT", "DEAD", "LEFT"
GOSSIP_BATCH = 15


@dataclass
class PeerInfo:
    peer_id: str
    nick: str
    ip: str
    port: int
    session: int
    status: str = ALIVE
    last_seen: float = 0.0
    first_seen: float = 0.0
    rto: RTOEstimator = field(default_factory=RTOEstimator)
    last_file_list_req: float = 0.0
    last_inventory_req: float = 0.0

    @property
    def addr(self) -> tuple[str, int]:
        return (self.ip, self.port)

    @property
    def usable(self) -> bool:
        return self.status in (ALIVE, SUSPECT)


class Membership:
    def __init__(self, node) -> None:
        self.node = node
        self.cfg = node.cfg
        self.log = node.log
        self.peers: dict[str, PeerInfo] = {}
        self.lock = threading.RLock()
        self.last_change = time.perf_counter()
        self._last_heartbeat = 0.0
        self._last_gossip = 0.0
        self._joined = threading.Event()
        self._pending_joins: dict[tuple[str, int], float] = {}   # address -> last JOIN time

    # ---- queries -----------------------------------------------------------
    def get(self, peer_id: str) -> PeerInfo | None:
        with self.lock:
            return self.peers.get(peer_id)

    def alive_peers(self) -> list[PeerInfo]:
        with self.lock:
            return [p for p in self.peers.values() if p.usable]

    def by_name(self, text: str) -> PeerInfo | None:
        """Find a peer by nickname (case-insensitive) or peer-ID prefix."""
        text = text.lower()
        with self.lock:
            candidates = sorted(self.peers.values(), key=lambda p: (not p.usable, -p.session))
            for peer in candidates:
                if peer.nick.lower() == text:
                    return peer
            for peer in candidates:
                if peer.peer_id.startswith(text):
                    return peer
        return None

    def nick_of(self, peer_id: str) -> str:
        if peer_id == self.node.peer_id:
            return self.node.cfg.name
        peer = self.get(peer_id)
        return peer.nick if peer else peer_id[:6]

    # ---- sending helpers ---------------------------------------------------
    def _self_info(self) -> dict:
        return {"n": self.cfg.name, "ip": self.node.advertise_ip, "p": self.node.port}

    def _send_raw(self, msg_type: int, addr, payload: dict, dest_session: int = 0) -> None:
        pkt = Packet(msg_type=msg_type, sender_id=self.node.peer_bytes, sender_session=self.node.session,
                     dest_session=dest_session, stream_id=Stream.UNSEQUENCED, payload=encode_json(payload))
        self.node.transport.send(pkt, addr)

    def send_join(self, addr) -> None:
        self._pending_joins[addr] = time.perf_counter()
        self._send_raw(MsgType.JOIN, addr, self._self_info())

    # ---- startup: discovery and bootstrap -----------------------------------
    def start_joining(self) -> None:
        threading.Thread(target=self._join_worker, name="join", daemon=True).start()

    def _join_worker(self) -> None:
        targets = discovery_targets(self.cfg, self.node.port)
        for _ in range(3):
            for addr in targets:
                self._send_raw(MsgType.DISCOVER, addr, self._self_info())
            time.sleep(0.3)
        bootstraps = []
        for text in self.cfg.bootstrap:
            host, _, port = text.rpartition(":")
            bootstraps.append((host, int(port)))
        for attempt in range(self.cfg.join_max_retries):
            if self._joined.is_set() or not self.node.running:
                break
            for addr in bootstraps:
                self.send_join(addr)
            if not bootstraps:
                break
            time.sleep(self.cfg.join_retry_interval)
        if bootstraps and not self._joined.is_set():
            self.node.emit("warning", text="Bootstrap peer did not answer. Running alone; "
                                           "other peers can still join this peer.")

    # ---- packet handling ----------------------------------------------------
    def check_session(self, pkt: Packet, addr) -> str:
        """Session freshness check applied to every packet before dispatch.
        Returns 'ok', 'stale', 'unknown' or 'restarted'."""
        sender = pkt.sender_hex
        with self.lock:
            peer = self.peers.get(sender)
            if peer is None:
                return "unknown"
            if pkt.sender_session < peer.session:
                return "stale"
            if pkt.sender_session > peer.session:
                return "restarted"
            if peer.status == LEFT:
                return "stale"
            return "ok"

    def touch(self, pkt: Packet, addr) -> None:
        """Any valid packet from a known peer is fresh evidence it is alive."""
        revived = None
        with self.lock:
            peer = self.peers.get(pkt.sender_hex)
            if peer is None:
                return
            peer.last_seen = time.perf_counter()
            if peer.status in (SUSPECT, DEAD):
                old = peer.status
                peer.status = ALIVE
                revived = (peer, old)
                if old == DEAD:
                    self.last_change = time.perf_counter()
        if revived:
            peer, old = revived
            self.node.emit("peer_alive", peer=peer.nick, pid=peer.peer_id, was=old)
            if old == DEAD:
                self.node.on_peer_up(peer, restarted=False)

    def add_or_update(self, peer_id: str, nick: str, ip: str, port: int, session: int,
                      direct: bool) -> PeerInfo | None:
        """Insert/refresh a peer. direct=True means the packet came from that
        peer itself (fresh evidence); gossip never marks a peer alive."""
        if peer_id == self.node.peer_id or not is_hex(peer_id, 16):
            return None
        event = None
        with self.lock:
            peer = self.peers.get(peer_id)
            now = time.perf_counter()
            if peer is None:
                if not direct:
                    return None
                peer = PeerInfo(peer_id, nick, ip, port, session, ALIVE, now, now,
                                RTOEstimator(self.cfg.initial_rto, self.cfg.min_rto, self.cfg.max_rto))
                self.peers[peer_id] = peer
                self.last_change = now
                event = ("new", peer)
            elif session > peer.session and direct:
                peer.session, peer.nick, peer.ip, peer.port = session, nick, ip, port
                peer.status, peer.last_seen = ALIVE, now
                peer.rto = RTOEstimator(self.cfg.initial_rto, self.cfg.min_rto, self.cfg.max_rto)
                self.last_change = now
                event = ("restart", peer)
            elif session == peer.session and direct:
                peer.nick, peer.ip, peer.port = nick, ip, port
        if event:
            kind, peer = event
            self.node.on_peer_up(peer, restarted=(kind == "restart"))
        return peer

    def handle(self, pkt: Packet, addr) -> None:
        """Handle membership message types (stream 0)."""
        try:
            data = pkt.json()
        except PacketError:
            self.node.stats.inc("malformed")
            return
        mtype = pkt.msg_type
        nick = str(data.get("n", "?"))[:32]
        port = data.get("p", addr[1]) if isinstance(data.get("p"), int) else addr[1]
        ip = addr[0]                      # the address we actually heard it from
        if mtype == MsgType.DISCOVER:
            self._send_raw(MsgType.DISCOVER_REPLY, addr, self._self_info())
        elif mtype == MsgType.DISCOVER_REPLY:
            if self.get(pkt.sender_hex) is None:
                self.send_join((ip, port))
        elif mtype == MsgType.JOIN:
            peer = self.add_or_update(pkt.sender_hex, nick, ip, port, pkt.sender_session, direct=True)
            if peer:
                reply = self._self_info()
                reply["peers"] = self._peer_entries(exclude=peer.peer_id)[:GOSSIP_BATCH]
                self._send_raw(MsgType.JOIN_ACK, peer.addr, reply, peer.session)
        elif mtype == MsgType.JOIN_ACK:
            peer = self.add_or_update(pkt.sender_hex, nick, ip, port, pkt.sender_session, direct=True)
            if peer:
                self._joined.set()
                self._pending_joins.pop(addr, None)
                self._learn_from_gossip(data.get("peers", []), addr)
        elif mtype == MsgType.PEER_LIST:
            self._learn_from_gossip(data.get("peers", []), addr)
        elif mtype == MsgType.HEARTBEAT:
            peer = self.get(pkt.sender_hex)
            if peer is None:
                # heard from someone we do not know (e.g. we restarted): introduce ourselves
                self.send_join(addr)
                return
            self.node.on_heartbeat(peer, data)
        elif mtype == MsgType.LEAVE:
            self._mark(pkt.sender_hex, LEFT, "left the group")

    def _learn_from_gossip(self, entries, gossiper_addr) -> None:
        if not isinstance(entries, list):
            return
        for entry in entries[:64]:
            try:
                peer_id, nick, ip, port, session = entry
                port, session = int(port), int(session)
            except (TypeError, ValueError):
                continue
            if peer_id == self.node.peer_id or not is_hex(str(peer_id), 16):
                continue
            # a loopback address in gossip from another machine means "same host as the gossiper"
            if str(ip).startswith("127.") and not gossiper_addr[0].startswith("127."):
                ip = gossiper_addr[0]
            known = self.get(peer_id)
            if known is not None and (session <= known.session):
                continue      # nothing new; never resurrect DEAD/LEFT from gossip
            # Unknown peer, or a newer session: contact it directly. It is only
            # added once it answers us itself (fresh evidence).
            last = self._pending_joins.get((ip, port), 0.0)
            if time.perf_counter() - last > 2.0:
                self.send_join((ip, port))

    def _peer_entries(self, exclude: str | None = None) -> list:
        with self.lock:
            out = []
            for p in self.peers.values():
                if p.status == ALIVE and p.peer_id != exclude:
                    ip = p.ip if not p.ip.startswith("127.") else self.node.advertise_ip_for_gossip(p)
                    out.append([p.peer_id, p.nick, ip, p.port, p.session])
            return out

    # ---- periodic work -----------------------------------------------------------
    def tick(self) -> None:
        now = time.perf_counter()
        changes = []
        with self.lock:
            for peer in self.peers.values():
                silence = now - peer.last_seen
                if peer.status == ALIVE and silence > self.cfg.suspect_timeout:
                    peer.status = SUSPECT
                    changes.append((peer, SUSPECT))
                elif peer.status == SUSPECT and silence > self.cfg.dead_timeout:
                    changes.append((peer, DEAD))
        for peer, state in changes:
            if state == SUSPECT:
                self.node.emit("peer_suspect", peer=peer.nick, pid=peer.peer_id)
            else:
                self._mark(peer.peer_id, DEAD, "stopped responding (no heartbeat for "
                           f"{self.cfg.dead_timeout:.0f}s)")
        if now - self._last_heartbeat >= self.cfg.heartbeat_interval:
            self._last_heartbeat = now
            payload = self.node.heartbeat_payload()
            for peer in self.alive_peers():
                self._send_raw(MsgType.HEARTBEAT, peer.addr, payload, peer.session)
        if now - self._last_gossip >= self.cfg.peer_list_interval:
            self._last_gossip = now
            entries = self._peer_entries()
            for peer in self.alive_peers():
                visible = [e for e in entries if e[0] != peer.peer_id]
                for i in range(0, len(visible), GOSSIP_BATCH):
                    self._send_raw(MsgType.PEER_LIST, peer.addr, {"peers": visible[i:i + GOSSIP_BATCH]},
                                   peer.session)

    def _mark(self, peer_id: str, status: str, reason: str) -> None:
        with self.lock:
            peer = self.peers.get(peer_id)
            if peer is None or peer.status == status or peer.status in (DEAD, LEFT) and status == DEAD:
                return
            peer.status = status
            self.last_change = time.perf_counter()
        self.node.on_peer_down(peer, status, reason)

    def leave(self) -> None:
        for _ in range(3):
            for peer in self.alive_peers():
                self._send_raw(MsgType.LEAVE, peer.addr, {"reason": "user"}, peer.session)
            time.sleep(0.05)
