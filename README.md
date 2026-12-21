# Decentralized P2P Group Communication and Distributed File Sharing over UDP

**Computer Networks — Complex Engineering Problem (CEP)**
NUST College of Electrical and Mechanical Engineering, Department of Computer Engineering

**Group:** Talha Saeed (534607), Saad Younas (534612) · **Instructor:** Umer Farooq

**Repository:** https://github.com/Talha2218/p2p-group-communication-cep

```powershell
git clone https://github.com/Talha2218/p2p-group-communication-cep.git
```

Every participant runs the same program and is at the same time a client and a
server. There is **no central server, no central database and no central
storage**. Peers find each other with UDP broadcast or a one-time bootstrap
address, chat reliably and in order, and store files as 256 KiB chunks with
two replicas each on different peers. Downloads pull different chunks from
several peers in parallel, survive a source being killed mid-transfer, and
the group automatically re-creates lost replicas.

Everything runs on **one UDP socket per peer**, using our own application-layer
protocol **P2PGCP v1.0** ([PROTOCOL.md](PROTOCOL.md)) and our own **Selective
Repeat ARQ** for TCP-like reliability.

| Item | Where |
|---|---|
| Protocol specification | [PROTOCOL.md](PROTOCOL.md) |
| Design document | [docs/DESIGN.md](docs/DESIGN.md) |
| Full CEP report | [docs/REPORT.md](docs/REPORT.md) (Word/PDF: `python scripts/build_report.py`) |
| Live demo script | [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md) |
| Viva questions | [docs/VIVA_GUIDE.md](docs/VIVA_GUIDE.md) |
| Troubleshooting | [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) |
| Progress + traceability | [PROJECT_STATUS.md](PROJECT_STATUS.md) |

### Contributions
| Member | Reg. No. | Part |
|---|---|---|
| Talha Saeed | 534607 | protocol, UDP transport, discovery & membership, Selective Repeat ARQ, chat, CLI (`network/`, `reliability/`, `chat/`, `ui/`) |
| Saad Younas | 534612 | chunking & hashing, metadata, HRW placement, replication & repair, multi-source download & fault tolerance, experiments & graphs (`storage/`, `transfer/`, `scripts/`) |

---

## 1. Install (Windows 10/11, PowerShell)

1. **Install Python 3.11 or newer** from <https://www.python.org/downloads/>.
   Tick **"Add python.exe to PATH"** in the installer.
2. **Check the version**
   ```powershell
   python --version
   ```
3. **Open the project in VS Code**: *File → Open Folder…* → select
   `p2p-group-communication`, then *Terminal → New Terminal* (PowerShell).
   (Or from PowerShell: `code .` inside the folder.)
4. **Create and activate a virtual environment**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   If PowerShell refuses to run scripts:
   ```powershell
   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
   ```
5. **Install dependencies** (Rich for the terminal UI, Matplotlib for graphs,
   pytest for tests, python-docx/reportlab only for building the Word/PDF report)
   ```powershell
   pip install -r requirements.txt
   ```

Linux/macOS: the same commands work with `source .venv/bin/activate`.

## 2. Generate the sample files

Two unique, deterministic 2 MiB files per peer (`runtime/<peer>/shared/`):

```powershell
python scripts/generate_test_files.py
```

Other sizes: `python scripts/generate_test_files.py --peers A B C D E --size-mib 5 --count 2`

## 3. Run — Scenario A: four terminals on one laptop

Open four terminals (or run `powershell -ExecutionPolicy Bypass -File scripts\start_four_peers.ps1`,
which opens them for you):

```powershell
python main.py --name A --port 5000 --ip 127.0.0.1
python main.py --name B --port 5001 --bootstrap 127.0.0.1:5000
python main.py --name C --port 5002 --bootstrap 127.0.0.1:5000
python main.py --name D --port 5003 --bootstrap 127.0.0.1:5000
```

A fifth peer can join at any time through **any** existing peer:

```powershell
python main.py --name E --port 5004 --bootstrap 127.0.0.1:5001
```

Each peer stores its data only in its own folder `runtime/<name>/`
(`chunks/`, `downloads/`, `metadata/`, `logs/`, `shared/`). Peers never read
each other's folders — all communication is UDP.

## 4. Run — Scenario B: four laptops on one Wi-Fi / mobile hotspot

1. Connect all laptops to the same hotspot.
2. On every laptop find its IPv4 address: `ipconfig` → *Wireless LAN adapter Wi-Fi* → **IPv4 Address** (e.g. `192.168.43.23`).
3. Allow Python through Windows Firewall **on the private network only**:
   when Windows asks the first time, tick **Private networks** and click *Allow*.
   Or (PowerShell as Administrator, adjust the path to your python.exe):
   ```powershell
   New-NetFirewallRule -DisplayName "P2PGCP UDP" -Direction Inbound -Protocol UDP -LocalPort 5000-5010 -Action Allow -Profile Private
   ```
   Make sure the hotspot network is set to **Private** (Settings → Network → Wi-Fi → network → *Private*).
   Do **not** turn the firewall off.
4. Start the peers (same port on every laptop is fine because the IPs differ):
   ```powershell
   # laptop 1
   python main.py --name A --port 5000
   # laptops 2-4 (broadcast discovery usually finds A automatically; the bootstrap is a fallback)
   python main.py --name B --port 5000 --bootstrap 192.168.43.23:5000
   ```
   If the hotspot blocks broadcast, the `--bootstrap` address is enough.
   If one laptop has several adapters, add `--ip <its Wi-Fi IPv4>`.

## 5. Run — Scenario C: three laptops, one of them running two peers

Same as Scenario B, but on the laptop with two peers use two ports:

```powershell
python main.py --name C --port 5000 --bootstrap 192.168.43.23:5000
python main.py --name D --port 5001 --bootstrap 192.168.43.23:5000
```

Peers on the same laptop each have their own port and their own `runtime/<name>` folder.

**Which IP to use?** `127.0.0.1` only when *all* peers are on the same computer.
Across laptops always use the Wi-Fi IPv4 address shown by `ipconfig`.

## 6. Using the application

Plain text is sent as a group message. Commands:

| Command | Purpose |
|---|---|
| `/help` | list commands |
| `/peers` | membership table (ID, address, session, status, last heartbeat, RTT) |
| `/status`, `/network`, `/stats` | this peer, socket/impairment settings, measured counters |
| `/chat <msg>` · `/msg <peer> <msg>` · `/history` | group chat · private message · history |
| `/share "C:\path\My File.pdf"` | share any file (paths with spaces in quotes) |
| `/shareall [folder]` | share every file in `runtime/<name>/shared` (or the folder given) |
| `/files` · `/fileinfo <file>` | catalog · metadata with chunk hashes |
| `/chunks [file]` · `/replicas <file>` | where every chunk is stored · intended vs confirmed holders |
| `/get <file> [--remote]` | multi-source download (`--remote`: do not reuse own chunks) |
| `/downloads` · `/cancel <id>` | list / cancel downloads |
| `/storage` · `/verify <file>` | local chunk storage · SHA-256 verification |
| `/ping <peer>` | RTT measurement |
| `/loss <pct> [data,ack,chat,control]` · `/impair loss= dup= delay= reorder= corrupt=` | **simulated** impairment for testing |
| `/ratelimit <KiB/s>` · `/window <n>` | upload rate limit · Selective Repeat window |
| `/corrupt <file> <chunk>` | test aid: damage a stored chunk to show detection/repair |
| `/leave` or `/exit` | graceful departure (LEAVE sent to everybody) |

Typical session on every peer: `/shareall`, then `/files`, `/chunks`, `/get C_file1_2MB.bin`.

**Packet loss test:** `python main.py --name A --port 5000 --loss 10` or `/loss 10` at runtime.
Simulated drops are counted separately (`sim_dropped` in `/stats`).

**Peer failure test:** start the peers with `--demo` (uploads slowed to 64 KiB/s,
or `/ratelimit 64`), start `/get <file> --remote` on one peer and close another
peer's window (or kill it in Task Manager) while it is listed as a source.
The downloader prints `[FAILURE]`, `[RECOVERY]`, `[SUCCESS]` and `SHA-256 MATCH`.

**Closing safely:** `/leave` (or `/exit`, or Ctrl+C) sends LEAVE so the others
react immediately instead of waiting for the 8 s failure timeout.

## 7. Tests

```powershell
python -m pytest -q                         # all 41 tests (about 2 minutes)
python -m pytest -q -m "not integration"    # unit tests only (2 seconds)
python -m pytest tests/test_integration.py -v
```

The integration tests start real separate peer processes, kill them, and check
results over real UDP sockets.

## 8. Experiments and graphs

```powershell
python scripts/run_experiments.py all       # writes results/raw_data/*.csv (15-20 min)
python scripts/generate_graphs.py           # writes results/graphs/*.png from those CSVs
python scripts/run_demo.py                  # automated 4-peer kill-a-source demonstration
```

## 9. Building the report and the submission ZIP

```powershell
python scripts/build_report.py              # docs/REPORT.md -> docs/CEP_Report.docx and .pdf
python scripts/package_submission.py        # -> dist/P2P_Group_Communication_CEP.zip
```

## 10. Project structure

```
main.py, config.py, node.py        entry point, all tunables, the peer that wires everything
network/   packet.py protocol.py udp_transport.py discovery.py membership.py impairment.py
reliability/ selective_repeat.py retransmission.py channels.py
chat/      chat_service.py history.py
storage/   hashing.py metadata.py chunk_manager.py placement.py replication.py
transfer/  uploader.py fetcher.py downloader.py
ui/        commands.py cli.py display.py
utils/     helpers.py logger.py statistics.py
scripts/   generate_test_files.py start_four_peers.ps1 harness.py run_demo.py
           run_experiments.py generate_graphs.py build_report.py package_submission.py
tests/     test_protocol.py test_reliability.py test_chunking.py test_replication.py test_integration.py
docs/      REPORT.md DESIGN.md INSTALLATION.md DEMO_GUIDE.md TROUBLESHOOTING.md VIVA_GUIDE.md diagrams/
results/   raw_data/*.csv  graphs/*.png
```
