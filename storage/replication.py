"""Distributed storage maintenance: initial distribution, take-over by new
peers, repair after failures and safe removal of surplus replicas
(PROTOCOL.md 9.3).

Every peer runs the same loop independently; there is no coordinator:

  1. compute the intended placement (HRW + cap) from the current membership
  2. PULL every chunk I am intended to hold but do not have
     (from a peer with a verified replica, otherwise from the owner's seed)
  3. DELETE a chunk I hold but am no longer intended for, but only after
     every intended holder has *confirmed* (announced) that it has it.

Because only an intended holder ever pulls a chunk, exactly one peer repairs
each missing replica (deterministic repair ownership, no duplicate work).
"""

import threading
import time

from network.protocol import MsgType
from storage.placement import place_file


class ReplicationManager:
    def __init__(self, node) -> None:
        self.node = node
        self.cfg = node.cfg
        self.lock = threading.Lock()
        self.in_progress: set[tuple[str, int]] = set()
        self.failed_at: dict[tuple[str, int], float] = {}
        self.pending_requests: dict[tuple[str, str], set] = {}   # (requester pid, fid) -> chunks
        self.last_report: dict = {}
        self.repairs = 0
        self._last_run = 0.0

    # ---- placement --------------------------------------------------------------------
    def eligible_peers(self) -> list[str]:
        return sorted([self.node.peer_id] + [p.peer_id for p in self.node.membership.alive_peers()])

    def placement(self, meta) -> tuple[list[list[str]], bool]:
        return place_file(meta.fid, meta.nc, self.eligible_peers(), self.cfg.replication_factor)

    # ---- main loop ---------------------------------------------------------------------
    def tick(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_run < self.cfg.replication_interval:
            return
        if now - self.node.membership.last_change < self.cfg.stabilization_delay:
            return     # membership is still changing: wait, avoid needless chunk movement
        self._last_run = now
        me = self.node.peer_id
        for meta in self.node.catalog.all():
            placement, _degraded = self.placement(meta)
            for index, intended in enumerate(placement):
                key = (meta.fid, index)
                held = self.node.store.has(meta.fid, index)
                if me in intended and not held:
                    self._pull(meta, index)
                elif held and me not in intended:
                    self._maybe_drop(meta, index, intended)

    def _pull(self, meta, index: int) -> None:
        key = (meta.fid, index)
        with self.lock:
            if key in self.in_progress or len(self.in_progress) >= self.cfg.max_replication_pulls:
                return
            if time.monotonic() - self.failed_at.get(key, 0.0) < 3.0:
                return
        if self.node.store_seed_locally(meta, index):   # I own the original file: local copy
            return
        sources = self.node.alive_holders(meta.fid, index)
        kind = "have"
        if not sources:
            sources = self.node.alive_holders(meta.fid, index, kind="seed")
            kind = "seed"
        if not sources:
            return          # no replica anywhere right now; /chunks reports UNAVAILABLE
        source = min(sources, key=lambda pid: (self.node.rtt_of(pid), pid))
        with self.lock:
            self.in_progress.add(key)
        self.node.fetches.start(meta, index, source, "replicate", self._on_pulled, src_kind=kind)

    def _on_pulled(self, fetch, ok: bool, reason: str, data: bytes | None) -> None:
        key = (fetch.meta.fid, fetch.index)
        stored = ok and self.node.store.store(fetch.meta.fid, fetch.index, data)
        with self.lock:
            self.in_progress.discard(key)
            if not stored:
                self.failed_at[key] = time.monotonic()
        self._last_run = 0.0          # a pull slot is free: run the loop again soon
        nick = self.node.membership.nick_of(fetch.source_id)
        if stored:
            self.node.stats.inc("replicas_stored")
            repair = fetch.src_kind == "have"
            if repair:
                self.repairs += 1
                self.node.stats.inc("repairs")
            self.node.emit("replica_stored", file=fetch.meta.name, chunk=fetch.index, peer=nick,
                           kind="repair/rebalance" if repair else "initial distribution")
            self.node.announce_inventory()
            self._report_completion(fetch.meta.fid)
        else:
            self.node.log.info("replication pull of %s/%d from %s failed: %s",
                               fetch.meta.name, fetch.index, nick, reason)

    def _maybe_drop(self, meta, index: int, intended: list[str]) -> None:
        """Remove a surplus replica only when all intended holders confirmed theirs."""
        for pid in intended:
            if pid == self.node.peer_id:
                return
            peer = self.node.membership.get(pid)
            if peer is None or not peer.usable:
                return
            if (meta.fid, index) not in self.node.inventory.chunks_of(pid):
                return
        self.node.store.delete(meta.fid, index)
        self.node.emit("replica_removed", file=meta.name, chunk=index,
                       text="surplus replica removed after new holders confirmed theirs")
        self.node.announce_inventory()

    # ---- REPLICATE_REQUEST / REPLICATE_COMPLETE -----------------------------------------
    def on_replicate_request(self, peer_id: str, data: dict) -> None:
        fid, chunks = data.get("fid"), data.get("chunks", [])
        if not isinstance(fid, str) or not isinstance(chunks, list):
            return
        with self.lock:
            self.pending_requests[(peer_id, fid)] = {c for c in chunks if isinstance(c, int)}
        self._report_completion(fid)
        self._last_run = 0.0          # run the loop at the next tick

    def _report_completion(self, fid: str) -> None:
        with self.lock:
            items = [(k, v) for k, v in self.pending_requests.items() if k[1] == fid]
        for (peer_id, _), chunks in items:
            if all(self.node.store.has(fid, c) for c in chunks):
                with self.lock:
                    self.pending_requests.pop((peer_id, fid), None)
                self.node.send_control(peer_id, MsgType.REPLICATE_COMPLETE, {"fid": fid, "chunks": sorted(chunks)})

    # ---- reporting ------------------------------------------------------------------------
    def health(self, meta) -> list[dict]:
        """Per-chunk view: intended holders vs confirmed holders."""
        placement, degraded = self.placement(meta)
        rows = []
        for index in range(meta.nc):
            confirmed = self.node.alive_holders(meta.fid, index, include_self=True)
            count = len(confirmed)
            rf = self.cfg.replication_factor
            status = "Healthy" if count >= rf else ("Degraded" if count > 0 else "UNAVAILABLE")
            rows.append({"chunk": index, "intended": placement[index], "confirmed": confirmed,
                         "status": status, "degraded_placement": degraded})
        return rows
