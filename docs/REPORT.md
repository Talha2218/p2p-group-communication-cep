# Decentralized Peer-to-Peer Group Communication and Distributed File-Sharing System over UDP

**National University of Sciences and Technology (NUST)**

**College of Electrical and Mechanical Engineering**

**Department of Computer Engineering**

**Course:** Computer Networks — Complex Engineering Problem (CEP)

| | |
|---|---|
| Project title | Decentralized Peer-to-Peer Group Communication and Distributed File-Sharing System over UDP |
| Student 1 | Talha Saeed — Reg. No. 534607 |
| Student 2 | Saad Younas — Reg. No. 534612 |
| Instructor | Umer Farooq |
| Submission date | 21 December 2026 |
| Source code (GitHub) | https://github.com/Talha2218/p2p-group-communication-cep |

<!-- pagebreak -->

## 1A. Source Code Repository and How to Run

The complete project (source code, tests, experiment scripts, measured data, graphs,
documentation and this report) is in the GitHub repository:

**https://github.com/Talha2218/p2p-group-communication-cep**

To download and run it (Windows PowerShell, Python 3.11 or newer):

```
git clone https://github.com/Talha2218/p2p-group-communication-cep.git
cd p2p-group-communication-cep
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts/generate_test_files.py
python -m pytest -q
python scripts/run_demo.py
```

To use it interactively, open four terminals:

```
python main.py --name A --port 5000 --ip 127.0.0.1
python main.py --name B --port 5001 --bootstrap 127.0.0.1:5000
python main.py --name C --port 5002 --bootstrap 127.0.0.1:5000
python main.py --name D --port 5003 --bootstrap 127.0.0.1:5000
```

then type `/shareall` in every peer, and use `/files`, `/chunks <file>`, `/get <file>`,
plain text for group chat and `/msg <peer> <text>` for private messages. The README in
the repository explains every command and the multi-laptop setup.

<!-- pagebreak -->

## 1B. Contribution of Group Members

The project was designed together; the protocol specification (PROTOCOL.md), testing and this
report were joint work. Implementation responsibilities were divided as follows:

| Member | Registration No. | Main responsibilities | Main files |
|---|---|---|---|
| Talha Saeed | 534607 | Protocol header and message types; UDP transport and packet validation; peer discovery, membership, heartbeats and failure detection; Selective Repeat ARQ, RTO estimation and reliable channels; group and private chat; terminal interface | `network/`, `reliability/`, `chat/`, `ui/`, `main.py`, `node.py` |
| Saad Younas | 534612 | File chunking and SHA-256 hashing; metadata catalog and inventory synchronisation; rendezvous-hash replica placement; replication and automatic repair; chunk upload pump and rate limiting; multi-source downloader and fault tolerance; experiments and performance graphs | `storage/`, `transfer/`, `scripts/run_experiments.py`, `scripts/generate_graphs.py` |

**Saad Younas — summary of work.** Saad implemented the distributed storage and file-transfer half of
the system. Files are identified by their SHA-256 hash and cut into 256 KiB chunks
(`storage/hashing.py`, `storage/metadata.py`); every peer keeps the catalog and announces only chunks it
has verified (`storage/chunk_manager.py`). Replica holders are chosen with rendezvous (HRW) hashing plus
a per-file cap so no peer holds a complete file (`storage/placement.py`), and the replication loop pulls
missing replicas and repairs them after a failure (`storage/replication.py`). On the transfer side the
uploader serves chunks round-robin with a token-bucket rate limit (`transfer/uploader.py`), the fetcher
receives one chunk over its own Selective Repeat stream with a 2.5 s stall detector and packet-level
resume (`transfer/fetcher.py`), and the downloader schedules chunks over several sources in parallel and
switches replica when a source fails (`transfer/downloader.py`). Saad also wrote the experiment scripts
and produced graphs 1–12.

**Talha Saeed — summary of work.** Talha implemented the communication half: the 40-byte P2PGCP header
with CRC-32 validation (`network/packet.py`, `network/protocol.py`), the single-socket UDP transport with
simulated impairment (`network/udp_transport.py`, `network/impairment.py`), broadcast/bootstrap discovery,
heartbeats, gossip and session handling (`network/discovery.py`, `network/membership.py`), the Selective
Repeat ARQ with SACK, fast retransmit and adaptive RTO (`reliability/`), reliable group and private chat
(`chat/`), and the Rich terminal interface with its 29 commands (`ui/`).

<!-- pagebreak -->

## 2. Abstract

Group communication tools usually depend on a central server, which is a single
point of failure and a bottleneck. This project designs and implements a fully
decentralized alternative: a peer-to-peer (P2P) group chat and distributed
file-sharing system that runs over UDP, with no central server, database or
storage. We specified our own application-layer protocol, P2PGCP v1.0, with a
40-byte big-endian header, 28 message types and multiplexed streams. Because UDP
is unreliable, we implemented TCP-like reliability ourselves using Selective
Repeat ARQ with a 32-packet sliding window, cumulative and selective
acknowledgements, adaptive retransmission timeouts (Jacobson/Karels with Karn's
rule), fast retransmission and receiver flow control. Peers discover each other
by LAN broadcast or a one-time bootstrap address, keep membership with heartbeats
and gossip, and detect crashes within 8 seconds. Files are identified by their
SHA-256 hash, split into 256 KiB chunks and stored with two replicas on different
peers chosen by rendezvous (highest-random-weight) hashing with a balance cap that
guarantees no peer holds a complete file. Downloads fetch different chunks from
several peers in parallel, verify each chunk and the whole file with SHA-256, and
switch to another replica within about 2.6 seconds when a source is killed. Lost
replicas are re-created automatically. All 41 automated tests (35 unit and 6
multi-process integration tests) pass. Measurements on one computer show about
63 Mbps goodput without loss, 100 % in-order chat delivery up to 30 % simulated
loss, and a clear linear dependence of throughput on window size when delay is present.

## 3. Table of Contents

1. Cover Page · 1A. Source Code Repository and How to Run · 1B. Contribution of Group Members · 2. Abstract · 3. Table of Contents · 4. Introduction · 5. Problem Statement ·
6. Project Objectives · 7. Scope and Limitations · 8. Literature Review · 9. Functional Requirements ·
10. Non-Functional Requirements · 11. System Architecture · 12. Application-Layer Protocol Specification ·
13. Peer Discovery and Membership · 14. Reliable Group Communication · 15. Selective Repeat ARQ Implementation ·
16. Distributed File Storage · 17. Chunking and Replication · 18. Rendezvous Hashing ·
19. Multi-Source Parallel Downloading · 20. Fault Tolerance and Recovery · 21. Automatic Re-Replication ·
22. Data Structures and Algorithms · 23. Concurrency and Thread Management · 24. Implementation Details ·
25. Experimental Setup · 26. Testing Methodology · 27. Measured Results · 28. Performance Graphs ·
29. Discussion of Results · 30. Engineering Trade-Offs · 31. CEP Attribute Mapping ·
32. Challenges and Solutions · 33. Limitations · 34. Future Improvements · 35. Conclusion ·
36. References · 37. Appendix

## 4. Introduction

Most chat and file-sharing applications follow the client–server model: every
message and file passes through a server that also stores the data. This is easy
to build but the server is a single point of failure (if it is down, nobody can
communicate) and a bottleneck (all traffic crosses it). Peer-to-peer systems
remove this dependency: every participant acts as both client and server, and
data is spread across many machines.

In this project we build such a system on top of UDP. UDP gives only best-effort
delivery of independent datagrams, so ordering, loss recovery and duplicate
suppression — normally provided by TCP — had to be engineered at the application
layer. The result is a runnable Python application (`main.py`) that every group
member starts; together the peers provide real-time group and private chat, a
shared distributed file store with replication, parallel multi-source downloads
and automatic recovery from peer crashes.

## 5. Problem Statement

Design and implement a multi-party, UDP-based group communication application for
at least four peers with real-time chat and file sharing, and **no central server
or storage**. Peers must discover each other without a server, maintain an
up-to-date member list and detect joins, departures and crashes. Messages from a
sender must reach every peer in order and without duplicates despite packet loss.
At least two files of at least 2 MiB per participant must be split into
fixed-size chunks stored on different peers, each chunk on at least two peers,
with no peer holding a complete file. A joining peer must receive the file list
and chunk locations and take over its share of storage. Any peer must be able to
download a complete file from at least two peers in parallel, and the download
must complete even if a source peer crashes during the transfer. A complete
application-layer protocol must be specified so that independent implementations
can interoperate.

## 6. Project Objectives

1. Specify an interoperable application-layer protocol (P2PGCP v1.0) with exact header layout and message sequences.
2. Implement reliable, ordered, duplicate-free delivery over UDP (Selective Repeat ARQ).
3. Implement server-less discovery, membership, heartbeat-based failure detection and graceful departure.
4. Implement reliable group chat and private messaging.
5. Implement distributed chunk storage with RF = 2 using rendezvous hashing, with no complete copy on one peer.
6. Implement catalog and chunk-location synchronisation, including for late joiners.
7. Implement multi-source parallel downloads with SHA-256 integrity checks.
8. Survive the crash of an active source during a download; restore replication automatically.
9. Test everything automatically with real processes and real UDP sockets; measure performance and plot graphs.

## 7. Scope and Limitations

**In scope:** IPv4 LAN (one Wi-Fi network, hotspot, or one computer), any number
of peers (tested with 2–6), files of any size (tested up to 20 MiB), chat,
private messages, sharing, downloading, replication, repair, simulated
impairment, measurement.

**Out of scope / limitations:** no NAT traversal (Internet-wide operation), no
authentication or encryption (members are trusted; private messages are not
encrypted), no congestion control (not required; replaced by flow control, rate
limiting and fair scheduling), no total ordering across different senders,
metadata fully replicated on every peer (fine for hundreds of files). Section 33
lists limitations in detail.

## 8. Literature Review

**UDP (RFC 768).** UDP adds only ports, a length and a checksum to IP. It is
connectionless and provides no delivery, ordering or duplicate guarantees, which
makes it the right substrate when an application wants to design its own
reliability and multiplexing. RFC 8085 (UDP Usage Guidelines) advises
applications built on UDP to avoid IP fragmentation by limiting datagram size,
to implement their own loss recovery and to control their sending rate. We follow
these guidelines: our datagrams are at most 1200 bytes, we retransmit with
exponential back-off, and bulk transfers are paced.

**TCP (RFC 9293) and its timers (RFC 6298).** TCP provides a reliable, ordered
byte stream using sequence numbers, cumulative acknowledgements, a sliding window,
retransmission timers and flow control through an advertised receive window. RFC
6298 defines how to compute the retransmission timeout from smoothed RTT
(SRTT) and RTT variation (RTTVAR), with RTO = SRTT + 4·RTTVAR, based on
Jacobson's 1988 work. Karn and Partridge showed that RTT samples from
retransmitted segments are ambiguous and must not be used (Karn's rule). We
borrow all of these ideas. Selective acknowledgements (SACK, RFC 2018) let a
receiver report out-of-order blocks so the sender retransmits only what is
missing; our ACK carries an explicit SACK list.

**ARQ protocols (Kurose & Ross).** Stop-and-Wait transmits one packet per round
trip, so utilisation is very low when the bandwidth–delay product is large.
Go-Back-N keeps up to W packets in flight but discards out-of-order packets, so a
single loss causes the whole window to be resent. Selective Repeat buffers
out-of-order packets at the receiver and retransmits only lost packets, using an
individual timer per packet; its window must not exceed half the sequence-number
space. We chose Selective Repeat (justified with measurements in Section 29).

**Multiplexing on top of UDP.** Protocols such as QUIC multiplex several
independent streams over one UDP flow so that loss on one stream does not block
others (no head-of-line blocking between streams). We apply the same idea in a
simple form: a 32-bit Stream ID in every header separates group chat, private
chat, control and one stream per chunk transfer, each with its own sequence space.

**BitTorrent (BEP 3; Cohen 2003).** BitTorrent splits files into fixed-size
pieces described by SHA-1 hashes in a metainfo file, lets peers download different
pieces from different peers in parallel and verifies every piece. Pieces are
announced with "have" messages and requested individually. Our design borrows
fixed-size chunks with per-chunk hashes, per-chunk requests, parallel multi-source
download and holder announcements (CHUNK_AVAILABLE). Unlike BitTorrent we do not
use a tracker (which is a central server), we use SHA-256 rather than SHA-1, and
we actively *place* replicas on peers instead of relying on voluntary seeding.

**Rendezvous / Highest-Random-Weight hashing (Thaler & Ravishankar 1998).** To map
an object to one of n servers, compute a pseudo-random weight for every
(object, server) pair and choose the server with the highest weight. All clients
agree without communication, load is balanced, and when a server is added or
removed only the objects whose top choice changes move. Choosing the k highest
weights gives k replicas. We use HRW with SHA-256 and add a deterministic cap
(Section 18).

**Gossip-based membership (Demers et al. 1987; Das et al. 2002 — SWIM).**
Epidemic protocols spread information by periodic exchanges with other members
and converge without a coordinator. SWIM separates failure detection from
membership dissemination. Our design uses periodic heartbeats for failure
detection and periodic PEER_LIST gossip for dissemination, with the rule that
only direct evidence (a packet from the peer itself) can mark a peer alive.

**SHA-256 (FIPS 180-4).** A cryptographic hash producing a 256-bit digest. It is
collision resistant, so equal digests imply equal content for all practical
purposes. It is not encryption: it cannot be reversed to obtain the data. We use
it as the file identifier, for chunk verification and for whole-file verification.

**Borrowed vs. our own decisions.** Borrowed: sequence numbers, cumulative ACKs,
SACK, adaptive RTO, Karn's rule, fast retransmit (TCP); Selective Repeat
(textbook ARQ); chunking with per-chunk hashes and parallel multi-source download
(BitTorrent); HRW hashing; heartbeat + gossip membership. Our own: the P2PGCP
header and message set; the session/destination-session mechanism against stale
packets; the per-file placement cap; pull-based repair by the intended holder with
"delete only after confirmation"; holder-announced inventories with versioned
deltas; the 2.5 s transfer stall detector with packet-level resume; the
round-robin upload pump with token-bucket rate limiting.

## 9. Functional Requirements

| ID | Requirement | Status |
|---|---|---|
| FR1 | Peer discovery by broadcast and bootstrap; bootstrap not needed after joining | Implemented, tested |
| FR2 | Membership list; detect join, leave, crash | Implemented, tested |
| FR3 | Group chat: per-sender order, no duplicates, under loss | Implemented, tested (0–30 % loss) |
| FR4 | Private messages | Implemented, tested |
| FR5 | Reliable transfer over UDP (Selective Repeat) | Implemented, tested |
| FR6 | Share files; ≥ 2 files of ≥ 2 MiB per peer | Implemented, tested |
| FR7 | Fixed-size chunks, ≥ 2 replicas, no complete file on one peer | Implemented, tested |
| FR8 | Joining peer receives catalog + locations and takes over storage | Implemented, tested |
| FR9 | Multi-source parallel download with integrity check | Implemented, tested |
| FR10 | Source failure during download → replica switch | Implemented, tested |
| FR11 | Automatic re-replication | Implemented, tested |
| FR12 | Simulated packet loss/dup/delay/reorder/corruption | Implemented, used in tests |
| FR13 | Statistics, logging, CLI commands | Implemented |

## 10. Non-Functional Requirements

* **Decentralisation:** identical peers, no special role after joining.
* **Reliability:** no message loss/duplication while both ends are alive.
* **Fault tolerance:** survive any single peer crash without data loss.
* **Performance:** saturate a LAN link without starving chat (bounded windows, fair pump).
* **Portability:** Python 3.11+ standard library for networking; Windows 10/11 and Linux.
* **Robustness:** malformed packets never crash a peer; atomic metadata writes; bounded buffers.
* **Understandability:** short modules, comments explaining networking logic.

## 11. System Architecture

![Architecture of one peer](diagrams/fig_architecture.png)

Every peer is the same program (Figure 1). The `Node` owns one UDP socket through
`UDPTransport`; a receiver thread validates each datagram and the Node dispatches
it by message type to the membership manager, the reliable channel manager
(streams 1–3), the chunk fetcher (incoming file data) or the uploader (ACKs for
outgoing file data). Above these, the chat service, the replication manager and
the download manager implement the application features. A timer thread drives
retransmissions, stall detection, heartbeats and replication.

![Four-peer full mesh](diagrams/fig_topology.png)

After joining, every pair of peers communicates directly (Figure 2). The
bootstrap peer only introduces; any member can be used as bootstrap.

## 12. Application-Layer Protocol Specification

The normative specification is `PROTOCOL.md` (included in the appendix of the
submission). Summary:

![Header layout](diagrams/fig_header.png)

| Field | Offset | Size | Type | Meaning |
|---|---|---|---|---|
| Magic | 0 | 2 | uint16 | 0x5047 "PG" |
| Version | 2 | 1 | uint8 | 0x10 = v1.0 (major in high nibble) |
| Message Type | 3 | 1 | uint8 | Section 3 of PROTOCOL.md |
| Flags | 4 | 1 | bitmask | RELIABLE, MORE_FRAGMENTS, RETRANSMISSION, LAST_PACKET |
| Header Length | 5 | 1 | uint8 | 40 |
| Sender Peer ID | 6 | 8 | bytes | persistent random identity |
| Sender Session | 14 | 4 | uint32 | per launch; larger = newer |
| Destination Session | 18 | 4 | uint32 | receiver's session or 0 |
| Stream ID | 22 | 4 | uint32 | 0, 1, 2, 3 or ≥ 1024 |
| Sequence Number | 26 | 4 | uint32 | per stream |
| Acknowledgement Number | 30 | 4 | uint32 | cumulative ACK in ACK packets |
| Payload Length | 34 | 2 | uint16 | ≤ 1160 |
| Checksum | 36 | 4 | uint32 | CRC-32 of datagram with this field zero |

All integers are big-endian (network byte order); Python format `!HBBBB8sIIIIIHI`.
Maximum datagram is 1200 bytes; with 28 bytes of IP and UDP headers the IP packet
is 1228 bytes, below the 1500-byte MTU, so IP fragmentation never occurs. Control
payloads are compact UTF-8 JSON; file data is raw binary (1024 bytes per packet);
ACK payloads are binary (receive window, SACK count, SACK list). Messages larger
than 1160 bytes are fragmented over consecutive sequence numbers (flag
MORE_FRAGMENTS) and reassembled by concatenation, which is safe because the stream
is delivered in order.

**Message types** (28): DISCOVER 0x01, DISCOVER_REPLY 0x02, JOIN 0x03, JOIN_ACK
0x04, PEER_LIST 0x05, HEARTBEAT 0x06, LEAVE 0x07, PING 0x08, PONG 0x09, CHAT 0x10,
PRIVATE_CHAT 0x11, ACK 0x12, NACK 0x13, FILE_ANNOUNCE 0x20, FILE_LIST_REQUEST 0x21,
FILE_LIST_RESPONSE 0x22, METADATA_REQUEST 0x23, METADATA_RESPONSE 0x24, CHUNK_OFFER
0x30, CHUNK_REQUEST 0x31, CHUNK_DATA 0x32, CHUNK_ACK 0x33, CHUNK_COMPLETE 0x34,
CHUNK_AVAILABLE 0x35, INVENTORY_REQUEST 0x36, REPLICATE_REQUEST 0x40,
REPLICATE_COMPLETE 0x41, ERROR 0x7F. PROTOCOL.md gives, for each, the sender and
receiver, payload fields with examples, expected response, reliability and error
handling, plus Mermaid sequence diagrams for all 15 operations. Serialization is
tested against known byte sequences (`tests/test_protocol.py`).

## 13. Peer Discovery and Membership

**Discovery.** At start-up a peer broadcasts DISCOVER three times to
255.255.255.255 (and any `--broadcast` address) on the configured port range
5000–5010, and to 127.0.0.1 on those ports for several peers on one computer.
Every peer answers DISCOVER_REPLY; the newcomer then sends JOIN. If broadcast is
blocked, `--bootstrap ip:port` sends JOIN directly (every 1 s, up to 10 times).

**Joining.** JOIN_ACK contains the responder's identity and up to 15 known alive
peers; the newcomer sends JOIN directly to each of them. A peer is added to the
table only when a packet from that peer itself arrives ("fresh evidence"). Gossip
(PEER_LIST every 6 s) can only trigger a JOIN, never mark a peer alive, so stale
gossip cannot resurrect a crashed peer. Duplicate JOINs are answered again and
change nothing.

**Failure detection.** Heartbeats every 2 s. Any packet refreshes a peer's
last-seen time. ALIVE → SUSPECT after 5 s of silence → DEAD after 8 s. LEAVE (sent
three times by `/leave`) marks a peer LEFT immediately. DEAD/LEFT peers are
excluded from placement and their streams are torn down.

**Sessions and restarts.** The session ID is `launch_counter << 8 | random8`, so a
restarted peer always has a larger session. Packets with an older sender session
and packets whose destination session is not ours are discarded. A newer session
resets all stream state and inventory for that peer. All timers are configurable
in `config.py`.

## 14. Reliable Group Communication

A group message is sent as an independent reliable unicast to every alive member
(application-level multicast) on stream 1; private messages use stream 2 to one
member. The per-pair Selective Repeat stream gives **per-sender FIFO,
exactly-once delivery**. Example from the assignment: if the network delivers
packets 3, 1, 2, 2, the receiver buffers 3, delivers 1, then 2 (which releases
3), and discards the second 2 as a duplicate while re-acknowledging it; the user
sees "Hello", "How are you?", "Welcome" exactly once (unit test
`test_example_from_assignment_3_1_2_2`).

Handled cases: CHAT loss (RTO retransmission), ACK loss (duplicate discarded and
re-ACKed), duplicates, reordering, temporary unavailability (retransmission with
back-off up to 12 retries), sender restart (new session → new stream), new peer
joining mid-conversation (its stream starts at sequence 0, so it never waits for
older messages), peer leaving before acknowledgement (stream torn down; count of
undelivered messages reported). Chat history is a bounded deque of 500 entries.

**Guarantees and limitations.** While both peers are alive and connected,
every message is delivered once and in sender order. If a receiver dies
permanently, messages not yet acknowledged to it are discarded (reported). There
is no total order between different senders.

## 15. Selective Repeat ARQ Implementation

![Selective Repeat window](diagrams/fig_sr_window.png)

`reliability/selective_repeat.py` contains the algorithm without any socket code,
so it can be unit-tested deterministically.

**Sender.** `base` = oldest unacknowledged sequence number, `next_seq` = next new
one. New packets may be sent while `next_seq < base + min(W, rwnd)` (W = 32).
Each in-flight packet has its own deadline; on expiry only that packet is resent
and its timeout doubles (cap 4 s; chunk streams cap 1 s). If three higher
packets are SACKed while a packet is missing, it is resent immediately (fast
retransmit). On an ACK every packet below the cumulative number or listed in the
SACK list is marked acknowledged; RTT samples are taken only from packets never
retransmitted (Karn's rule) and fed into the per-peer RTO estimator.

**Receiver.** Packets below `expected` or already buffered are duplicates
(discarded, counted, re-ACKed); packets beyond `expected + W` are dropped; others
are buffered and the contiguous run from `expected` is delivered in order. Every
data packet is answered with an ACK containing the cumulative number, the free
window and the SACK list.

**RTO.** `SRTT ← 7/8·SRTT + 1/8·R`, `RTTVAR ← 3/4·RTTVAR + 1/4·|SRTT − R|`,
`RTO = SRTT + 4·RTTVAR`, clamped to [100 ms, 3 s], initial 300 ms.

**Flow control and fairness.** The receiver window (`rwnd`) bounds what the sender
may have outstanding. Bulk data is sent by a single upload pump that serves all
upload streams round-robin and enforces an optional token-bucket rate limit
(`/ratelimit`, KiB/s); chat and control packets bypass the pump.

**Parameters.** W = 32: 32 × 1 KiB in flight per stream is enough for LAN RTTs
(Section 29) while keeping buffers tiny (32 KiB per stream). Initial RTO 300 ms
(conservative until RTT is measured), minimum 100 ms to avoid spurious
retransmissions caused by operating-system scheduling jitter, retry limit 12 for
chat/control (≈ 20 s with back-off).

## 16. Distributed File Storage

Terminology: a **file** (identified by SHA-256 of its content) is split into
**chunks** (256 KiB, the last may be shorter); a chunk is sent as **packets**
(1024 bytes of data each) over a **transfer stream** (one per chunk transfer); a
**replica** is a verified copy of a chunk in a peer's managed storage.

Each peer keeps four kinds of data strictly apart: (1) original user files — only
read, never deleted; (2) managed chunk storage `runtime/<name>/chunks/<fid>/<i>.chk`;
(3) temporary download data `downloads/.partial/`; (4) completed downloads. Every
chunk is verified against its SHA-256 when stored, at start-up and whenever it is
served. Metadata (`FileMeta`: file ID, name, owner, size, chunk size, number of
chunks, chunk hashes, timestamp) is immutable and replicated on every peer;
merging catalogs is a set union keyed by file ID, so conflicts cannot occur.
Metadata files are written atomically (temporary file, fsync, `os.replace`).

The original file is used only as a *seed* during initial distribution. Downloads
use only managed replicas (`have` inventory), never seeds. Integration test 17
moves every original file away after distribution and verifies downloads still work.

**Confirmed vs. intended locations.** A peer announces a chunk (CHUNK_AVAILABLE)
only after it has verified and stored it; the inventory table holds only these
confirmed locations. The intended locations (placement) are computed separately.
`/replicas` shows both.

## 17. Chunking and Replication

![Chunking and placement](diagrams/fig_chunking.png)

For four peers sharing two 2 MiB files each: 8 files, 16 MiB, 64 chunks,
128 replicas (RF = 2), 32 MiB of managed chunk data. Measured distribution after
replication (Graph 8): A 32 chunks (8.0 MiB), B 30 (7.5 MiB), C 31 (7.75 MiB),
D 35 (8.75 MiB) — total 128 replicas, every peer holding chunks of all 8 files but
no peer holding all chunks of any file.

**Sharing sequence.** `/share` hashes the file, adds the metadata, registers the
seed, sends FILE_ANNOUNCE and CHUNK_OFFER to all peers, computes the placement,
copies its own assigned chunks from the seed and sends REPLICATE_REQUEST to the
other intended holders. Holders pull their chunks (CHUNK_REQUEST with
`src=seed`), verify, store, announce, and reply REPLICATE_COMPLETE.

## 18. Rendezvous Hashing

`score(fid, i, P) = first 8 bytes of SHA-256(fid_bytes ‖ uint32_be(i) ‖ peerid_bytes)`
(44 input bytes, unambiguous fixed-length encoding). For each chunk all eligible
peers (ALIVE or SUSPECT, including self) are ranked by score and the two highest
are the intended holders. Every peer with the same membership view computes the
same placement, so no coordination is needed.

**Why HRW alone is not enough.** Each chunk is placed independently. With four
peers a given peer is in the top two for a chunk with probability 1/2, so it wins
all eight chunks of a file with probability (1/2)⁸ = 1/256; over 4 peers × 8 files
this happens with about 12 % probability — which would violate "no peer holds a
complete file". **Our constraint:** a per-file cap
`cap = min(ceil(RF·N/P) + 1, N − 1)` chunks per peer (5 for N = 8, P = 4). Chunks
are processed in index order; for each, the highest-ranked peers below the cap are
chosen. If the cap is infeasible (e.g. 2 peers, RF = 2: every peer must hold every
chunk) the placement is marked **DEGRADED** and data preservation wins. The unit
tests check 300 files for the "no complete copy" property, minimal movement
when a fifth peer joins (< 60 % of replicas move; ideal is 40 %), and determinism.

## 19. Multi-Source Parallel Downloading

A download coordinator thread repeatedly assigns pending chunks: candidates are
alive peers whose confirmed inventory contains the chunk (excluding sources that
already failed for that chunk); at most 2 chunks per source and 6 in total are in
flight; the source with fewest failures, then fewest active transfers, then
lowest RTT is chosen. Each chunk transfer is a separate stream (random 32-bit ID ≥
1024): CHUNK_REQUEST → CHUNK_DATA (Selective Repeat, W = 32) → SHA-256 check →
CHUNK_COMPLETE. Verified chunks are written as `.part` files; when all are present
they are merged into a temporary file, the whole-file SHA-256 is compared to the
file ID, and only then is the file atomically renamed into `downloads/`. With
`--remote` the downloader ignores its own stored chunks (used to demonstrate
multi-source transfer); by default verified local chunks are reused.

Measured: with 3, 4, 5 and 6 peers a download used 2, 3, 4 and 4–5 distinct
remote sources respectively, with overlapping transfer periods (integration test 8
checks overlap explicitly). Live progress shows percentage, chunks, active
sources, speed, elapsed time and retransmissions.

## 20. Fault Tolerance and Recovery

![Failure timeline](diagrams/fig_failure_timeline.png)

When a source stops sending, the fetch for that chunk sees no packet for 2.5 s
(transfer stall timeout, independent from the 8 s membership timeout) and fails.
The downloader keeps the already-received packets, excludes the source for that
chunk, and the coordinator re-requests the chunk from another confirmed holder
with `start` = first missing packet, so only the missing part is transferred
again. A NACK ("not_held", "corrupt", "busy") or a SHA-256 mismatch triggers the
same switch immediately. Verified chunks are never discarded. If all holders of a
chunk fail, the coordinator waits and retries up to five rounds and then reports
an explicit failure — completion is never declared without whole-file
verification. Console output follows the required format:
`[FAILURE] Chunk 3 from Peer B: timeout (kept 97/256 packets)`,
`[RECOVERY] Searching alternate replica for chunk 3: D`,
`[SUCCESS] Download ... completed`, `[INTEGRITY] SHA-256 MATCH`.

For the live demonstration `/ratelimit 64` (or `--demo`) limits upload speed to
64 KiB/s so a 2 MiB download lasts long enough for the instructor to terminate a
source; this slows real transfers and does not simulate anything.

**Measured (5 trials, 4 peers, sources limited to 128 KiB/s, the downloaded file
chosen so the downloader holds none of its chunks, an active source killed 0.8 s
after it started sending):**

| Trial | Victim | Chunks affected | Failure detected after kill (s) | First chunk recovered from another replica (s) | Download time (s) | SHA-256 |
|---|---|---|---|---|---|---|
| 1 | B | 4 | 2.539 | 4.544 | 7.80 | MATCH |
| 2 | B | 3 | 2.589 | 4.602 | 9.81 | MATCH |
| 3 | B | 4 | 2.501 | 5.765 | 7.69 | MATCH |
| 4 | B | 4 | 2.519 | 4.673 | 7.77 | MATCH |
| 5 | D | 4 | 2.543 | 5.972 | 9.84 | MATCH |

Detection time is 2.54 ± 0.03 s (the 2.5 s stall timeout plus up to one 100 ms
check interval). Recovery time includes re-transferring the rest of the affected
chunk at the 128 KiB/s limit. Without failure the same downloads took
6.43 ± 0.93 s; with failure 8.58 ± 1.14 s (Graph 9): about 2.2 s extra, all
downloads complete and verified.

## 21. Automatic Re-Replication

Every peer runs the replication loop (every 2 s or when nudged) once membership
has been stable for 3 s (stabilisation delay, to avoid moving data during brief
glitches). It recomputes the placement for the current members; a peer that is
now an intended holder of a chunk it lacks pulls it from a surviving confirmed
holder (or, during initial distribution, from the owner's seed), verifies,
stores and announces it. Because only the intended holder pulls, repair
ownership is deterministic and no chunk is repaired twice. A peer holding a chunk
it is no longer intended for deletes it **only after every intended holder has
confirmed** its copy, so a replica is never removed before its replacement is
verified. If no surviving replica exists the chunk is reported UNAVAILABLE.
Graph 11 shows the measured status before the failure, after detection and after
repair. The same loop implements take-over by a joining peer (integration test 16).

## 22. Data Structures and Algorithms

| Structure | Python type | Use |
|---|---|---|
| Peer table | `dict[peer_id → PeerInfo]` | membership, O(1) lookup |
| Reliable streams | `dict[(peer_id, stream) → SRSender/SRReceiver]` | stream isolation |
| SR in-flight | `dict[seq → Slot]` + `deque` of pending | per-packet timers |
| SR receive buffer | `dict[seq → payload]` | out-of-order buffering |
| Catalog | `dict[fid → FileMeta]` (frozen dataclass) | metadata |
| Inventory | `dict[peer → {ver, have: set, seed: set}]` | confirmed locations |
| Delayed packets | `heapq` | impairment |
| Chat history | `deque(maxlen=500)` | bounded memory |

Algorithms: Selective Repeat (O(W) work per poll), Jacobson/Karels RTO, HRW
placement O(N · P log P) per file, greedy capped assignment, least-loaded source
selection O(holders), token-bucket rate limiting, versioned delta inventory sync.

## 23. Concurrency and Thread Management

Threads: UDP receiver; delayed-send; upload pump; timer (20 ms tick:
retransmissions; 100 ms: stall detection; 200 ms: heartbeats, failure detection,
replication; 1 s: inventory announcements); one coordinator per download; a pool
of four workers for chunk assembly and hashing; the CLI thread. Each shared
structure has its own lock; locks protect only short dictionary operations;
callbacks and socket sends run outside locks; waits use `Event`/`Condition` with
timeouts (no busy waiting). Exceptions inside handlers and the pump are caught and
logged so a bug cannot kill a thread silently. Durations use
`time.perf_counter()` (monotonic, sub-microsecond) because on Windows with Python
3.12 `time.monotonic()` advances in ~16 ms steps, which would make RTT samples
useless (an issue we found and fixed — Section 32).

## 24. Implementation Details

* Language: Python 3.12 (compatible with 3.11+), standard `socket`, `struct`,
  `hashlib`, `zlib`, `threading`; Rich for the terminal; Matplotlib for graphs.
* About 3,900 lines of application code (including comments and docstrings) in 28 modules, plus tests and scripts; every peer runs `main.py`.
* Windows specifics: `SIO_UDP_CONNRESET` disabled so that ICMP "port unreachable"
  from a crashed peer does not break `recvfrom`; 4 MiB socket buffers.
* CLI: 29 commands, colour-coded events, prompt redrawn after asynchronous output.
* `--json` mode prints one JSON event per line and reads commands from stdin; the
  tests and experiments use it to drive real peer processes.
* Security hygiene: packet validation (magic, version, lengths, flags, CRC),
  JSON schema checks, file names sanitised, bounded buffers and message sizes.

## 25. Experimental Setup

* Hardware/OS: one Windows 10 Pro laptop; Python 3.12.10. **All results are
  localhost results** (all peers as separate processes on one computer, real UDP
  sockets over the loopback interface). Physical multi-laptop measurements were
  not performed in our environment; `scripts/run_experiments.py` starts all
  peers on one computer, and its `--env lan` option only changes the label written to the CSV files.
  Across laptops, peers must be started by hand and measured with `/ping`, `/get` and `/stats`.
* Default configuration: 4 peers, 2 files × 2 MiB per peer, chunk 256 KiB, RF 2,
  window 32, downloads with `--remote`.
* Impairment: applied by the sender just before `sendto()` with a seeded RNG,
  counted separately (`sim_dropped`); categories data/ack/chat/control.
* Repetitions: 3 trials per point (5 for failure experiments); graphs show mean ± standard deviation.
* Definitions: transfer time = monotonic time from download start until whole-file
  SHA-256 verified; goodput (Mbps) = verified remote bytes × 8 / (time × 10⁶);
  retransmission % = data retransmissions / data packets sent × 100 (summed over
  sources); chat delivery % = unique delivered / expected × 100; storage overhead =
  managed replica bytes / original bytes; recovery time = first verified chunk from
  an alternate remote replica − time of kill; chat latency = receive wall-clock −
  send wall-clock (valid on one host; across laptops use `/ping` RTT because
  clocks are not synchronised).

## 26. Testing Methodology

* **Unit tests (35):** protocol known-answer bytes, malformed packet rejection,
  ACK encoding; Selective Repeat over a simulated lossy link (0–40 % loss, 80 % ACK
  loss, duplication, reordering), window/rwnd limits, selective and fast
  retransmission, retry exhaustion, RTO bounds; chunking, metadata validation,
  path sanitising, chunk-store corruption detection and restart verification,
  seeds, inventory deltas; HRW definition, determinism, no-full-copy property over
  300 files, balance, movement on join, degraded cases, cap formula.
* **Integration tests (6, real processes and sockets):** see the table below.
* All tests: `python -m pytest -q` → **41 passed** (about 2 minutes).

| Assignment test | Automated in | Result |
|---|---|---|
| 1 Peer discovery (4 processes) | `test_discovery_dynamic_join_and_bootstrap_failure` | PASS |
| 2 Dynamic joining (5th peer) | same | PASS |
| 3 Bootstrap failure | same | PASS |
| 4 Group chat 100 ordered messages | `test_group_chat_ordered_exactly_once_under_loss[0]` | PASS |
| 5 Packet loss 0/10/20 % (+5, 30 % in experiments) | `...[0/10/20]` + `run_experiments chat` | PASS |
| 6 ACK loss | loss applied to all categories incl. ACKs; unit `test_ack_loss_...` | PASS |
| 7 Distributed storage (8 files, 128 replicas, physical files, no full copy) | `test_storage_multisource_download_and_crash_recovery` | PASS |
| 8 Multi-source download with overlap | same | PASS |
| 9 Kill an active source | same | PASS |
| 10 Re-replication | same | PASS |
| 11 File integrity (SHA-256) | same | PASS |
| 12 Corrupted chunk | `test_corruption_new_peer_offline_sources_restart_and_leave` | PASS |
| 13 Concurrent chat + downloads | `run_experiments chat` (Graph 7) | Measured |
| 14 Peer restart | `test_corruption_...` | PASS |
| 15 Large files 2/5/10/20 MiB | `run_experiments filesize` (Graph 5) | Measured |
| 16 Metadata sync for new peer | `test_corruption_...` | PASS |
| 17 Original files offline | `test_corruption_...` | PASS |
| 18 Graceful departure | `test_corruption_...` | PASS |

## 27. Measured Results

**Packet loss (4 peers, 2 MiB download, loss on data + ACK packets at every peer, 3 trials):**

| Loss | Transfer time (s) | Goodput (Mbps) | Data retransmissions | Retransmission % | Simulated drops |
|---|---|---|---|---|---|
| 0 % | 0.265 ± 0.015 | 63.3 ± 3.4 | 0 | 0.00 | 0 |
| 5 % | 0.735 ± 0.255 | 25.2 ± 10.1 | 119 | 5.48 | 215 |
| 10 % | 2.50 ± 1.00 | 7.4 ± 2.6 | 237 | 10.36 | 442 |
| 20 % | 7.87 ± 1.10 | 2.16 ± 0.28 | 518 | 20.17 | 912 |

Every download completed with a matching SHA-256.

**Window size (goodput, Mbps, mean of 3):**

| Window | 1 | 2 | 4 | 8 | 16 | 32 | 64 |
|---|---|---|---|---|---|---|---|
| raw localhost | 57.9 | 65.8 | 59.0 | 64.8 | 67.8 | 66.8 | 68.5 |
| +10 ms delay per packet | 0.97 | 1.93 | 3.78 | 7.14 | 13.3 | 28.2 | 43.6 |

**Network size:** 2 peers 53.3 Mbps (1 source), 3 peers 64.4 (2), 4 peers 54.4 (3),
5 peers 64.9 (4), 6 peers 63.7 (4–5 sources).

**File size:** 2 MiB 0.264 s, 5 MiB 0.657 s, 10 MiB 1.32 s, 20 MiB 2.59 s
(≈ 64 Mbps at every size: time grows linearly).

**Chat:** 100 % of 100 messages delivered in order with zero duplicates at 0, 5,
10, 20 and 30 % loss on chat + ACK packets, needing 0, 10, 35, 74 and 107
retransmissions. One-way latency idle: median 1.28 ms (p95 2.28 ms); during two
downloads to the receiving peer: median 1.99 ms (p95 40.8 ms, max 45 ms).

**Failure:** see the table in Section 20 (detection 2.54 ± 0.03 s, recovery
4.5–6.0 s, download 6.43 s → 8.58 s, 5/5 SHA-256 matches). Replication status:
before failure 64/64 chunks healthy; 9 s after the kill 30 healthy + 34 degraded
(one replica left, none unavailable); after re-replication 64/64 healthy again.

**Storage:** 128 replicas: A 32, B 30, C 31, D 35 chunks; storage overhead = 32 MiB / 16 MiB = **2.0**.

### 27.1 Execution evidence (run on 21 December 2026)

The final version of the code was run on our laptop (Windows 10, Python 3.12) before submission:

* **Automated tests:** `python -m pytest -q` → **41 passed** in 112 s (35 unit tests and 6 multi-process
  integration tests using real UDP sockets and real process kills).
* **End-to-end demonstration:** `python scripts/run_demo.py` → four peer processes, group and private
  chat, 8 files shared (128 replicas confirmed in 12.1 s), a rate-limited multi-source download, a hard kill
  of an active source, replica switching with packet-level resume, SHA-256 MATCH, and automatic
  re-replication. Complete console output (also saved in `results/run_logs/demo_run.txt`):

```
---------------------------- 1. Generating 8 test files (2 per peer, 2 MiB each) ----------------------------
-------------------- 2. Starting 4 independent peer processes (B, C, D bootstrap via A) ---------------------
  A (me)   6e26fa9d30dc5dde  172.19.166.35:5600  SELF
  B        e27120ecef0bff0f  127.0.0.1:5601  ALIVE
  C        79a0d5e17cbab49b  127.0.0.1:5602  ALIVE
  D        af6065f975d2c970  127.0.0.1:5603  ALIVE
------------------------------------ 3. Group chat and a private message ------------------------------------
  B received: Hello everyone from A
  C received privately: this is only for C
----------- 4. Every peer shares its two files; waiting until every chunk has 2 verified replicas -----------
  64 chunks x RF=2 = 128 replicas confirmed in 12.1 s
  Placement of C_file2_2MB.bin:
  chunk 0: B, D  Healthy
  chunk 1: C, D  Healthy
  chunk 2: B, C  Healthy
  chunk 3: B, C  Healthy
  chunk 4: B, C  Healthy
  chunk 5: B, C  Healthy
  chunk 6: A, D  Healthy
  chunk 7: A, D  Healthy
----------------- 5. Rate-limited multi-source download on A (sources limited to 64 KiB/s) ------------------
  Active sources: B, C, D
-------------------- 6. KILLING peer D (an active source) - hard crash, no LEAVE message --------------------
  [FAILURE] chunk 0 from D: timeout (kept 63/256 packets) -> alternates ['B']
  [FAILURE] chunk 6 from D: timeout (kept 43/256 packets) -> alternates []
  [FAILURE] chunk 7 from D: timeout (kept 0/256 packets) -> alternates []
  chunk 6 verified from local (no remote replica left)
  chunk 7 verified from local (no remote replica left)
  chunk 2 verified from B
  chunk 1 verified from C
  chunk 4 verified from C
  chunk 3 verified from B
  chunk 0 verified from B
  chunk 5 verified from C
  [SUCCESS] C_file2_2MB.bin in 13.104 s, sources {'B': 3, 'C': 3}, replica switches 3
  [INTEGRITY] SHA-256 MATCH
----------------------------- 7. Automatic re-replication among the 3 survivors -----------------------------
  RF=2 restored for all 64 chunks; confirmed 12.8 s after the kill (8 s failure detection + 3 s stabilisation
+ copy time)
```

Notes on this run: peer D was killed while it was sending chunks 0, 6 and 7. Chunk 0 was resumed from
peer B starting at packet 63 (the 63 packets already received were kept). Chunks 6 and 7 had their only
other copy on the downloading peer itself, so the downloader used its own verified copy instead of waiting.
All other chunks came from B and C in parallel, and the whole file matched its SHA-256.

## 28. Performance Graphs

![Graph 1](../results/graphs/g01_loss_vs_time.png)

![Graph 2](../results/graphs/g02_loss_vs_goodput.png)

![Graph 3](../results/graphs/g03_loss_vs_retransmissions.png)

![Graph 4](../results/graphs/g04_peers_vs_throughput.png)

![Graph 5](../results/graphs/g05_filesize_vs_time.png)

![Graph 6](../results/graphs/g06_window_vs_throughput.png)

![Graph 7](../results/graphs/g07_chat_latency.png)

![Graph 8](../results/graphs/g08_storage_distribution.png)

![Graph 9](../results/graphs/g09_failure_download_time.png)

![Graph 10](../results/graphs/g10_recovery_time.png)

![Graph 11](../results/graphs/g11_replication_status.png)

![Graph 12](../results/graphs/g12_chat_delivery.png)

## 29. Discussion of Results

**Loss (Graphs 1–3).** The retransmission percentage tracks the injected loss
almost exactly (5.5 %, 10.4 %, 20.2 %), showing that Selective Repeat resends only
what was lost — Go-Back-N would resend whole windows. At 0 % loss there were zero
retransmissions, so the RTO is not too aggressive. Transfer time grows faster than
the loss rate because each lost packet costs at least one RTO (≥ 100 ms) unless
fast retransmit catches it, and lost ACKs (also dropped) delay window advance;
with 20 % loss on both data and ACKs a 2 MiB file still completes in ~8 s.

**Window (Graph 6).** On raw localhost the RTT is ~0.1 ms, so even W = 1 is not the
bottleneck — the CPU (Python) is, at ~60–68 Mbps. With 10 ms added per packet
(RTT ≥ 20 ms) goodput doubles every time the window doubles, exactly as the
formula throughput ≈ W × packet size / RTT predicts — the classic justification
for sliding windows and against Stop-and-Wait. The default W = 32 is in the linear
region for Wi-Fi-like delays, and W = 64 still helps at 20 ms RTT, but larger windows
increase burst losses and buffers; 32 is our balance for LAN use.

**Peers and file size (Graphs 4–5).** On one computer all processes share the same
CPU, so more sources do not increase aggregate throughput (≈ 54–65 Mbps for 2–6
peers); the scheduler nevertheless spread chunks over 1→4/5 distinct sources as
peers were added. On a real LAN each source has its own CPU and NIC, so parallel
sources should help when a single source's upload is the limit — demonstrated
artificially by rate limiting in the failure experiments. Download time is linear in
file size (constant ~64 Mbps), so there is no per-file overhead problem.

**Chat during transfers (Graph 7).** Median latency rises only from 1.3 to 2.0 ms,
but the tail grows to ~40 ms because chat packets share the receiver's socket
queue and Python interpreter with thousands of data packets per second. Sending
chat immediately (bypassing the pump) keeps the median low; a lower window or rate
limit would reduce the tail further at the cost of throughput — the WP2 trade-off.

**Chat under loss (Graph 12).** Delivery stays at 100 % with in-order, duplicate-free
display; the price is retransmissions growing roughly linearly with loss
(≈ 3.5 per 1 % loss per 100 messages, including retransmissions caused by lost ACKs).

**Failure (Graphs 9–11).** See Section 20: detection happens at the 2.5 s stall
timeout, the replacement chunk is verified shortly after, and the download
finishes with a matching hash; replication returns to 64/64 healthy chunks after
the 8 s membership timeout plus the 3 s stabilisation delay and the copy time.

## 30. Engineering Trade-Offs (WP2)

| Conflict | Our choice and justification |
|---|---|
| Speed vs reliability | Full reliability (SR ARQ) for everything; speed recovered with windows (Graph 6) and parallel streams. Cost under loss shown in Graphs 1–3. |
| Replication vs storage | RF = 2 → overhead 2.0 (measured). Survives one failure; RF = 3 would cost 3.0. |
| Replication vs bandwidth | Repair copies only missing chunks; 3 s stabilisation avoids churn; surplus deleted only after confirmation (no ping-pong). |
| Chat latency vs file throughput | Chat bypasses the bulk pump; bulk bounded by window × streams and optional rate limit. Median chat latency barely changes; tail rises to ~40 ms (Graph 7). |
| Chunk size vs metadata | 256 KiB → 8 hashes per 2 MiB (≈ 600 B metadata) yet 8-way parallelism; 64 KiB would quadruple metadata and requests; 1 MiB would give only 2 chunks per file (poor spreading, cap impossible). |
| Window vs memory | 32 × 1 KiB = 32 KiB per stream; 6 streams = 192 KiB buffer per download. |
| Fast vs false failure detection | Membership 8 s (4 missed heartbeats → robust at 20 % loss); transfers 2.5 s (active streams normally see packets every few ms). |

## 31. CEP Attribute Mapping

| Attribute | Requirement | Implementation | Evidence | Test |
|---|---|---|---|---|
| WP1/WK3 Engineering fundamentals | UDP, IP, packet structure, sockets, reliable transfer | `udp_transport.py`, `packet.py`, `selective_repeat.py` | PROTOCOL.md §2, §5 | `test_protocol.py`, `test_reliability.py` |
| WP1/WK4 Specialist knowledge | distributed systems, P2P, fault tolerance, SR ARQ, distributed storage | `membership.py`, `replication.py`, `downloader.py` | Sections 13–21 | integration tests 1–18 |
| WP1/WK5 Engineering design | bandwidth, storage, placement, resources, concurrency | windows, pump + token bucket, HRW + cap, bounded queues | Sections 15, 18, 23 | Graphs 6–8 |
| WP1/WK8 Research literature | RFCs, BitTorrent, ARQ, HRW | Section 8 and references | — | — |
| WP2 Conflicting requirements | speed/reliability, RF/storage/bandwidth, chat/throughput, chunk size, window/memory, detection speed | Section 30 | Graphs 1–3, 6, 7, 8 | experiments |
| WP3 Depth of analysis | TCP vs custom UDP; SW/GBN/SR; central vs decentralised discovery; broadcast vs bootstrap; random vs HRW; single vs multi-source | DESIGN.md §2, Section 29 | Graph 6 (SW = W 1), Graph 4 | unit + experiments |
| WP4 Familiarity of issues | joining, crashes, loss, duplicates, reordering, partial downloads, metadata inconsistency, replica failure, delay | Sections 13–21 | logs, `/stats` | `test_reliability.py`, integration tests |
| WP7 Interdependence | networks + programming + DSA + OS concurrency + file handling + distributed systems | Section 22–24; subsystems depend on each other (membership → placement → storage → transfer) | architecture figure | full suite |

## 32. Challenges and Solutions

| Challenge | Solution |
|---|---|
| Windows `recvfrom` raised `ConnectionResetError` after sending to a crashed peer | disabled `SIO_UDP_CONNRESET` on the socket |
| RTT samples were 0 or 16 ms on Windows | `time.monotonic()` has ~16 ms resolution on Python 3.12/Windows → switched to `time.perf_counter()`; spurious retransmissions disappeared (0 at 0 % loss) |
| Upload pump silently died when `/ratelimit 0` was set mid-wait (division by zero) | rate read once per loop; pump body wrapped in exception logging |
| Event field named `kind` collided with `emit(kind, ...)`, so a repair was stored but never announced | positional-only event name parameter |
| HRW could place a complete file on one peer | deterministic per-file cap |
| Stale gossip could revive a crashed peer | only direct packets mark peers alive; gossip only triggers JOIN |
| Restarted peers confused by old packets | session IDs (sender + destination) |
| Killed source kept upload slots busy at the other side | downloader sends CHUNK_COMPLETE(ok=false) when abandoning a stream |
| Rich swallowed text such as `[me -> group]` as markup | escape all dynamic text |

## 33. Limitations

* No authentication/encryption; any member can read private messages on the wire.
* LAN-only (no NAT traversal); broadcast may be blocked on some networks (bootstrap works).
* Per-sender order only; no global order of chat messages.
* Both replicas lost within the detection + stabilisation window (~11 s) → chunk unavailable until re-shared.
* Full metadata on every peer (scales to hundreds of files, not millions).
* Measurements are from one computer; Wi-Fi numbers will differ.
* Python throughput ceiling ≈ 65 Mbps per downloader on our laptop.

## 34. Future Improvements

* Encryption and authentication (e.g. pre-shared group key, per-message MAC).
* Erasure coding (Reed–Solomon) to reduce overhead below 2.0 with the same fault tolerance.
* Congestion control (AIMD) for shared networks; delayed/aggregated ACKs.
* Vector clocks or a sequencer-less total order for chat.
* DHT-based metadata for very large catalogs; NAT traversal for Internet use.
* Persistent chat history synchronisation for late joiners.

## 35. Conclusion

We designed, specified, implemented, tested and measured a complete server-less
group communication and file-sharing system over UDP. Our own protocol, P2PGCP v1.0,
and our Selective Repeat implementation provide ordered, exactly-once chat and
reliable file transfer under heavy simulated loss. Rendezvous hashing with a cap
spreads two replicas of every chunk so that no peer holds a complete file, new
peers take over their share automatically, downloads combine several sources in
parallel with end-to-end SHA-256 verification, and the crash of an active source
is detected in about 2.6 s and handled transparently, followed by automatic
re-replication. All 41 automated tests pass and all graphs are generated from
measured data. The project connected transport-layer theory (ARQ, timers, flow
control), distributed-systems techniques (membership, gossip, placement,
replication) and operating-system concepts (threads, locks, atomic files) in one
working system.

## 36. References

1. J. Postel, "User Datagram Protocol," RFC 768, IETF, Aug. 1980.
2. W. Eddy (Ed.), "Transmission Control Protocol (TCP)," RFC 9293, IETF, Aug. 2022.
3. L. Eggert, G. Fairhurst and G. Shepherd, "UDP Usage Guidelines," RFC 8085 (BCP 145), IETF, Mar. 2017.
4. V. Paxson, M. Allman, J. Chu and M. Sargent, "Computing TCP's Retransmission Timer," RFC 6298, IETF, Jun. 2011.
5. M. Mathis, J. Mahdavi, S. Floyd and A. Romanow, "TCP Selective Acknowledgment Options," RFC 2018, IETF, Oct. 1996.
6. S. Bradner, "Key words for use in RFCs to Indicate Requirement Levels," RFC 2119, IETF, Mar. 1997.
7. B. Cohen, "The BitTorrent Protocol Specification," BEP 3, BitTorrent.org. Available: https://www.bittorrent.org/beps/bep_0003.html
8. B. Cohen, "Incentives Build Robustness in BitTorrent," Workshop on Economics of Peer-to-Peer Systems, Berkeley, CA, 2003.
9. D. G. Thaler and C. V. Ravishankar, "Using Name-Based Mappings to Increase Hit Rates," IEEE/ACM Transactions on Networking, vol. 6, no. 1, pp. 1–14, Feb. 1998.
10. J. F. Kurose and K. W. Ross, *Computer Networking: A Top-Down Approach*, 8th ed. Pearson, 2021 (Chapter 3: Transport Layer; Chapter 2: P2P file distribution).
11. V. Jacobson, "Congestion Avoidance and Control," in Proc. ACM SIGCOMM '88, 1988, pp. 314–329.
12. P. Karn and C. Partridge, "Improving Round-Trip Time Estimates in Reliable Transport Protocols," in Proc. ACM SIGCOMM '87, 1987, pp. 2–7.
13. National Institute of Standards and Technology, "Secure Hash Standard (SHS)," FIPS PUB 180-4, Aug. 2015.
14. A. Demers et al., "Epidemic Algorithms for Replicated Database Maintenance," in Proc. 6th ACM Symposium on Principles of Distributed Computing (PODC), 1987, pp. 1–12.
15. A. Das, I. Gupta and A. Motivala, "SWIM: Scalable Weakly-consistent Infection-style Process Group Membership Protocol," in Proc. IEEE DSN, 2002, pp. 303–312.
16. A. S. Tanenbaum and M. van Steen, *Distributed Systems*, 3rd ed., 2017.
17. Python Software Foundation, "socket — Low-level networking interface," Python 3 documentation. Available: https://docs.python.org/3/library/socket.html

## 37. Appendix

* **A. Protocol specification** — `PROTOCOL.md` (full message definitions and Mermaid sequence diagrams for all 15 operations).
* **B. Design document** — `docs/DESIGN.md` (alternatives, data structures, threads, storage layout).
* **C. All 20 diagrams** — `docs/diagrams/DIAGRAMS.md` (Mermaid) and `diagrams.html`.
* **D. Raw measurements** — `results/raw_data/*.csv`.
* **E. Requirement traceability matrix** — `PROJECT_STATUS.md`.
* **F. How to run** — `README.md`, `docs/INSTALLATION.md`, `docs/DEMO_GUIDE.md`.
* **G. Test commands** — `python -m pytest -q`; experiments `python scripts/run_experiments.py all`; graphs `python scripts/generate_graphs.py`.
* **H. GitHub repository** — https://github.com/Talha2218/p2p-group-communication-cep
