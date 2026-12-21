"""Central configuration. Every tunable value lives here so it can be
explained and changed in one place. Values can be overridden from the
command line (see main.py)."""

from dataclasses import dataclass, field


@dataclass
class Config:
    # ---- identity / networking -------------------------------------------
    name: str = "A"
    port: int = 5000
    bind_ip: str = "0.0.0.0"
    advertise_ip: str = ""            # "" = auto-detect
    bootstrap: list = field(default_factory=list)   # ["ip:port", ...]
    discovery_ports: tuple = (5000, 5010)            # inclusive range for broadcast discovery
    broadcast_addrs: list = field(default_factory=lambda: ["255.255.255.255"])
    enable_broadcast: bool = True
    runtime_root: str = "runtime"

    # ---- packet sizes (see PROTOCOL.md section 2) --------------------------
    max_datagram: int = 1200
    data_per_packet: int = 1024       # file bytes in one CHUNK_DATA packet
    chunk_size: int = 262144          # 256 KiB, fixed in protocol v1.0

    # ---- membership timers (seconds) --------------------------------------
    heartbeat_interval: float = 2.0
    suspect_timeout: float = 5.0
    dead_timeout: float = 8.0
    peer_list_interval: float = 6.0
    join_retry_interval: float = 1.0
    join_max_retries: int = 10

    # ---- reliability ------------------------------------------------------
    window_size: int = 32             # Selective Repeat window (packets)
    initial_rto: float = 0.300
    min_rto: float = 0.100
    max_rto: float = 3.0
    max_backoff: float = 4.0
    max_retries: int = 12             # for chat / control streams
    fast_retransmit_sacks: int = 3

    # ---- storage / replication -------------------------------------------
    replication_factor: int = 2
    stabilization_delay: float = 3.0
    replication_interval: float = 2.0
    max_replication_pulls: int = 6

    # ---- transfers --------------------------------------------------------
    max_parallel_chunks: int = 6      # per download
    max_per_source: int = 2           # concurrent chunks from one source
    transfer_stall_timeout: float = 2.5
    max_uploads: int = 24
    rate_limit_kib: float = 0.0       # upload rate limit in KiB/s, 0 = unlimited
    max_chunk_rounds: int = 5

    # ---- UI / logging -----------------------------------------------------
    json_events: bool = False         # machine-readable output (tests / experiments)
    demo: bool = False
    chat_history: int = 500
    seed: int | None = None           # random seed for impairment
    loss_percent: float = 0.0         # initial simulated loss (--loss)
    script: str = ""                  # --script: commands run automatically after start-up
