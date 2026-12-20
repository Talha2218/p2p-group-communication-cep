"""Drive real peer processes (python main.py --json) from Python.

Used by the multi-process integration tests and the experiment scripts.
Every peer is a separate operating-system process with its own UDP socket
and its own runtime folder; the harness only talks to each process through
its stdin/stdout (never through the peers' folders), exactly like a user typing.
"""

import json
import os
import subprocess
import sys
import threading
import time

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN = os.path.join(PROJECT, "main.py")


class PeerProcess:
    def __init__(self, name: str, port: int, runtime: str, bootstrap: str | None = None,
                 extra: list[str] | None = None) -> None:
        self.name = name
        self.port = port
        args = [sys.executable, "-u", MAIN, "--name", name, "--port", str(port), "--runtime", runtime,
                "--json", "--no-broadcast", "--discovery-ports", f"{port}-{port}"]
        if bootstrap:
            args += ["--bootstrap", bootstrap]
        args += extra or []
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                     bufsize=1, cwd=PROJECT)
        self.events: list[dict] = []
        self.cv = threading.Condition()
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        self.wait_event(lambda e: e.get("event") == "ready", timeout=15)

    def _read(self) -> None:
        for line in self.proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                event = {"event": "stdout", "text": line}
            event["_rx"] = time.time()
            with self.cv:
                self.events.append(event)
                self.cv.notify_all()

    # ---- interaction ---------------------------------------------------------------
    def wait_event(self, predicate, timeout: float = 30.0, start: int = 0) -> dict:
        deadline = time.time() + timeout
        with self.cv:
            index = start
            while True:
                while index < len(self.events):
                    if predicate(self.events[index]):
                        return self.events[index]
                    index += 1
                remaining = deadline - time.time()
                if remaining <= 0:
                    raise TimeoutError(f"{self.name}: event not seen within {timeout}s")
                self.cv.wait(remaining)

    def cmd(self, line: str, timeout: float = 30.0) -> dict:
        with self.cv:
            start = len(self.events)
        self.proc.stdin.write(line + "\n")
        self.proc.stdin.flush()
        result = self.wait_event(lambda e: e.get("event") == "result", timeout, start)
        if not result.get("ok"):
            raise RuntimeError(f"{self.name} {line!r} failed: {result.get('error')}")
        return result["data"]

    def mark(self) -> int:
        with self.cv:
            return len(self.events)

    def find(self, kind: str, start: int = 0) -> list[dict]:
        with self.cv:
            return [e for e in self.events[start:] if e.get("event") == kind]

    def kill(self) -> None:
        """Hard crash (like closing the window / Task Manager): no LEAVE is sent."""
        self.proc.kill()
        self.proc.wait(timeout=10)

    def stop(self) -> None:
        if self.proc.poll() is None:
            try:
                self.proc.stdin.write("/exit\n")
                self.proc.stdin.flush()
                self.proc.wait(timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.kill()

    @property
    def alive(self) -> bool:
        return self.proc.poll() is None


def generate_files(runtime: str, peers: list[str], count: int = 2, size_mib: float = 2) -> None:
    subprocess.run([sys.executable, os.path.join(PROJECT, "scripts", "generate_test_files.py"),
                    "--runtime", runtime, "--peers", *peers, "--count", str(count),
                    "--size-mib", str(size_mib)], check=True, cwd=PROJECT, capture_output=True)


def start_network(runtime: str, names: list[str], base_port: int, extra=None) -> list[PeerProcess]:
    peers = []
    for i, name in enumerate(names):
        bootstrap = None if i == 0 else f"127.0.0.1:{base_port}"
        peers.append(PeerProcess(name, base_port + i, runtime, bootstrap, extra))
    wait_membership(peers, len(names) - 1)
    return peers


def wait_membership(peers: list[PeerProcess], expected_others: int, timeout: float = 20) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        counts = [p.cmd("/status")["alive_peers"] for p in peers if p.alive]
        if all(c == expected_others for c in counts):
            return
        time.sleep(0.3)
    raise TimeoutError(f"membership did not converge: {counts}")


def wait_healthy(peer: PeerProcess, expected_files: int, timeout: float = 90) -> dict:
    """Wait until every chunk of every file has >= RF confirmed replicas."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        files = peer.cmd("/files")["files"]
        if len(files) == expected_files and all(f["healthy"] == f["chunks"] for f in files):
            return {"files": files}
        time.sleep(0.5)
    raise TimeoutError(f"storage not healthy: {peer.cmd('/files')}")


def stop_all(peers: list[PeerProcess]) -> None:
    for p in peers:
        if p.alive:
            p.stop()
