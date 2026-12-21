"""Automated end-to-end demonstration (backup for the live demo).

Starts four real peer processes A-D, shares two 2 MiB files from each, shows
the chunk placement, starts a rate-limited multi-source download on A,
KILLS an active source process, and shows the recovery and SHA-256 check,
followed by automatic re-replication. Everything is real UDP traffic.

    python scripts/run_demo.py            # uses ports 5600-5603 and a temp folder
"""

import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rich.console import Console  # noqa: E402

from scripts.harness import generate_files, start_network, stop_all, wait_healthy  # noqa: E402

console = Console(highlight=False)


def step(text: str) -> None:
    console.rule(f"[bold blue]{text}")


def main() -> None:
    runtime = tempfile.mkdtemp(prefix="p2p_demo_")
    peers = []
    try:
        step("1. Generating 8 test files (2 per peer, 2 MiB each)")
        generate_files(runtime, list("ABCD"))
        step("2. Starting 4 independent peer processes (B, C, D bootstrap via A)")
        peers = start_network(runtime, list("ABCD"), 5600)
        A, B, C, D = peers
        for row in A.cmd("/peers")["peers"]:
            console.print(f"  {row['nick']:<8} {row['pid']}  {row['ip']}:{row['port']}  {row['status']}")
        step("3. Group chat and a private message")
        mark = B.mark()
        A.cmd("/chat Hello everyone from A")
        console.print(f"  B received: [cyan]{B.wait_event(lambda e: e.get('event') == 'chat', 10, mark)['text']}[/cyan]")
        mark = C.mark()
        A.cmd("/msg C this is only for C")
        console.print(f"  C received privately: [magenta]{C.wait_event(lambda e: e.get('event') == 'private_chat', 10, mark)['text']}[/magenta]")
        step("4. Every peer shares its two files; waiting until every chunk has 2 verified replicas")
        for p in peers:
            p.cmd(f'/shareall "{os.path.join(runtime, p.name, "shared")}"')
        t0 = time.time()
        wait_healthy(A, 8)
        console.print(f"  [green]64 chunks x RF=2 = 128 replicas confirmed in {time.time() - t0:.1f} s[/green]")
        # pick a file of which A stores no chunk, so every chunk (and every recovery)
        # must come from ANOTHER peer over the network
        files = A.cmd("/chunks")["files"]
        table = min(files, key=lambda f: sum("A" in r["holders"] for r in f["rows"]))
        target = table["file"]
        console.print(f"  Placement of {target}:")
        for row in table["rows"]:
            console.print(f"  chunk {row['chunk']}: {', '.join(row['holders'])}  {row['status']}")
        step("5. Rate-limited multi-source download on A (sources limited to 64 KiB/s)")
        for p in (B, C, D):
            p.cmd("/ratelimit 64")
        mark = A.mark()
        A.cmd(f"/get {target} --remote")
        ev = A.wait_event(lambda e: e.get("event") == "chunk_receiving", 15, mark)
        victim = {"B": B, "C": C, "D": D}[ev["peer"]]
        time.sleep(1.5)
        sources = sorted({e["peer"] for e in A.find("chunk_receiving", mark)})
        console.print(f"  Active sources: {', '.join(sources)}")
        step(f"6. KILLING peer {victim.name} (an active source) - hard crash, no LEAVE message")
        kill_time = time.time()
        victim.kill()
        done = A.wait_event(lambda e: e.get("event") in ("download_complete", "download_failed"), 180, mark)
        for e in A.find("transfer_failure", mark):
            console.print(f"  [red][FAILURE] chunk {e['chunk']} from {e['peer']}: {e['reason']}[/red] "
                          f"(kept {e['kept']}/{e['total']} packets) -> alternates {e['alternates']}")
        for e in A.find("chunk_verified", mark):
            console.print(f"  [green]chunk {e['chunk']} verified from {e['peer']}[/green]")
        if done["event"] == "download_complete":
            console.print(f"  [bold green][SUCCESS] {done['file']} in {done['seconds']} s, sources {done['sources']}, "
                          f"replica switches {done['replica_switches']}[/bold green]")
            console.print("  [bold green][INTEGRITY] SHA-256 MATCH[/bold green]" if done["sha_ok"] else "  [red]MISMATCH[/red]")
        else:
            console.print(f"  [red]Download failed: {done.get('error')}[/red]")
        step("7. Automatic re-replication among the 3 survivors")
        survivors = [p for p in peers if p.alive]
        for p in survivors:
            p.cmd("/ratelimit 0")
        wait_healthy(survivors[0], 8, 120)
        console.print(f"  [green]RF=2 restored for all 64 chunks; confirmed {time.time() - kill_time:.1f} s after the kill "
                      f"(8 s failure detection + 3 s stabilisation + copy time)[/green]")
    finally:
        stop_all(peers)
        shutil.rmtree(runtime, ignore_errors=True)


if __name__ == "__main__":
    main()
