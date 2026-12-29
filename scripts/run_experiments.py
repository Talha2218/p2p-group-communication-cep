"""Run the performance experiments and write REAL measurements to
results/raw_data/*.csv. Every number comes from peer processes exchanging
UDP packets; nothing is simulated except the optional packet impairment,
which is applied to real packets before sendto() and labelled as simulated.

    python scripts/run_experiments.py all          # everything (about 15-20 min)
    python scripts/run_experiments.py loss window  # selected experiments
    python scripts/run_experiments.py all --trials 5

Environment label: by default results are tagged "localhost" (all peers on
one computer). --env lan only changes that label:
this script always starts every peer on the local computer.

Measurement definitions (see docs/REPORT.md, section 25):
  transfer time   = monotonic time from download start to whole-file SHA-256 verified
  goodput (Mbps)  = verified remote file bytes * 8 / (transfer time * 1e6)
  retransmission% = data retransmissions / data packets sent * 100 (summed over source peers)
  chat latency    = receive wall-clock - send wall-clock (valid: same host, same clock)
  recovery time   = first verified chunk from an alternate replica - time the source was killed
"""

import argparse
import csv
import os
import shutil
import statistics
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.harness import (PeerProcess, generate_files, start_network, stop_all,  # noqa: E402
                             wait_healthy)

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(PROJECT, "results", "raw_data")
NAMES = list("ABCDEFGH")


def write_csv(name: str, rows: list[dict]) -> None:
    os.makedirs(RAW, exist_ok=True)
    path = os.path.join(RAW, name)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"  wrote {path} ({len(rows)} rows)")


class Network:
    """A fresh set of peers with 2 shared files each, fully replicated."""

    def __init__(self, n_peers: int, base_port: int, size_mib: float = 2, files_per_peer: int = 2,
                 extra=None) -> None:
        self.runtime = tempfile.mkdtemp(prefix="p2p_exp_")
        self.names = NAMES[:n_peers]
        generate_files(self.runtime, self.names, files_per_peer, size_mib)
        self.peers = start_network(self.runtime, self.names, base_port, extra)
        for p in self.peers:
            p.cmd(f'/shareall "{os.path.join(self.runtime, p.name, "shared")}"')
        wait_healthy(self.peers[0], n_peers * files_per_peer, 180)
        self.by_name = {p.name: p for p in self.peers}

    def all_cmd(self, line: str) -> None:
        for p in self.peers:
            if p.alive:
                p.cmd(line)

    def sum_stat(self, key: str, peers=None) -> int:
        return sum(p.cmd("/stats").get(key, 0) for p in (peers or self.peers) if p.alive)

    def download(self, peer: PeerProcess, name: str, remote=True, timeout=300) -> dict:
        mark = peer.mark()
        peer.cmd(f"/get {name}" + (" --remote" if remote else ""))
        done = peer.wait_event(lambda e: e.get("event") in ("download_complete", "download_failed"), timeout, mark)
        return done

    def close(self) -> None:
        stop_all(self.peers)
        shutil.rmtree(self.runtime, ignore_errors=True)


def other_file(net: Network, downloader: str, index: int = 1) -> str:
    owner = [n for n in net.names if n != downloader][(index - 1) % (len(net.names) - 1)]
    return f"{owner}_file1_2MB.bin"


# ---- experiments ---------------------------------------------------------------------------
def exp_loss(args) -> None:
    """Graphs 1, 2, 3: packet loss vs transfer time, goodput, retransmissions."""
    print("[loss] 4 peers, 2 MiB downloads, loss on data+ack packets at every peer")
    net = Network(4, 7000)
    rows = []
    try:
        A = net.peers[0]
        for loss in (0, 5, 10, 20):
            net.all_cmd(f"/loss {loss} data,ack")
            for trial in range(args.trials):
                file_name = other_file(net, "A", trial + 1).replace("file1", f"file{1 + trial % 2}")
                net.all_cmd("/resetstats")
                done = net.download(A, file_name)
                sent = net.sum_stat("data_packets_sent")
                retx = net.sum_stat("data_retransmissions")
                dropped = net.sum_stat("sim_dropped")
                rows.append({"experiment": "loss", "env": args.env, "peers": 4, "file_mb": 2, "chunk_kib": 256,
                             "window": 32, "loss_pct": loss, "trial": trial, "ok": done.get("sha_ok", False),
                             "seconds": done.get("seconds"), "goodput_mbps": done.get("goodput_mbps"),
                             "data_packets_sent": sent, "data_retransmissions": retx,
                             "retx_pct": round(100 * retx / sent, 3) if sent else 0,
                             "sim_dropped": dropped, "sources": len(done.get("sources", {}))})
                print(f"  loss={loss}% trial={trial} t={done.get('seconds')}s goodput={done.get('goodput_mbps')} retx={retx}")
        net.all_cmd("/loss 0")
    finally:
        net.close()
    write_csv("loss_transfer.csv", rows)


def exp_window(args) -> None:
    """Graph 6: Selective Repeat window size vs throughput."""
    print("[window] window sizes 1..64")
    net = Network(4, 7100)
    rows = []
    try:
        A = net.peers[0]
        # delay 0 = raw localhost (RTT ~0.1 ms); delay 10 ms on data+ack packets emulates
        # a slower Wi-Fi/WAN path (RTT ~20 ms) where the window size really matters
        for delay in (0, 10):
            net.all_cmd(f"/impair delay={delay} cats=data,ack")
            for window in (1, 2, 4, 8, 16, 32, 64):
                net.all_cmd(f"/window {window}")
                for trial in range(args.trials):
                    done = net.download(A, other_file(net, "A", trial + 1).replace("file1", f"file{1 + trial % 2}"))
                    rows.append({"experiment": "window", "env": args.env, "sim_delay_ms": delay, "window": window,
                                 "trial": trial, "seconds": done.get("seconds"),
                                 "goodput_mbps": done.get("goodput_mbps"), "ok": done.get("sha_ok", False)})
                    print(f"  delay={delay}ms window={window} trial={trial} goodput={done.get('goodput_mbps')}")
        net.all_cmd("/impair off cats=all")
    finally:
        net.close()
    write_csv("window_throughput.csv", rows)


def exp_peers(args) -> None:
    """Graph 4: number of peers vs download throughput (+ graph 8 storage distribution for 4 peers)."""
    print("[peers] network sizes 2..6")
    rows, storage_rows = [], []
    for n in (2, 3, 4, 5, 6):
        net = Network(n, 7200 + n * 10)
        try:
            A = net.peers[0]
            for trial in range(args.trials):
                done = net.download(A, other_file(net, "A", trial + 1), remote=True)
                rows.append({"experiment": "peers", "env": args.env, "peers": n, "trial": trial,
                             "seconds": done.get("seconds"), "goodput_mbps": done.get("goodput_mbps"),
                             "distinct_sources": len(done.get("sources", {})), "ok": done.get("sha_ok", False)})
                print(f"  peers={n} trial={trial} goodput={done.get('goodput_mbps')} sources={done.get('sources')}")
            if n == 4:
                for p in net.peers:
                    st = p.cmd("/storage")
                    storage_rows.append({"experiment": "storage", "env": args.env, "peer": p.name,
                                         "chunks": len(st["rows"]), "bytes": st["total_bytes"],
                                         "files_represented": st["files"]})
        finally:
            net.close()
    write_csv("peers_throughput.csv", rows)
    write_csv("storage_distribution.csv", storage_rows)


def exp_filesize(args) -> None:
    """Graph 5: file size vs download time."""
    print("[filesize] 2, 5, 10, 20 MiB")
    rows = []
    for size in (2, 5, 10, 20):
        net = Network(4, 7300 + size, size_mib=size, files_per_peer=1)
        try:
            for trial in range(max(1, args.trials - 1)):
                downloader = net.peers[trial % 4]
                owner = net.peers[(trial + 1) % 4].name
                done = net.download(downloader, f"{owner}_file1_{size:g}MB.bin")
                rows.append({"experiment": "filesize", "env": args.env, "file_mb": size, "trial": trial,
                             "seconds": done.get("seconds"), "goodput_mbps": done.get("goodput_mbps"),
                             "ok": done.get("sha_ok", False)})
                print(f"  size={size}MiB trial={trial} t={done.get('seconds')}s")
        finally:
            net.close()
    write_csv("filesize_time.csv", rows)


def exp_chat(args) -> None:
    """Graph 7 (chat latency with/without file transfer) and graph 12 (delivery under loss)."""
    print("[chat] latency idle vs during downloads; delivery under loss")
    net = Network(4, 7400)
    rows, delivery = [], []
    try:
        A, B, C, D = net.peers

        def send_batch(tag: str, count: int = 60) -> None:
            mark = B.mark()
            for i in range(count):
                A.cmd(f"/chat {tag} {i}")
                time.sleep(0.02)
            B.wait_event(lambda e: e.get("event") == "chat" and e["text"] == f"{tag} {count - 1}", 60, mark)
            for e in B.find("chat", mark):
                rows.append({"experiment": "chat_latency", "env": args.env, "condition": tag,
                             "latency_ms": e["latency_ms"]})

        send_batch("idle")
        # B downloads two files while A chats to B (bulk data competes with chat on B's socket)
        for p in (A, C, D):
            p.cmd("/ratelimit 0")
        marks = B.mark()
        B.cmd("/get C_file1_2MB.bin --remote")
        B.cmd("/get D_file2_2MB.bin --remote")
        send_batch("during_transfer")
        B.wait_event(lambda e: e.get("event") == "download_complete", 120, marks)

        for loss in (0, 5, 10, 20, 30):
            net.all_cmd(f"/loss {loss} chat,ack")
            net.all_cmd("/resetstats")
            mark = B.mark()
            expected = 100
            for i in range(expected):
                A.cmd(f"/chat L{loss} {i}")
            deadline = time.time() + 60
            while time.time() < deadline and len(B.find("chat", mark)) < expected:
                time.sleep(0.2)
            got = [e["text"] for e in B.find("chat", mark)]
            in_order = got == [f"L{loss} {i}" for i in range(len(got))]
            delivery.append({"experiment": "chat_delivery", "env": args.env, "loss_pct": loss,
                             "expected": expected, "unique_delivered": len(set(got)),
                             "duplicates_displayed": len(got) - len(set(got)), "in_order": in_order,
                             "delivery_pct": 100 * len(set(got)) / expected,
                             "chat_retransmissions": A.cmd("/stats").get("chat_retransmissions", 0)})
            print(f"  loss={loss}% delivered={len(set(got))}/{expected} in_order={in_order}")
        net.all_cmd("/loss 0")
    finally:
        net.close()
    write_csv("chat_latency.csv", rows)
    write_csv("chat_delivery.csv", delivery)


def _health_counts(peer: PeerProcess) -> dict:
    counts = {"Healthy": 0, "Degraded": 0, "UNAVAILABLE": 0}
    for f in peer.cmd("/chunks")["files"]:
        for r in f["rows"]:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
    return counts


def exp_failure(args) -> None:
    """Graphs 9, 10, 11: download time with/without failure, recovery time, replication status."""
    print("[failure] rate-limited downloads with and without killing an active source")
    rows, recov, health = [], [], []
    rate = 128
    for trial in range(args.trials):
        for scenario in ("no_failure", "failure"):
            net = Network(4, 7500 + trial * 20 + (10 if scenario == "failure" else 0))
            try:
                A = net.peers[0]
                for p in net.peers[1:]:
                    p.cmd(f"/ratelimit {rate}")
                if scenario == "failure" and trial == 0:
                    health.append({"experiment": "replication_status", "phase": "before failure",
                                   **_health_counts(A)})
                # download a file of which A stores no chunk (or the fewest), so every
                # chunk - and every recovery - must come from a REMOTE replica
                files = A.cmd("/chunks")["files"]
                target = min(files, key=lambda f: sum("A" in r["holders"] for r in f["rows"]))
                mark = A.mark()
                A.cmd(f"/get {target['file']} --remote")
                kill_time = None
                victim = None
                if scenario == "failure":
                    ev = A.wait_event(lambda e: e.get("event") == "chunk_receiving", 20, mark)
                    victim = net.by_name[ev["peer"]]
                    time.sleep(0.8)
                    kill_time = time.time()
                    victim.kill()
                done = A.wait_event(lambda e: e.get("event") in ("download_complete", "download_failed"), 300, mark)
                rows.append({"experiment": "failure", "env": args.env, "scenario": scenario, "trial": trial,
                             "file": target["file"], "distinct_sources": len(done.get("sources", {})),
                             "rate_limit_kib": rate, "seconds": done.get("seconds"), "ok": done.get("sha_ok", False),
                             "replica_switches": done.get("replica_switches", 0)})
                if scenario == "failure":
                    failed_chunks = {f["chunk"] for f in done.get("failures", [])}
                    detect = min((f["t"] for f in done.get("failures", [])), default=None)
                    recovered = [e["t"] for e in A.find("chunk_verified", mark)
                                 if e["chunk"] in failed_chunks and e["t"] >= kill_time
                                 and not str(e["peer"]).startswith("local")]
                    recov.append({"experiment": "recovery", "env": args.env, "trial": trial,
                                  "file": target["file"],
                                  "detection_s": round(detect - kill_time, 3) if detect else None,
                                  "recovery_s": round(min(recovered) - kill_time, 3) if recovered else None,
                                  "failed_chunks": len(failed_chunks), "victim": victim.name})
                    print(f"  trial={trial} detect={recov[-1]['detection_s']}s recover={recov[-1]['recovery_s']}s "
                          f"total={done.get('seconds')}s")
                    if trial == 0:
                        survivors = [p for p in net.peers if p.alive]
                        for p in survivors:
                            p.cmd("/ratelimit 0")
                        time.sleep(max(0.0, 9.0 - (time.time() - kill_time)))
                        health.append({"experiment": "replication_status", "phase": "after failure detected",
                                       **_health_counts(survivors[0])})
                        wait_healthy(survivors[0], 8, 120)
                        health.append({"experiment": "replication_status", "phase": "after re-replication",
                                       **_health_counts(survivors[0])})
                else:
                    print(f"  trial={trial} no failure total={done.get('seconds')}s")
            finally:
                net.close()
    write_csv("failure_download.csv", rows)
    write_csv("failure_recovery.csv", recov)
    write_csv("replication_status.csv", health)


EXPERIMENTS = {"loss": exp_loss, "window": exp_window, "peers": exp_peers, "filesize": exp_filesize,
               "chat": exp_chat, "failure": exp_failure}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("which", nargs="+", choices=list(EXPERIMENTS) + ["all"])
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--env", default="localhost", choices=["localhost", "lan"])
    args = parser.parse_args()
    chosen = list(EXPERIMENTS) if "all" in args.which else args.which
    for name in chosen:
        start = time.time()
        EXPERIMENTS[name](args)
        print(f"[{name}] finished in {time.time() - start:.0f} s")


if __name__ == "__main__":
    main()
