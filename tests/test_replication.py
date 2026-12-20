"""Rendezvous-hash placement tests."""

import hashlib
import os
import struct

from storage.placement import hrw_score, per_file_cap, place_file

PEERS4 = [os.urandom(8).hex() for _ in range(4)]


def fids(n):
    return [hashlib.sha256(f"file{i}".encode()).hexdigest() for i in range(n)]


def test_score_definition():
    fid, pid = "ab" * 32, "01" * 8
    data = bytes.fromhex(fid) + struct.pack("!I", 5) + bytes.fromhex(pid)
    assert len(data) == 44
    assert hrw_score(fid, 5, pid) == int.from_bytes(hashlib.sha256(data).digest()[:8], "big")


def test_two_distinct_replicas_deterministic():
    for fid in fids(30):
        a, _ = place_file(fid, 8, PEERS4)
        b, _ = place_file(fid, 8, list(reversed(PEERS4)))
        assert a == b
        assert all(len(set(h)) == 2 for h in a)


def test_no_peer_holds_complete_file_with_four_peers():
    for fid in fids(300):
        placement, degraded = place_file(fid, 8, PEERS4)
        assert not degraded
        for pid in PEERS4:
            assert sum(pid in h for h in placement) < 8


def test_balance_128_replicas():
    counts = {p: 0 for p in PEERS4}
    for fid in fids(8):
        placement, _ = place_file(fid, 8, PEERS4)
        for holders in placement:
            for p in holders:
                counts[p] += 1
    assert sum(counts.values()) == 128
    assert max(counts.values()) <= 8 * 5          # cap = ceil(2*8/4)+1 = 5 per file


def test_minimal_movement_when_peer_joins():
    peers5 = PEERS4 + [os.urandom(8).hex()]
    moved = total = 0
    for fid in fids(20):
        before, _ = place_file(fid, 8, PEERS4)
        after, _ = place_file(fid, 8, peers5)
        for b, a in zip(before, after):
            total += 2
            moved += len(set(a) - set(b))
    # ideal share for a new 5th peer is 2/5 of replicas; allow some slack from the cap
    assert moved / total < 0.6


def test_degraded_with_two_peers_and_one_peer():
    _, degraded = place_file(fids(1)[0], 8, PEERS4[:2])
    assert degraded                                 # RF=2 with 2 peers forces full copies
    placement, degraded = place_file(fids(1)[0], 8, PEERS4[:1])
    assert degraded and all(h == [PEERS4[0]] for h in placement)


def test_cap_formula():
    assert per_file_cap(8, 4, 2) == (5, False)
    assert per_file_cap(8, 2, 2) == (8, True)
    assert per_file_cap(8, 3, 2) == (7, False)
