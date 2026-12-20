"""Local storage of one peer.

Four kinds of data are kept strictly apart:
  1. original user files   - anywhere on disk; only *read* (as a "seed") and never deleted
  2. managed chunk storage - runtime/<name>/chunks/<fid>/<index>.chk (the distributed replicas)
  3. temporary downloads   - runtime/<name>/downloads/.partial/<fid>/
  4. completed downloads   - runtime/<name>/downloads/<file name>

Every chunk is verified against its SHA-256 before it is stored, when it is
loaded at start-up and every time it is served to another peer.
"""

import os
import threading

from storage.hashing import sha256_hex
from utils.helpers import atomic_write_bytes, atomic_write_json, read_json


class ChunkStore:
    def __init__(self, root: str, catalog) -> None:
        self.root = root
        self.chunk_dir = os.path.join(root, "chunks")
        self.seeds_path = os.path.join(root, "metadata", "shared_files.json")
        self.catalog = catalog
        self.lock = threading.Lock()
        self.have: dict[tuple[str, int], int] = {}      # (fid, index) -> size in bytes
        self.seeds: dict[str, str] = read_json(self.seeds_path, {})   # fid -> original file path
        self.version = 0                                 # inventory version (bumped on change)
        os.makedirs(self.chunk_dir, exist_ok=True)

    # ---- start-up --------------------------------------------------------------
    def load_and_verify(self) -> tuple[int, int]:
        """Scan the chunk folder; keep only chunks whose hash matches the catalog."""
        good = bad = 0
        for fid in os.listdir(self.chunk_dir):
            folder = os.path.join(self.chunk_dir, fid)
            meta = self.catalog.get(fid)
            if not os.path.isdir(folder):
                continue
            for name in os.listdir(folder):
                path = os.path.join(folder, name)
                if not name.endswith(".chk") or not name[:-4].isdigit():
                    if name.startswith(".tmp_"):
                        os.remove(path)            # left-over from an interrupted write
                    continue
                index = int(name[:-4])
                try:
                    with open(path, "rb") as handle:
                        data = handle.read()
                except OSError:
                    continue
                if meta and index < meta.nc and sha256_hex(data) == meta.hashes[index]:
                    self.have[(fid, index)] = len(data)
                    good += 1
                else:
                    os.remove(path)
                    bad += 1
        return good, bad

    # ---- managed chunks ---------------------------------------------------------
    def _path(self, fid: str, index: int) -> str:
        return os.path.join(self.chunk_dir, fid, f"{index}.chk")

    def has(self, fid: str, index: int) -> bool:
        with self.lock:
            return (fid, index) in self.have

    def store(self, fid: str, index: int, data: bytes) -> bool:
        meta = self.catalog.get(fid)
        if meta is None or sha256_hex(data) != meta.hashes[index]:
            return False
        atomic_write_bytes(self._path(fid, index), data)
        with self.lock:
            self.have[(fid, index)] = len(data)
            self.version += 1
        return True

    def read(self, fid: str, index: int) -> bytes | None:
        """Read and verify a managed chunk. A corrupt chunk is deleted (it will
        be re-replicated) and None is returned."""
        meta = self.catalog.get(fid)
        try:
            with open(self._path(fid, index), "rb") as handle:
                data = handle.read()
        except OSError:
            data = None
        if meta is None or data is None or sha256_hex(data) != meta.hashes[index]:
            if self.has(fid, index):
                self.delete(fid, index)
            return None
        return data

    def delete(self, fid: str, index: int) -> None:
        try:
            os.remove(self._path(fid, index))
        except OSError:
            pass
        with self.lock:
            if self.have.pop((fid, index), None) is not None:
                self.version += 1

    def snapshot(self) -> tuple[int, set]:
        with self.lock:
            return self.version, set(self.have)

    def total_bytes(self) -> int:
        with self.lock:
            return sum(self.have.values())

    # ---- seeds: original user-owned files ------------------------------------
    def add_seed(self, fid: str, path: str) -> None:
        with self.lock:
            self.seeds[fid] = os.path.abspath(path)
            snapshot = dict(self.seeds)
        atomic_write_json(self.seeds_path, snapshot)

    def seed_chunks(self) -> set:
        result = set()
        with self.lock:
            seeds = dict(self.seeds)
        for fid, path in seeds.items():
            meta = self.catalog.get(fid)
            if meta and os.path.isfile(path) and os.path.getsize(path) == meta.size:
                result.update((fid, i) for i in range(meta.nc))
        return result

    def read_seed(self, fid: str, index: int) -> bytes | None:
        meta = self.catalog.get(fid)
        with self.lock:
            path = self.seeds.get(fid)
        if meta is None or path is None:
            return None
        try:
            with open(path, "rb") as handle:
                handle.seek(index * meta.cs)
                data = handle.read(meta.chunk_len(index))
        except OSError:
            return None
        return data if sha256_hex(data) == meta.hashes[index] else None

    # ---- testing aid -----------------------------------------------------------
    def corrupt(self, fid: str, index: int) -> bool:
        """Flip one byte of a stored chunk on disk (used by tests and the demo to
        prove that corruption is detected). The in-memory index is unchanged on
        purpose: the corruption is only discovered when the chunk is read."""
        path = self._path(fid, index)
        if not os.path.exists(path):
            return False
        with open(path, "r+b") as handle:
            first = handle.read(1)
            handle.seek(0)
            handle.write(bytes([first[0] ^ 0xFF]))
        return True
