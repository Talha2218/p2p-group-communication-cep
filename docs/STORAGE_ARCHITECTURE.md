# Where a shared file lives

A peer can list a file without holding any of its bytes. The catalog describes the file, the inventory tracks who has each chunk, and the local store holds the bytes this peer can serve.

## Trace one file

Suppose B shares a 600 KiB file. The peer reads it in 256 KiB chunks and computes both the whole-file SHA-256 (the file ID) and one digest per chunk. Each peer can use the same metadata to check the following boundaries.

| Chunk index | Byte range, inclusive | Expected size |
| --- | --- | ---: |
| 0 | 0–262143 | 256 KiB |
| 1 | 262144–524287 | 256 KiB |
| 2 | 524288–614399 | 88 KiB |

The final chunk is shorter. Padding it to 256 KiB would change its hash. The index identifies where to put the bytes even when chunk 2 arrives first.

## Inspect one peer

Paths below are relative to `runtime/<peer>/`.

| Location | Purpose | Counts as a managed replica? |
| --- | --- | --- |
| Original path listed in `metadata/shared_files.json` | Seed for distribution or repair | No |
| `chunks/<fid>/<index>.chk` | Verified chunk in managed storage | Yes, once verified and announced to peers |
| `downloads/.partial/<fid>/` | Staging area for an active download | No |
| `downloads/<filename>` | Assembled user copy | No |

Use `/files` to check catalog visibility, `/chunks` to inspect reported holders and `/storage` to list local replicas. If a file appears in the first view but has no local rows in the last, inspect its remote holders before concluding that data was lost.

See [metadata validation](../storage/metadata.py), [chunk storage](../storage/chunk_manager.py) and [hashing](../storage/hashing.py).
