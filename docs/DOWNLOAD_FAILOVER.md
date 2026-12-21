# Following a download through a source failure

A download can switch replicas while the original source still appears alive in the peer list. The fetch timer tracks progress on one chunk, while membership tracks the peer as a whole.

## Example with two sources

A requests chunk 4 from B. C also advertises a verified copy. B stops responding after A receives packets 0 through 61.

1. After the default 2.5 seconds of inactivity, the fetch times out. A marks B as failed for chunk 4 and puts the chunk back in the pending queue.
2. A keeps the received packets in memory. If C is eligible and has capacity, A can request the missing data starting at packet 62. Other completed chunks remain available.
3. A checks the assembled chunk against the catalog digest. Once all chunks pass, A assembles them in index order and checks the whole-file digest before publishing the download.

## What changes the recovery path?

| Observation | Action |
| --- | --- |
| A complete chunk fails its hash check | Discard its packet buffer before retrying. Reusing those bytes could repeat the failure. |
| Several remote sources are available | Prefer fewer past failures, then lower active load, lower RTT and finally peer ID. |
| No usable remote holder remains | Try a verified local replica, even during a remote-first request. |
| All candidates have failed | Retry in bounded rounds. If the limit is exceeded, report the unavailable chunk indices. |

## Reproduce the source switch

Use four local peers with healthy replication. On B, C and D run `/ratelimit 64`. On A run `/get C_file2_2MB.bin --remote` with the sample files. Stop one **active source** while the download is running. Inspect `/downloads` and then `/verify C_file2_2MB.bin`. Restore the surviving uploaders with `/ratelimit 0`.

The packet buffer belongs to the running downloader. This example covers losing an uploader while A stays running. Restarting A loses its in-memory buffer.

See [source selection](../transfer/downloader.py), [packet recovery](../transfer/fetcher.py) and [the crash test](../tests/test_integration.py).
