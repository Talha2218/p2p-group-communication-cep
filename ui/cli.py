"""Terminal front-ends.

InteractiveCLI: Rich-coloured output for humans. Asynchronous events (chat,
failures, progress) are printed under a lock; before printing, the current
prompt line is cleared and afterwards the prompt is redrawn, so incoming
messages do not get mixed into what the user is typing.

JsonCLI: one JSON object per line on stdout, commands read from stdin.
Used by the automated multi-process tests and the experiment scripts.
"""

import json
import os
import queue
import sys
import threading

from ui.commands import CommandError, CommandProcessor

PROMPT = "> "


class InteractiveCLI:
    def __init__(self, node) -> None:
        from rich.console import Console
        self.node = node
        self.commands = CommandProcessor(node)
        self.console = Console(highlight=False)
        self.lock = threading.Lock()
        # Events are queued and printed by a separate UI thread, so network threads
        # (which emit events) never wait for a slow console. Otherwise a busy
        # terminal would delay ACKs and cause needless retransmissions.
        self._events: queue.Queue = queue.Queue(maxsize=5000)
        threading.Thread(target=self._event_printer, name="ui-print", daemon=True).start()
        node.add_listener(self.on_event)

    def _event_printer(self) -> None:
        from ui.display import render_event
        while True:
            ev = self._events.get()
            try:
                self._print(render_event(ev))
            except Exception:
                self.node.log.exception("render failed")

    def _print(self, renderable) -> None:
        with self.lock:
            sys.stdout.write("\r\x1b[2K")
            self.console.print(renderable)
            sys.stdout.write(PROMPT)
            sys.stdout.flush()

    def on_event(self, ev: dict) -> None:
        if ev["event"] == "download_progress" and not self.node.cfg.demo and ev["percent"] < 100:
            # keep the screen readable: progress every ~25 % unless in demo mode
            if int(ev["percent"]) // 25 == getattr(self, "_last_quarter", {}).get(ev["id"], -1):
                return
            self.__dict__.setdefault("_last_quarter", {})[ev["id"]] = int(ev["percent"]) // 25
        try:
            self._events.put_nowait(ev)
        except queue.Full:
            pass                      # never block the network thread

    def banner(self) -> None:
        from rich.panel import Panel
        n = self.node
        text = (f"[bold]P2PGCP v1.0[/bold] peer [bold cyan]{n.cfg.name}[/bold cyan]  id {n.peer_id}  "
                f"session {n.session}\nListening on UDP {n.advertise_ip}:{n.port}   runtime folder "
                f"{os.path.abspath(n.root)}\nType [bold]/help[/bold] for commands; plain text = group chat.")
        if n.cfg.demo:
            text += f"\n[yellow]DEMO MODE: upload rate limit {n.uploader.bucket.rate / 1024:.0f} KiB/s[/yellow]"
        with self.lock:
            self.console.print(Panel(text, border_style="blue"))

    def run_script(self, path: str) -> None:
        """Run commands from a text file (one per line) in a background thread,
        exactly as if typed. "/sleep N" waits N seconds; lines starting with # are skipped.
        The user can keep typing their own commands at the same time."""
        import time
        from ui.display import render_result

        def worker():
            try:
                with open(path, encoding="utf-8") as handle:
                    lines = [ln.strip() for ln in handle if ln.strip() and not ln.strip().startswith("#")]
            except OSError as exc:
                self._print(f"[red]Cannot read script {path}: {exc}[/red]")
                return
            for line in lines:
                if not self.node.running:
                    return
                if line.startswith("/sleep"):
                    time.sleep(float(line.split()[1]) if len(line.split()) > 1 else 1.0)
                    continue
                self._print(f"[dim]> {line}   (auto)[/dim]")
                try:
                    name, data = self.commands.execute(line)
                    rendered = render_result(name, data)
                    if rendered is not None:
                        self._print(rendered)
                except CommandError as exc:
                    self._print(f"[red]{exc}[/red]")
                except Exception as exc:
                    self.node.log.exception("script command failed")
                    self._print(f"[red]Command failed: {exc}[/red]")

        threading.Thread(target=worker, name="script", daemon=True).start()

    def run(self) -> None:
        from ui.display import render_result
        self.banner()
        if getattr(self.node.cfg, "script", ""):
            self.run_script(self.node.cfg.script)
        while self.node.running:
            try:
                line = input(PROMPT)
            except (EOFError, KeyboardInterrupt):
                break
            try:
                name, data = self.commands.execute(line)
            except CommandError as exc:
                self._print(f"[red]{exc}[/red]")
                continue
            except Exception as exc:          # never let a command crash the peer
                self.node.log.exception("command failed")
                self._print(f"[red]Command failed: {exc}[/red]")
                continue
            if data.get("exit"):
                break
            if name == "clear":
                self.console.clear()
                continue
            rendered = render_result(name, data)
            if rendered is not None:
                with self.lock:
                    self.console.print(rendered)
        self._print("[yellow]Leaving the group...[/yellow]")


class JsonCLI:
    def __init__(self, node) -> None:
        self.node = node
        self.commands = CommandProcessor(node)
        self.lock = threading.Lock()
        node.add_listener(self.emit)

    def emit(self, obj: dict) -> None:
        line = json.dumps(obj, default=str)
        with self.lock:
            try:
                sys.stdout.write(line + "\n")
                sys.stdout.flush()
            except (OSError, ValueError):
                pass        # the controlling process closed our stdout

    def run(self) -> None:
        self.emit({"event": "ready", "name": self.node.cfg.name, "pid": self.node.peer_id,
                   "port": self.node.port, "session": self.node.session})
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                name, data = self.commands.execute(line)
                self.emit({"event": "result", "cmd": name, "ok": True, "data": data})
                if data.get("exit"):
                    break
            except CommandError as exc:
                self.emit({"event": "result", "cmd": line.split()[0], "ok": False, "error": str(exc)})
            except Exception as exc:
                self.node.log.exception("command failed")
                self.emit({"event": "result", "cmd": line.split()[0], "ok": False, "error": repr(exc)})
