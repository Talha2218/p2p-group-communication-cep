# How replicas move when membership changes

The placement algorithm answers “Who should store this chunk?” The inventory answers “Who has confirmed a copy?” During repair those answers can differ.

## Work through the capacity limit

A 2 MiB file contains eight 256 KiB chunks. At replication factor two, a healthy group holds 16 managed copies of chunks. For each chunk, peers rank candidate holders by rendezvous hash using the file ID, chunk index and peer ID. A per-file cap limits how many chunks one peer may hold.

| Live peers | Rounded-up fair share | Cap per peer | Interpretation |
| ---: | ---: | ---: | --- |
| 4 | 4 | 5 | One spare slot above the fair share |
| 3 | 6 | 7 | No peer needs all eight chunks |
| 2 | 8 | 8 | Both peers must hold the full file to maintain two copies |

The cap is an upper bound. Four peers do not each store five chunks. With just one peer, two distinct holders are impossible.

## Trace a handover

Assume A and B hold chunk 3. When D joins, the new target pair is B and D.

1. D sees that it is responsible for chunk 3 and requests a copy. A or B can supply it.
2. D verifies the received bytes, stores the chunk and announces its inventory.
3. A checks that B and D are both usable and both advertise chunk 3. Only then can A delete its surplus copy.

If D fails before confirmation, A keeps its copy. Seeing three holders briefly during a handover is expected. If a holder crashes instead, the replacement needs a surviving replica or an available original seed. A digest alone cannot recreate the missing bytes.

For a demo, compare `/chunks` before and after a join. Check `/storage` on the new holder and use `/verify <file>` there to confirm the local bytes. Allow time for inventory updates to reach the other peers.

See [placement and cap calculation](../storage/placement.py) and [replica maintenance](../storage/replication.py).
