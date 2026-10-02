#!/usr/bin/env python3
"""Render measured figures, explicitly labeled schematics, and summary tables."""
from collections import defaultdict
import csv
import json
from pathlib import Path
import statistics

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm
from matplotlib.patches import Patch
import numpy as np

WIKI = Path(__file__).resolve().parents[1]
DATA, IMAGES = WIKI / "data", WIKI / "images"
plt.rcParams.update({"font.size": 10, "axes.spines.top": False,
                     "axes.spines.right": False, "figure.dpi": 130,
                     "savefig.dpi": 180, "svg.fonttype": "none"})
COLORS = ["#2563eb", "#dc2626", "#059669", "#9333ea", "#d97706"]


def save(fig, name):
    fig.savefig(IMAGES / (name + ".png"), bbox_inches="tight", facecolor="white")
    fig.savefig(IMAGES / (name + ".svg"), bbox_inches="tight", facecolor="white")
    plt.close(fig)


def line_range(ax, groups, xs, metric, color, label, factor=1):
    med = [g[metric] * factor for g in groups]
    low = [g[metric + "_low"] * factor for g in groups]
    high = [g[metric + "_high"] * factor for g in groups]
    ax.plot(xs, med, "o-", color=color, label=label, ms=4)
    ax.fill_between(xs, low, high, color=color, alpha=.13)


def main():
    IMAGES.mkdir(exist_ok=True)
    records = [json.loads(line) for line in (DATA / "trials.jsonl").read_text().splitlines()]
    plan = json.loads((DATA / "plan.json").read_text())
    assert len(records) == len(plan["order"]), "Collection is incomplete"
    assert [r["sequence"] for r in records] == list(range(len(records)))
    groups = defaultdict(list)
    for r, expected in zip(records, plan["order"]):
        assert all(r[k] == v for k, v in expected.items())
        assert r["returncode"] == 0 and r["rows"] % r["blocks"] == 0
        assert r["min_s"] <= r["avg_s"] <= r["max_s"]
        groups[(r["experiment"], r["rows"], r["columns"], r["blocks"], r["workers"])].append(r)
    summary = []
    metrics = ("avg_s", "effective_GBps", "whole_process_cpu_cores", "wall_s")
    for key, rr in sorted(groups.items()):
        assert len(rr) == plan["repeats"]
        out = dict(zip(("experiment", "rows", "columns", "blocks", "workers"), key))
        out.update(block_rows=out["rows"] // out["blocks"], repeats=len(rr))
        for metric in metrics:
            values = [r[metric] for r in rr]
            out[metric] = statistics.median(values)
            out[metric + "_low"], out[metric + "_high"] = min(values), max(values)
        summary.append(out)
    with (DATA / "summary.csv").open("w") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)

    gran = [r for r in summary if r["experiment"] == "granularity"]
    threads = sorted({r["workers"] for r in gran})
    fig, axes = plt.subplots(3, 1, figsize=(10, 10), sharex=True, layout="constrained")
    for p, color in zip(threads, COLORS):
        gg = sorted((r for r in gran if r["workers"] == p), key=lambda r: r["block_rows"])
        xs = [r["block_rows"] for r in gg]
        for ax, metric, factor in zip(axes, ("avg_s", "effective_GBps", "whole_process_cpu_cores"), (1000, 1, 1)):
            line_range(ax, gg, xs, metric, color, f"{p} workers", factor)
    axes[0].set(yscale="log", ylabel="Timed iteration (ms)",
                title="Task granularity: 4096 × 4096 doubles (128 MiB matrix)")
    axes[0].legend(ncol=5, fontsize=9)
    axes[1].set(ylabel="Effective bandwidth (GB/s)", title="Nominal bytes / mean iteration time — not measured DRAM traffic")
    axes[2].set(ylabel="CPU seconds / process wall second", xlabel="Rows per block (log₂ scale)",
                title="Whole-process CPU use: includes initialization and runtime startup/shutdown")
    axes[2].text(.01, .95, "HPX idle-rate is unavailable in this installation; this is NOT its replacement.",
                 transform=axes[2].transAxes, va="top", fontsize=9,
                 bbox=dict(facecolor="white", edgecolor="none", alpha=.85))
    for ax in axes:
        ax.set_xscale("log", base=2)
        ax.grid(alpha=.2, which="both")
    fig.suptitle("Measured medians; shading = full range of 3 independent process trials", fontsize=11)
    save(fig, "01-granularity")

    strong = [r for r in summary if r["experiment"] == "strong"]
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.2), layout="constrained")
    scaling = []
    for n, color in zip((256, 1024, 4096), COLORS):
        gg = sorted((r for r in strong if r["rows"] == n), key=lambda r: r["workers"])
        t1 = gg[0]["avg_s"]
        xs = [r["workers"] for r in gg]
        times = np.array([r["avg_s"] for r in gg])
        lows = np.array([r["avg_s_low"] for r in gg])
        highs = np.array([r["avg_s_high"] for r in gg])
        label = f"N={n} ({8*n*n/2**20:g} MiB)"
        axes[0].plot(xs, times/t1, "o-", color=color, label=label)
        axes[0].fill_between(xs, lows/t1, highs/t1, color=color, alpha=.13)
        axes[1].plot(xs, t1/times, "o-", color=color)
        axes[1].fill_between(xs, t1/highs, t1/lows, color=color, alpha=.13)
        axes[2].plot(xs, t1/times/np.array(xs), "o-", color=color)
        axes[2].fill_between(xs, t1/highs/np.array(xs), t1/lows/np.array(xs), color=color, alpha=.13)
        for r in gg:
            scaling.append(dict(rows=n, workers=r["workers"], median_ms=1000*r["avg_s"],
                                speedup=t1/r["avg_s"], efficiency=t1/r["avg_s"]/r["workers"]))
    p = np.arange(1, 11)
    axes[0].plot(p, 1/p, "k--", label="Ideal strong scaling")
    axes[1].plot(p, p, "k--")
    axes[2].axhline(1, color="k", ls="--")
    axes[0].set(ylabel="T(p) / T(1)", yscale="log", title="Normalized runtime")
    axes[1].set(ylabel="T(1) / T(p)", title="Speedup")
    axes[2].set(ylabel="Speedup / workers", title="Parallel efficiency")
    axes[0].legend(fontsize=8)
    for ax in axes:
        ax.set(xlabel="HPX workers", xticks=[1, 2, 4, 6, 8, 10])
        ax.grid(alpha=.2)
    fig.suptitle("Strong scaling — 128 blocks at every worker count; median one-worker reference")
    save(fig, "02-strong-scaling")

    weak = sorted((r for r in summary if r["experiment"] == "weak"), key=lambda r: r["workers"])
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), layout="constrained")
    t1 = weak[0]["avg_s"]
    xs = [r["workers"] for r in weak]
    ratios = np.array([r["avg_s"]/t1 for r in weak])
    low = np.array([r["avg_s_low"]/t1 for r in weak])
    high = np.array([r["avg_s_high"]/t1 for r in weak])
    axes[0].plot(xs, ratios, "o-", color=COLORS[0])
    axes[0].fill_between(xs, low, high, color=COLORS[0], alpha=.13)
    axes[1].plot(xs, 1/ratios, "o-", color=COLORS[1])
    axes[1].fill_between(xs, 1/high, 1/low, color=COLORS[1], alpha=.13)
    axes[0].set(ylabel="T(p, N(p)) / T(1, 2048)", title="Normalized runtime")
    axes[1].set(ylabel="T(1, 2048) / T(p, N(p))", title="Weak-scaling efficiency (not speedup / p)")
    for ax in axes:
        ax.axhline(1, color="k", ls="--", label="Ideal constant time")
        ax.set(xlabel="HPX workers", xticks=xs)
        ax.grid(alpha=.2)
    axes[0].legend(fontsize=9)
    fig.suptitle("Weak scaling — N ≈ 2048√p; 32 blocks/worker; work/worker differs from baseline by −2.4% to +3.4%")
    save(fig, "03-weak-scaling")

    fig, ax = plt.subplots(figsize=(12, 4.5), layout="constrained")
    sizes = [2**i for i in range(13)]
    grid = np.array([[next(r["avg_s"]*1000 for r in gran if r["workers"] == p and r["block_rows"] == b)
                     for b in sizes] for p in threads])
    im = ax.imshow(grid, aspect="auto", origin="lower", cmap="viridis_r",
                   norm=LogNorm(vmin=grid.min(), vmax=grid.max()))
    ax.set(xticks=range(13), xticklabels=sizes, yticks=range(len(threads)), yticklabels=threads,
           xlabel="Rows per block (log₂-spaced cells)", ylabel="HPX workers",
           title="Measured iteration time: the fastest region depends on task size AND worker count")
    for row in range(len(threads)):
        ax.plot(np.argmin(grid[row]), row, "*", ms=16, color="white", markeredgecolor="black")
    ax.plot([np.log2(4096/p) for p in threads], range(len(threads)), "r--", lw=2,
            label="blocks = workers (right: fewer blocks than workers)")
    ax.legend(loc="upper left", fontsize=8, framealpha=.95)
    fig.colorbar(im, ax=ax, label="Median iteration time (ms), logarithmic color scale")
    fig.supxlabel("★ Fastest tested block size per worker count; only 3 trials, not a universal optimum", fontsize=10)
    save(fig, "04-heatmap")

    fig, axes = plt.subplots(3, 1, figsize=(11, 7), sharex=True, layout="constrained")
    for ax, title in zip(axes, ("Tiny tasks: frequent runtime bookkeeping", "Enough substantial tasks: work spread across workers", "Too few tasks: idle capacity")):
        ax.set(title=title, yticks=range(4), yticklabels=[f"worker {i}" for i in range(4)], ylim=(-.6, 3.6))
        for worker in range(4):
            ax.barh(worker, 12, color="#e5e7eb", height=.65)
    for worker in range(4):
        for start in np.arange(0, 12, 1):
            axes[0].barh(worker, .35, left=start, height=.65, color="#f59e0b")
            axes[0].barh(worker, .45, left=start+.35, height=.65, color="#2563eb")
        for start in (0, 4, 8):
            axes[1].barh(worker, .2, left=start, height=.65, color="#f59e0b")
            axes[1].barh(worker, 3.7, left=start+.2, height=.65, color="#2563eb")
    for worker in (0, 1):
        axes[2].barh(worker, .2, height=.65, color="#f59e0b")
        axes[2].barh(worker, 11.5, left=.2, height=.65, color="#2563eb")
    axes[-1].set(xlabel="Illustrative time — no measured timestamps or durations", xticks=[])
    fig.legend(handles=[Patch(color="#2563eb", label="Application task (may still stall on memory)"),
                        Patch(color="#f59e0b", label="Runtime work"), Patch(color="#e5e7eb", label="No task executing")],
               loc="outside lower center", ncol=3, fontsize=9)
    fig.suptitle("SCHEMATIC, NOT A TRACE — possible explanations to test, not observed worker states")
    save(fig, "05-worker-schematic")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5), layout="constrained")
    n = np.logspace(1, 4, 200)
    axes[0].loglog(n, 2*n*n/(8*(n*n+2*n)), label="GEMV: 2N² / [8(N²+2N)]", color=COLORS[0])
    axes[0].loglog(n, 2*n**3/(24*n*n), label="GEMM: 2N³ / (24N²)", color=COLORS[1])
    axes[0].set(xlabel="Square matrix dimension N", ylabel="Nominal FLOP / compulsory byte",
                title="Analytical reuse potential — assumes ideal data reuse")
    axes[0].legend(fontsize=8)
    x = np.logspace(-2, 2, 200)
    axes[1].loglog(x, np.minimum(x, 1), color="#111827", lw=3)
    axes[1].axvline(1, color="#9ca3af", ls="--")
    axes[1].text(.025, .08, "Bandwidth ceiling", rotation=37, fontsize=10)
    axes[1].text(2, .65, "Compute ceiling", fontsize=10)
    axes[1].set(xlabel="Arithmetic intensity / machine balance", ylabel="Attainable FLOP/s / peak FLOP/s",
                title="Dimensionless roofline: min(relative intensity, 1)")
    for ax in axes:
        ax.grid(alpha=.2, which="both")
    fig.suptitle("ANALYTICAL CONTEXT — not a measured M1 Pro roofline or a GEMM benchmark")
    save(fig, "06-reuse-and-roofline")

    facts = dict(trial_count=len(records), configuration_count=len(summary),
                 measured_iteration_count=len(records)*(plan["iterations"]-1),
                 started_utc=plan["started_utc"], finished_utc=records[-1]["finished_utc"],
                 fastest_by_workers=[min((r for r in gran if r["workers"] == p), key=lambda r:r["avg_s"]) for p in threads],
                 strong=scaling,
                 weak=[dict(r, relative_time=r["avg_s"]/weak[0]["avg_s"],
                            efficiency=weak[0]["avg_s"]/r["avg_s"],
                            relative_work_per_worker=r["rows"]**2/(r["workers"]*2048**2)) for r in weak])
    (DATA / "findings.json").write_text(json.dumps(facts, indent=2) + "\n")
    print(json.dumps({k:v for k,v in facts.items() if k not in ("fastest_by_workers", "weak", "strong")}, indent=2))


if __name__ == "__main__":
    main()
