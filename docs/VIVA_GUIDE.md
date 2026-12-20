# Viva Preparation Guide

All answers describe **our actual code**. File names are given so you can open
the code if the examiner asks "show me".

---

## A. One-page quick revision sheet

| Topic | Our value / choice | Where |
|---|---|---|
| Transport | UDP, IPv4, **one socket per peer** | `network/udp_transport.py` |
| Header | **40 bytes**, big-endian, `!HBBBB8sIIIIIHI`, magic `0x5047`, version `0x10` | `network/packet.py` |
| Max datagram | **1200 B** → payload ≤ 1160 B; file data 1024 B/packet | `network/protocol.py` |
| Integrity of packets | CRC-32 over the whole datagram | `packet.py` |
| Integrity of data | **SHA-256** per chunk and per file; file ID = SHA-256(file) | `storage/hashing.py` |
| Streams | 0 unsequenced, 1 group chat, 2 private chat, 3 control, ≥1024 one per chunk transfer | `protocol.py` |
| ARQ | **Selective Repeat**, window **32**, per-packet timers, SACK, fast retransmit after 3 SACKs | `reliability/selective_repeat.py` |
| RTO | Jacobson/Karels, initial 300 ms, [100 ms, 3 s], Karn's rule, exponential back-off | `reliability/retransmission.py` |
| Heartbeat | every **2 s**; SUSPECT after **5 s**; DEAD after **8 s** | `network/membership.py` |
| Transfer stall timeout | **2.5 s** → switch replica | `transfer/fetcher.py` |
| Chunk | **256 KiB** = 256 packets; 2 MiB file = 8 chunks | `config.py` |
| Replication | **RF = 2**, HRW (rendezvous) hashing + per-file cap | `storage/placement.py` |
| 4 peers × 2 files × 2 MiB | 8 files, 16 MiB, 64 chunks, 128 replicas, 32 MiB stored | — |
| Download | ≤ 6 chunks in parallel, ≤ 2 per source, least-loaded source | `transfer/downloader.py` |
| Repair | only the **new intended holder** pulls → no duplicate repair; 3 s stabilisation delay | `storage/replication.py` |

## B. Five-minute project explanation (say this)

"Our system is a group chat and file-sharing application with no server. Every
peer runs the same Python program and has one UDP socket. A new peer finds the
group by LAN broadcast or by sending JOIN to any known peer — the bootstrap —
which replies with the member list; after that the bootstrap has no special
role. Peers exchange heartbeats every 2 seconds, so a crashed peer is suspected
after 5 seconds and declared dead after 8.

Because UDP is unreliable, we built TCP-like reliability ourselves: Selective
Repeat ARQ with sequence numbers, a 32-packet sliding window, cumulative ACKs
with selective acknowledgements, a retransmission timer per packet computed from
measured RTT, and duplicate suppression. Chat, private chat, control messages and
every chunk transfer each get their own stream, so one never blocks another.

Files are identified by their SHA-256 hash and cut into 256 KiB chunks. Using
rendezvous hashing, every peer independently computes the same two holders for
each chunk; the holders pull and verify the chunk and announce it. A per-file cap
ensures no peer holds a complete file. To download, a peer requests different
chunks from different holders in parallel, checks every chunk's SHA-256 and the
whole file's SHA-256. If a source stops sending for 2.5 seconds, the chunk is
re-requested from the other replica, resuming where it stopped. When a peer
dies, the peers that are now responsible for its chunks copy them from the
surviving replica, restoring two replicas. We measured all of this with scripts
and graphs."

## C. Module-by-module code explanation

| Module | Responsibility | Key functions |
|---|---|---|
| `main.py` | parse arguments, create `Node`, start CLI | `parse_args`, `main` |
| `config.py` | every tunable value | `Config` |
| `node.py` | wires subsystems; packet dispatcher; catalog/inventory sync; sharing | `_on_packet`, `_on_message`, `share_file`, `announce_inventory`, `on_peer_up/down` |
| `network/packet.py` | header pack/unpack, CRC-32, validation, ACK payload | `encode`, `decode`, `encode_ack_payload` |
| `network/udp_transport.py` | socket, receive thread, impairment, delayed send | `send`, `_receive_loop` |
| `network/membership.py` | peer table, JOIN/LEAVE, heartbeats, failure detection, gossip | `handle`, `tick`, `add_or_update`, `check_session` |
| `network/impairment.py` | simulated loss/dup/delay/reorder/corrupt | `process` |
| `reliability/selective_repeat.py` | SR sender & receiver | `SRSender.poll`, `on_ack`, `SRReceiver.on_data` |
| `reliability/retransmission.py` | adaptive RTO | `RTOEstimator.sample` |
| `reliability/channels.py` | per-(peer,stream) reliable message channels, fragmentation | `send_message`, `on_data`, `tick` |
| `chat/chat_service.py` | group/private chat, history | `send_group`, `send_private`, `on_message` |
| `storage/metadata.py` | `FileMeta`, `Catalog`, `InventoryTable` | `from_dict`, `apply_delta` |
| `storage/chunk_manager.py` | local chunk files, seeds, verification | `store`, `read`, `load_and_verify` |
| `storage/placement.py` | HRW score + cap | `hrw_score`, `place_file` |
| `storage/replication.py` | pull missing replicas, drop surplus safely | `tick`, `_pull`, `_maybe_drop` |
| `transfer/uploader.py` | serve chunks, round-robin pump, token-bucket rate limit | `on_request`, `_pump_once` |
| `transfer/fetcher.py` | receive one chunk from one source, stall detection | `start`, `on_data`, `tick` |
| `transfer/downloader.py` | multi-source scheduler, failover, assembly | `_schedule`, `_on_fetch_done`, `_assemble` |
| `ui/commands.py`, `ui/cli.py`, `ui/display.py` | commands, Rich output, JSON mode | `execute`, `render_event` |

## D. Example numerical calculations

* Header 40 B → payload ≤ 1200 − 40 = **1160 B**. IP+UDP add 28 B → 1228 B < 1500 B MTU → **no IP fragmentation**.
* 2 MiB = 2 097 152 B ÷ 262 144 B = **8 chunks**; each chunk 262 144 ÷ 1024 = **256 packets**; file = 2048 packets.
* 8 files × 8 chunks = **64 chunks**; × RF 2 = **128 replicas** = 128 × 256 KiB = **32 MiB**; 4 peers → ~32 chunks (8 MiB) each.
* Storage overhead = 32 MiB / 16 MiB = **2.0**.
* Per-file cap with 4 peers: ceil(2·8/4) + 1 = **5** chunks of one file per peer (< 8, so never a full copy).
* Window throughput bound = W × packet / RTT. With W = 32, 1024 B, RTT = 20 ms → 32 768 B / 0.02 s = **1.6 MB/s (13 Mbps) per stream**; 6 parallel streams ≈ 78 Mbps. With W = 1 → 0.4 Mbps per stream.
* Wire efficiency for data: 1024 / (1024 + 40 + 28) = **93.8 %**.
* RTO example: SRTT 10 ms, RTTVAR 2 ms → RTO = 10 + 4·2 = 18 ms → clamped to the **100 ms** minimum.
* Probability a chunk is lost forever with RF = 2: both holders must fail before repair (~11 s window).

## E. 80+ expected questions with answers

### Basics of networking
1. **What is P2P?** An architecture where every node is both client and server and nodes communicate directly; no central server is needed. In our project every peer serves chunks, stores replicas and forwards nothing through a server.
2. **Why UDP instead of TCP?** The assignment requires it, and UDP lets us design reliability ourselves: one socket for many logical streams, our own ACK scheme, no head-of-line blocking between chat and files, broadcast for discovery (TCP cannot broadcast).
3. **How does UDP work?** Connectionless datagrams with source port, destination port, length and checksum (8-byte header, RFC 768). No handshake, no ordering, no retransmission, no flow control.
4. **What is a socket?** An OS endpoint (IP address + port + protocol) a program uses to send/receive. We use `socket.socket(AF_INET, SOCK_DGRAM)` bound to `0.0.0.0:<port>`.
5. **What is an IP datagram?** The network-layer packet carrying our UDP segment; it has source/destination IP addresses and may be fragmented if larger than the MTU (we avoid that).
6. **What is a port number?** A 16-bit number identifying an application endpoint on a host. Each peer on one laptop uses a different port (5000, 5001, ...).
7. **Why 1200-byte datagrams?** 1200 + 28 header bytes stays far below the 1500-byte Ethernet/Wi-Fi MTU, so IP never fragments our packets (a lost fragment would lose the whole datagram). RFC 8085 recommends avoiding fragmentation.
8. **What is the MTU?** Maximum Transmission Unit — the largest frame payload a link carries (1500 B on Ethernet).
9. **Byte order?** Network byte order = big-endian, `!` in Python `struct`.
10. **What does your checksum protect?** CRC-32 over the whole datagram detects corrupted packets (including our simulated corruption); they are dropped and retransmitted. SHA-256 protects the data end-to-end.

### Discovery and membership
11. **What is bootstrapping?** Joining a network by first contacting a known member that introduces you to the others.
12. **Is our bootstrapping static or dynamic?** Dynamic: any running peer can be the bootstrap (`--bootstrap` can point to B, C...), and LAN broadcast can replace it entirely. The address is only used to send the first JOIN.
13. **What happens if the bootstrap peer crashes?** Nothing for existing members — they talk directly. New peers can use any other member as bootstrap. Tested in `test_discovery_dynamic_join_and_bootstrap_failure`.
14. **How does peer discovery work?** DISCOVER is broadcast to 255.255.255.255 on ports 5000–5010 (and 127.0.0.1 ports); peers answer DISCOVER_REPLY; then JOIN/JOIN_ACK; JOIN_ACK and periodic PEER_LIST gossip spread the member list.
15. **What is a heartbeat?** A small periodic "I am alive" message (every 2 s). It also carries the catalog digest and inventory version so peers notice missing metadata.
16. **How is a crashed peer detected?** No packet for 5 s → SUSPECT; 8 s → DEAD. Any packet from it resets the timer.
17. **Why 8 seconds?** 4 missed heartbeats: fast enough for the demo, but a couple of lost heartbeats (even at 20 % loss) do not cause false deaths. Trade-off: faster detection = more false positives.
18. **Can stale gossip bring a dead peer back?** No. Gossip about a peer only makes us send it a JOIN; it becomes ALIVE only when a packet from that peer itself arrives.
19. **What is a session ID?** A 32-bit value that changes every launch (launch counter × 256 + random). It distinguishes a restarted peer from old delayed packets.
20. **What happens when a peer restarts?** Same peer ID, higher session. Others reset stream state, forget its old inventory, and resynchronise. Old packets (lower session) are dropped.
21. **What is the destination session field for?** Packets addressed to an older incarnation of the receiver are discarded, so a restarted peer is not confused by retransmissions meant for its previous run.
22. **Duplicate JOIN?** Answered again with JOIN_ACK; the table is not changed (idempotent).
23. **What is a graceful LEAVE?** `/leave` sends LEAVE 3 times to every peer; they mark LEFT immediately and start repair without waiting 8 s.
24. **Is the peer list consistent everywhere?** Eventually consistent: JOIN_ACK + PEER_LIST every 6 s + heartbeats converge within seconds.

### Reliability
25. **What is a sequence number?** A counter on every data packet of a stream so the receiver can order packets, detect gaps and discard duplicates.
26. **What is an ACK?** Feedback from the receiver. Ours carries a cumulative ACK (next expected seq), a SACK list and the free receive window.
27. **What is a NACK in our protocol?** A negative reply to a request — e.g. "I do not hold this chunk", "chunk corrupt", "busy". It makes the downloader switch source at once.
28. **What is ARQ?** Automatic Repeat reQuest: detect loss via ACK/timeout and retransmit.
29. **Stop-and-Wait vs Go-Back-N vs Selective Repeat?** Stop-and-Wait sends one packet then waits (throughput = 1 packet/RTT). GBN keeps W packets in flight but on loss resends the whole window. SR keeps W in flight and resends only the lost packets, buffering out-of-order packets at the receiver.
30. **Why Selective Repeat?** Best efficiency under loss: only missing packets are resent. Our graph 6 shows window size matters when RTT is non-trivial.
31. **What is a sliding window?** The range of sequence numbers the sender may have unacknowledged at once (`base` to `base+W`). It slides forward when the oldest packets are ACKed.
32. **SR window rule?** Window ≤ half the sequence space. With 32-bit sequence numbers and W = 32 this is trivially satisfied.
33. **How are duplicates handled?** Receiver: seq < expected or already buffered → discard, count, re-ACK. Never delivered twice.
34. **How is ordering maintained?** Out-of-order packets are buffered; delivery happens only for the contiguous run starting at `expected`.
35. **What happens if an ACK is lost?** The sender times out and retransmits; the receiver sees a duplicate, discards it and ACKs again. Cumulative ACKs also make most lost ACKs harmless.
36. **What is RTO?** Retransmission timeout: time to wait for an ACK before resending. We compute it from measured RTT (SRTT + 4·RTTVAR), clamp it to [100 ms, 3 s] and double it on each retry.
37. **What is Karn's rule?** Do not take RTT samples from retransmitted packets (ambiguous which copy was ACKed).
38. **Fast retransmit?** If 3 later packets are SACKed while one is missing, resend it immediately without waiting for the timer.
39. **Flow control?** The receiver advertises its free buffer (`rwnd`) in every ACK; the sender never exceeds min(W, rwnd).
40. **Congestion control?** Not required; instead we bound windows, limit parallel transfers, rate-limit uploads (token bucket) and serve streams round-robin.
41. **What if retries are exhausted?** After 12 retransmissions of one chat/control packet the stream is declared broken and a warning is shown; for transfers, a 2.5 s stall switches the source.
42. **How do chat and files not block each other?** Separate streams and separate threads: chat/control are sent immediately, bulk data goes through the upload pump. A lost file packet never delays a chat message.

### Chat
43. **How is group chat delivered?** As one reliable unicast per member (application-level multicast) on stream 1.
44. **Ordering guarantee?** Per-sender FIFO, exactly once. No total order between different senders (that would need a coordinator or vector clocks).
45. **New peer joining mid-conversation?** Its streams start at seq 0, so it never waits for older messages; it simply does not receive history.
46. **Peer leaving before ACK?** When it is marked DEAD/LEFT its streams are torn down and the number of undelivered messages is reported.
47. **Is private chat encrypted?** No — v1.0 does not encrypt; we never claim otherwise. Encryption is future work.
48. **How is chat history stored?** Bounded `deque(maxlen=500)` in memory.

### Files, chunks, storage
49. **What is a chunk?** A fixed 256 KiB piece of a file; the unit of storage and replication.
50. **Chunk vs packet?** A chunk is a storage unit (256 KiB); a packet is a network unit (1024 B of data). One chunk = 256 packets.
51. **Why 256 KiB chunks?** Balance: small enough to spread a 2 MiB file over 8 chunks (parallelism, fine-grained repair), large enough that metadata (one 64-hex hash per chunk) stays small. Same order as BitTorrent piece sizes.
52. **Why RF = 2?** Survives any single peer failure with 2× storage overhead; RF = 3 would survive two failures but cost 3× storage and bandwidth.
53. **How many chunks in a 2 MiB file?** 8.
54. **How many physical replicas for 8 files?** 128 (64 chunks × 2).
55. **What is a replica?** A verified copy of a chunk in a peer's managed storage (`runtime/<peer>/chunks/<fileID>/<index>.chk`).
56. **Where is metadata stored?** Each peer keeps the full catalog in `metadata/catalog.json` (atomic writes). Locations are soft state from announcements.
57. **What is the file ID?** SHA-256 of the whole file; also used to verify the download.
58. **What if two peers share the same file?** Same file ID → same metadata → merged without conflict.
59. **Original file vs managed storage?** The original stays where the user keeps it and is only read as a *seed* for the first distribution. Downloads only use managed replicas (test 17 moves originals away and downloads still work).
60. **Can a peer hold a whole file?** Not with ≥ 3 peers: the per-file cap forbids it. With only 2 peers and RF = 2 it is unavoidable; we report "DEGRADED placement".

### HRW / placement
61. **What is HRW hashing?** Rendezvous hashing: for each chunk compute a score for every peer, `SHA-256(fileID ‖ index ‖ peerID)`, and pick the highest RF scores.
62. **Why HRW?** Deterministic without coordination (every peer computes the same answer), balanced, and when a peer joins/leaves only the chunks whose top-2 changed move.
63. **Why is HRW alone not enough?** Each chunk is independent, so one peer could win a slot for every chunk of a file (≈12 % chance somewhere among 8 files with 4 peers). Our cap prevents that deterministically.
64. **Time complexity of placement?** For one chunk: P hashes + sort = O(P log P); for a file O(N·P log P). With P = 4, N = 8 that is trivial.
65. **What is stored where is "intended" vs "confirmed"?** Intended = HRW result; confirmed = holders that verified and announced the chunk. `/replicas` shows both.

### Download and fault tolerance
66. **How does parallel downloading work?** Up to 6 chunks at once, each from a chosen holder over its own stream; at most 2 per source, so several sources are used.
67. **How is the source chosen?** Fewest failures, then fewest active transfers, then lowest RTT.
68. **What happens when a source crashes?** No packet for 2.5 s → fetch fails → source excluded for that chunk → next holder is asked, resuming from the first missing packet. Verified chunks are kept.
69. **Why a separate transfer timeout?** Membership death takes 8 s; 2.5 s of silence on an active stream (that normally gets a packet every few ms) is enough evidence.
70. **What if all replicas of a chunk are gone?** It is reported UNAVAILABLE; the download retries up to 5 rounds and then fails with an explicit message. We never invent data.
71. **How is integrity verified?** Each chunk's SHA-256 vs metadata, then the whole file's SHA-256 vs the file ID; only then is it renamed into `downloads/`.
72. **What about a corrupted chunk on disk?** Detected when read (served or verified): deleted, NACK "corrupt" sent, and re-replication restores it from the other replica (test 12).
73. **How is re-replication performed?** Every peer recomputes placement for the new membership; a peer newly responsible for a chunk pulls it from a surviving holder, verifies, stores, announces.
74. **How are duplicate repairs avoided?** Only the intended holder pulls (deterministic ownership) and in-progress pulls are tracked.
75. **Why the stabilisation delay?** Wait 3 s after a membership change so a brief glitch does not move data back and forth.
76. **When is a surplus replica deleted?** Only after every intended holder has confirmed its copy — never before the replacement is verified.

### Concurrency and data structures
77. **Which threads exist?** UDP receiver, delayed-send, upload pump, timer (20 ms tick: retransmissions, stall checks, heartbeats, replication), one coordinator per download, a 4-thread pool for chunk verification, and the CLI thread.
78. **How are race conditions prevented?** Each shared structure has its own lock (`threading.Lock`/`RLock`); callbacks run outside locks; counters are in a locked `Statistics` object.
79. **How is deadlock avoided?** Locks are short, never nested across subsystems, and no network I/O waits inside a lock.
80. **Busy waiting?** No: threads sleep on `Condition`/`Event` with timeouts.
81. **Data structures used?** dicts (peer table, streams keyed by (peer, stream)), sets (inventories), deque (pending messages, chat history), heap (delayed packets), list of chunk states.
82. **Why `time.perf_counter()`?** It is monotonic with sub-microsecond resolution; on Windows with Python 3.12 `time.monotonic()` ticks only every ~16 ms, which would ruin RTT measurement.
83. **How does the application avoid a central server?** Discovery by broadcast/any bootstrap, membership by gossip and heartbeats, metadata replicated on every peer, placement computed locally by HRW, chunks stored on peers, repairs decided locally.
84. **Limitations?** Not secure (no authentication/encryption), no NAT traversal (LAN only), group chat has no total order, metadata is fully replicated (fine for hundreds of files, not millions), and simultaneous failure of both holders before repair loses a chunk.

## F. Difficult cross-questions

* **"Your ACK is not reliable — what if all ACKs are lost?"** The sender keeps retransmitting with back-off; each duplicate triggers a new ACK. After 12 retries the stream is declared broken (the peer is almost certainly gone).
* **"Isn't the bootstrap a central server?"** No: it is contacted once, can be any member, and broadcast works without it. Killing it is part of our tests.
* **"How do you know the replica really exists?"** Only the holder announces it, and only after SHA-256 verification. Intended ≠ confirmed.
* **"What if two peers have different membership views?"** They may briefly compute different placements; replicas are only deleted when all intended holders confirm, so nothing is lost and views converge in seconds.
* **"Can a malicious peer break this?"** Yes — v1.0 trusts members (no authentication). Hashes stop accidental corruption and wrong data from being accepted, but a peer can refuse service. Documented limitation.
* **"Why does throughput not increase with window size on localhost?"** RTT is ~0.1 ms, so even W = 1 is not the bottleneck; with 10 ms simulated delay the effect is clear (graph 6).
* **"Is your latency measurement valid across laptops?"** One-way latency uses sender and receiver clocks, valid on one machine. Across laptops use `/ping` RTT (no clock sync needed).

## G. Common mistakes during the demo
* Killing a peer that is not currently a source.
* Forgetting `/ratelimit 64` → download finishes in under a second.
* Forgetting `/loss 0` after the loss step.
* Using 127.0.0.1 across laptops.
* Two peers with the same `--name`.
