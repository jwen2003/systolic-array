"""Plot resource sweeps and ownership timelines from experiment CSVs."""

import csv
from io import StringIO
from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D


COLORS = {"OS": "#126985", "WS": "#b84825", "IS": "#398047"}
SHAPES = ((64, 8, 8), (8, 8, 64), (8, 8, 8))
NATIVE = "SCALE-Sim v3.0.0   |   8×8 dense GEMM   |   independent DRAM-side ports"
CYCLE = "Python Cycle Model v0.1   |   N8 L8 shared B   |   DMA 8 in / 8 out   |   FIFO 16 words"
plt.rcParams.update({"svg.hashsalt": "v3-memory-resource-sweep", "font.size": 10,
                    "axes.spines.top": False, "axes.spines.right": False,
                    "axes.grid": True, "axes.axisbelow": True, "grid.alpha": 0.2})


def records(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def shape(row):
    return tuple(int(row[k]) for k in "MKP")


def caption(dims):
    return "/".join(map(str, dims))


def save(fig, folder, number, name, title, footer):
    fig.suptitle(title, x=0.07, ha="left", fontweight="bold", fontsize=15)
    fig.text(0.07, 0.015, footer, color="#43515b", fontsize=9)
    fig.tight_layout(rect=(0.02, 0.05, 0.99, 0.93))
    svg = StringIO()
    fig.savefig(svg, format="svg", metadata={"Date": None})
    (folder / f"{number:02d}_{name}.svg").write_text(
        "\n".join(line.rstrip() for line in svg.getvalue().splitlines()) + "\n",
        encoding="utf-8",
    )
    plt.close(fig)


def common_sweep(ax, rows, dims, metric, ylabel):
    for flow, color in COLORS.items():
        series = [r for r in rows if shape(r) == dims and r["dataflow"] == flow and
                  r["family"] == "bandwidth" and r["mode"] == "USER" and r["status"] == "ok"]
        if series:
            series.sort(key=lambda r: int(r["dram_a_rate"]))
            ax.plot([int(r["dram_a_rate"]) for r in series], [float(r[metric]) for r in series],
                    "o-", label=flow, color=color)
    ax.set_xscale("log", base=2)
    ax.set_xticks([1, 2, 4, 8, 16, 32], ["1", "2", "4", "8", "16", "32"])
    ax.set(xlabel="Words/cycle per A, B and C port", ylabel=ylabel, title=caption(dims), ylim=(0, None))
    ax.legend(frameon=False)


def capacity_curve(out, rows, port, dims, number):
    fig, ax = plt.subplots(figsize=(8.8, 4.8))
    for flow, color in COLORS.items():
        series = [r for r in rows if shape(r) == dims and r["dataflow"] == flow and
                  r["family"] == "capacity" and r["status"] == "ok"]
        if not series:
            continue
        xs = [int(r[f"{port}_capacity_kib"]) for r in series]
        ys = [float(r[f"dram_{port}_amplification"]) for r in series]
        ax.plot(xs, ys, "o--", color=color, label=flow)
        for x, y, r in zip(xs, ys, series):
            if f"dram_{port}_footprint_mismatch" in r["diagnostics"]:
                ax.plot(x, y, "x", color="black", markersize=10, markeredgewidth=1.7)
    ax.set_xscale("log", base=2)
    ax.set_xticks([1, 4, 64], ["1", "4", "64"])
    ax.set(xlabel=f"Configured {port.upper()} buffer (KiB, half active)",
           ylabel="Valid DRAM trace entries / tensor elements", ylim=(0, None))
    handles, labels = ax.get_legend_handles_labels()
    ax.legend(handles + [Line2D([], [], marker="x", color="black", linestyle="None")],
              labels + ["Invalid footprint: model diagnostic only"], frameon=False)
    save(fig, out, number, f"{port}_capacity_amplification",
         f"{caption(dims)}: DRAM {port.upper()} access amplification", NATIVE + "   |   32 words/cycle")


def plot_native(root, out):
    bw = records(root / "bandwidth_comparison.csv")
    cap = records(root / "capacity_comparison.csv")
    for number, name, title, metric, ylabel in (
        (1, "bandwidth_array_cycles", "Bandwidth versus array service window", "array_service_cycles", "Cycles (inclusive)"),
        (2, "bandwidth_utilization", "Bandwidth versus effective utilization", "effective_util_pct", "Useful MAC / PE-cycle (%)"),
    ):
        fig, axes = plt.subplots(1, 3, figsize=(12.7, 4.4))
        for ax, dims in zip(axes, SHAPES):
            common_sweep(ax, bw, dims, metric, ylabel)
        save(fig, out, number, name, title, NATIVE + "   |   64 KiB per buffer")
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.7))
    common_sweep(axes[0], bw, SHAPES[0], "native_stall_cycles", "Native stall cycles")
    drain = sorted([r for r in cap if r["family"] == "drain" and r["c_capacity_kib"] == "1"],
                   key=lambda r: int(r["dram_c_rate"]))
    axes[1].plot([int(r["dram_c_rate"]) for r in drain], [int(r["native_stall_cycles"]) for r in drain],
                 "o-", color=COLORS["WS"])
    axes[1].set_xscale("log", base=2)
    axes[1].set_xticks([1, 2, 4, 8, 32], ["1", "2", "4", "8", "32"])
    axes[1].set(xlabel="C DRAM words/cycle (A/B 32)", ylabel="Native stall cycles",
                title="17/33/65 WS, C buffer 1 KiB", ylim=(0, None))
    save(fig, out, 3, "bandwidth_stalls", "Stalls with full buffers and a constrained output buffer", NATIVE)
    capacity_curve(out, cap, "b", (64, 8, 256), 4)
    capacity_curve(out, cap, "a", (256, 8, 64), 5)
    fig, axes = plt.subplots(1, 2, figsize=(11.4, 4.7))
    for ax, dims in zip(axes, SHAPES[:2]):
        categories = ("sync32", "a1", "b1", "c1", "sync1")
        for flow, color in COLORS.items():
            vals = {r["point"]: float(r["native_prefetch_span"]) for r in bw
                    if shape(r) == dims and r["dataflow"] == flow and r["point"] in categories}
            if vals:
                ax.plot(range(len(categories)), [vals[key] for key in categories], "o-", color=color, label=flow)
        ax.set_xticks(range(len(categories)), ["All 32", "A 1", "B 1", "C 1", "All 1"])
        ax.set(title=caption(dims), xlabel="Restricted DRAM port(s), words/cycle",
               ylabel="Native prefetch-inclusive cycle difference", ylim=(0, None))
        ax.legend(frameon=False)
    save(fig, out, 6, "isolated_port_latency", "Native scheduling under representative DRAM constraints", NATIVE)


def plot_cycle(root, out):
    results = records(root / "comparison.csv")
    ownership = records(root / "ownership_timeline.csv")
    fig, ax = plt.subplots(figsize=(8.3, 4.7))
    for flow, color in (("OS", COLORS["OS"]), ("WS", COLORS["WS"])):
        rows = [r for r in results if r["dataflow"] == flow]
        ax.plot(range(1, 6), [int(r["total_cycles"]) for r in rows], "o-", color=color, label=flow)
    ax.set(xlabel="Device result tile capacity", ylabel="Cycles to final memory response", ylim=(0, None))
    ax.set_xticks(range(1, 6))
    ax.legend(frameon=False)
    save(fig, out, 7, "result_capacity_total_cycles", "Result capacity versus operation batch time", CYCLE)
    fig, ax = plt.subplots(figsize=(8.3, 4.7))
    rows = [r for r in results if r["dataflow"] == "OS"]
    for field, text, style in (("task_ii_mean", "Mean", "o-"), ("max_start_interval", "Maximum", "s--")):
        ax.plot(range(1, 6), [float(r[field]) for r in rows], style, label=text)
    ax.axhline(8, color="#777777", linewidth=1, linestyle=":", label="Ideal II")
    ax.set(xlabel="Device result tile capacity", ylabel="START interval (cycles)", ylim=(0, None))
    ax.set_xticks(range(1, 6))
    ax.legend(frameon=False)
    save(fig, out, 8, "result_capacity_start_interval", "START intervals (same for OS and WS)", CYCLE)
    fig, axes = plt.subplots(2, 1, figsize=(11.4, 7), sharex=True)
    for ax, tiles in zip(axes, (3, 5)):
        time = records(root / f"stream_os_t{tiles}_r8" / "cycle_trace.csv")
        xs = [int(r["cycle"]) for r in time]
        ax.step(xs, [int(r["result_buffer_reserved"]) for r in time], where="post", label="Reserved")
        ax.step(xs, [int(r["result_buffer_occupancy"]) for r in time], where="post", label="Device occupied")
        ax.step(xs, [int(r["dma_occupancy"]) for r in time], where="post", label="DMA FIFO")
        for i, t in enumerate(r for r in ownership if r["dataflow"] == "OS" and int(r["tiles"]) == tiles):
            ax.axvline(int(t["ack"]), color="#85451d", alpha=0.5, linewidth=1,
                       linestyle="--", label="ACK" if i == 0 else None)
        ax.set(title=f"OS, {tiles}-tile capacity", ylabel="Elements", ylim=(0, None))
        ax.legend(frameon=False, ncol=4)
    axes[-1].set_xlabel("Model cycle")
    save(fig, out, 9, "ownership_timeline", "Result reservations and ACK timing", CYCLE)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    out = root / "figures"
    out.mkdir(exist_ok=True)
    (plot_cycle if len(sys.argv) == 3 and sys.argv[2] == "cycle" else plot_native)(root, out)
