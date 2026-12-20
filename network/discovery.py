"""Server-less peer discovery (PROTOCOL.md 6.1 / 6.2).

Two mechanisms, both optional and both only used to find *some* peer:
  1. LAN broadcast: DISCOVER sent to 255.255.255.255 (and any configured
     subnet broadcast) on every port of the discovery range, plus to
     127.0.0.1 on those ports so several peers on one laptop find each other.
  2. Manual bootstrap: JOIN sent directly to --bootstrap ip:port.
After a peer is found, JOIN/JOIN_ACK and gossip do the rest; the bootstrap
peer has no further special role.
"""


def discovery_targets(cfg, own_port: int) -> list[tuple[str, int]]:
    low, high = cfg.discovery_ports
    targets: list[tuple[str, int]] = []
    for port in range(low, high + 1):
        if cfg.enable_broadcast:
            for addr in cfg.broadcast_addrs:
                targets.append((addr, port))
        if port != own_port:
            targets.append(("127.0.0.1", port))
    return targets
