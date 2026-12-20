# Live Demonstration Guide (10–15 minutes)

**Setup before the instructor arrives (2 minutes)**

```powershell
cd p2p-group-communication
.\.venv\Scripts\Activate.ps1
Remove-Item -Recurse -Force runtime -ErrorAction SilentlyContinue   # clean start
python scripts/generate_test_files.py                                # 8 files, 2 MiB each
python scripts/generate_test_files.py --peers A B C D --size-mib 5 --count 1   # optional bigger demo file
```

Arrange four terminal windows in a 2×2 grid (VS Code: split terminal, or
`powershell -ExecutionPolicy Bypass -File scripts\start_four_peers.ps1`).
Before the kill step we type `/ratelimit 64` on the source peers: this limits their
**upload** speed to 64 KiB/s so the download takes long enough to kill a source by
hand. It slows real transfers; nothing is simulated. (Starting with `--demo` does
the same from the beginning, but then the initial distribution is slow too.)

**Backup plan:** if anything goes wrong on stage, run `python scripts/run_demo.py`
— it performs the whole scenario automatically with four real processes.

---

### Step 1 — Start four independent peers
| Peer | Command |
|---|---|
| A | `python main.py --name A --port 5000 --ip 127.0.0.1` |
| B | `python main.py --name B --port 5001 --bootstrap 127.0.0.1:5000` |
| C | `python main.py --name C --port 5002 --bootstrap 127.0.0.1:5000` |
| D | `python main.py --name D --port 5003 --bootstrap 127.0.0.1:5000` |

*Expected:* each window shows a banner with its peer ID and session, then `[JOIN] Peer X joined`.
*Explain:* "Every window is a separate process with its own UDP socket and its own
storage folder. A is only an introducer: B, C, D send JOIN to A once, learn the
others from JOIN_ACK and then talk to everyone directly."
*If it goes wrong:* "Cannot open UDP port" → another program uses it; pick another `--port`.

### Step 2 — Membership table (any peer)
`/peers` — *Expected:* 3 others ALIVE, last-seen < 2 s, sessions, RTT.
*Explain:* heartbeats every 2 s; SUSPECT after 5 s silence, DEAD after 8 s; session ID changes on every launch.

### Step 3 — Group chat
A: `Hello everyone` · C: `Hi A!` — *Expected:* cyan lines on all other peers.
*Explain:* each message is a reliable unicast to every member on stream 1 with
per-pair sequence numbers, ACKs, retransmission and duplicate suppression.

### Step 4 — Private message
B: `/msg D only D can read this` — *Expected:* magenta `[PRIVATE from B]` only on D.
*Explain:* stream 2, sent to D only. Not encrypted (we say so honestly).

### Step 5 — Reliable chat under packet loss
On **A and B**: `/loss 30 chat,ack`. On A type quickly: `one`, `two`, `three`, `four`, `five`.
*Expected:* B shows one…five **in order, once each**. A: `/stats` → `chat_retransmissions` > 0, `sim_dropped` > 0.
Then `/loss 0` on both.
*Explain:* dropped packets are retransmitted after the RTO; out-of-order packets wait in the
receive buffer; duplicates (from lost ACKs) are discarded but re-acknowledged.

### Step 6 — Share two files from every peer
On each peer: `/shareall`
*Expected:* `[SHARE] ... placement A:[..] B:[..]`, followed by `[REPLICA] ... stored+verified` lines.
*Explain:* the file is hashed (SHA-256 = file ID), cut into 256 KiB chunks; HRW hashing picks 2 holders per chunk; holders **pull** their chunks and confirm.

### Step 7 — Show all eight files
`/files` — *Expected:* 8 files, 8 chunks each, Available 8/8, **RF=2 OK**.

### Step 8 — Chunk distribution
`/chunks C_file1_2MB.bin` and `/replicas C_file1_2MB.bin`
*Expected:* every chunk on two different peers; no peer has all 8.
*Explain:* score = SHA-256(fileID ‖ chunk ‖ peerID); top-2 scores win; a per-file cap
(5 of 8 with 4 peers) guarantees no peer stores a complete file.

### Step 9 — Real files on disk
`/storage`, then in Explorer open `runtime\B\chunks\<file id>\` — 256 KiB `.chk` files.
*Explain:* 64 chunks × 2 = 128 replicas = 32 MiB spread over 4 folders (about 8 MiB each).

### Step 10 — A fifth peer joins dynamically
New terminal: `python main.py --name E --port 5004 --bootstrap 127.0.0.1:5001`
*Expected:* `[JOIN] Peer E joined` everywhere; on E `/files` shows 8 files within seconds;
after ~10 s `/storage` on E shows chunks it took over; old holders print `[REBALANCE] Removed surplus chunk`.
*Explain:* catalog sync (FILE_LIST / METADATA), inventory sync (CHUNK_OFFER), then E pulls the chunks HRW assigns to it; old copies are deleted only after E confirmed its copy.

### Step 11 — Rate-limited multi-source download
On B, C, D and E: `/ratelimit 64`. Then on A: `/get C_file1_2MB.bin --remote`
(`--remote` makes A fetch every chunk over the network even if it stores some itself).
*Expected:* `Chunk 0 receiving from Peer B`, `Chunk 1 receiving from Peer D`… and progress lines every second.

### Step 12 — Show the different active sources
Point at the progress line: `sources: B, D, E`.
*Explain:* scheduler: at most 2 chunks per source, 6 in parallel, chooses the least-loaded / most reliable holder.

### Step 13 — Kill an active source
Close the window of one peer listed as a source (or Task Manager → end that `python.exe`).

### Step 14 — Detection and replica switching
*Expected on A within ~2.5 s:*
```
[FAILURE] Chunk 3 from Peer B: timeout (kept 97/256 packets)
[RECOVERY] Searching alternate replica for chunk 3: D
  Chunk 3 receiving from Peer D (resuming at packet 97)
```
*Explain:* transfer-level stall timeout (2.5 s) is faster than membership death (8 s).
Already-verified chunks and already-received packets are kept.

### Step 15 — Completion and integrity
*Expected:* `[SUCCESS] Download completed` and `[INTEGRITY] SHA-256 MATCH`. Then `/verify C_file1_2MB.bin`.

### Step 16 — Automatic re-replication
On the surviving peers: `/ratelimit 0` (so repair runs at full speed).
~8 s after the kill all peers print `[FAILURE] Peer B ... marked DEAD`, then `[REPLICA] Stored chunk … (repair/rebalance)`.
`/files` returns to **RF=2 OK**. *Explain:* only the new intended holder (by HRW) repairs each chunk, so no duplicate repair work.

### Step 17 — Kill the original bootstrap peer A
Close A's window. On C: `still working without A` → appears on D and E. `/peers` shows A DEAD.
*Explain:* bootstrap is only an introduction, not a coordinator.

### Step 18 — Statistics and graphs
`/stats` on the downloader; open `results\graphs\` (graphs 1–12 from `scripts/run_experiments.py`).

---

## Common mistakes to avoid
* Do not start two peers with the same `--name` (they would share a folder) or the same port.
* Kill a peer that is **currently** listed as a source, not one that already finished.
* Without `/ratelimit 64` (or `--demo`) a 2 MiB localhost download takes < 1 s — too fast to kill.
* Remember `/loss 0` after the packet-loss step.
* On multiple laptops, use the Wi-Fi IPv4 from `ipconfig`, not 127.0.0.1.
