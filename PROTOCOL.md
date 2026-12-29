# P2PGCP — Peer-to-Peer Group Communication Protocol

**Version 1.0** · Transport: UDP over IPv4 · Status: implemented by this repository

This document is the normative specification. Every behaviour described here
is implemented in the code (file references in brackets). A peer written by
someone else that follows this document can interoperate with ours.

The key words MUST, SHOULD and MAY are used in their usual RFC 2119 sense.

---

## 1. Design overview

* Every peer runs identical code and owns **one UDP socket** (default port
  5000, configurable). The same socket is used for every message type.
* There is **no server**. A *bootstrap* address (or a LAN broadcast) is only
  used to find the first peer; after that, peers talk directly.
* Several logical **streams** are multiplexed over the one socket using the
  `Stream ID` header field (application-layer multiplexing, like ports
  inside a port):

| Stream ID | Name | Reliability | Used for |
|---|---|---|---|
| 0 | `UNSEQUENCED` | none (best effort; app-level retry where stated) | DISCOVER, JOIN, HEARTBEAT, PEER_LIST, LEAVE, PING/PONG, ACK, CHUNK_ACK, CHUNK_COMPLETE |
| 1 | `GROUP_CHAT` | Selective Repeat, in-order per sender | CHAT |
| 2 | `PRIVATE_CHAT` | Selective Repeat, in-order per sender | PRIVATE_CHAT |
| 3 | `CONTROL` | Selective Repeat, in-order per sender, fragmentation | file catalog, metadata, inventory, chunk requests, replication, NACK, ERROR |
| 4 – 1023 | reserved | — | MUST NOT be used |
| 1024 – 2³²−1 | `TRANSFER` | Selective Repeat, one stream per chunk transfer | CHUNK_DATA (+ CHUNK_ACK) |

Reliable streams 1–3 exist **independently for every ordered pair of peers**
(A→B stream 1 is unrelated to A→C stream 1 and to B→A stream 1). This gives
stream isolation: a lost file packet never blocks a chat message, and a lost
chat message to C never blocks chat to B.

---

## 2. Packet format

All multi-byte integers are **unsigned, big-endian (network byte order)**.
Python `struct` format string: **`!HBBBB8sIIIIIHI`** — header size **40 bytes**.

```
 0                   1                   2                   3
 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
+-------------------------------+---------------+---------------+
|        Magic (0x5047 "PG")    |   Version     |  Message Type |
+---------------+---------------+---------------+---------------+
|     Flags     | Header Length |                               |
+---------------+---------------+                               +
|                 Sender Peer ID (8 bytes)                      |
+                               +-------------------------------+
|                               |                               |
+-------------------------------+                               +
|                     Sender Session ID                         |
+---------------------------------------------------------------+
|                   Destination Session ID                      |
+---------------------------------------------------------------+
|                         Stream ID                             |
+---------------------------------------------------------------+
|                      Sequence Number                          |
+---------------------------------------------------------------+
|                   Acknowledgement Number                      |
+-------------------------------+-------------------------------+
|        Payload Length         |                               |
+-------------------------------+        Checksum (CRC-32)      |
|                               |                               |
+-------------------------------+-------------------------------+
|                    Payload (0 – 1160 bytes)                   |
```

(The ASCII art is schematic; the authoritative offsets are in the table.)

| # | Field | Offset | Size (B) | Type | Valid values / meaning |
|---|---|---|---|---|---|
| 1 | Magic | 0 | 2 | uint16 | MUST be `0x5047` (ASCII "PG"). Anything else is dropped silently. |
| 2 | Version | 2 | 1 | uint8 | High nibble = major, low nibble = minor. v1.0 = `0x10`. Receivers MUST drop packets whose major ≠ 1. |
| 3 | Message Type | 3 | 1 | uint8 | One of the codes in §3. Unknown codes → dropped (an ERROR MAY be returned). |
| 4 | Flags | 4 | 1 | uint8 bitmask | bit0 `0x01` RELIABLE (needs ACK) · bit1 `0x02` MORE_FRAGMENTS · bit2 `0x04` RETRANSMISSION · bit3 `0x08` LAST_PACKET (final packet of a chunk) · bits4-7 MUST be 0 |
| 5 | Header Length | 5 | 1 | uint8 | Bytes before the payload. v1.0 = **40**. Receivers MUST accept ≥ 40 and skip unknown extra header bytes (forward compatibility). |
| 6 | Sender Peer ID | 6 | 8 | bytes | Random 64-bit identity, generated once and persisted in `identity.json`. Shown as 16 hex digits. |
| 7 | Sender Session ID | 14 | 4 | uint32 | Changes on every launch: upper 24 bits = persisted launch counter, lower 8 bits = random. A **larger** value means a **newer** incarnation of the same peer. |
| 8 | Destination Session ID | 18 | 4 | uint32 | Session of the intended receiver as known by the sender, or 0 when unknown/broadcast. A receiver MUST drop any packet whose value is non-zero and differs from its own session (it was meant for an older incarnation). |
| 9 | Stream ID | 22 | 4 | uint32 | See §1 table. |
| 10 | Sequence Number | 26 | 4 | uint32 | Per (sender, receiver, stream) sequence number of DATA packets, starting at 0. For CHUNK_DATA it is the packet index within the chunk. 0 on unsequenced packets. |
| 11 | Acknowledgement Number | 30 | 4 | uint32 | Only meaningful in ACK / CHUNK_ACK: **cumulative ACK = next sequence number expected** (all lower numbers received). 0 otherwise. |
| 12 | Payload Length | 34 | 2 | uint16 | Bytes of payload. MUST equal datagram length − header length. Max **1160**. |
| 13 | Checksum | 36 | 4 | uint32 | CRC-32 (IEEE 802.3 polynomial, as `zlib.crc32`) of the entire datagram computed with this field set to 0. Mismatch → drop. |

**Sizes.** Maximum datagram = **1200 bytes** (header 40 + payload ≤ 1160).
1200 B plus 20 B IPv4 + 8 B UDP = 1228 B, well below the 1500 B Ethernet / Wi-Fi
MTU, so IP fragmentation never happens. CHUNK_DATA carries **1024 bytes** of
file data per packet (a power of two that keeps the arithmetic simple:
one 256 KiB chunk = exactly 256 packets).

**Payload encodings.**
* Control payloads are **JSON, UTF-8, compact separators** (`{"a":1}`).
* `CHUNK_DATA` payload is raw file bytes.
* `ACK` / `CHUNK_ACK` payload is binary (see §5.3).
* An empty payload is allowed (length 0).

### 2.1 Known-answer test vector

Header for a HEARTBEAT with sender ID `0102030405060708`, sender session 0x00000101,
destination session 0, stream 0, seq 0, ack 0, payload `{}`:

```
50 47 10 06 00 28 01 02 03 04 05 06 07 08 00 00 01 01
00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 02
<crc32 4 bytes> 7b 7d
```
The exact CRC is asserted in `tests/test_protocol.py`.

---

## 3. Message types

| Code | Name | Stream | Direction | Reliable | Purpose |
|---|---|---|---|---|---|
| 0x01 | DISCOVER | 0 | joiner → broadcast/ports | no (repeated 3×) | "Is anybody there?" |
| 0x02 | DISCOVER_REPLY | 0 | peer → joiner | no | "I am here" + my identity |
| 0x03 | JOIN | 0 | joiner → known peer | app retry every 1 s, max 10 | Request membership |
| 0x04 | JOIN_ACK | 0 | peer → joiner | no (JOIN is retried) | Accept + responder identity + peer list |
| 0x05 | PEER_LIST | 0 | any → any | no (periodic) | Membership gossip |
| 0x06 | HEARTBEAT | 0 | any → every peer | no (periodic, 2 s) | Liveness + state digests |
| 0x07 | LEAVE | 0 | leaver → every peer | no (sent 3×) | Graceful departure |
| 0x08 | PING | 0 | any → one peer | no | RTT measurement |
| 0x09 | PONG | 0 | reply | no | RTT measurement |
| 0x10 | CHAT | 1 | sender → each member | **yes** | Group message |
| 0x11 | PRIVATE_CHAT | 2 | sender → one member | **yes** | One-to-one message |
| 0x12 | ACK | 0 | receiver → sender | no | SR acknowledgement for streams 1–3 |
| 0x13 | NACK | 3 | responder → requester | **yes** | Request refused (e.g. chunk not held, server busy) |
| 0x20 | FILE_ANNOUNCE | 3 | sharer → every member | **yes** | New shared file metadata |
| 0x21 | FILE_LIST_REQUEST | 3 | any → any | **yes** | Ask for catalog summary |
| 0x22 | FILE_LIST_RESPONSE | 3 | reply | **yes** | Catalog summary |
| 0x23 | METADATA_REQUEST | 3 | any → any | **yes** | Ask full metadata of file IDs |
| 0x24 | METADATA_RESPONSE | 3 | reply | **yes** (fragmented) | Full metadata |
| 0x30 | CHUNK_OFFER | 3 | holder → requester | **yes** | Full inventory snapshot |
| 0x31 | CHUNK_REQUEST | 3 | downloader → holder | **yes** | Open a transfer stream for one chunk |
| 0x32 | CHUNK_DATA | ≥1024 | holder → downloader | **yes** (SR on that stream) | 1024-byte slice of a chunk |
| 0x33 | CHUNK_ACK | ≥1024 | downloader → holder | no | SR acknowledgement for a transfer stream |
| 0x34 | CHUNK_COMPLETE | 0 | downloader → holder | no | Chunk verified (or failed); stream closed |
| 0x35 | CHUNK_AVAILABLE | 3 | holder → every member | **yes** | Incremental inventory change |
| 0x36 | INVENTORY_REQUEST | 3 | any → holder | **yes** | Ask for full inventory (answered with CHUNK_OFFER) |
| 0x40 | REPLICATE_REQUEST | 3 | sharer → intended holder | **yes** | "Please store these chunks now" (hint) |
| 0x41 | REPLICATE_COMPLETE | 3 | holder → sharer | **yes** | "I stored and verified them" |
| 0x7F | ERROR | 3 | any → any | **yes** | Protocol error report |

### 3.1 Payload definitions

Keys are short to save space. `pid` = peer ID as 16 hex chars, `fid` = file ID
as 64 hex chars (SHA-256 of the file).

**DISCOVER** `{"n": nick, "ip": advertised_ip, "p": port}` → expected response DISCOVER_REPLY.

**DISCOVER_REPLY** `{"n": nick, "ip": advertised_ip, "p": port}` → joiner then sends JOIN.

**JOIN** `{"n": nick, "ip": advertised_ip, "p": port}`. A JOIN from an
already-known peer with the **same session** is a duplicate: it is answered
with JOIN_ACK again and changes nothing else. A JOIN with a **newer session**
means the peer restarted (§6.6). A JOIN with an **older** session is ignored.

**JOIN_ACK** `{"n": nick, "ip": advertised_ip, "p": port, "peers": [[pid, nick, ip, port, session], ...]}`
(at most 15 entries; the remainder arrives through PEER_LIST.)

**PEER_LIST** `{"peers": [[pid, nick, ip, port, session], ...]}` — only peers the
sender currently considers ALIVE (never SUSPECT/DEAD/LEFT). ≤ 15 entries per
packet; more entries are split over several packets.

**HEARTBEAT** `{"n": nick, "iv": inventory_version, "cd": catalog_digest, "pc": alive_peer_count}`
* `cd` = first 16 hex chars of SHA-256 over the sorted, concatenated file IDs of
  the sender's catalog. A receiver whose own digest differs sends
  FILE_LIST_REQUEST (rate-limited to once per 4 s per peer).
* `iv` = sender's inventory version. A receiver holding an older version sends
  INVENTORY_REQUEST.

**LEAVE** `{"reason": "user"}`.

**PING** `{"t": opaque_number}` · **PONG** echoes the same payload.

**CHAT** `{"m": text, "no": per-sender message number, "ts": sender wall-clock unix time}`
**PRIVATE_CHAT** same keys. Text is limited to 1000 UTF-8 bytes.

**ACK / CHUNK_ACK** binary, see §5.3.

**NACK** `{"ref": "CHUNK_REQUEST", "fid": fid, "c": chunk_index, "s": stream_id, "why": reason}`
where `why` ∈ `"not_held"`, `"corrupt"`, `"busy"`, `"unknown_file"`.

**FILE_ANNOUNCE** `{"meta": FileMeta}` (FileMeta below).

**FILE_LIST_REQUEST** `{}` → **FILE_LIST_RESPONSE** `{"files": [[fid, name, size], ...]}`.

**METADATA_REQUEST** `{"fids": [fid, ...]}` → **METADATA_RESPONSE** `{"metas": [FileMeta, ...]}`.

**FileMeta**
```json
{"fid": "<sha256 of whole file>", "name": "A_file1_2MB.bin", "size": 2097152,
 "cs": 262144, "nc": 8, "owner": "<pid>", "oname": "A",
 "hashes": ["<sha256 chunk 0>", "..."], "ts": 1766246400}
```
FileMeta is **immutable**: two metas with the same `fid` describe the same
bytes. Receivers MUST check `len(hashes) == nc == ceil(size / cs)` and
`cs == 262144` (v1.0 fixed chunk size) and drop invalid metas.

**CHUNK_OFFER** `{"ver": inventory_version, "have": {fid: [chunk_index, ...]}, "seed": {fid: [chunk_index, ...]}}`
(sent in answer to INVENTORY_REQUEST, and unsolicited to every peer right after `/share`).
`have` = verified chunks in managed distributed storage. `seed` = chunks the
sender can read from an original user-owned file it shared (used **only** for
initial replication, never for user downloads).

**CHUNK_AVAILABLE** `{"ver": new_version, "add": [[fid, idx], ...], "rem": [[fid, idx], ...]}`.
Applied only if `ver == last_known_version + 1`; otherwise the receiver sends
INVENTORY_REQUEST to resynchronise.

**INVENTORY_REQUEST** `{}` → CHUNK_OFFER.

**CHUNK_REQUEST** `{"fid": fid, "c": chunk_index, "s": stream_id, "start": first_packet_index, "why": "download"|"replicate", "src": "have"|"seed"}`
The holder answers by opening the stream (sending CHUNK_DATA) or with NACK.

**CHUNK_DATA** header `stream`=transfer stream, `seq`=packet index, flag
LAST_PACKET on the final packet; payload = bytes `[seq*1024, min((seq+1)*1024, chunk_len))` of the chunk.

**CHUNK_COMPLETE** `{"s": stream_id, "fid": fid, "c": idx, "ok": true|false}`.

**REPLICATE_REQUEST** `{"fid": fid, "chunks": [idx, ...]}` → after storing
them the receiver sends **REPLICATE_COMPLETE** `{"fid": fid, "chunks": [idx, ...]}`.

**ERROR** `{"code": int, "msg": text}` — codes: 1 malformed payload, 2 unsupported, 3 internal.

---

## 4. Identities, sessions and freshness

* **Peer ID** — 8 random bytes created on first launch and stored in
  `runtime/<name>/identity.json`; reused on restart.
* **Session ID** — new on every launch (`launch_counter << 8 | random8`).
  Receivers remember the highest session seen per peer:
  * packet with **older** session → dropped (stale packet from a previous run);
  * packet with **newer** session → the peer restarted: all reliable stream
    state to/from it is reset and its inventory is forgotten until re-announced.
* **Destination Session** guards the other direction: packets addressed to a
  previous incarnation of *me* are dropped.

---

## 5. Reliability: Selective Repeat ARQ

Implemented in `reliability/selective_repeat.py` and used identically for chat,
control and chunk transfer streams.

### 5.1 Sender
* `base` = oldest unacknowledged seq; `next_seq` = next new seq.
* May transmit while `next_seq < base + min(W, rwnd)` where **W = 32** packets
  (configurable) and `rwnd` is the receiver's advertised free buffer.
* Every unacked packet has its **own timer** (Selective Repeat). On timeout it
  alone is retransmitted (flag RETRANSMISSION) and its timeout doubles
  (exponential back-off, capped at 4 s on streams 1–3 and 1 s on transfer streams).
* **Fast retransmit:** if 3 packets with higher sequence numbers are SACKed
  while packet *k* is still missing, *k* is retransmitted immediately once.
* **RTO** — Jacobson/Karels (RFC 6298 style): `SRTT ← 7/8·SRTT + 1/8·R`,
  `RTTVAR ← 3/4·RTTVAR + 1/4·|SRTT−R|`, `RTO = SRTT + 4·RTTVAR`, clamped to
  [100 ms, 3 s], initial 300 ms. **Karn's rule:** RTT samples are taken only
  from packets that were never retransmitted. One estimator per remote peer.
* **Retry exhaustion:** after 12 retransmissions of one packet (control/chat)
  the stream is declared broken, an event is raised and the stream is reset.
  Transfer streams use a separate **stall timeout** (§8.4).

### 5.2 Receiver
* `expected` = lowest seq not yet received. Packets with
  `seq < expected` are duplicates: discarded, counted, **but re-ACKed** (the
  earlier ACK may have been lost).
* Packets with `expected ≤ seq < expected + W` are buffered (duplicates in the
  buffer are discarded). Packets beyond the window are dropped.
* Buffered packets are delivered to the application **in order**, each exactly
  once, as soon as the gap before them is filled.

### 5.3 ACK / CHUNK_ACK format
Header: `Stream ID` = the stream being acknowledged, `Acknowledgement Number`
= cumulative ACK (= `expected`), `Sequence Number` = 0.
Payload (binary, big-endian):

| Offset | Size | Field |
|---|---|---|
| 0 | 2 | `rwnd` — free receive-buffer slots |
| 2 | 2 | `n` — number of SACK entries (≤ 64) |
| 4 | 4·n | SACK list — seqs ≥ `expected` already buffered |

An ACK is sent for **every** data packet received (including duplicates).

### 5.4 Fragmentation (streams 1–3)
A message whose JSON payload exceeds 1160 bytes is cut into 1160-byte pieces
sent with **consecutive sequence numbers**; every piece except the last has
flag MORE_FRAGMENTS. Because the stream is delivered in order, the receiver
reassembles by concatenating pieces until a piece without MORE_FRAGMENTS
arrives. Max reassembled message: 256 KiB.

---

## 6. Membership

Timers (all configurable in `config.py`): heartbeat **2 s**, suspect after
**5 s** silence, dead after **8 s** silence, peer-list gossip every **6 s**.

### 6.1 Discovery (LAN broadcast)
```mermaid
sequenceDiagram
    participant N as New peer
    participant LAN as Broadcast 255.255.255.255:5000-5010 (+127.0.0.1 ports)
    participant P as Existing peer
    N->>LAN: DISCOVER (×3, 0.3 s apart)
    LAN->>P: DISCOVER
    P->>N: DISCOVER_REPLY
    N->>P: JOIN
    P->>N: JOIN_ACK (+ peer list)
```

### 6.2 Joining via bootstrap
```mermaid
sequenceDiagram
    participant E as Peer E (new)
    participant B as Bootstrap B
    participant X as Other peers
    E->>B: JOIN (repeat every 1 s until JOIN_ACK, max 10)
    B->>E: JOIN_ACK {peers:[A,C,D]}
    E->>X: JOIN (direct, to each listed peer)
    X->>E: JOIN_ACK
    E->>X: FILE_LIST_REQUEST, INVENTORY_REQUEST (stream 3)
    X->>E: FILE_LIST_RESPONSE, CHUNK_OFFER
    E->>X: METADATA_REQUEST (unknown fids)
    X->>E: METADATA_RESPONSE (fragmented)
    Note over E: computes HRW placement, pulls its share (§9)
```
After JOIN_ACK the bootstrap has no special role; if it crashes the others are unaffected.

### 6.3 Membership synchronisation
Every 6 s each peer sends PEER_LIST (ALIVE peers only) to every ALIVE peer.
A receiver that learns about an unknown peer X **does not** mark it alive;
it sends JOIN directly to X and marks X ALIVE only when a packet **from X
itself** arrives. Gossip about a peer that is locally DEAD/LEFT with the same
or an older session is ignored. This prevents stale gossip from resurrecting a
crashed peer.

### 6.4 Heartbeats and failure detection
Every 2 s: HEARTBEAT to every ALIVE/SUSPECT peer. Any valid packet from a
peer refreshes `last_seen`. States:
`ALIVE —(5 s silence)→ SUSPECT —(8 s silence)→ DEAD`, `any → LEFT` on LEAVE,
`SUSPECT → ALIVE` on any packet. DEAD/LEFT peers are removed from placement
calculations and their streams are torn down.

### 6.5 Graceful departure
`/leave`: send LEAVE three times (50 ms apart) to every peer, stop. Receivers
mark LEFT immediately (no 8 s wait) → triggers re-replication (§9.3).

### 6.6 Restart
Same peer ID, higher session ID. Receivers reset stream state, forget the
old inventory, mark ALIVE, and process its new CHUNK_OFFER. The restarted peer
reloads its catalog and verifies its stored chunks from disk before announcing them.

---

## 7. Chat

### 7.1 Group chat
```mermaid
sequenceDiagram
    participant A
    participant B
    participant C
    A->>B: CHAT seq=5 (stream 1)
    A->>C: CHAT seq=5 (stream 1, separate pair state)
    B->>A: ACK cum=6
    Note over A,C: packet to C lost
    A->>C: CHAT seq=5 (RETRANSMISSION after RTO)
    C->>A: ACK cum=6
```
A group message is sent as a separate reliable unicast to every ALIVE
member (application-level multicast). Guarantees: **per-sender FIFO, no
duplicates, no gaps** while both ends stay alive. No total order across
different senders. A peer that joins later starts with a fresh stream (seq 0),
so it never waits for messages sent before it joined.

### 7.2 Private chat
Identical, but stream 2 and only one recipient. Private messages are **not
encrypted** in v1.0.

---

## 8. Files, chunks, packets

### 8.1 Terminology
* **File** — user data, identified by `fid = SHA-256(file)`.
* **Chunk** — fixed 256 KiB (262 144 B) slice; the last chunk may be shorter.
  A 2 MiB file has 8 chunks.
* **Packet** — one CHUNK_DATA datagram carrying ≤ 1024 B of a chunk.
  A full chunk is 256 packets.
* **Transfer stream** — one SR stream (ID ≥ 1024) moving one chunk from one holder to one requester.
* **Replica** — a verified copy of a chunk in a peer's managed storage. RF = 2.

### 8.2 Sharing
```mermaid
sequenceDiagram
    participant A as Sharer A
    participant All as Every peer
    participant H as Intended holders
    A->>A: hash file, build FileMeta, register as seed
    A->>All: FILE_ANNOUNCE {meta}
    A->>H: REPLICATE_REQUEST {fid, chunks}
    H->>A: CHUNK_REQUEST(src=seed) per chunk
    A->>H: CHUNK_DATA ... (SR)
    H->>A: CHUNK_COMPLETE ok
    H->>All: CHUNK_AVAILABLE {add}
    H->>A: REPLICATE_COMPLETE
```

### 8.3 Multi-source download
1. Look up FileMeta; for every chunk the candidate sources are the ALIVE peers
   whose `have` inventory contains it (never `seed`).
2. Up to 6 chunks are fetched concurrently, **max 2 per source**; the source
   with fewest active transfers, fewest failures and lowest RTT wins. With ≥ 2
   remote holders available, chunks are spread over ≥ 2 sources.
3. Per chunk: CHUNK_REQUEST → CHUNK_DATA (SR, W = 32) → verify SHA-256 →
   CHUNK_COMPLETE.
4. Verified chunks are written to `downloads/.partial/<fid>/`; finally merged,
   the whole-file SHA-256 is checked against `fid`, then atomically renamed.

### 8.4 Source failure during a download
```mermaid
sequenceDiagram
    participant D as Downloader
    participant B as Source B
    participant C as Replica C
    B-->>D: CHUNK_DATA seq 0..97
    Note over B: process killed
    Note over D: no packet for 2.5 s (stall timeout)
    D->>D: mark B failed for this download, keep packets 0..97
    D->>C: CHUNK_REQUEST {start: 98}
    C->>D: CHUNK_DATA seq 98..255
    D->>D: verify chunk SHA-256
    D->>C: CHUNK_COMPLETE ok
```
The transfer-level stall timeout (2.5 s) is much faster than membership death
(8 s). Already verified chunks and already received packets are kept.
If the request is NACKed, or the chunk fails verification, the next replica is used.

---

## 9. Placement, replication and repair

### 9.1 Rendezvous (HRW) score
`score(fid, idx, pid) = int.from_bytes(SHA-256( bytes.fromhex(fid) ‖ uint32_be(idx) ‖ bytes.fromhex(pid) )[0:8], "big")`
(32 + 4 + 8 = 44 input bytes.)

### 9.2 Placement with balance cap
Eligible peers = ALIVE ∪ SUSPECT (including self), sorted by `pid`.
For file with `N` chunks, `P` eligible peers, `RF` = min(2, P):
`cap = ceil(RF·N / P) + 1`, then `cap = min(cap, N − 1)` if `ceil(RF·N/P) ≤ N − 1`
else `cap = N` (**degraded**: impossible to avoid a full copy, reported).
For idx = 0 … N−1, rank peers by descending score; pick the first RF whose
per-file count < cap; if fewer than RF qualify, fill from the ranking ignoring
the cap (degraded). Every peer with the same view computes the same result.

### 9.3 Replication / repair loop (every 2 s, each peer independently)
Only runs when membership has been stable for 3 s (stabilisation delay).
1. For each chunk where *I* am an intended holder and do not hold it → pull it
   (CHUNK_REQUEST `why=replicate`) from a confirmed `have` holder, else from
   the owner's `seed`. Max 6 concurrent pulls per peer.
2. After storing and verifying: CHUNK_AVAILABLE `add` to everybody.
3. For each chunk I hold but am **not** intended for → delete only if **every**
   intended holder has it confirmed in its `have` inventory; then CHUNK_AVAILABLE `rem`.

Because only intended holders pull, repair ownership is deterministic and no
two peers repair the same replica. If no `have`/`seed` source exists the chunk
is reported **UNAVAILABLE**; nothing is invented.

---

## 10. Error handling summary

| Condition | Action |
|---|---|
| bad magic / version / length / checksum | drop, count `malformed` |
| JSON decode error | drop, send ERROR code 1 |
| stale session (sender or destination) | drop, count `stale` |
| duplicate data packet | drop, re-ACK, count `duplicates` |
| retry exhaustion on stream 1–3 | `warning` event (names the stream and the number of undelivered messages), reset stream |
| transfer stall 2.5 s / NACK / hash mismatch | switch replica |
| all replicas failed | chunk retried later (up to 5 rounds), then download fails with explicit error |


---

## 11. Message sequences for every operation

Each operation below lists the exact message order. Operations 1, 2, 7, 10 and 12
also appear in sections 6–8 above.

### 11.1 Peer discovery — see §6.1 · 11.2 Peer joining — see §6.2

### 11.3 Membership synchronisation
```mermaid
sequenceDiagram
    participant X as Peer X
    participant Y as Peer Y
    participant Z as Peer Z (unknown to Y)
    loop every 6 s
        X->>Y: PEER_LIST {peers:[... Z ...]} (ALIVE only)
    end
    Y->>Z: JOIN (Z unknown: contact directly)
    Z->>Y: JOIN_ACK
    Note over Y: Z marked ALIVE only now (fresh evidence)
```

### 11.4 Heartbeat exchange and failure detection
```mermaid
sequenceDiagram
    participant A
    participant B
    loop every 2 s
        A->>B: HEARTBEAT {n, iv, cd, pc}
        B->>A: HEARTBEAT {n, iv, cd, pc}
    end
    Note over B: B crashes
    Note over A: 5 s silence -> SUSPECT
    Note over A: 8 s silence -> DEAD, streams reset, repair starts
    A->>B: (heartbeats stop)
    opt digest mismatch seen in a heartbeat
        A->>B: FILE_LIST_REQUEST / INVENTORY_REQUEST
    end
```

### 11.5 Group chat — see §7.1

### 11.6 Private chat
```mermaid
sequenceDiagram
    participant A
    participant B
    A->>B: PRIVATE_CHAT seq=n (stream 2) {m, no, ts}
    B->>A: ACK cum=n+1
    Note over A,B: no other peer receives anything
```

### 11.7 File sharing and 11.8 chunk distribution — see §8.2

### 11.9 File metadata synchronisation
```mermaid
sequenceDiagram
    participant N as Peer with missing metadata
    participant P as Peer
    P->>N: HEARTBEAT {cd: "3fa1..."} (digest differs)
    N->>P: FILE_LIST_REQUEST
    P->>N: FILE_LIST_RESPONSE {files:[[fid,name,size],...]}
    N->>P: METADATA_REQUEST {fids:[unknown...]}
    P->>N: METADATA_RESPONSE {metas:[...]} (fragmented if > 1160 B)
    N->>P: INVENTORY_REQUEST
    P->>N: CHUNK_OFFER {ver, have, seed}
```

### 11.10 Multi-source download — see §8.3

### 11.11 Lost packet recovery
```mermaid
sequenceDiagram
    participant S as Sender
    participant R as Receiver
    S->>R: DATA seq 0
    S--xR: DATA seq 1 (lost)
    S->>R: DATA seq 2
    R->>S: ACK cum=1 SACK[2]
    S->>R: DATA seq 3
    R->>S: ACK cum=1 SACK[2,3]
    S->>R: DATA seq 4
    R->>S: ACK cum=1 SACK[2,3,4]
    Note over S: 3 SACKs above the hole -> fast retransmit (else RTO)
    S->>R: DATA seq 1 (flag RETRANSMISSION)
    R->>S: ACK cum=5 (1..4 delivered in order)
```

### 11.12 Peer crashing during a download — see §8.4

### 11.13 Replica repair
```mermaid
sequenceDiagram
    participant H as New intended holder H
    participant S as Surviving holder S
    participant All as Every peer
    Note over H: X marked DEAD; membership stable 3 s; HRW recomputed
    H->>S: CHUNK_REQUEST {fid, c, s, start:0, why:"replicate", src:"have"}
    S->>H: CHUNK_DATA x N (SR)
    H->>S: CHUNK_COMPLETE {ok:true}
    H->>All: CHUNK_AVAILABLE {ver, add:[[fid,c]]}
    Note over All: surplus holders delete only after all intended holders confirmed
```

### 11.14 Graceful departure
```mermaid
sequenceDiagram
    participant L as Leaving peer
    participant P as Every other peer
    L->>P: LEAVE {reason:"user"} (x3, 50 ms apart)
    Note over P: mark LEFT immediately, reset streams, start repair
```

### 11.15 Peer restart
```mermaid
sequenceDiagram
    participant R as Restarted peer (same ID, session s+1)
    participant B as Bootstrap
    participant O as Other peer
    R->>B: JOIN (sender session s+1)
    B->>R: JOIN_ACK {peers}
    Note over B: newer session: reset streams, forget old inventory
    R->>O: JOIN
    O->>R: JOIN_ACK
    O->>R: FILE_LIST_REQUEST, INVENTORY_REQUEST
    R->>O: CHUNK_OFFER (chunks re-verified from disk)
    Note over O: late packets with session s are dropped as stale
```

## 12. Session and sequence rules (summary)

* Sequence numbers start at 0 for every new (sender, receiver, stream) and for
  every new session; they never wrap in practice (32 bits).
* ACK semantics: `ack` = next expected sequence (all lower received); the SACK
  list names buffered higher sequences; every data packet is ACKed, duplicates too.
* Duplicate suppression is per (sender, stream) within one session.
* Stream isolation: loss, retransmission or blocking on one stream never delays another.
