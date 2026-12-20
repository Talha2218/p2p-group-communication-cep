"""Command processing, independent of how results are shown.

Every command returns a dict. The interactive CLI renders that dict with Rich
tables; the --json mode (used by automated tests and experiments) prints it
as one JSON line. So tests exercise exactly the same code a user does.
"""

import glob
import os
import shlex
import time

from network.impairment import ALL_CATEGORIES
from network.membership import ALIVE
from storage.hashing import sha256_file
from utils.helpers import human_size

HELP = [
    ("/help", "show this help"),
    ("/peers", "membership table"),
    ("/status", "summary of this peer"),
    ("/chat <message>", "group message (plain text without / also works)"),
    ("/msg <peer> <message>", "private message to one peer"),
    ("/history [n]", "last n chat messages"),
    ("/share <path>", "share a file (quotes allowed for spaces)"),
    ("/shareall <folder>", "share every file in a folder"),
    ("/files", "distributed file catalog"),
    ("/fileinfo <file>", "metadata of one file"),
    ("/chunks [file]", "chunk -> replica locations (all files if omitted)"),
    ("/replicas <file>", "intended vs confirmed replica holders"),
    ("/get <file> [--remote]", "download (--remote: do not reuse local chunks)"),
    ("/downloads", "list downloads"),
    ("/cancel <download_id>", "cancel a running download"),
    ("/storage", "chunks stored on this peer"),
    ("/stats", "packet / transfer statistics"),
    ("/network", "socket, addresses and impairment settings"),
    ("/verify <file>", "verify local chunks and downloaded copy with SHA-256"),
    ("/ping <peer>", "measure round-trip time"),
    ("/loss <pct> [cats]", "simulated loss, cats = data,ack,chat,control"),
    ("/impair k=v ...", "loss= dup= delay= reorder= corrupt= cats="),
    ("/ratelimit <KiB/s>", "upload rate limit (0 = unlimited)"),
    ("/window <packets>", "Selective Repeat window for new transfers"),
    ("/resetstats", "zero all counters (used by experiments)"),
    ("/corrupt <file> <chunk>", "TEST AID: damage a locally stored chunk"),
    ("/clear", "clear the screen"),
    ("/leave", "leave gracefully (LEAVE to all) and exit"),
    ("/exit", "same as /leave"),
]


class CommandError(Exception):
    pass


def split_args(text: str) -> list[str]:
    """Split respecting quotes but keeping Windows backslashes."""
    parts = shlex.split(text, posix=False)
    return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]


class CommandProcessor:
    def __init__(self, node) -> None:
        self.node = node

    def execute(self, line: str) -> tuple[str, dict]:
        line = line.strip()
        if not line:
            return "noop", {}
        if not line.startswith("/"):
            return "chat", self.cmd_chat(line)
        name, _, rest = line[1:].partition(" ")
        name = name.lower()
        handler = getattr(self, f"cmd_{name}", None)
        if handler is None:
            raise CommandError(f"Unknown command /{name}. Type /help.")
        return name, handler(rest.strip())

    # ---- helpers --------------------------------------------------------------------
    def _file(self, text: str):
        if not text:
            raise CommandError("Please give a file name or file ID.")
        meta = self.node.catalog.find(text)
        if meta is None:
            raise CommandError(f"No unique file matches '{text}'. See /files.")
        return meta

    def _peer(self, text: str):
        peer = self.node.membership.by_name(text)
        if peer is None:
            raise CommandError(f"Unknown peer '{text}'. See /peers.")
        return peer

    def _nick(self, pid: str) -> str:
        return self.node.membership.nick_of(pid)

    # ---- general ------------------------------------------------------------------------
    def cmd_help(self, _rest: str) -> dict:
        return {"commands": HELP}

    def cmd_clear(self, _rest: str) -> dict:
        return {}

    def cmd_peers(self, _rest: str) -> dict:
        now = time.perf_counter()
        rows = [{"nick": self.node.cfg.name + " (me)", "pid": self.node.peer_id, "ip": self.node.advertise_ip,
                 "port": self.node.port, "session": self.node.session, "status": "SELF", "last_seen": 0.0,
                 "chunks": len(self.node.store.snapshot()[1])}]
        with self.node.membership.lock:
            peers = list(self.node.membership.peers.values())
        for p in sorted(peers, key=lambda p: p.nick):
            rows.append({"nick": p.nick, "pid": p.peer_id, "ip": p.ip, "port": p.port, "session": p.session,
                         "status": p.status, "last_seen": round(now - p.last_seen, 1),
                         "chunks": len(self.node.inventory.chunks_of(p.peer_id)),
                         "rtt_ms": round(p.rto.srtt * 1000, 3) if p.rto.srtt is not None else None})
        return {"peers": rows, "alive": len(self.node.membership.alive_peers()) + 1}

    def cmd_status(self, _rest: str) -> dict:
        n = self.node
        return {"name": n.cfg.name, "pid": n.peer_id, "session": n.session, "addr": f"{n.advertise_ip}:{n.port}",
                "uptime_s": round(time.perf_counter() - n.started_at, 1),
                "alive_peers": len(n.membership.alive_peers()), "files": len(n.catalog.all()),
                "chunks_stored": len(n.store.snapshot()[1]), "storage": human_size(n.store.total_bytes()),
                "uploads": n.uploader.active_count(), "downloads": n.downloads.active_count(),
                "replication_pulls": n.fetches.active_count("replicate"),
                "impairment": n.transport.impairment.settings.describe(),
                "rate_limit_kib": n.uploader.bucket.rate / 1024}

    # ---- chat ------------------------------------------------------------------------------
    def cmd_chat(self, rest: str) -> dict:
        if not rest:
            raise CommandError("Usage: /chat <message>")
        count = self.node.chat.send_group(rest)
        return {"text": rest, "recipients": count}

    def cmd_msg(self, rest: str) -> dict:
        target, _, text = rest.partition(" ")
        if not target or not text.strip():
            raise CommandError("Usage: /msg <peer> <message>")
        peer = self._peer(target)
        if not peer.usable:
            raise CommandError(f"{peer.nick} is {peer.status}; message not sent.")
        self.node.chat.send_private(peer, text.strip())
        return {"to": peer.nick, "text": text.strip()}

    def cmd_history(self, rest: str) -> dict:
        count = int(rest) if rest.isdigit() else 30
        return {"messages": self.node.chat.history.last(count)}

    # ---- files -------------------------------------------------------------------------
    def cmd_share(self, rest: str) -> dict:
        args = split_args(rest)
        if not args:
            raise CommandError('Usage: /share "C:\\path\\to\\file"')
        path = os.path.expanduser(" ".join(args) if len(args) > 1 and not os.path.exists(args[0]) else args[0])
        if not os.path.isfile(path):
            raise CommandError(f"File not found: {path}")
        meta = self.node.share_file(path)
        return {"file": meta.name, "fid": meta.fid, "size": meta.size, "chunks": meta.nc}

    def cmd_shareall(self, rest: str) -> dict:
        args = split_args(rest)
        folder = args[0] if args else os.path.join(self.node.root, "shared")
        files = sorted(f for f in glob.glob(os.path.join(folder, "*")) if os.path.isfile(f))
        if not files:
            raise CommandError(f"No files in {folder}")
        shared = [self.node.share_file(f).name for f in files]
        return {"shared": shared, "folder": folder}

    def cmd_files(self, _rest: str) -> dict:
        rows = []
        for meta in self.node.catalog.all():
            health = self.node.replication.health(meta)
            available = sum(1 for h in health if h["confirmed"])
            healthy = sum(1 for h in health if h["status"] == "Healthy")
            rows.append({"fid": meta.fid, "name": meta.name, "size": meta.size, "owner": meta.oname,
                         "chunks": meta.nc, "available": available, "healthy": healthy})
        return {"files": rows}

    def cmd_fileinfo(self, rest: str) -> dict:
        meta = self._file(rest)
        data = meta.to_dict()
        data["owner_nick"] = meta.oname
        data["seed_here"] = meta.fid in self.node.store.seeds
        return {"meta": data}

    def cmd_chunks(self, rest: str) -> dict:
        metas = [self._file(rest)] if rest else self.node.catalog.all()
        files = []
        for meta in metas:
            rows = []
            for h in self.node.replication.health(meta):
                rows.append({"chunk": h["chunk"], "size": meta.chunk_len(h["chunk"]),
                             "holders": sorted(self._nick(p) for p in h["confirmed"]), "status": h["status"]})
            files.append({"file": meta.name, "fid": meta.fid, "size": meta.size, "chunks": meta.nc,
                          "rf": self.node.cfg.replication_factor, "rows": rows})
        return {"files": files}

    def cmd_replicas(self, rest: str) -> dict:
        meta = self._file(rest)
        rows = []
        for h in self.node.replication.health(meta):
            rows.append({"chunk": h["chunk"], "intended": [self._nick(p) for p in h["intended"]],
                         "confirmed": sorted(self._nick(p) for p in h["confirmed"]), "status": h["status"]})
        degraded = bool(self.node.replication.health(meta)[0]["degraded_placement"]) if meta.nc else False
        return {"file": meta.name, "rows": rows, "degraded_placement": degraded}

    def cmd_get(self, rest: str) -> dict:
        args = split_args(rest)
        remote_only = "--remote" in args
        args = [a for a in args if a != "--remote"]
        meta = self._file(" ".join(args))
        download = self.node.downloads.start(meta, remote_only=remote_only)
        return {"id": download.id, "file": meta.name, "chunks": meta.nc, "remote_only": remote_only}

    def cmd_downloads(self, _rest: str) -> dict:
        return {"downloads": [d.summary() | {"percent": round(d.percent(), 1)} for d in self.node.downloads.all()]}

    def cmd_cancel(self, rest: str) -> dict:
        download = self.node.downloads.get(rest.strip())
        if download is None:
            raise CommandError("Usage: /cancel <download_id>  (see /downloads)")
        download.cancel()
        return {"id": download.id, "state": download.state}

    def cmd_storage(self, _rest: str) -> dict:
        _ver, items = self.node.store.snapshot()
        rows = []
        for fid, index in sorted(items):
            meta = self.node.catalog.get(fid)
            rows.append({"file": meta.name if meta else fid[:12], "chunk": index,
                         "size": self.node.store.have.get((fid, index), 0),
                         "path": os.path.join("chunks", fid[:12] + "...", f"{index}.chk")})
        files = {r["file"] for r in rows}
        return {"rows": rows, "total_bytes": self.node.store.total_bytes(), "files": len(files),
                "folder": os.path.abspath(self.node.store.chunk_dir),
                "seeds": {fid[:12]: path for fid, path in self.node.store.seeds.items()}}

    def cmd_stats(self, _rest: str) -> dict:
        snap = self.node.stats.snapshot()
        snap["active_uploads"] = self.node.uploader.active_count()
        snap["active_fetches"] = self.node.fetches.active_count()
        snap["chunks_served"] = self.node.uploader.served_chunks
        snap["repairs"] = self.node.replication.repairs
        snap["unacked_messages"] = self.node.channels.pending_count()
        completed = [d.summary() for d in self.node.downloads.all() if d.state == "complete"]
        if completed:
            snap["last_download_goodput_mbps"] = completed[-1]["goodput_mbps"]
        return snap

    def cmd_network(self, _rest: str) -> dict:
        n = self.node
        return {"bind": f"{n.cfg.bind_ip}:{n.port}", "advertised": f"{n.advertise_ip}:{n.port}",
                "broadcast": n.cfg.broadcast_addrs if n.cfg.enable_broadcast else "disabled",
                "discovery_ports": f"{n.cfg.discovery_ports[0]}-{n.cfg.discovery_ports[1]}",
                "bootstrap": n.cfg.bootstrap or "none", "impairment": n.transport.impairment.settings.describe(),
                "rate_limit_kib": n.uploader.bucket.rate / 1024, "window": n.cfg.window_size,
                "max_datagram": n.cfg.max_datagram, "chunk_size": n.cfg.chunk_size}

    def cmd_verify(self, rest: str) -> dict:
        meta = self._file(rest)
        local = []
        for index in range(meta.nc):
            if self.node.store.has(meta.fid, index):
                ok = self.node.store.read(meta.fid, index) is not None
                local.append({"chunk": index, "ok": ok})
        self.node.announce_inventory()
        path = os.path.join(self.node.root, "downloads", meta.name)
        download = None
        if os.path.isfile(path):
            digest = sha256_file(path)
            download = {"path": path, "sha256": digest, "match": digest == meta.fid}
        return {"file": meta.name, "expected_sha256": meta.fid, "local_chunks": local, "download": download}

    def cmd_ping(self, rest: str) -> dict:
        peer = self._peer(rest.strip())
        self.node.ping(peer)
        return {"peer": peer.nick}

    # ---- testing aids -----------------------------------------------------------------
    def cmd_loss(self, rest: str) -> dict:
        args = split_args(rest)
        if not args:
            raise CommandError("Usage: /loss <percent> [data,ack,chat,control]")
        settings = self.node.transport.impairment.settings
        settings.loss = float(args[0])
        if len(args) > 1:
            settings.categories = self._categories(args[1])
        return {"impairment": settings.describe()}

    def cmd_impair(self, rest: str) -> dict:
        settings = self.node.transport.impairment.settings
        for item in split_args(rest):
            key, _, value = item.partition("=")
            if key == "cats":
                settings.categories = self._categories(value)
            elif key in ("loss", "dup", "delay", "reorder", "corrupt"):
                attr = {"dup": "duplicate", "delay": "delay_ms"}.get(key, key)
                setattr(settings, attr, float(value))
            elif key == "off":
                settings.loss = settings.duplicate = settings.delay_ms = settings.reorder = settings.corrupt = 0
            else:
                raise CommandError(f"Unknown impairment key {key}")
        return {"impairment": settings.describe()}

    @staticmethod
    def _categories(text: str) -> set:
        cats = {c.strip() for c in text.split(",") if c.strip()}
        if "all" in cats:
            return set(ALL_CATEGORIES)
        bad = cats - set(ALL_CATEGORIES)
        if bad:
            raise CommandError(f"Unknown categories {bad}; use {ALL_CATEGORIES}")
        return cats

    def cmd_ratelimit(self, rest: str) -> dict:
        try:
            value = float(rest)
        except ValueError as exc:
            raise CommandError("Usage: /ratelimit <KiB/s>   (0 = unlimited)") from exc
        self.node.uploader.bucket.set_rate_kib(value)
        return {"rate_limit_kib": value}

    def cmd_window(self, rest: str) -> dict:
        if not rest.strip().isdigit() or not 1 <= int(rest) <= 512:
            raise CommandError("Usage: /window <1-512>")
        self.node.cfg.window_size = int(rest)
        return {"window": int(rest)}

    def cmd_resetstats(self, _rest: str) -> dict:
        self.node.stats.reset()
        return {"reset": True}

    def cmd_corrupt(self, rest: str) -> dict:
        args = split_args(rest)
        if len(args) < 2 or not args[-1].isdigit():
            raise CommandError("Usage: /corrupt <file> <chunk_index>")
        meta = self._file(" ".join(args[:-1]))
        index = int(args[-1])
        if not self.node.store.corrupt(meta.fid, index):
            raise CommandError(f"Chunk {index} of {meta.name} is not stored on this peer.")
        return {"file": meta.name, "chunk": index, "text": "one byte flipped on disk"}

    def cmd_leave(self, _rest: str) -> dict:
        return {"exit": True}

    def cmd_exit(self, _rest: str) -> dict:
        return {"exit": True}

    # used by tests: alive peer names
    def alive_names(self) -> list[str]:
        return sorted(p.nick for p in self.node.membership.alive_peers() if p.status == ALIVE)
