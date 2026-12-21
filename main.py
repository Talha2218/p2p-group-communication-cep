"""Entry point. Every peer runs exactly this program.

Examples (one terminal each):
    python main.py --name A --port 5000
    python main.py --name B --port 5001 --bootstrap 127.0.0.1:5000
    python main.py --name C --port 5002 --bootstrap 127.0.0.1:5000
    python main.py --name D --port 5003 --bootstrap 127.0.0.1:5000
"""

import argparse
import os
import sys

# make "python main.py" work from any folder
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import Config  # noqa: E402
from node import Node  # noqa: E402
from utils.helpers import parse_addr  # noqa: E402


def parse_args(argv=None) -> Config:
    p = argparse.ArgumentParser(description="P2PGCP decentralized group chat and file sharing over UDP")
    p.add_argument("--name", required=True, help="nickname, also the runtime folder name (runtime/<name>)")
    p.add_argument("--port", type=int, default=5000, help="UDP port to listen on (0 = any free port)")
    p.add_argument("--bootstrap", action="append", default=[], metavar="IP:PORT",
                   help="address of any running peer (repeatable). Only used to join.")
    p.add_argument("--ip", default="", help="IP address to advertise to other peers (default: auto)")
    p.add_argument("--broadcast", action="append", default=[], metavar="ADDR",
                   help="extra broadcast address, e.g. 192.168.43.255")
    p.add_argument("--no-broadcast", action="store_true", help="disable LAN broadcast discovery")
    p.add_argument("--discovery-ports", default="5000-5010", help="port range probed by DISCOVER")
    p.add_argument("--runtime", default="runtime", help="root folder for per-peer storage")
    p.add_argument("--loss", type=float, default=0.0, help="simulated packet loss percent (testing)")
    p.add_argument("--seed", type=int, default=None, help="random seed for simulated impairment")
    p.add_argument("--window", type=int, default=32, help="Selective Repeat window size (packets)")
    p.add_argument("--rate-limit", type=float, default=None, help="upload rate limit in KiB/s (0 = unlimited)")
    p.add_argument("--demo", action="store_true", help="demo mode: slow uploads (default 64 KiB/s) and verbose progress")
    p.add_argument("--json", action="store_true", help="machine-readable JSON lines (tests/experiments)")
    p.add_argument("--script", default="", help="text file of commands to run automatically after start-up")
    a = p.parse_args(argv)

    for b in a.bootstrap:
        parse_addr(b)                                  # validate early with a clear error
    low, _, high = a.discovery_ports.partition("-")
    cfg = Config(name=a.name, port=a.port, bootstrap=a.bootstrap, advertise_ip=a.ip,
                 runtime_root=a.runtime, json_events=a.json, demo=a.demo, seed=a.seed,
                 window_size=a.window, enable_broadcast=not a.no_broadcast,
                 discovery_ports=(int(low), int(high or low)))
    cfg.broadcast_addrs = ["255.255.255.255"] + a.broadcast
    if a.rate_limit is not None:
        cfg.rate_limit_kib = a.rate_limit
    elif a.demo:
        cfg.rate_limit_kib = 64.0
    cfg.loss_percent = a.loss
    cfg.script = a.script
    return cfg


def main(argv=None) -> int:
    cfg = parse_args(argv)
    if os.name == "nt":
        os.system("")          # enables ANSI colour codes in old Windows consoles
    try:
        node = Node(cfg)
    except OSError as exc:
        print(f"Cannot open UDP port {cfg.port}: {exc}. Is another peer already using it? Try --port {cfg.port + 1}.")
        return 2
    if cfg.loss_percent:
        node.transport.impairment.settings.loss = cfg.loss_percent
    if cfg.json_events:
        from ui.cli import JsonCLI
        cli = JsonCLI(node)
    else:
        from ui.cli import InteractiveCLI
        cli = InteractiveCLI(node)
    node.start()
    try:
        cli.run()
    finally:
        node.shutdown(graceful=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
