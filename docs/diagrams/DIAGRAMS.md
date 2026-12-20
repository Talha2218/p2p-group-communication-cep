# Diagrams (Mermaid)

These diagrams match the implementation. They render in GitHub, in VS Code's
Markdown preview (with a Mermaid extension) and in `diagrams.html` (open in a
browser). PNG versions of the key figures are produced by
`python scripts/draw_diagrams.py` into this folder.

## 1. Overall decentralized architecture
```mermaid
flowchart LR
  subgraph Peer["Every peer runs the same program"]
    CLI[CLI / JSON UI] --> CMD[CommandProcessor]
    CMD --> NODE[Node dispatcher]
    NODE --> MEM[Membership<br/>heartbeat, gossip]
    NODE --> CH[ChannelManager<br/>SR streams 1-3]
    NODE --> CHAT[ChatService]
    NODE --> CAT[Catalog + Inventory]
    NODE --> REP[ReplicationManager<br/>HRW placement]
    NODE --> UP[Uploader<br/>round-robin pump]
    NODE --> FET[FetchManager<br/>SR receive + SHA-256]
    FET --> DL[DownloadManager<br/>multi-source]
    CAT --> STORE[(ChunkStore<br/>runtime/name/chunks)]
    UP --> STORE
    REP --> STORE
    NODE --> UDP[UDPTransport<br/>one UDP socket]
  end
  UDP <-->|P2PGCP over UDP| OTHERS((Other peers))
```

## 2. Four-peer topology (full mesh after joining)
```mermaid
flowchart LR
  A((A :5000)) --- B((B :5001))
  A --- C((C :5002))
  A --- D((D :5003))
  B --- C
  B --- D
  C --- D
  E((E :5004 joins later)) -. JOIN via B .-> B
```

## 3. Application start-up
```mermaid
flowchart TD
  S([python main.py]) --> P[Parse arguments -> Config]
  P --> I[Load/create identity.json<br/>peer ID, launch counter -> session ID]
  I --> SK[Bind UDP socket, 4 MB buffers]
  SK --> L[Load catalog.json, verify stored chunks with SHA-256]
  L --> T[Start threads: receiver, delay, upload pump, timer]
  T --> J[Discovery: DISCOVER broadcast x3<br/>JOIN to bootstrap until JOIN_ACK]
  J --> UI[Command loop]
```

## 4. Peer discovery
```mermaid
flowchart TD
  A[Start] --> B[Send DISCOVER to broadcast + localhost ports]
  B --> C{DISCOVER_REPLY?}
  C -- yes --> D[Send JOIN to replier]
  C -- no --> E{--bootstrap given?}
  E -- yes --> F[Send JOIN every 1 s, max 10]
  E -- no --> G[Wait: others will discover us]
  D --> H[JOIN_ACK: add peer, learn peer list]
  F --> H
  H --> I[JOIN every listed unknown peer directly]
```

## 5. JOIN and membership sequence
```mermaid
sequenceDiagram
  participant E as New peer E
  participant B as Bootstrap B
  participant A as Peer A
  E->>B: JOIN {n, ip, p}
  B->>E: JOIN_ACK {peers: [A, C, D]}
  E->>A: JOIN
  A->>E: JOIN_ACK
  E->>A: FILE_LIST_REQUEST, INVENTORY_REQUEST
  A->>E: FILE_LIST_RESPONSE, CHUNK_OFFER
  E->>A: METADATA_REQUEST
  A->>E: METADATA_RESPONSE (fragmented)
  loop every 2 s
    E->>A: HEARTBEAT {iv, cd}
  end
```

## 6. Heartbeat and failure detection
```mermaid
stateDiagram-v2
  [*] --> ALIVE: packet from the peer itself
  ALIVE --> SUSPECT: 5 s without packets
  SUSPECT --> ALIVE: any packet
  SUSPECT --> DEAD: 8 s without packets
  ALIVE --> LEFT: LEAVE received
  SUSPECT --> LEFT: LEAVE received
  DEAD --> ALIVE: packet (same session) or JOIN (new session)
  LEFT --> ALIVE: JOIN with newer session (restart)
```

## 7. Reliable group chat
```mermaid
sequenceDiagram
  participant A
  participant B
  participant C
  A->>B: CHAT seq=0 "Hello"
  A->>C: CHAT seq=0 "Hello"
  B->>A: ACK cum=1
  C--xA: ACK lost
  Note over A: RTO expires for C
  A->>C: CHAT seq=0 (RETRANSMISSION)
  C->>A: ACK cum=1 (duplicate discarded, shown once)
```

## 8. Selective Repeat sliding window
```mermaid
flowchart LR
  subgraph Sender window W=8, base=3
    s0[0 ACKed]:::ok --- s1[1 ACKed]:::ok --- s2[2 ACKed]:::ok --- s3[3 sent]:::wait --- s4[4 SACKed]:::ok --- s5[5 sent]:::wait --- s6[6 SACKed]:::ok --- s7[7 sent]:::wait --- s8[8..10 usable]:::free --- s11[11 not allowed]:::no
  end
  classDef ok fill:#bbf7d0;
  classDef wait fill:#fde68a;
  classDef free fill:#bfdbfe;
  classDef no fill:#e5e7eb;
```

## 9. Packet loss and retransmission
```mermaid
sequenceDiagram
  participant S as Sender
  participant R as Receiver
  S->>R: seq 0
  S--xR: seq 1 (lost)
  S->>R: seq 2
  R->>S: ACK cum=1, SACK [2]
  S->>R: seq 3
  R->>S: ACK cum=1, SACK [2,3]
  S->>R: seq 4
  R->>S: ACK cum=1, SACK [2,3,4]
  Note over S: 3 SACKs above hole -> fast retransmit
  S->>R: seq 1 (RETRANSMISSION)
  R->>S: ACK cum=5 (deliver 1,2,3,4 in order)
```

## 10. File sharing
```mermaid
flowchart TD
  A[/share path/] --> B[Read file: SHA-256 of file and of every 256 KiB chunk]
  B --> C[FileMeta: fid, name, size, nc, hashes]
  C --> D[Register original as seed; add to catalog]
  D --> E[FILE_ANNOUNCE + CHUNK_OFFER to all peers]
  E --> F[HRW placement for every chunk]
  F --> G[Store own intended chunks from seed]
  F --> H[REPLICATE_REQUEST to other intended holders]
  H --> I[Holders pull, verify, store, CHUNK_AVAILABLE]
  I --> J[REPLICATE_COMPLETE back to sharer]
```

## 11. File splitting and chunking
```mermaid
flowchart LR
  F["File 2 MiB (2,097,152 B)<br/>fid = SHA-256(file)"] --> C0[Chunk 0<br/>256 KiB]
  F --> C1[Chunk 1]
  F --> Cd[...]
  F --> C7[Chunk 7]
  C0 --> P0["256 packets x 1024 B<br/>CHUNK_DATA seq 0..255"]
```

## 12. HRW replica placement
```mermaid
flowchart TD
  X["Chunk (fid, 3)"] --> SA["score A = SHA256(fid||3||A)"]
  X --> SB["score B"]
  X --> SC["score C"]
  X --> SD["score D"]
  SA & SB & SC & SD --> R[Sort scores descending]
  R --> K{Peer below per-file cap?}
  K -- yes --> P[Pick top 2 -> intended holders]
  K -- no --> N[Skip, take next peer]
  N --> P
```

## 13. Distributed chunk storage (example)
```mermaid
flowchart LR
  subgraph A[runtime/A/chunks]
    a1[f1:0] & a2[f1:2] & a3[f2:1]
  end
  subgraph B[runtime/B/chunks]
    b1[f1:0] & b2[f1:1] & b3[f2:3]
  end
  subgraph C[runtime/C/chunks]
    c1[f1:1] & c2[f1:3] & c3[f2:1]
  end
  subgraph D[runtime/D/chunks]
    d1[f1:2] & d2[f1:3] & d3[f2:3]
  end
```

## 14. New peer synchronisation
```mermaid
flowchart TD
  J[JOIN_ACK received] --> F[FILE_LIST_REQUEST to every peer]
  F --> M[METADATA_REQUEST for unknown fids]
  M --> V[Validate + add FileMeta to catalog]
  J --> I[INVENTORY_REQUEST -> CHUNK_OFFER]
  V & I --> W[Wait for 3 s stable membership]
  W --> P[Compute HRW placement incl. me]
  P --> Q[Pull my chunks from confirmed holders]
  Q --> S[Verify SHA-256, store, CHUNK_AVAILABLE]
  S --> G[Old holders delete surplus after confirmation]
```

## 15. Multi-source downloading
```mermaid
sequenceDiagram
  participant D as Downloader
  participant B
  participant C
  participant E
  D->>B: CHUNK_REQUEST c0 stream 7781
  D->>C: CHUNK_REQUEST c1 stream 9123
  D->>E: CHUNK_REQUEST c2 stream 4410
  par parallel streams
    B->>D: CHUNK_DATA x256 (SR)
  and
    C->>D: CHUNK_DATA x256
  and
    E->>D: CHUNK_DATA x256
  end
  D->>D: SHA-256 per chunk, merge, SHA-256 of file
```

## 16. Peer failure during download
```mermaid
sequenceDiagram
  participant D as Downloader
  participant B as Source B
  participant C as Replica C
  B->>D: CHUNK_DATA 0..96
  Note over B: killed
  Note over D: 2.5 s without packets
  D->>D: [FAILURE] keep packets 0..96, exclude B
  D->>C: CHUNK_REQUEST start=97
  C->>D: CHUNK_DATA 97..255
  D->>D: [SUCCESS] chunk verified
  Note over D,C: 8 s: B marked DEAD everywhere -> repair
```

## 17. Automatic re-replication
```mermaid
flowchart TD
  F[Peer marked DEAD or LEFT] --> W[Wait stabilisation delay 3 s]
  W --> P[Every peer recomputes HRW placement]
  P --> Q{Am I a new intended holder<br/>of a chunk I do not have?}
  Q -- no --> Z[Nothing to do]
  Q -- yes --> S{Surviving confirmed holder?}
  S -- yes --> R[Pull + verify + store + announce]
  S -- no --> U[Report UNAVAILABLE, never invent data]
  R --> H[RF=2 restored]
```

## 18. File integrity verification
```mermaid
flowchart TD
  P[All packets of chunk received] --> H{SHA-256 == meta.hashes i?}
  H -- no --> X[Discard, exclude source, retry other replica]
  H -- yes --> W[Write .part atomically]
  W --> A{All chunks done?}
  A -- yes --> M[Merge into .tmp]
  M --> F{SHA-256 of file == fid?}
  F -- yes --> R[Atomic rename into downloads/ -> SHA-256 MATCH]
  F -- no --> E[Delete .tmp, report failure]
```

## 19. Graceful shutdown
```mermaid
flowchart TD
  L[/leave, /exit or Ctrl+C/] --> S[Send LEAVE x3 to every alive peer]
  S --> C[Cancel downloads]
  C --> T[Stop upload pump, timer, receiver]
  T --> K[Close socket]
  K --> O[Others mark LEFT immediately -> repair]
```

## 20. Packet header layout (40 bytes)
```mermaid
flowchart LR
  m["Magic 2B"] --- v["Ver 1B"] --- t["Type 1B"] --- f["Flags 1B"] --- h["HdrLen 1B"] --- id["Sender ID 8B"] --- ss["Sender session 4B"] --- ds["Dest session 4B"] --- st["Stream 4B"] --- sq["Seq 4B"] --- ak["Ack 4B"] --- pl["PayloadLen 2B"] --- ck["CRC-32 4B"]
```
