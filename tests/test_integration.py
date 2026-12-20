"""Multi-process integration tests. Each peer is a separate OS process
(python main.py --json) with its own UDP socket and runtime folder.
The test inspects runtime folders only to *verify* results (e.g. that chunk
files physically exist); the peers themselves never read each other's folders.

Run:  python -m pytest tests/test_integration.py -v     (takes a few minutes)
"""

import os
import shutil
import time

import pytest

from scripts.harness import (PeerProcess, generate_files, start_network, stop_all, wait_healthy,
                             wait_membership)

pytestmark = pytest.mark.integration


def share_all(peers, runtime):
    for p in peers:
        p.cmd(f'/shareall "{os.path.join(runtime, p.name, "shared")}"')


def chunk_files_on_disk(runtime, name, fid):
    folder = os.path.join(runtime, name, "chunks", fid)
    return sorted(int(f[:-4]) for f in os.listdir(folder) if f.endswith(".chk")) if os.path.isdir(folder) else []


# TEST 1, 2, 3 ---------------------------------------------------------------------------
def test_discovery_dynamic_join_and_bootstrap_failure(tmp_path):
    rt = str(tmp_path)
    peers = start_network(rt, list("ABCD"), 6300)                         # TEST 1
    try:
        for p in peers:
            names = {x["nick"] for x in p.cmd("/peers")["peers"] if x["status"] == "ALIVE"}
            assert names == set("ABCD") - {p.name}
        E = PeerProcess("E", 6304, rt, bootstrap="127.0.0.1:6301")         # TEST 2 (bootstrap = B)
        peers.append(E)
        wait_membership(peers, 4)
        A = peers[0]
        A.kill()                                                          # TEST 3: original bootstrap crashes
        rest = peers[1:]
        deadline = time.time() + 20
        while time.time() < deadline:
            states = [{x["nick"]: x["status"] for x in p.cmd("/peers")["peers"]}.get("A") for p in rest]
            if all(s == "DEAD" for s in states):
                break
            time.sleep(0.5)
        assert all(s == "DEAD" for s in states)
        mark = [p.mark() for p in rest]
        rest[0].cmd("/chat still alive without A")
        for p, m in zip(rest[1:], mark[1:]):
            ev = p.wait_event(lambda e: e.get("event") == "chat", 10, m)
            assert ev["text"] == "still alive without A"
    finally:
        stop_all(peers)


# TEST 4, 5, 6 + private chat -------------------------------------------------------------
@pytest.mark.parametrize("loss", [0, 10, 20])
def test_group_chat_ordered_exactly_once_under_loss(tmp_path, loss):
    rt = str(tmp_path)
    base = 6310 + loss
    peers = start_network(rt, list("ABC"), base, extra=["--seed", "42"])
    try:
        A, B, C = peers
        for p in peers:                         # loss applies to every category incl. ACKs (TEST 6)
            p.cmd(f"/loss {loss} all")
        marks = {p.name: p.mark() for p in (B, C)}
        for i in range(1, 101):
            A.cmd(f"/chat message {i}")
        for p in (B, C):
            p.wait_event(lambda e: e.get("event") == "chat" and e["text"] == "message 100", 60, marks[p.name])
            texts = [e["text"] for e in p.find("chat", marks[p.name])]
            assert texts == [f"message {i}" for i in range(1, 101)]      # in order, no duplicates
        if loss:
            assert A.cmd("/stats").get("chat_retransmissions", 0) > 0
        # private message reaches only its recipient
        mb, mc = B.mark(), C.mark()
        A.cmd("/msg B secret for B")
        assert B.wait_event(lambda e: e.get("event") == "private_chat", 20, mb)["text"] == "secret for B"
        time.sleep(1.5)
        assert C.find("private_chat", mc) == []
    finally:
        stop_all(peers)


# TEST 7, 8, 9, 10, 11 ---------------------------------------------------------------------
def test_storage_multisource_download_and_crash_recovery(tmp_path):
    rt = str(tmp_path)
    generate_files(rt, list("ABCD"))
    peers = start_network(rt, list("ABCD"), 6340)
    try:
        A, B, C, D = peers
        share_all(peers, rt)
        files = wait_healthy(A, 8)["files"]                                 # TEST 7
        assert len(files) == 8 and all(f["chunks"] == 8 for f in files)
        chunk_table = A.cmd("/chunks")["files"]
        total_replicas = 0
        for f in chunk_table:
            for row in f["rows"]:
                assert len(set(row["holders"])) >= 2
            for p in peers:                                                 # physical files + no full copy
                on_disk = chunk_files_on_disk(rt, p.name, f["fid"])
                total_replicas += len(on_disk)
                assert len(on_disk) < 8, f"{p.name} holds a complete copy of {f['file']}"
        assert total_replicas == 128

        # TEST 8: multi-source download with overlapping sources
        m = A.mark()
        A.cmd("/get B_file1_2MB.bin --remote")
        done = A.wait_event(lambda e: e.get("event") in ("download_complete", "download_failed"), 60, m)
        assert done["event"] == "download_complete" and done["sha_ok"]      # TEST 11
        assert len(done["sources"]) >= 2 and len(done["overlap_sources"]) >= 2

        # TEST 9: kill an active source during a rate-limited download
        for p in (B, C, D):
            p.cmd("/ratelimit 64")
        m = A.mark()
        A.cmd("/get C_file2_2MB.bin --remote")
        ev = A.wait_event(lambda e: e.get("event") == "chunk_receiving", 15, m)
        victim = {"B": B, "C": C, "D": D}[ev["peer"]]
        time.sleep(1.0)
        victim.kill()
        done = A.wait_event(lambda e: e.get("event") in ("download_complete", "download_failed"), 120, m)
        assert done["event"] == "download_complete" and done["sha_ok"]
        assert done["replica_switches"] >= 1

        # TEST 10: re-replication restores RF=2 among survivors
        survivors = [p for p in peers if p.alive]
        for p in survivors:
            p.cmd("/ratelimit 0")
        wait_healthy(survivors[0], 8, 120)
    finally:
        stop_all(peers)


# TEST 12, 14, 16, 17, 18 -------------------------------------------------------------------
def test_corruption_new_peer_offline_sources_restart_and_leave(tmp_path):
    rt = str(tmp_path)
    generate_files(rt, list("ABCD"))
    peers = start_network(rt, list("ABCD"), 6360)
    try:
        A, B, C, D = peers
        share_all(peers, rt)
        wait_healthy(A, 8)

        # TEST 17: take every original file offline; downloads must use chunk replicas only
        for p in peers:
            shutil.move(os.path.join(rt, p.name, "shared"), os.path.join(rt, p.name, "offline"))
        m = B.mark()
        B.cmd("/get A_file2_2MB.bin --remote")
        done = B.wait_event(lambda e: e.get("event") in ("download_complete", "download_failed"), 60, m)
        assert done["event"] == "download_complete" and done["sha_ok"]

        # TEST 12: corrupt a stored chunk; it is detected and repaired from the other replica
        info = C.cmd("/storage")["rows"][0]
        C.cmd(f'/corrupt "{info["file"]}" {info["chunk"]}')
        verify = C.cmd(f'/verify "{info["file"]}"')
        assert any(not c["ok"] for c in verify["local_chunks"] if c["chunk"] == info["chunk"])
        wait_healthy(A, 8, 60)
        assert info["chunk"] in [r["chunk"] for r in C.cmd("/storage")["rows"] if r["file"] == info["file"]]

        # TEST 16: a new peer receives the catalog and takes over its share of storage
        E = PeerProcess("E", 6364, rt, bootstrap="127.0.0.1:6362")
        peers.append(E)
        wait_membership(peers, 4)
        deadline = time.time() + 60
        while time.time() < deadline and (len(E.cmd("/files")["files"]) < 8 or len(E.cmd("/storage")["rows"]) < 10):
            time.sleep(1)
        assert len(E.cmd("/files")["files"]) == 8
        assert len(E.cmd("/storage")["rows"]) >= 10           # fair share is about 128/5 = 25
        wait_healthy(E, 8, 90)
        m = E.mark()
        E.cmd("/get D_file1_2MB.bin")
        done = E.wait_event(lambda e: e.get("event") in ("download_complete", "download_failed"), 60, m)
        assert done["event"] == "download_complete" and done["sha_ok"]

        # TEST 14: restart D with the same identity and a new session
        old_session = D.cmd("/status")["session"]
        D.stop()
        D2 = PeerProcess("D", 6363, rt, bootstrap="127.0.0.1:6361")
        peers[3] = D2
        assert D2.cmd("/status")["session"] > old_session
        wait_membership([p for p in peers if p.alive], 4, 30)
        m = B.mark()
        D2.cmd("/chat D is back")
        assert B.wait_event(lambda e: e.get("event") == "chat", 15, m)["text"] == "D is back"
        wait_healthy(A, 8, 90)

        # TEST 18: graceful leave is noticed immediately and storage is repaired
        m = A.mark()
        C.cmd("/leave")
        left = A.wait_event(lambda e: e.get("event") == "peer_left", 10, m)
        assert left["peer"] == "C"
        wait_healthy(A, 8, 120)
    finally:
        stop_all(peers)
