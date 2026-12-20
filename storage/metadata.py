"""File metadata (FileMeta), the distributed file catalog, and the table of
which peer has which chunk (inventory).

* FileMeta is immutable: its ID is the SHA-256 of the file, so two peers can
  never disagree about the content of a given file ID. Merging catalogs from
  different peers is therefore a simple set union (no conflicts possible).
* Chunk *locations* are soft state: every peer is the only authority on its
  own storage and announces it (CHUNK_OFFER / CHUNK_AVAILABLE). A location is
  "confirmed" only after the holder verified the chunk and announced it.
"""

import hashlib
import math
import os
import threading
import time
from dataclasses import asdict, dataclass

from network.protocol import CHUNK_SIZE
from utils.helpers import atomic_write_json, is_hex, read_json, safe_filename


@dataclass(frozen=True)
class FileMeta:
    fid: str
    name: str
    size: int
    cs: int
    nc: int
    owner: str
    oname: str
    hashes: tuple
    ts: int

    def to_dict(self) -> dict:
        data = asdict(self)
        data["hashes"] = list(self.hashes)
        return data

    @staticmethod
    def from_dict(data: dict) -> "FileMeta":
        """Validate untrusted metadata received from the network."""
        try:
            meta = FileMeta(
                fid=str(data["fid"]), name=safe_filename(str(data["name"])), size=int(data["size"]),
                cs=int(data["cs"]), nc=int(data["nc"]), owner=str(data["owner"]),
                oname=str(data.get("oname", "?"))[:32], hashes=tuple(str(h) for h in data["hashes"]),
                ts=int(data.get("ts", 0)),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"invalid metadata: {exc}") from exc
        if not is_hex(meta.fid, 64) or meta.cs != CHUNK_SIZE or meta.size <= 0:
            raise ValueError("invalid metadata header")
        if meta.nc != math.ceil(meta.size / meta.cs) or len(meta.hashes) != meta.nc:
            raise ValueError("chunk count does not match size")
        if not all(is_hex(h, 64) for h in meta.hashes):
            raise ValueError("bad chunk hash")
        return meta

    def chunk_len(self, index: int) -> int:
        if index < self.nc - 1:
            return self.cs
        return self.size - self.cs * (self.nc - 1)


class Catalog:
    """All files known to this peer, persisted in metadata/catalog.json."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.files: dict[str, FileMeta] = {}
        self.lock = threading.Lock()
        for item in read_json(path, []):
            try:
                meta = FileMeta.from_dict(item)
                self.files[meta.fid] = meta
            except ValueError:
                continue

    def add(self, meta: FileMeta) -> bool:
        with self.lock:
            if meta.fid in self.files:
                return False
            self.files[meta.fid] = meta
            snapshot = [m.to_dict() for m in self.files.values()]
        atomic_write_json(self.path, snapshot)
        return True

    def get(self, fid: str) -> FileMeta | None:
        with self.lock:
            return self.files.get(fid)

    def all(self) -> list[FileMeta]:
        with self.lock:
            return sorted(self.files.values(), key=lambda m: (m.name, m.fid))

    def find(self, text: str) -> FileMeta | None:
        """Look a file up by exact name, file-ID prefix, or unique name substring."""
        text = text.strip().strip('"')
        files = self.all()
        for meta in files:
            if meta.name == text or meta.fid == text:
                return meta
        matches = [m for m in files if len(text) >= 4 and m.fid.startswith(text.lower())]
        if len(matches) == 1:
            return matches[0]
        matches = [m for m in files if text.lower() in m.name.lower()]
        return matches[0] if len(matches) == 1 else None

    def digest(self) -> str:
        with self.lock:
            ids = "".join(sorted(self.files))
        return hashlib.sha256(ids.encode()).hexdigest()[:16]


class InventoryTable:
    """What every *remote* peer has announced: verified replicas ('have') and
    chunks it can read from an original shared file ('seed')."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.peers: dict[str, dict] = {}

    def _entry(self, pid: str) -> dict:
        return self.peers.setdefault(pid, {"ver": -1, "have": set(), "seed": set(), "updated": 0.0})

    def version(self, pid: str) -> int:
        with self.lock:
            return self.peers.get(pid, {}).get("ver", -1)

    def replace(self, pid: str, ver: int, have: set, seed: set) -> None:
        with self.lock:
            entry = self._entry(pid)
            entry.update(ver=ver, have=have, seed=seed, updated=time.perf_counter())

    def apply_delta(self, pid: str, ver: int, add: list, rem: list) -> bool:
        """Apply an incremental CHUNK_AVAILABLE. Returns False if a version was
        missed (caller must then request the full inventory)."""
        with self.lock:
            entry = self._entry(pid)
            if ver != entry["ver"] + 1:
                return False
            entry["have"].update(add)
            entry["have"].difference_update(rem)
            entry["ver"] = ver
            entry["updated"] = time.perf_counter()
            return True

    def forget(self, pid: str) -> None:
        with self.lock:
            self.peers.pop(pid, None)

    def holders(self, fid: str, index: int, kind: str = "have") -> list[str]:
        key = (fid, index)
        with self.lock:
            return [pid for pid, entry in self.peers.items() if key in entry[kind]]

    def chunks_of(self, pid: str) -> set:
        with self.lock:
            return set(self.peers.get(pid, {}).get("have", set()))


def meta_from_file(path: str, owner: str, owner_name: str) -> FileMeta:
    from storage.hashing import hash_file_and_chunks
    fid, hashes, size = hash_file_and_chunks(path, CHUNK_SIZE)
    if size == 0:
        raise ValueError("cannot share an empty file")
    return FileMeta(fid=fid, name=safe_filename(os.path.basename(path)), size=size, cs=CHUNK_SIZE,
                    nc=len(hashes), owner=owner, oname=owner_name, hashes=tuple(hashes), ts=int(time.time()))
