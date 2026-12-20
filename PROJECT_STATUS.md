# Project Status

Last updated: 2026-12-20. Environment used for verification: Windows 10 Pro,
Python 3.12.10, all peers on one computer (localhost).

## Phases

| Phase | Objective | Status |
|---|---|---|
| 1 | Requirements, architecture, protocol spec | Done — `PROTOCOL.md`, `docs/DESIGN.md` |
| 2 | UDP transport, packet encode/decode | Done — `network/udp_transport.py`, `network/packet.py` |
| 3 | Discovery and membership | Done — `network/membership.py`, `network/discovery.py` |
| 4 | Group chat and private messages | Done — `chat/` |
| 5 | Selective Repeat ARQ | Done — `reliability/` |
| 6 | Chunking, hashing, metadata | Done — `storage/hashing.py`, `storage/metadata.py`, `storage/chunk_manager.py` |
| 7 | Replica placement and distributed storage | Done — `storage/placement.py`, `storage/replication.py` |
| 8 | Multi-source downloads | Done — `transfer/` |
| 9 | Failure recovery, re-replication | Done |
| 10 | Terminal interface | Done — `ui/` (29 commands) |
| 11 | Unit and integration tests | Done — 41 tests, all passing |
| 12 | Experiments and graphs | Done — `results/raw_data/*.csv`, `results/graphs/g01..g12` (localhost) |
| 13 | Report, diagrams, guides | Done — `docs/` (REPORT.md + .docx + .pdf) |
| 14 | Audit, packaging | Done — `dist/P2P_Group_Communication_CEP.zip` |

## Final acceptance checklist (verified by running the code)

- [x] Four independent peers communicate using UDP — integration test 1
- [x] Additional peers can join dynamically — test 2, test 16
- [x] No permanent central server exists — bootstrap killed in test 3
- [x] Bootstrap failure does not stop the network — test 3
- [x] Group messages are delivered in sender order — test 4
- [x] Duplicate messages are suppressed — tests 4–6, unit tests
- [x] Reliable messaging works under controlled packet loss — 0/10/20 % (tests), 0–30 % (experiment)
- [x] Private messaging works — test in `test_group_chat_ordered_exactly_once_under_loss`
- [x] Every participant shares at least two 2 MiB files — tests 7, experiments
- [x] Files are divided into fixed-size chunks — unit tests, test 7
- [x] Every chunk has two distinct verified replica holders — test 7 (128 physical chunk files)
- [x] No single peer holds a complete managed file under normal four-peer operation — test 7 + unit test over 300 files
- [x] Joining peers receive existing file metadata — test 16
- [x] Joining peers take over storage responsibilities — test 16
- [x] Downloads use at least two remote peers concurrently — test 8 (overlap check)
- [x] Downloaded files match their original SHA-256 hashes — every download test
- [x] Killing an active source does not prevent completion — test 9, failure experiment (5/5), `run_demo.py`
- [x] Missing replicas are repaired automatically — test 10, test 18, Graph 11
- [x] Chat remains responsive during file transfers — Graph 7 (median 2.0 ms, p95 41 ms)
- [x] Actual measured performance data is collected — `results/raw_data/`
- [x] Graphs are generated from measured data — `scripts/generate_graphs.py`
- [x] Protocol documentation matches the implementation — audited (header, types, timers, payloads)
- [x] Installation instructions are complete — README, docs/INSTALLATION.md
- [x] Submitted commands work — every CLI command and script was executed at least once (the .ps1 launcher was syntax-checked)
- [x] Unverified functionality is clearly identified — see below
- [x] Final project ZIP is prepared

## Not verified in this environment (be honest in the viva)

| Item | Why | How to verify |
|---|---|---|
| Multiple physical laptops (Scenarios B, C) | only one computer available | follow README §4–5 and run the manual demo; measure with `/ping`, `/get` and `/stats` (the experiment harness starts all peers locally) |
| LAN broadcast discovery across laptops | same | start peers without `--bootstrap`; check `/peers` |
| Interactive window resizing / very old consoles | cosmetic | use Windows Terminal or VS Code terminal |
| Linux | not run here (code uses only portable APIs; the Windows-only `SIO_UDP_CONNRESET` call is guarded) | `python -m pytest -q` on Linux |

Verified on localhost: three peers started **without** `--bootstrap` found each other purely by broadcast
DISCOVER; `/share` with a quoted path containing spaces; `/cancel` of a running download. Every integration
test uses the bootstrap path. `scripts/start_four_peers.ps1` was syntax-checked with the PowerShell parser
(it opens windows, so it was not launched here).

## Requirement traceability matrix

| Requirement | Implementation file | Function(s) | Test | Status |
|---|---|---|---|---|
| Binary header, big-endian, version, checksum | `network/packet.py` | `encode`, `decode` | `test_protocol.py` (known bytes) | PASS |
| Message types with unique IDs | `network/protocol.py` | `MsgType` | `test_message_type_codes_are_unique` | PASS |
| Fragmentation of large metadata | `reliability/channels.py` | `send_message`, `_reassemble` | integration (METADATA_RESPONSE > 1160 B for 8 files) | PASS |
| Broadcast discovery | `network/discovery.py`, `membership.py` | `discovery_targets`, `_join_worker` | manual localhost run | PASS (localhost) |
| Bootstrap join | `network/membership.py` | `_join_worker`, `handle` (JOIN/JOIN_ACK) | integration test 1–2 | PASS |
| Heartbeat, suspect, dead | `network/membership.py` | `tick`, `_mark` | integration test 3 | PASS |
| Stale gossip cannot resurrect | `network/membership.py` | `_learn_from_gossip`, `add_or_update(direct=…)` | code review + test 3 (A stays DEAD) | PASS |
| Restart with new session | `node.py`, `membership.py` | `_load_identity`, `check_session`, `on_peer_up` | integration test 14 | PASS |
| Graceful leave | `network/membership.py` | `leave`, `handle` (LEAVE) | integration test 18 | PASS |
| Selective Repeat ARQ | `reliability/selective_repeat.py` | `SRSender.poll/on_ack`, `SRReceiver.on_data` | `test_reliability.py` (9 tests) | PASS |
| Adaptive RTO + Karn | `reliability/retransmission.py` | `RTOEstimator.sample` | `test_rto_estimator_karn_and_bounds` | PASS |
| Flow control (rwnd) | `selective_repeat.py` | `poll` (min(W, rwnd)) | `test_window_limits_inflight_and_rwnd` | PASS |
| Group chat order / no duplicates | `chat/chat_service.py`, `channels.py` | `send_group`, `on_data` | integration test 4–6 | PASS |
| Private chat | `chat/chat_service.py` | `send_private` | integration (recipient only) | PASS |
| Chunking 256 KiB, SHA-256 | `storage/hashing.py`, `metadata.py` | `hash_file_and_chunks`, `meta_from_file` | `test_chunking.py` | PASS |
| HRW placement + cap | `storage/placement.py` | `hrw_score`, `place_file` | `test_replication.py` (7 tests) | PASS |
| RF = 2, verified replicas only | `storage/replication.py`, `chunk_manager.py` | `_pull`, `_on_pulled`, `store` | integration test 7 | PASS |
| No complete file on one peer | `storage/placement.py` | `per_file_cap` | test 7 + unit | PASS |
| New peer catalog + take-over | `node.py`, `replication.py` | `on_peer_up`, `_on_file_list_response`, `tick` | integration test 16 | PASS |
| Multi-source parallel download | `transfer/downloader.py`, `fetcher.py` | `_schedule`, `FetchManager.start` | integration test 8 | PASS |
| Chunk + file integrity | `transfer/fetcher.py`, `downloader.py` | `_finish`, `_assemble` | integration tests 8, 11 | PASS |
| Replica switch on source crash | `transfer/fetcher.py`, `downloader.py` | `tick` (stall), `_on_fetch_done` | integration test 9; failure experiment | PASS |
| Resume partial chunk | `transfer/fetcher.py` | `ChunkFetch.__init__` (start) | `run_demo.py` (kept 62/256 packets) | PASS |
| Re-replication | `storage/replication.py` | `tick`, `_pull`, `_maybe_drop` | integration tests 10, 18 | PASS |
| Corrupted chunk detection + repair | `storage/chunk_manager.py`, `uploader.py` | `read`, `on_request` (NACK corrupt) | integration test 12 | PASS |
| Originals offline | `storage/chunk_manager.py` | seeds never used for downloads | integration test 17 | PASS |
| Impairment (loss/dup/delay/reorder/corrupt) | `network/impairment.py` | `process` | experiments, integration tests | PASS |
| Rate limit + fair scheduling | `transfer/uploader.py` | `TokenBucket`, `_pump_once` | failure experiment (128 KiB/s) | PASS |
| CLI commands | `ui/commands.py` | `cmd_*` (29) | CLI smoke run with every command | PASS |
| Large files 2–20 MiB | whole system | — | filesize experiment | PASS |
| Concurrent chat + downloads | whole system | — | chat experiment (Graph 7) | PASS |
| Experiments + graphs | `scripts/run_experiments.py`, `generate_graphs.py` | — | executed | PASS |
| Multi-laptop operation | whole system | — | not executed (one computer) | NOT TESTED |
