"""Plot figures from audited CSVs, with the fixed 8×8 experiment scope."""

import csv
from io import StringIO
from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


COLORS = {"OS": "#126985", "WS": "#b84825"}
ORDER = ("square", "M", "K", "P", "irregular")
FOOTER = "SCALE-Sim v3.0.0   |   8×8 physical array   |   dense GEMM   |   CALC"
plt.rcParams.update({"svg.hashsalt": "v3-scalesim-shape-sweep", "axes.spines.top": False,
                    "axes.spines.right": False, "axes.grid": True, "axes.axisbelow": True,
                    "grid.alpha": 0.22, "font.size": 10, "figure.facecolor": "white"})


def load(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def shape(row):
    return f"{row['M']}/{row['K']}/{row['P']}"


def save(fig, path, title):
    fig.suptitle(title, x=0.07, ha="left", fontweight="bold", fontsize=15)
    fig.text(0.07, 0.015, FOOTER, color="#43515b", fontsize=9)
    fig.tight_layout(rect=(0.025, 0.045, 0.995, 0.94))
    svg = StringIO()
    fig.savefig(svg, format="svg", metadata={"Date": None})
    path.write_text("\n".join(line.rstrip() for line in svg.getvalue().splitlines()) + "\n",
                    encoding="utf-8")
    plt.close(fig)


def sweep_data(rows, dim, flow):
    selected = [r for r in rows if r["dataflow"] == flow and r["group"] in ("square", dim)]
    return sorted(selected, key=lambda r: int(r[dim]))


def sweep_axis(ax, rows, dim, metric, units):
    for flow, color in COLORS.items():
        selected = sweep_data(rows, dim, flow)
        xs = [int(r[dim]) for r in selected]
        ys = [float(r[metric]) for r in selected]
        ax.plot(xs, ys, "o-", color=color, label=flow, linewidth=2)
    ax.set_xscale("log", base=2)
    ax.set_xticks(xs, [str(x) for x in xs])
    fixed = ", ".join(f"{d}=8" for d in "MKP" if d != dim)
    ax.set(xlabel=f"Logical {dim} ({fixed})", ylabel=units, ylim=(0, None))
    ax.legend(frameon=False)


def equal_mac(out, rows):
    fig, axes = plt.subplots(2, 2, figsize=(10.3, 7))
    for ax, macs in zip(axes.flat, sorted({int(r["useful_macs"]) for r in rows})):
        selected = sorted((r for r in rows if int(r["useful_macs"]) == macs),
                          key=lambda r: "MKP".index(r["group"]))
        for slip, (flow, color) in zip((-0.18, 0.18), COLORS.items()):
            bars = ax.bar(np.arange(3) + slip, [int(r[f"{flow.lower()}_cycles"]) for r in selected],
                          width=0.34, color=color, label=flow)
            ax.bar_label(bars, fontsize=8, padding=2)
        ax.set_xticks(range(3), [shape(r) for r in selected])
        ax.set_title(f"{macs:,} useful MACs")
        ax.set(xlabel="M/K/P", ylabel="Array service cycles", ylim=(0, ax.get_ylim()[1] * 1.18))
        ax.legend(frameon=False)
    save(fig, out / "05_equal_mac_cycles.svg", "Equal-MAC shapes, different schedules")


def memory_plot(out, memory, records, name):
    fig, axes = plt.subplots(2, 1, figsize=(13.1, 7.4), sharex=True)
    for ax, operand in zip(axes, "AB"):
        for slip, (flow, color) in zip((-0.19, 0.19), COLORS.items()):
            selected = [r for r in records if
                        (r["memory"], r["operand"], r["dataflow"]) == (memory, operand, flow)]
            selected.sort(key=lambda r: ORDER.index(r["group"]))
            labels = [shape(r) for r in selected]
            vals = [float(r["amplification_over_math_unique"]) for r in selected]
            ax.bar(np.arange(len(selected)) + slip, vals, width=0.36, color=color, label=flow)
        ax.axhline(1, color="#263645", linestyle="--", linewidth=1, label="One reference per element")
        ax.set_ylabel(f"{operand}: references / unique")
        ax.legend(frameon=False, ncol=3, loc="upper left")
        ax.set_ylim(0, max(ax.get_ylim()[1] * 1.25, 1.5))
    axes[-1].set_xticks(range(len(labels)), labels, rotation=30, ha="right")
    axes[-1].set_xlabel("Logical M/K/P")
    save(fig, out / name, f"{memory} A/B access amplification from valid trace entries")


def ratios(out, rows):
    os = [r for r in rows if r["dataflow"] == "OS"]
    ws = {shape(r): r for r in rows if r["dataflow"] == "WS"}
    values = [int(r["array_service_window_cycles"]) / int(ws[shape(r)]["array_service_window_cycles"])
              for r in os]
    fig, ax = plt.subplots(figsize=(13.1, 5.3))
    ax.bar(range(len(os)), values, color=[COLORS["WS"] if value > 1 else COLORS["OS"] for value in values])
    ax.axhline(1, color="#263645", linestyle="--", linewidth=1)
    ax.set_xticks(range(len(os)), [shape(r) for r in os], rotation=30, ha="right")
    ax.set(xlabel="Logical M/K/P", ylabel="OS window / WS window", ylim=(0, max(values) * 1.17))
    save(fig, out / "08_native_scheduling_ratio.svg", "Native scheduling performance ratio")


def irregular(out, rows):
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.5), sharey=True)
    for ax, metric, title in zip(axes, ("mapping_efficiency_pct_native", "effective_array_utilization_pct"),
                                 ("Native mapping efficiency", "Effective array-window utilization")):
        for slip, (flow, color) in zip((-0.19, 0.19), COLORS.items()):
            selected = [r for r in rows if r["group"] == "irregular" and r["dataflow"] == flow]
            bars = ax.bar(np.arange(3) + slip, [float(r[metric]) for r in selected], width=0.36,
                          color=color, label=flow)
            ax.bar_label(bars, fmt="%.1f", fontsize=8, padding=2)
        ax.set_xticks(range(3), [shape(r) for r in selected])
        ax.set(xlabel="Logical M/K/P", ylabel="Percent", ylim=(0, 100), title=title)
        ax.legend(frameon=False)
    save(fig, out / "09_irregular_mapping_vs_utilization.svg", "Irregular shapes: space versus time")


def main(root):
    rows = load(root / "comparison.csv")
    mem = load(root / "memory_access_summary.csv")
    pair = load(root / "equal_mac_comparison.csv")
    out = root / "figures"
    out.mkdir(exist_ok=True)
    for index, dim in enumerate("MKP", 1):
        fig, ax = plt.subplots(figsize=(7.7, 4.7))
        sweep_axis(ax, rows, dim, "array_service_window_cycles", "Array service cycles (inclusive)")
        save(fig, out / f"0{index}_{dim.lower()}_cycles.svg", f"{dim} sweep: native array service window")
    fig, axes = plt.subplots(1, 3, figsize=(11.8, 4.4), sharey=True)
    for ax, dim in zip(axes, "MKP"):
        sweep_axis(ax, rows, dim, "effective_array_utilization_pct", "Effective utilization (%)")
        ax.set_ylim(0, 100)
    save(fig, out / "04_array_utilization.svg", "Useful MACs per available PE-cycle")
    equal_mac(out, pair)
    memory_plot(out, "SRAM", mem, "06_sram_amplification.svg")
    memory_plot(out, "DRAM", mem, "07_dram_amplification.svg")
    ratios(out, rows)
    irregular(out, rows)
    print(f"Generated nine figures in {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
