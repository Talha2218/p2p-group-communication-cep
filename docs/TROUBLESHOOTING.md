# Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `Cannot open UDP port 5000` | another peer/program uses the port | use another `--port`; check with `netstat -ano -p udp | findstr :5000` |
| Peers on one laptop do not see each other | wrong bootstrap port, or a peer started without `--bootstrap` and broadcast is blocked | start B–D with `--bootstrap 127.0.0.1:5000`; `/peers` on A |
| Laptops do not see each other | firewall, wrong IP, hotspot *client isolation* | see below |
| `python` not found | Python not on PATH | reinstall with "Add to PATH" or use `py` instead of `python` |
| `Activate.ps1 cannot be loaded` | execution policy | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `/files` shows fewer files on a new peer | catalog sync still running | wait 2–4 s (heartbeat digest triggers sync) |
| `/files` shows `x/8 healthy` | replication still copying, or a peer just failed | wait ~15 s; check `/replicas <file>` and `/peers` |
| Chunk `UNAVAILABLE` | every holder of that chunk is gone | start a peer that holds it, or re-share the original with `/share` |
| Download stalls | all holders of a chunk are rate-limited, dead, or busy | `/ratelimit 0` on sources; `/downloads`; after 5 retry rounds the download fails with a clear message |
| Kill demo finishes before you can kill | transfers too fast | start peers with `--demo` or `/ratelimit 64` on the sources; use a 5 MiB file |
| Colours look like `←[32m` | very old console | use Windows Terminal or VS Code terminal |

## Multiple laptops checklist
1. `ipconfig` on every laptop → note the **Wi-Fi IPv4** (e.g. 192.168.43.x). All must be in the same subnet.
2. `ping 192.168.43.23` from another laptop. If ping fails, the hotspot isolates clients
   (common on public/university Wi-Fi and some phones' "client isolation"/"AP isolation" setting).
   Use a phone hotspot with isolation off, or a home router.
3. Windows Firewall: network profile must be **Private**; allow Python for Private networks when prompted,
   or add the inbound UDP rule from README §4. Never disable the whole firewall.
4. Use `--bootstrap <ip of A>:5000` (broadcast may be filtered).
5. If a laptop has VPN/virtual adapters, pass `--ip <Wi-Fi IPv4>` so peers advertise the right address.

## Logs
Every peer writes `runtime/<name>/logs/peer.log` (all events, warnings, stack traces).
`/stats` shows `malformed`, `stale`, `send_errors`, `sim_dropped` counters.

## Clean restart
Close all peers, then `Remove-Item -Recurse -Force runtime` and regenerate files.
(Deleting `runtime/<name>/identity.json` gives that peer a new peer ID.)
