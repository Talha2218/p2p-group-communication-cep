"""Draw the key report figures as PNG (docs/diagrams/fig_*.png) with Matplotlib,
so the Word/PDF report contains real images without needing internet access.
The full set of 20 diagrams (Mermaid) is in docs/diagrams/DIAGRAMS.md.

    python scripts/draw_diagrams.py
"""

import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "diagrams")
C = {"blue": "#dbeafe", "green": "#dcfce7", "amber": "#fef3c7", "red": "#fee2e2", "grey": "#f3f4f6",
     "purple": "#ede9fe", "edge": "#1f2937"}


def box(ax, x, y, w, h, text, color="blue", size=9, bold=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                fc=C[color], ec=C["edge"], lw=1))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=size,
            fontweight="bold" if bold else "normal", wrap=True)


def arrow(ax, x1, y1, x2, y2, text="", both=False, style="-|>", color="#374151", size=8):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="<|-|>" if both else style,
                                 mutation_scale=12, color=color, lw=1.2))
    if text:
        ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 0.12, text, ha="center", fontsize=size, color="#111827")


def canvas(w, h, title):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, w * 2)
    ax.set_ylim(0, h * 2)
    ax.axis("off")
    ax.set_title(title, fontsize=13, fontweight="bold")
    return fig, ax


def save(fig, name):
    os.makedirs(OUT, exist_ok=True)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, name), dpi=180)
    plt.close(fig)
    print("saved docs/diagrams/" + name)


def architecture():
    fig, ax = canvas(10, 6, "Figure 1. Architecture of one peer (every peer is identical)")
    box(ax, 0.3, 10, 4, 1.2, "CLI (Rich) / JSON mode\nui/cli.py, commands.py", "grey")
    box(ax, 5, 10, 8, 1.2, "Node: packet dispatcher, catalog & inventory sync\nnode.py", "purple", bold=True)
    mods = [("Membership\nheartbeat, gossip,\nfailure detection", "blue"), ("ChannelManager\nSelective Repeat\nstreams 1-3", "green"),
            ("ChatService\ngroup + private", "green"), ("ReplicationManager\nHRW placement,\nrepair", "amber"),
            ("Uploader\nround-robin pump,\ntoken bucket", "amber"), ("FetchManager +\nDownloadManager\nmulti-source", "amber")]
    for i, (text, color) in enumerate(mods):
        x = 0.3 + i * 3.25
        box(ax, x, 6.6, 3, 1.9, text, color, 8)
        arrow(ax, 9, 10, x + 1.5, 8.5)
    box(ax, 6.2, 3.6, 7.5, 1.3, "ChunkStore + Catalog\n(runtime/<name>/chunks, metadata)", "grey")
    box(ax, 0.3, 3.6, 5, 1.3, "UDPTransport: ONE UDP socket\nreceiver thread + impairment", "blue", bold=True)
    box(ax, 14.5, 3.6, 5, 1.3, "Timer thread (20 ms):\nretransmit, stall, heartbeat, repair", "red", 8)
    arrow(ax, 4.3, 10.6, 5, 10.6)
    arrow(ax, 1.2, 4.9, 1.2, 6.6)
    ax.text(1.4, 5.6, "packets up", fontsize=7)
    for x in (11.1, 14.4, 17.6):
        arrow(ax, x, 6.6, 10, 4.9)
    box(ax, 0.3, 0.5, 19.2, 1.4, "LAN (Wi-Fi hotspot or localhost): P2PGCP datagrams to/from all other peers - no server",
        "grey", 10, True)
    arrow(ax, 2.8, 3.6, 2.8, 1.9, both=True)
    save(fig, "fig_architecture.png")


def topology():
    fig, ax = canvas(7, 5, "Figure 2. Four-peer full mesh (E joins later via B)")
    pos = {"A": (2.5, 7.5), "B": (11.5, 7.5), "C": (2.5, 2), "D": (11.5, 2)}
    for a in pos:
        for b in pos:
            if a < b:
                ax.plot([pos[a][0] + 0.9, pos[b][0] + 0.9], [pos[a][1] + 0.5, pos[b][1] + 0.5], color="#2563eb", lw=1.4,
                        zorder=0)
    for name, (x, y) in pos.items():
        box(ax, x, y, 1.8, 1, f"{name}\n:{5000 + 'ABCD'.index(name)}", "blue", 10, True)
    box(ax, 9.4, 4.75, 1.8, 1, "E\n:5004", "green", 10, True)
    arrow(ax, 10.9, 5.8, 12, 7.45)
    ax.text(11.45, 6.3, "JOIN", ha="left", fontsize=8, color="#111827")
    ax.text(7, 0.3, "Every pair talks directly over UDP; the bootstrap only introduces.", ha="center", fontsize=9)
    save(fig, "fig_topology.png")


def header():
    fig, ax = plt.subplots(figsize=(12, 2.6))
    fields = [("Magic", 2), ("Ver", 1), ("Type", 1), ("Flags", 1), ("HLen", 1), ("Sender Peer ID", 8),
              ("Sender Session", 4), ("Dest Session", 4), ("Stream ID", 4), ("Sequence", 4), ("Ack", 4),
              ("PayLen", 2), ("CRC-32", 4)]
    x = 0
    colors = ["#dbeafe", "#dcfce7", "#fef3c7", "#ede9fe"]
    for i, (name, size) in enumerate(fields):
        ax.add_patch(plt.Rectangle((x, 0), size, 1, fc=colors[i % 4], ec="black"))
        ax.text(x + size / 2, 0.55, name, ha="center", va="center", fontsize=8, rotation=0 if size > 1 else 90)
        ax.text(x + size / 2, -0.25, f"{x}", ha="center", fontsize=7, color="#555")
        x += size
    ax.text(40, -0.25, "40", ha="center", fontsize=7, color="#555")
    ax.set_xlim(-0.5, 41)
    ax.set_ylim(-0.6, 1.5)
    ax.axis("off")
    ax.set_title("Figure 3. P2PGCP v1.0 header: 40 bytes, big-endian (struct '!HBBBB8sIIIIIHI'), then payload <= 1160 B",
                 fontsize=11, fontweight="bold")
    save(fig, "fig_header.png")


def sr_window():
    fig, ax = plt.subplots(figsize=(11, 2.8))
    states = ["acked"] * 3 + ["sent", "sacked", "sent", "sacked", "sent", "usable", "usable", "usable", "no", "no"]
    colors = {"acked": "#bbf7d0", "sent": "#fde68a", "sacked": "#86efac", "usable": "#bfdbfe", "no": "#e5e7eb"}
    for i, s in enumerate(states):
        ax.add_patch(plt.Rectangle((i, 0), 1, 1, fc=colors[s], ec="black"))
        ax.text(i + 0.5, 0.5, str(i), ha="center", va="center")
    ax.add_patch(plt.Rectangle((3, -0.15), 8, 1.3, fill=False, ec="#dc2626", lw=2.5))
    ax.text(7, 1.3, "window W = 8 (base = 3)", ha="center", color="#dc2626", fontweight="bold")
    for label, color, x in (("ACKed", "#bbf7d0", 0), ("sent, waiting (own timer)", "#fde68a", 2.3),
                            ("SACKed (out of order)", "#86efac", 6.2), ("may send now", "#bfdbfe", 9.6),
                            ("not allowed yet", "#e5e7eb", 12)):
        ax.add_patch(plt.Rectangle((x, -1), 0.4, 0.4, fc=color, ec="black"))
        ax.text(x + 0.5, -0.8, label, va="center", fontsize=8)
    ax.set_xlim(-0.2, 14)
    ax.set_ylim(-1.2, 1.7)
    ax.axis("off")
    ax.set_title("Figure 4. Selective Repeat sender window: only packets 3, 5, 7 are retransmitted if their timers expire",
                 fontsize=11, fontweight="bold")
    save(fig, "fig_sr_window.png")


def chunking():
    """Uses the real placement code on a real test file ID and four example peer IDs."""
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from storage.placement import hrw_score, place_file
    fid = "e10f580bd4d9f486d69bd01f1c8cf2ce6aac99f6748b155cd4e5e811d7f77031"   # A_file1_2MB.bin
    peers = {"A": "aa" * 8, "B": "bb" * 8, "C": "cc" * 8, "D": "dd" * 8}
    names = {v: k for k, v in peers.items()}
    placement, _ = place_file(fid, 8, list(peers.values()))
    scores = {n: hrw_score(fid, 3, pid) for n, pid in peers.items()}
    fig, ax = canvas(10, 4.5, "Figure 5. File -> chunks -> packets, and HRW replica placement (computed)")
    box(ax, 0.3, 6.5, 4.5, 1.6, "A_file1_2MB.bin\nfid = e10f580b...", "purple", 9, True)
    for i in range(8):
        box(ax, 6 + i * 1.7, 6.8, 1.5, 1, f"chunk {i}\n256 KiB", "amber", 7)
    arrow(ax, 4.8, 7.3, 6, 7.3)
    box(ax, 6, 3.9, 6.6, 1.3, "chunk 3 -> 256 packets x 1024 B\n(CHUNK_DATA seq 0..255, SR window 32)", "green", 8)
    arrow(ax, 11.9, 6.8, 9.3, 5.2)
    top = " ".join(f"{n}={v >> 48:04x}.." for n, v in scores.items())
    chosen = ", ".join(names[p] for p in placement[3])
    box(ax, 13.2, 3.4, 6.5, 2.4, f"HRW for chunk 3:\nscore(P) = SHA-256(fid || 3 || P)[0:8]\n{top}\n"
                                 f"-> holders: {chosen} (cap 5/file)", "blue", 8)
    arrow(ax, 12.6, 4.5, 13.2, 4.5)
    for i, (n, pid) in enumerate(peers.items()):
        held = " ".join(str(c) for c, h in enumerate(placement) if pid in h)
        box(ax, 0.3 + i * 4.9, 0.4, 4.4, 1.6, f"Peer {n} (ID {pid[:4]}..) stores\nchunks {held}", "grey", 8)
    ax.text(10, 2.4, "Peer IDs are example values; scores and holders are computed by storage/placement.py",
            ha="center", fontsize=8, color="#555")
    save(fig, "fig_chunking.png")


def failure_timeline():
    fig, ax = plt.subplots(figsize=(11, 3.4))
    events = [(0, "download starts\n(B, C, D sending)"), (3.0, "B killed"), (5.5, "stall timeout 2.5 s\n[FAILURE]"),
              (6.0, "chunk re-requested\nfrom replica C\n(resume at packet k)"), (8.5, "chunk verified"),
              (11.0, "B marked DEAD (8 s)"), (14.0, "repair after 3 s\nstabilisation"), (16, "file SHA-256 MATCH")]
    ax.axhline(0, color="black", lw=1)
    for i, (t, label) in enumerate(events):       # labels alternate above / below the line
        ax.plot(t, 0, "o", color="#dc2626" if "kill" in label or "FAIL" in label else "#2563eb")
        above = i % 2 == 0
        ax.text(t, 0.12 if above else -0.12, label, ha="center", va="bottom" if above else "top", fontsize=8)
    ax.set_xlim(-1, 17.5)
    ax.set_ylim(-1, 1)
    ax.set_yticks([])
    ax.set_xlabel("time (s), illustrative ordering; measured values are in graphs 9-10")
    ax.set_title("Figure 6. Source failure during a download: detection, replica switch, repair", fontsize=11,
                 fontweight="bold")
    save(fig, "fig_failure_timeline.png")


if __name__ == "__main__":
    architecture()
    topology()
    header()
    sr_window()
    chunking()
    failure_timeline()
