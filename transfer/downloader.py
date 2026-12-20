"""User downloads (/get): multi-source, parallel, fault tolerant.

One coordinator thread per download runs this loop every 0.2 s:

    for each chunk that is not done and not in progress:
        choose the best source among ALIVE peers that have a verified replica
        (fewest active transfers -> fewest failures -> lowest RTT),
        at most `max_per_source` chunks from one source at the same time,
        at most `max_parallel_chunks` chunks in flight in total
    start a ChunkFetch for it

When a fetch fails (timeout / NACK / hash mismatch / source died) the source
is excluded for that chunk, the packets already received are kept, and the
chunk goes back to "pending", so the next loop iteration re-assigns it to
another replica. Verified chunks are never thrown away.
"""

import os
import shutil
import threading
import time

from storage.hashing import sha256_file
from utils.helpers import atomic_write_bytes, safe_filename

PENDING, ACTIVE, DONE = "pending", "active", "done"


class Download:
    def __init__(self, manager, download_id: str, meta, remote_only: bool) -> None:
        self.manager = manager
        self.node = manager.node
        self.id = download_id
        self.meta = meta
        self.remote_only = remote_only
        self.status = [PENDING] * meta.nc
        self.chunk_source: list[str | None] = [None] * meta.nc
        self.failed_sources: dict[int, set] = {i: set() for i in range(meta.nc)}
        self.partial: dict[int, dict] = {}
        self.active: dict[int, object] = {}
        self.source_failures: dict[str, int] = {}
        self.rounds = 0
        self.state = "running"
        self.error = ""
        self.started = time.monotonic()
        self.started_wall = time.time()
        self.finished_at: float | None = None
        self.bytes_received = 0
        self.retransmitted_packets = 0
        self.replica_switches = 0
        self.failures: list[dict] = []
        self.sources_used: dict[str, int] = {}
        self.overlap_sources: set[str] = set()       # sources active at the same time as another
        self.result_path = ""
        self.sha_ok = False
        self.lock = threading.Lock()
        self.cv = threading.Condition(self.lock)
        self.partial_dir = os.path.join(self.node.root, "downloads", ".partial", meta.fid)
        self._last_progress = 0.0
        self._no_source_since: float | None = None

    # ---- helpers -------------------------------------------------------------------
    def done_count(self) -> int:
        return sum(1 for s in self.status if s == DONE)

    def percent(self) -> float:
        return 100.0 * self.done_count() / self.meta.nc

    def active_sources(self) -> list[str]:
        with self.lock:
            return sorted({self.node.membership.nick_of(f.source_id) for f in self.active.values()})

    def elapsed(self) -> float:
        return (self.finished_at or time.monotonic()) - self.started

    # ---- main loop -----------------------------------------------------------------
    def run(self) -> None:
        os.makedirs(self.partial_dir, exist_ok=True)
        self._reuse_local_chunks()
        self.node.emit("download_started", id=self.id, file=self.meta.name, chunks=self.meta.nc,
                       size=self.meta.size, already=self.done_count())
        with self.lock:
            while self.state == "running":
                if all(s == DONE for s in self.status):
                    break
                self._schedule()
                self._maybe_progress()
                self.cv.wait(timeout=0.2)
        if self.state == "running":
            self._assemble()
        self.manager.finished(self)

    def _reuse_local_chunks(self) -> None:
        """Copy chunks that this peer already stores and verified (unless --remote)."""
        if self.remote_only:
            return
        for index in range(self.meta.nc):
            if self.node.store.has(self.meta.fid, index):
                data = self.node.store.read(self.meta.fid, index)
                if data is not None:
                    atomic_write_bytes(self._part_path(index), data)
                    self.status[index] = DONE
                    self.chunk_source[index] = "local"

    def _part_path(self, index: int) -> str:
        return os.path.join(self.partial_dir, f"{index}.part")

    def _schedule(self) -> None:
        """Assign pending chunks to sources. Called with self.lock held."""
        cfg = self.node.cfg
        load: dict[str, int] = {}
        for fetch in self.active.values():
            load[fetch.source_id] = load.get(fetch.source_id, 0) + 1
        stuck = []
        for index in range(self.meta.nc):
            if len(self.active) >= cfg.max_parallel_chunks:
                break
            if self.status[index] != PENDING:
                continue
            holders = self.node.alive_holders(self.meta.fid, index)
            candidates = [pid for pid in holders if pid not in self.failed_sources[index]
                          and load.get(pid, 0) < cfg.max_per_source]
            usable_holders = [pid for pid in holders if pid not in self.failed_sources[index]]
            if not usable_holders and self._use_local_copy(index):
                continue
            if not candidates:
                if holders and all(pid in self.failed_sources[index] for pid in holders):
                    stuck.append(index)
                elif not holders:
                    stuck.append(index)
                continue
            source = min(candidates, key=lambda pid: (self.source_failures.get(pid, 0), load.get(pid, 0),
                                                      self.node.rtt_of(pid), pid))
            self._start_fetch(index, source)
            load[source] = load.get(source, 0) + 1
        self._handle_stuck(stuck)

    def _handle_stuck(self, stuck: list[int]) -> None:
        if not stuck or self.active:
            self._no_source_since = None if not stuck else self._no_source_since
            return
        now = time.monotonic()
        if self._no_source_since is None:
            self._no_source_since = now
            return
        if now - self._no_source_since < 2.0:
            return
        self._no_source_since = now
        self.rounds += 1
        if self.rounds > self.node.cfg.max_chunk_rounds:
            names = ", ".join(str(i) for i in stuck)
            self.state = "failed"
            self.error = f"no replica could supply chunk(s) {names}"
            return
        for index in stuck:                      # give previously failed sources another chance
            self.failed_sources[index].clear()
        self.node.emit("recovery", id=self.id, text=f"Retry round {self.rounds}: waiting for replicas "
                                                    f"of chunk(s) {stuck}")

    def _use_local_copy(self, index: int) -> bool:
        """--remote mode fallback: if no remote replica can serve this chunk but a
        verified copy is stored on this peer, use it rather than waiting."""
        if not self.node.store.has(self.meta.fid, index):
            return False
        data = self.node.store.read(self.meta.fid, index)
        if data is None:
            return False
        atomic_write_bytes(self._part_path(index), data)
        self.status[index] = DONE
        self.chunk_source[index] = "local"
        self.node.emit("chunk_verified", id=self.id, chunk=index, peer="local (no remote replica left)", ms=0)
        return True

    def _start_fetch(self, index: int, source: str) -> None:
        self.status[index] = ACTIVE
        self.chunk_source[index] = source
        if self.active:
            others = {f.source_id for f in self.active.values()} - {source}
            if others:
                self.overlap_sources.update(others | {source})
        prefill = self.partial.pop(index, {})
        fetch = self.node.fetches.start(self.meta, index, source, "download", self._on_fetch_done,
                                        prefill=prefill)
        self.active[index] = fetch
        resumed = f" (resuming at packet {fetch.start})" if fetch.start else ""
        self.node.emit("chunk_receiving", id=self.id, chunk=index,
                       peer=self.node.membership.nick_of(source), text=resumed)

    def _on_fetch_done(self, fetch, ok: bool, reason: str, data: bytes | None) -> None:
        source_nick = self.node.membership.nick_of(fetch.source_id)
        if ok:
            atomic_write_bytes(self._part_path(fetch.index), data)
        with self.lock:
            if self.active.get(fetch.index) is fetch:
                del self.active[fetch.index]
            if self.state != "running":
                return
            self.retransmitted_packets += fetch.retransmitted_seen
            if ok:
                self.status[fetch.index] = DONE
                self.bytes_received += len(data)
                self.sources_used[source_nick] = self.sources_used.get(source_nick, 0) + 1
            else:
                self.status[fetch.index] = PENDING
                self.failed_sources[fetch.index].add(fetch.source_id)
                self.source_failures[fetch.source_id] = self.source_failures.get(fetch.source_id, 0) + 1
                if fetch.packets:
                    self.partial[fetch.index] = dict(fetch.packets)
                self.replica_switches += 1
                self.failures.append({"chunk": fetch.index, "peer": source_nick, "reason": reason,
                                      "t": time.time()})
            self.cv.notify_all()
        if ok:
            self.node.emit("chunk_verified", id=self.id, chunk=fetch.index, peer=source_nick,
                           ms=round(1000 * (time.monotonic() - fetch.started), 1))
        else:
            self.node.stats.inc("replica_switches")
            alternates = [self.node.membership.nick_of(p) for p in self.node.alive_holders(self.meta.fid, fetch.index)
                          if p != fetch.source_id]
            self.node.emit("transfer_failure", id=self.id, chunk=fetch.index, peer=source_nick,
                           reason=reason, kept=len(fetch.packets), total=fetch.total,
                           alternates=alternates)

    def _maybe_progress(self) -> None:
        now = time.monotonic()
        if now - self._last_progress < 1.0:
            return
        self._last_progress = now
        elapsed = max(1e-6, now - self.started)
        self.node.emit("download_progress", id=self.id, file=self.meta.name, percent=round(self.percent(), 1),
                       done=self.done_count(), total=self.meta.nc,
                       sources=sorted({self.node.membership.nick_of(f.source_id) for f in self.active.values()}),
                       speed_kib=round(self.bytes_received / 1024 / elapsed, 1), elapsed=round(elapsed, 1),
                       retx=self.retransmitted_packets, remaining=self.meta.nc - self.done_count())

    # ---- completion ---------------------------------------------------------------------
    def _assemble(self) -> None:
        self.finished_at = time.monotonic()
        downloads = os.path.join(self.node.root, "downloads")
        final_path = os.path.join(downloads, safe_filename(self.meta.name))
        tmp_path = final_path + ".tmp"
        try:
            with open(tmp_path, "wb") as out:
                for index in range(self.meta.nc):
                    with open(self._part_path(index), "rb") as part:
                        out.write(part.read())
            digest = sha256_file(tmp_path)
            self.sha_ok = digest == self.meta.fid
            if not self.sha_ok:
                os.remove(tmp_path)
                self.state = "failed"
                self.error = "whole-file SHA-256 mismatch"
                return
            os.replace(tmp_path, final_path)
            shutil.rmtree(self.partial_dir, ignore_errors=True)
            self.result_path = final_path
            self.state = "complete"
        except OSError as exc:
            self.state = "failed"
            self.error = f"file error: {exc}"

    def cancel(self) -> None:
        with self.lock:
            if self.state == "running":
                self.state = "cancelled"
                self.cv.notify_all()
        self.node.fetches.cancel_where(lambda f: f.callback == self._on_fetch_done)

    def wake(self) -> None:
        with self.lock:
            self.cv.notify_all()

    def summary(self) -> dict:
        elapsed = self.elapsed()
        remote_bytes = self.bytes_received
        return {
            "id": self.id, "file": self.meta.name, "fid": self.meta.fid, "state": self.state,
            "error": self.error, "size": self.meta.size, "chunks": self.meta.nc,
            "done": self.done_count(), "seconds": round(elapsed, 3),
            "remote_bytes": remote_bytes,
            "goodput_mbps": round(remote_bytes * 8 / (elapsed * 1e6), 3) if elapsed > 0 else 0.0,
            "sources": self.sources_used, "overlap_sources": sorted(
                self.node.membership.nick_of(p) for p in self.overlap_sources),
            "local_chunks": sum(1 for s in self.chunk_source if s == "local"),
            "replica_switches": self.replica_switches, "retransmitted_packets": self.retransmitted_packets,
            "failures": self.failures, "sha_ok": self.sha_ok, "path": self.result_path,
            "started_wall": self.started_wall,
        }


class DownloadManager:
    def __init__(self, node) -> None:
        self.node = node
        self.downloads: dict[str, Download] = {}
        self.lock = threading.Lock()
        self._counter = 0

    def start(self, meta, remote_only: bool = False) -> Download:
        with self.lock:
            self._counter += 1
            download = Download(self, f"d{self._counter}", meta, remote_only)
            self.downloads[download.id] = download
        threading.Thread(target=download.run, name=f"download-{download.id}", daemon=True).start()
        return download

    def finished(self, download: Download) -> None:
        summary = download.summary()
        if download.state == "complete":
            self.node.stats.inc("downloads_completed")
            self.node.emit("download_complete", **summary)
        elif download.state == "cancelled":
            self.node.emit("download_cancelled", id=download.id, file=download.meta.name)
        else:
            self.node.stats.inc("downloads_failed")
            self.node.emit("download_failed", **summary)

    def get(self, download_id: str) -> Download | None:
        with self.lock:
            return self.downloads.get(download_id)

    def all(self) -> list[Download]:
        with self.lock:
            return list(self.downloads.values())

    def wake_all(self) -> None:
        for download in self.all():
            download.wake()

    def active_count(self) -> int:
        return sum(1 for d in self.all() if d.state == "running")
