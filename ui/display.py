"""Rich rendering of events and command results.
Colours: green = success, red = failure, yellow = warning/retransmission,
blue = network info, cyan = chat, magenta (purple) = file operations."""

from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from utils.helpers import human_size


def _join(items) -> str:
    return ", ".join(items) if items else "-"


# ---- asynchronous events -------------------------------------------------------------
def render_event(ev: dict):
    kind = ev["event"]
    if kind == "chat":
        return f"[cyan][{ev['sender']}][/cyan] {_escape(ev['text'])}"
    if kind == "private_chat":
        return f"[bold magenta][PRIVATE from {ev['sender']}][/bold magenta] {_escape(ev['text'])}"
    if kind == "peer_joined":
        return f"[blue][JOIN] Peer {ev['peer']} joined ({ev['ip']}:{ev['port']})[/blue]"
    if kind == "peer_restarted":
        return f"[blue][JOIN] Peer {ev['peer']} restarted with a new session[/blue]"
    if kind == "peer_alive":
        return f"[green][MEMBERSHIP] Peer {ev['peer']} is responding again[/green]"
    if kind == "peer_suspect":
        return f"[yellow][WARNING] Peer {ev['peer']} missed heartbeats (SUSPECT)[/yellow]"
    if kind == "peer_failed":
        return f"[bold red][FAILURE] Peer {ev['peer']} {_escape(ev['reason'])} -> marked DEAD[/bold red]"
    if kind == "peer_left":
        return f"[yellow][LEAVE] Peer {ev['peer']} left the group[/yellow]"
    if kind == "file_added":
        return f"[magenta][FILE] New file {_escape(ev['file'])} ({human_size(ev['size'])}, {ev['chunks']} chunks) from {ev['owner']}[/magenta]"
    if kind == "file_shared":
        holders = "; ".join(f"{k}:{v}" for k, v in sorted(ev["holders"].items()))
        warn = " [yellow](DEGRADED placement: too few peers)[/yellow]" if ev.get("degraded") else ""
        return (f"[magenta][SHARE] {_escape(ev['file'])} -> {ev['chunks']} chunks, placement {holders}[/magenta]{warn}")
    if kind == "replicate_complete":
        return f"[green][REPLICA] {ev['peer']} stored+verified chunks {ev['chunks']} of {_escape(ev['file'])}[/green]"
    if kind == "replica_stored":
        return f"[magenta][REPLICA] Stored chunk {ev['chunk']} of {_escape(ev['file'])} from {ev['peer']} ({ev['kind']})[/magenta]"
    if kind == "replica_removed":
        return f"[magenta][REBALANCE] Removed surplus chunk {ev['chunk']} of {_escape(ev['file'])}[/magenta]"
    if kind == "download_started":
        extra = f", {ev['already']} reused locally" if ev.get("already") else ""
        return f"[magenta][DOWNLOAD {ev['id']}] Downloading {_escape(ev['file'])} ({ev['chunks']} chunks{extra})[/magenta]"
    if kind == "chunk_receiving":
        return f"[blue]  Chunk {ev['chunk']} receiving from Peer {ev['peer']}{ev.get('text', '')}[/blue]"
    if kind == "chunk_verified":
        return f"[green]  Chunk {ev['chunk']} received from Peer {ev['peer']} [VERIFIED] ({ev['ms']} ms)[/green]"
    if kind == "transfer_failure":
        alt = _join(ev.get("alternates", []))
        return (f"[bold red][FAILURE] Chunk {ev['chunk']} from Peer {ev['peer']}: {_escape(ev['reason'])} "
                f"(kept {ev['kept']}/{ev['total']} packets)[/bold red]\n"
                f"[yellow][RECOVERY] Searching alternate replica for chunk {ev['chunk']}: {alt}[/yellow]")
    if kind == "recovery":
        return f"[yellow][RECOVERY] {_escape(ev['text'])}[/yellow]"
    if kind == "download_progress":
        return (f"[magenta]  Progress {_escape(ev['file'])}: {ev['percent']}% ({ev['done']}/{ev['total']} chunks) | "
                f"sources: {_join(ev['sources'])} | {ev['speed_kib']} KiB/s | {ev['elapsed']} s | "
                f"retx seen: {ev['retx']}[/magenta]")
    if kind == "download_complete":
        sources = ", ".join(f"{k}:{v}" for k, v in sorted(ev["sources"].items()))
        lines = [f"[bold green][SUCCESS] Download {ev['id']} completed: {_escape(ev['file'])} "
                 f"({human_size(ev['size'])}) in {ev['seconds']} s, goodput {ev['goodput_mbps']} Mbps[/bold green]",
                 f"[green]  chunks per source: {sources or '-'}; reused locally: {ev['local_chunks']}; "
                 f"replica switches: {ev['replica_switches']}[/green]",
                 f"[bold green][INTEGRITY] SHA-256 MATCH[/bold green] -> {_escape(ev['path'])}"]
        return "\n".join(lines)
    if kind == "download_failed":
        return f"[bold red][ERROR] Download {ev['id']} of {_escape(ev['file'])} failed: {_escape(ev['error'])}[/bold red]"
    if kind == "download_cancelled":
        return f"[yellow][CANCELLED] Download {ev['id']} of {_escape(ev['file'])}[/yellow]"
    if kind == "pong":
        return f"[blue][PING] {ev['peer']}: RTT {ev['rtt_ms']} ms[/blue]"
    if kind == "warning":
        return f"[yellow][WARNING] {_escape(ev['text'])}[/yellow]"
    if kind == "info":
        return f"[blue][INFO] {_escape(ev['text'])}[/blue]"
    return f"[dim]{kind}: {ev}[/dim]"


def _escape(text: str) -> str:
    return text.replace("[", "\\[")


# ---- command results ------------------------------------------------------------------
def render_result(name: str, data: dict):
    renderer = globals().get(f"_r_{name}")
    if renderer:
        return renderer(data)
    return None


def _table(title: str, columns: list[str]) -> Table:
    table = Table(title=title, header_style="bold blue", title_style="bold")
    for column in columns:
        table.add_column(column)
    return table


def _r_help(d):
    t = _table("Commands", ["Command", "Description"])
    for cmd, desc in d["commands"]:
        t.add_row(_escape(cmd), _escape(desc))
    return t


def _r_peers(d):
    t = _table(f"Peers ({d['alive']} alive incl. me)", ["Name", "Peer ID", "Address", "Session", "Status",
                                                       "Last seen", "Chunks", "RTT"])
    colours = {"ALIVE": "green", "SELF": "cyan", "SUSPECT": "yellow", "DEAD": "red", "LEFT": "dim"}
    for p in d["peers"]:
        c = colours.get(p["status"], "white")
        rtt = f"{p['rtt_ms']:.3f} ms" if p.get("rtt_ms") is not None else "-"
        t.add_row(p["nick"], p["pid"], f"{p['ip']}:{p['port']}", str(p["session"]), f"[{c}]{p['status']}[/{c}]",
                  f"{p['last_seen']} s", str(p["chunks"]), rtt)
    return t


def _r_status(d):
    body = "\n".join(f"[bold]{k}[/bold]: {v}" for k, v in d.items())
    return Panel(body, title="Status", border_style="blue")


def _r_chat(d):
    return "[cyan]" + escape(f"[me -> group of {d['recipients']}]") + f" {_escape(d['text'])}[/cyan]"


def _r_msg(d):
    return f"[bold magenta][PRIVATE to {d['to']}][/bold magenta] {_escape(d['text'])}"


def _r_history(d):
    t = _table("Chat history", ["Time", "From", "Type", "Message"])
    for m in d["messages"]:
        kind = m["kind"] + (f" -> {m['to']}" if m.get("to") else "")
        t.add_row(m["time"], m["from"], kind, _escape(m["text"]))
    return t


def _r_share(d):
    return f"[magenta][SHARE] {d['file']} ({human_size(d['size'])}, {d['chunks']} chunks) id {d['fid'][:16]}...[/magenta]"


def _r_shareall(d):
    return f"[magenta][SHARE] Shared {len(d['shared'])} file(s): {', '.join(d['shared'])}[/magenta]"


def _r_files(d):
    t = _table("Distributed files", ["File ID", "Name", "Size", "Owner", "Chunks", "Available", "Replication"])
    for f in d["files"]:
        status = "[green]RF=2 OK[/green]" if f["healthy"] == f["chunks"] else \
            f"[yellow]{f['healthy']}/{f['chunks']} healthy[/yellow]"
        t.add_row(f["fid"][:12], f["name"], human_size(f["size"]), f["owner"], str(f["chunks"]),
                  f"{f['available']}/{f['chunks']}", status)
    return t


def _r_fileinfo(d):
    m = d["meta"]
    lines = [f"[bold]Name[/bold]: {m['name']}", f"[bold]File ID (SHA-256)[/bold]: {m['fid']}",
             f"[bold]Size[/bold]: {m['size']} bytes ({human_size(m['size'])})",
             f"[bold]Chunk size[/bold]: {m['cs']}  [bold]Chunks[/bold]: {m['nc']}",
             f"[bold]Owner[/bold]: {m['oname']} ({m['owner']})", f"[bold]Original file on this peer[/bold]: {m['seed_here']}"]
    lines += [f"  chunk {i}: {h}" for i, h in enumerate(m["hashes"])]
    return Panel("\n".join(lines), title="File metadata", border_style="magenta")


def _r_chunks(d):
    tables = []
    for f in d["files"]:
        t = _table(f"{f['file']} | {human_size(f['size'])} | {f['chunks']} chunks | RF={f['rf']}",
                   ["Chunk", "Size", "Replica 1", "Replica 2", "Others", "Status"])
        for r in f["rows"]:
            h = r["holders"] + ["-", "-"]
            c = {"Healthy": "green", "Degraded": "yellow"}.get(r["status"], "red")
            t.add_row(str(r["chunk"]), human_size(r["size"]), h[0], h[1], _join(r["holders"][2:]),
                      f"[{c}]{r['status']}[/{c}]")
        tables.append(t)
    from rich.console import Group
    return Group(*tables) if tables else "[yellow]No files in the catalog yet.[/yellow]"


def _r_replicas(d):
    t = _table(f"Replicas of {d['file']}" + (" (DEGRADED placement)" if d["degraded_placement"] else ""),
               ["Chunk", "Intended (HRW)", "Confirmed", "Status"])
    for r in d["rows"]:
        c = {"Healthy": "green", "Degraded": "yellow"}.get(r["status"], "red")
        t.add_row(str(r["chunk"]), _join(r["intended"]), _join(r["confirmed"]), f"[{c}]{r['status']}[/{c}]")
    return t


def _r_get(d):
    return f"[magenta]Started download {d['id']} of {d['file']} ({d['chunks']} chunks)[/magenta]"


def _r_downloads(d):
    t = _table("Downloads", ["ID", "File", "State", "Progress", "Time", "Goodput", "Sources", "Switches", "SHA-256"])
    for x in d["downloads"]:
        t.add_row(x["id"], x["file"], x["state"], f"{x['percent']}%", f"{x['seconds']} s", f"{x['goodput_mbps']} Mbps",
                  ", ".join(f"{k}:{v}" for k, v in x["sources"].items()), str(x["replica_switches"]),
                  "MATCH" if x["sha_ok"] else "-")
    return t


def _r_storage(d):
    t = _table(f"Managed chunk storage: {len(d['rows'])} chunks, {human_size(d['total_bytes'])}, "
               f"{d['files']} files", ["File", "Chunk", "Size", "Integrity", "Path"])
    for r in d["rows"]:
        t.add_row(r["file"], str(r["chunk"]), human_size(r["size"]), "[green]verified[/green]", r["path"])
    t.caption = f"Folder: {d['folder']}"
    return t


def _r_stats(d):
    t = _table("Statistics (measured)", ["Metric", "Value"])
    rtt = d.pop("rtt", {})
    for key in sorted(d):
        t.add_row(key, str(d[key]))
    if rtt.get("count"):
        t.add_row("rtt avg / min / max", f"{rtt['avg_ms']:.3f} / {rtt['min_ms']:.3f} / {rtt['max_ms']:.3f} ms")
    return t


def _r_network(d):
    return Panel("\n".join(f"[bold]{k}[/bold]: {v}" for k, v in d.items()), title="Network", border_style="blue")


def _r_verify(d):
    lines = [f"Expected SHA-256: {d['expected_sha256']}"]
    for c in d["local_chunks"]:
        lines.append(f"  local chunk {c['chunk']}: " + ("[green]OK[/green]" if c["ok"] else "[red]CORRUPT (removed)[/red]"))
    if d["download"]:
        ok = d["download"]["match"]
        lines.append(f"Downloaded copy: {d['download']['path']}")
        lines.append("[bold green]SHA-256 MATCH[/bold green]" if ok else "[bold red]SHA-256 MISMATCH[/bold red]")
    else:
        lines.append("No downloaded copy on this peer.")
    return Panel("\n".join(lines), title=f"Verify {d['file']}", border_style="green")


def _r_ping(d):
    return f"[blue]PING sent to {d['peer']}...[/blue]"


def _r_loss(d):
    return f"[yellow]Simulated impairment: {d['impairment']}[/yellow]"


_r_impair = _r_loss


def _r_ratelimit(d):
    return f"[yellow]Upload rate limit: {d['rate_limit_kib']} KiB/s (0 = unlimited)[/yellow]"


def _r_corrupt(d):
    return f"[yellow]Corrupted chunk {d['chunk']} of {d['file']} ({d['text']})[/yellow]"


def _r_cancel(d):
    return f"[yellow]Download {d['id']}: {d['state']}[/yellow]"
