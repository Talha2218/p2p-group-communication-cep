# Design Document

This document explains *why* the system is built the way it is. The wire format
is in [PROTOCOL.md](../PROTOCOL.md); diagrams are in [diagrams/DIAGRAMS.md](diagrams/DIAGRAMS.md).

## 1. Requirements analysis

| # | Requirement (assignment) | Design response |
|---|---|---|
| R1 | ≥ 4 peers, no central server/storage | identical peers; any peer can introduce; data and metadata on peers only |
| R2 | discovery without server; join/leave/crash detection | broadcast DISCOVER + optional bootstrap; JOIN/JOIN_ACK; heartbeats 2 s; SUSPECT 5 s; DEAD 8 s; LEAVE |
| R3 | group chat in order, no duplicates, under loss | per-pair Selective Repeat stream 1; receiver buffer + in-order delivery |
| R4 | TCP-like reliability over UDP (no congestion control) | SR ARQ, SACK, adaptive RTO, flow control (rwnd); rate limiting instead of CC |
| R5 | ≥ 2 files of ≥ 2 MiB per participant, chunked, no full copy on one peer, RF ≥ 2 | 256 KiB chunks, RF = 2, HRW + per-file cap |
| R6 | joining peer gets file list + chunk locations + its share | catalog + inventory sync, deterministic placement, pull-based take-over |
| R7 | multi-source parallel download, integrity | ≤ 6 parallel chunk streams, ≤ 2 per source, SHA-256 per chunk and per file |
| R8 | source leaves/crashes during download → switch replica | 2.5 s transfer stall timeout, NACK, resume from first missing packet |
| R9 | own protocol spec, version field, byte order | P2PGCP v1.0, 40-byte big-endian header |
| Extra | re-replication, private messages, impairment, measurements | implemented |

## 2. Main design decisions and alternatives considered (WP3)

| Decision | Alternatives | Why we chose it |
|---|---|---|
| **Custom reliable UDP** | TCP connections between all pairs | assignment requires UDP; one socket handles any number of peers and streams; broadcast possible; no head-of-line blocking across chat and files |
| **Selective Repeat** | Stop-and-Wait, Go-Back-N | SW: 1 packet per RTT (graph 6, window = 1). GBN: one loss resends the whole window → wasteful at 10–20 % loss. SR resends only what is missing; receiver buffer cost (W × 1 KiB) is tiny |
| **Window 32** | 8, 64, adaptive | on LAN latency ~1–20 ms, 32 × 1 KiB per stream × 6 streams fills Wi-Fi; larger windows give no gain on localhost (graph 6) and raise burst loss risk |
| **Per-packet ACK with SACK + cumulative** | cumulative only (GBN-like), NACK-based | SACK tells the sender exactly which packets arrived; cumulative part makes lost ACKs harmless |
| **Adaptive RTO (Jacobson/Karels + Karn)** | fixed 300 ms | adapts from localhost (< 1 ms) to Wi-Fi (tens of ms); min 100 ms prevents spurious retransmissions caused by OS scheduling jitter |
| **Broadcast + bootstrap** | central tracker, multicast | tracker is a server (forbidden). Multicast is often blocked on hotspots. Broadcast works on most LANs; bootstrap is the fallback |
| **Heartbeat + gossip (PEER_LIST)** | SWIM-style probing, all-to-all only | simple to explain; O(N²) messages are fine for a group of ~10; gossip converges membership without a coordinator |
| **256 KiB chunks** | 64 KiB, 1 MiB | 2 MiB → 8 chunks: enough parallelism and balanced placement; metadata only 8 hashes per 2 MiB; repair granularity fine |
| **RF = 2** | RF = 3, erasure coding | assignment minimum; survives any single failure with 2× overhead; erasure coding is more complex to explain |
| **HRW (rendezvous) hashing + cap** | random placement, consistent-hash ring, round robin | deterministic without coordination; minimal movement on churn; random placement would need a coordinator to agree; the cap guarantees "no full copy" |
| **Pull-based replication by the intended holder** | push by owner / repair coordinator election | no coordinator, no duplicate repairs, and the holder verifies before announcing |
| **Inventory announced by the holder itself** | owner tracks locations | the holder is the only one who truly knows what it stores; avoids claiming unverified replicas |
| **Full metadata replication** | DHT of metadata | for a classroom group (≤ hundreds of files) simplest and most robust; any peer can answer queries |
| **Threads** | asyncio | blocking UDP + a few threads is easier to read for students; GIL is not a bottleneck at LAN speeds |

## 3. Data structures

| Structure | Type | Purpose | Complexity |
|---|---|---|---|
| peer table | `dict[peer_id → PeerInfo]` | membership | O(1) lookup |
| reliable channels | `dict[(peer_id, stream) → SRSender / SRReceiver]` | stream isolation | O(1) |
| SR sender | `deque` (pending), `dict[seq → Slot]` (in flight) | window ≤ W | O(W) per poll |
| SR receiver | `dict[seq → payload]` buffer | out-of-order buffering | O(1) insert |
| catalog | `dict[fid → FileMeta]` (frozen dataclass) | file metadata | O(1) |
| inventory | `dict[peer_id → {ver, have:set, seed:set}]` | confirmed locations | O(P) per holder query |
| local chunks | `dict[(fid, idx) → size]` + files on disk | managed storage | O(1) |
| delayed packets | `heapq` | impairment delay/reorder | O(log n) |
| chat history | `deque(maxlen=500)` | bounded memory | O(1) |
| download state | lists of chunk status/source, `dict` of partial packets | scheduler | O(N) per round |

HRW placement for one chunk: P SHA-256 computations + sort = O(P log P); for a
file O(N · P log P) — microseconds for P = 4, N = 8.

## 4. Concurrency model (OS / WP7)

| Thread | Wakes up | Work |
|---|---|---|
| `udp-recv` | each datagram (0.5 s timeout) | validate, dispatch, ACK |
| `udp-delay` | condition variable | release impairment-delayed packets |
| `timer` | every 20 ms | retransmissions (20 ms), transfer stall checks (100 ms), heartbeats/failure detection/replication (200 ms), inventory announce (1 s) |
| `upload-pump` | `Event` (ACK arrival / new stream) or 5 ms | round-robin one packet per upload stream, token bucket |
| `download-dN` | `Condition`, 200 ms | schedule chunks, progress |
| `chunk-verify` pool (4) | on chunk completion | join packets, SHA-256, write `.part`, callbacks |
| main | user input | commands |

Rules followed: every shared structure has its own lock; locks are held only for
short dictionary updates; callbacks and socket sends happen outside locks where
possible; no lock is taken while waiting for the network; no busy waiting (all
waits are `Event.wait`/`Condition.wait` with timeouts).

## 5. Traffic prioritisation (WP2: chat latency vs throughput)

* Chat, ACKs and control are sent **immediately** by the thread that produces them.
* Bulk chunk data goes through **one pump thread** that gives every upload
  stream one packet per turn (fair) and obeys the token-bucket rate limit.
* Window 32 per stream and ≤ 6 streams per download bound the amount of data
  queued in front of chat packets in the socket buffers.
* Measured effect: graph 7 (chat latency idle vs during two downloads).

## 6. Storage design

```
runtime/<name>/
  identity.json        peer ID + launch counter (session)
  metadata/catalog.json            all FileMeta (atomic write: temp file + fsync + os.replace)
  metadata/shared_files.json       fid -> original file path (seeds)
  chunks/<fid>/<index>.chk         managed replicas (verified)
  downloads/.partial/<fid>/<i>.part  verified chunks of an unfinished download
  downloads/<name>                  completed, whole-file SHA-256 verified
  logs/peer.log                     event and debug log
```

* Original files are only *read*; never moved or deleted.
* At start-up every stored chunk is re-hashed; corrupt or unknown chunks are removed.
* Interrupted writes leave only `.tmp_*` files, which are cleaned up.

## 7. Failure handling summary

| Failure | Detection | Reaction |
|---|---|---|
| packet loss | missing ACK (RTO) / SACK hole | retransmit only the missing packet |
| corrupted packet | CRC-32 mismatch | drop → treated as loss |
| duplicate / reordered packet | seq < expected / buffered | discard + re-ACK / buffer |
| corrupted stored chunk | SHA-256 at read | delete, NACK "corrupt", re-replicate |
| corrupted received chunk | SHA-256 after assembly | discard, try other replica |
| source stops mid-transfer | 2.5 s without packets | switch replica, resume at first missing packet |
| peer crash | 8 s without packets | DEAD → streams torn down → repair after 3 s stabilisation |
| graceful leave | LEAVE | LEFT immediately → repair |
| restart | higher session ID | reset streams, forget old inventory, resync |
| stale packets of old session | session comparison | dropped |
| too few peers | placement cap infeasible | DEGRADED placement reported, data kept |
| all replicas lost | no holder | chunk UNAVAILABLE, download fails explicitly |

## 8. Known limitations (honest)
* No authentication or encryption (all members are trusted). Private messages are only *addressed* privately.
* LAN only: no NAT traversal.
* Group chat has per-sender FIFO order, not total order.
* Every peer stores the full catalog (fine for hundreds of files).
* If both holders of a chunk crash within the ~11 s detection + stabilisation window, that chunk is lost (RF = 2 limitation); the owner can re-share it.
* Measurements in `results/` were made on one computer (localhost); Wi-Fi results will differ and must be measured by hand on separate laptops with `/ping`, `/get` and `/stats` (`--env lan` only changes the CSV label).
