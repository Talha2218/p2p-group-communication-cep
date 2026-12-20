"""Replica placement with Rendezvous / Highest-Random-Weight hashing
(Thaler & Ravishankar, 1998) plus a per-file balance cap (PROTOCOL.md 9).

Plain HRW: every peer gets a pseudo-random score for each chunk and the RF
highest scores win. Every peer computes the same answer independently and,
when a peer joins or leaves, only the chunks whose top-RF set changed move.

Why plain HRW is not enough here: each chunk is placed independently, so
nothing stops one peer from winning a top-2 slot for *every* chunk of a file
(with 4 peers the chance is (1/2)^8 per peer per 2 MiB file, i.e. about 12 %
over 32 peer/file pairs). The cap below forbids that deterministically.
"""

import hashlib
import math
import struct


def hrw_score(fid: str, index: int, peer_id: str) -> int:
    """score = first 8 bytes of SHA-256(fid_bytes || uint32_be(index) || peer_id_bytes)."""
    data = bytes.fromhex(fid) + struct.pack("!I", index) + bytes.fromhex(peer_id)
    return int.from_bytes(hashlib.sha256(data).digest()[:8], "big")


def per_file_cap(num_chunks: int, num_peers: int, rf: int) -> tuple[int, bool]:
    """Maximum chunks of one file a single peer may hold. Returns (cap, degraded)."""
    fair = math.ceil(rf * num_chunks / num_peers)
    if fair <= num_chunks - 1:
        return min(fair + 1, num_chunks - 1), False
    return num_chunks, True          # e.g. RF=2 with 2 peers: a full copy is unavoidable


def place_file(fid: str, num_chunks: int, peer_ids: list[str], rf: int = 2) -> tuple[list[list[str]], bool]:
    """Return (holders per chunk, degraded flag). Deterministic for the same inputs."""
    peers = sorted(set(peer_ids))
    if not peers:
        return [[] for _ in range(num_chunks)], True
    rf_eff = min(rf, len(peers))
    cap, degraded = per_file_cap(num_chunks, len(peers), rf_eff)
    counts = {pid: 0 for pid in peers}
    placement: list[list[str]] = []
    for index in range(num_chunks):
        ranked = sorted(peers, key=lambda pid: (hrw_score(fid, index, pid), pid), reverse=True)
        chosen = [pid for pid in ranked if counts[pid] < cap][:rf_eff]
        if len(chosen) < rf_eff:                # greedy ran out of capacity: keep RF, flag it
            degraded = True
            chosen += [pid for pid in ranked if pid not in chosen][:rf_eff - len(chosen)]
        for pid in chosen:
            counts[pid] += 1
        placement.append(chosen)
    if rf_eff < rf:
        degraded = True
    return placement, degraded
