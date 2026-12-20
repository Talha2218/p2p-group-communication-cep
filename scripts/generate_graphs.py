"""Generate the 12 report graphs from results/raw_data/*.csv (measured data only).
A graph whose CSV does not exist is skipped with a message; nothing is invented.

    python scripts/generate_graphs.py
"""

import csv
import os
import statistics
from collections import defaultdict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(PROJECT, "results", "raw_data")
OUT = os.path.join(PROJECT, "results", "graphs")
BLUE, ORANGE, GREEN, RED, GREY = "#2563eb", "#ea580c", "#16a34a", "#dc2626", "#6b7280"

plt.rcParams.update({"font.size": 11, "axes.titlesize": 13, "axes.titleweight": "bold",
                     "axes.grid": True, "grid.alpha": 0.3, "figure.dpi": 100})


def load(name: str) -> list[dict] | None:
    path = os.path.join(RAW, name)
    if not os.path.exists(path):
        print(f"  skip: {name} not found (run scripts/run_experiments.py)")
        return None
    with open(path, encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def grouped(rows, key, value, where=None):
    """Return sorted x, mean, stdev of `value` grouped by `key`."""
    groups = defaultdict(list)
    for r in rows:
        if where and not where(r):
            continue
        if r.get(value) not in ("", "None", None):
            groups[float(r[key])].append(float(r[value]))
    xs = sorted(groups)
    means = [statistics.mean(groups[x]) for x in xs]
    sds = [statistics.stdev(groups[x]) if len(groups[x]) > 1 else 0.0 for x in xs]
    return xs, means, sds


def save(fig, name: str, env_note: str) -> None:
    fig.text(0.99, 0.01, f"Measured, {env_note}", ha="right", va="bottom", fontsize=8, color=GREY)
    fig.tight_layout()
    os.makedirs(OUT, exist_ok=True)
    fig.savefig(os.path.join(OUT, name), dpi=200)
    plt.close(fig)
    print(f"  saved results/graphs/{name}")


def env_of(rows) -> str:
    envs = {r.get("env", "localhost") for r in rows}
    return ("localhost (all peers on one PC)" if envs == {"localhost"} else ", ".join(sorted(envs)))


def line_plot(rows, key, value, title, xlabel, ylabel, filename, color=BLUE, where=None, label=None):
    xs, means, sds = grouped(rows, key, value, where)
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.errorbar(xs, means, yerr=sds, marker="o", color=color, capsize=4, linewidth=2, label=label or "mean ± sd")
    ax.set_title(title)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.legend()
    save(fig, filename, env_of(rows))


def main() -> None:
    rows = load("loss_transfer.csv")
    if rows:
        line_plot(rows, "loss_pct", "seconds", "Graph 1: Packet Loss vs File Transfer Time (2 MiB)",
                  "Simulated packet loss on data and ACK packets (%)", "Transfer time (s)", "g01_loss_vs_time.png")
        line_plot(rows, "loss_pct", "goodput_mbps", "Graph 2: Packet Loss vs Goodput",
                  "Simulated packet loss (%)", "Goodput (Mbps)", "g02_loss_vs_goodput.png", GREEN)
        xs, retx, sd = grouped(rows, "loss_pct", "data_retransmissions")
        _, pct, _ = grouped(rows, "loss_pct", "retx_pct")
        fig, ax = plt.subplots(figsize=(7, 4.5))
        ax.bar([str(int(x)) for x in xs], retx, yerr=sd, color=ORANGE, capsize=4, label="retransmitted data packets")
        ax.set_xlabel("Simulated packet loss (%)")
        ax.set_ylabel("Retransmitted packets per 2 MiB download")
        ax2 = ax.twinx()
        ax2.plot([str(int(x)) for x in xs], pct, color=RED, marker="o", label="retransmission %")
        ax2.set_ylabel("Retransmission percentage (%)")
        ax2.grid(False)
        ax.set_title("Graph 3: Packet Loss vs Retransmissions")
        fig.legend(loc="upper left", bbox_to_anchor=(0.12, 0.88))
        save(fig, "g03_loss_vs_retransmissions.png", env_of(rows))

    rows = load("peers_throughput.csv")
    if rows:
        line_plot(rows, "peers", "goodput_mbps", "Graph 4: Number of Peers vs Download Throughput",
                  "Number of peers in the group", "Goodput (Mbps)", "g04_peers_vs_throughput.png")

    rows = load("filesize_time.csv")
    if rows:
        line_plot(rows, "file_mb", "seconds", "Graph 5: File Size vs Download Time",
                  "File size (MiB)", "Download time (s)", "g05_filesize_vs_time.png", ORANGE)

    rows = load("window_throughput.csv")
    if rows:
        fig, ax = plt.subplots(figsize=(7, 4.5))
        delays = sorted({r.get("sim_delay_ms", "0") for r in rows}, key=float)
        for delay, color in zip(delays, (BLUE, ORANGE, GREEN)):
            xs, means, sds = grouped(rows, "window", "goodput_mbps", lambda r, d=delay: r.get("sim_delay_ms", "0") == d)
            label = "raw localhost" if float(delay) == 0 else f"+{delay} ms simulated delay per packet"
            ax.errorbar(xs, means, yerr=sds, marker="o", capsize=4, linewidth=2, color=color, label=label)
        ax.set_xscale("log", base=2)
        ax.set_xticks([1, 2, 4, 8, 16, 32, 64], ["1", "2", "4", "8", "16", "32", "64"])
        ax.set_title("Graph 6: Sliding Window Size vs Throughput")
        ax.set_xlabel("Selective Repeat window (packets)")
        ax.set_ylabel("Goodput (Mbps)")
        ax.legend()
        save(fig, "g06_window_vs_throughput.png", env_of(rows))

    rows = load("chat_latency.csv")
    if rows:
        fig, ax = plt.subplots(figsize=(7, 4.5))
        conds = ["idle", "during_transfer"]
        data = [[float(r["latency_ms"]) for r in rows if r["condition"] == c] for c in conds]
        labels = ["No file transfer", "During 2 downloads"]
        try:
            ax.boxplot(data, tick_labels=labels, showfliers=True)       # matplotlib >= 3.9
        except TypeError:
            ax.boxplot(data, labels=labels, showfliers=True)            # older matplotlib
        for i, d in enumerate(data, start=1):
            if d:
                ax.text(i, statistics.median(d), f" median {statistics.median(d):.2f} ms", va="bottom", fontsize=9)
        ax.set_title("Graph 7: Chat Latency With and Without File Transfer")
        ax.set_ylabel("One-way chat latency (ms)")
        save(fig, "g07_chat_latency.png", env_of(rows))

    rows = load("storage_distribution.csv")
    if rows:
        fig, ax = plt.subplots(figsize=(7, 4.5))
        names = [r["peer"] for r in rows]
        mib = [int(r["bytes"]) / 1048576 for r in rows]
        bars = ax.bar(names, mib, color=BLUE)
        for bar, r in zip(bars, rows):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height(), f"{r['chunks']} chunks",
                    ha="center", va="bottom", fontsize=9)
        ax.axhline(sum(mib) / len(mib), color=RED, linestyle="--", label="ideal equal share")
        ax.set_title("Graph 8: Storage Distribution Across Peers (8 files, RF=2)")
        ax.set_xlabel("Peer")
        ax.set_ylabel("Managed chunk storage (MiB)")
        ax.legend()
        save(fig, "g08_storage_distribution.png", env_of(rows))

    rows = load("failure_download.csv")
    if rows:
        fig, ax = plt.subplots(figsize=(7, 4.5))
        scen = ["no_failure", "failure"]
        vals = [[float(r["seconds"]) for r in rows if r["scenario"] == s] for s in scen]
        means = [statistics.mean(v) if v else 0 for v in vals]
        sds = [statistics.stdev(v) if len(v) > 1 else 0 for v in vals]
        ax.bar(["No failure", "Active source killed"], means, yerr=sds, capsize=6, color=[GREEN, RED])
        rate = rows[0].get("rate_limit_kib", "?")
        ax.set_title("Graph 9: Download Time With and Without Peer Failure")
        ax.set_ylabel(f"Download time (s), sources limited to {rate} KiB/s")
        save(fig, "g09_failure_download_time.png", env_of(rows))

    rows = load("failure_recovery.csv")
    if rows:
        fig, ax = plt.subplots(figsize=(7, 4.5))
        trials = [int(r["trial"]) + 1 for r in rows]
        det = [float(r["detection_s"]) if r["detection_s"] not in ("", "None") else 0 for r in rows]
        rec = [float(r["recovery_s"]) if r["recovery_s"] not in ("", "None") else 0 for r in rows]
        width = 0.38
        ax.bar([t - width / 2 for t in trials], det, width, color=ORANGE, label="failure detected (stall timeout)")
        ax.bar([t + width / 2 for t in trials], rec, width, color=BLUE, label="chunk recovered from other replica")
        ax.set_xticks(trials)
        ax.set_ylim(0, max(rec + det) * 1.4)
        ax.set_title("Graph 10: Failure Recovery Time Across Trials")
        ax.set_xlabel("Trial")
        ax.set_ylabel("Seconds after the source was killed")
        ax.legend()
        save(fig, "g10_recovery_time.png", env_of(rows))

    rows = load("replication_status.csv")
    if rows:
        fig, ax = plt.subplots(figsize=(7, 4.5))
        phases = [r["phase"] for r in rows]
        bottom = [0] * len(rows)
        for key, color in (("Healthy", GREEN), ("Degraded", ORANGE), ("UNAVAILABLE", RED)):
            vals = [int(r.get(key, 0) or 0) for r in rows]
            ax.bar(phases, vals, bottom=bottom, color=color, label=key)
            bottom = [b + v for b, v in zip(bottom, vals)]
        ax.set_title("Graph 11: Replication Status Before and After Peer Failure")
        ax.set_ylabel("Number of chunks (64 total)")
        ax.legend()
        save(fig, "g11_replication_status.png", "localhost (all peers on one PC)")

    rows = load("chat_delivery.csv")
    if rows:
        fig, ax = plt.subplots(figsize=(7, 4.5))
        xs = [str(int(float(r["loss_pct"]))) for r in rows]
        ax.bar(xs, [float(r["delivery_pct"]) for r in rows], color=GREEN, label="unique messages delivered (%)")
        ax.set_ylim(0, 135)
        ax.set_xlabel("Simulated loss on chat and ACK packets (%)")
        ax.set_ylabel("Chat delivery rate (%)")
        ax2 = ax.twinx()
        ax2.plot(xs, [int(r["chat_retransmissions"]) for r in rows], color=RED, marker="o",
                 label="retransmissions needed")
        ax2.set_ylabel("Chat retransmissions (per 100 messages)")
        ax2.grid(False)
        ax.set_title("Graph 12: Chat Delivery Rate Under Packet Loss")
        ax2.set_ylim(0, max(int(r["chat_retransmissions"]) for r in rows) * 1.35 + 1)
        fig.legend(loc="upper left", bbox_to_anchor=(0.12, 0.88), ncol=2, fontsize=9)
        save(fig, "g12_chat_delivery.png", env_of(rows))


if __name__ == "__main__":
    main()
