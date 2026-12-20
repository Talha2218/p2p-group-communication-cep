"""Chunking, hashing, metadata validation and local chunk storage."""

import hashlib
import os

import pytest

from storage.chunk_manager import ChunkStore
from storage.hashing import hash_file_and_chunks, sha256_file
from storage.metadata import Catalog, FileMeta, InventoryTable, meta_from_file
from utils.helpers import safe_filename

CS = 262144


def make(path, size):
    data = bytes((i * 7 + 3) % 251 for i in range(size))
    with open(path, "wb") as f:
        f.write(data)
    return data


def test_2mib_file_has_8_chunks(tmp_path):
    path = tmp_path / "f.bin"
    data = make(path, 2 * 1024 * 1024)
    fid, hashes, size = hash_file_and_chunks(str(path), CS)
    assert size == len(data) and len(hashes) == 8
    assert fid == hashlib.sha256(data).hexdigest() == sha256_file(str(path))
    assert hashes[3] == hashlib.sha256(data[3 * CS:4 * CS]).hexdigest()


def test_last_chunk_shorter(tmp_path):
    path = tmp_path / "odd.bin"
    make(path, CS * 2 + 1000)
    meta = meta_from_file(str(path), "00" * 8, "A")
    assert meta.nc == 3 and meta.chunk_len(2) == 1000 and meta.chunk_len(0) == CS
    assert FileMeta.from_dict(meta.to_dict()) == meta


def test_metadata_validation_rejects_bad_input(tmp_path):
    path = tmp_path / "x.bin"
    make(path, CS + 5)
    good = meta_from_file(str(path), "00" * 8, "A").to_dict()
    for bad in ({**good, "nc": 5}, {**good, "cs": 1000}, {**good, "fid": "zz"}, {**good, "hashes": ["a"]}):
        with pytest.raises(ValueError):
            FileMeta.from_dict(bad)
    assert FileMeta.from_dict({**good, "name": "../../evil.bin"}).name == "evil.bin"


def test_safe_filename():
    assert safe_filename("..\\..\\Windows\\system32\\x.dll") == "x.dll"
    assert safe_filename("My File (1).pdf") == "My File (1).pdf"
    assert safe_filename("") == "unnamed"


def test_chunk_store_verifies_and_detects_corruption(tmp_path):
    src = tmp_path / "s.bin"
    data = make(src, CS * 2)
    root = tmp_path / "peer"
    catalog = Catalog(str(root / "metadata" / "catalog.json"))
    meta = meta_from_file(str(src), "00" * 8, "A")
    catalog.add(meta)
    store = ChunkStore(str(root), catalog)
    assert not store.store(meta.fid, 0, b"wrong data")            # hash mismatch refused
    assert store.store(meta.fid, 0, data[:CS])
    assert store.read(meta.fid, 0) == data[:CS]
    assert store.corrupt(meta.fid, 0)
    assert store.read(meta.fid, 0) is None                         # detected and deleted
    assert not store.has(meta.fid, 0)
    # persistence + verification on restart
    assert store.store(meta.fid, 1, data[CS:])
    store2 = ChunkStore(str(root), Catalog(str(root / "metadata" / "catalog.json")))
    assert store2.load_and_verify() == (1, 0)


def test_seed_reading(tmp_path):
    src = tmp_path / "s.bin"
    data = make(src, CS + 10)
    catalog = Catalog(str(tmp_path / "c.json"))
    meta = meta_from_file(str(src), "00" * 8, "A")
    catalog.add(meta)
    store = ChunkStore(str(tmp_path / "p"), catalog)
    store.add_seed(meta.fid, str(src))
    assert store.read_seed(meta.fid, 1) == data[CS:]
    os.rename(src, tmp_path / "moved.bin")                          # original taken offline
    assert store.read_seed(meta.fid, 1) is None and store.seed_chunks() == set()


def test_inventory_delta_versions():
    inv = InventoryTable()
    inv.replace("p1", 3, {("f", 0)}, set())
    assert inv.apply_delta("p1", 4, [("f", 1)], [("f", 0)])
    assert inv.holders("f", 1) == ["p1"] and inv.holders("f", 0) == []
    assert not inv.apply_delta("p1", 6, [("f", 2)], [])             # version 5 missed
