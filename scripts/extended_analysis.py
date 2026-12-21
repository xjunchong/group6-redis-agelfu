#!/usr/bin/env python3
"""Extended Stage 4 analysis for the revised report (Tables VI-VII, Fig. 7).

Reads only the stored CSVs in results/stage4 (no new runs) and writes:
  results/stage4/tables/system_metrics.csv   per workload x policy cost metrics
  results/stage4/tables/effect_sizes.csv     paired differences, 95% CI, Cohen's d_z,
                                             relative miss-ratio reduction
  figures/fig7_miss_ratio_reduction.png/.pdf relative miss-ratio reduction with 95% CI

Usage: python scripts/extended_analysis.py [results/stage4] [figures]
"""
import os, sys
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy import stats

sys.stdout.reconfigure(encoding="utf-8")
RES = sys.argv[1] if len(sys.argv) > 1 else "results/stage4"
FIG = sys.argv[2] if len(sys.argv) > 2 else "figures"
TAB = os.path.join(RES, "tables")
os.makedirs(TAB, exist_ok=True); os.makedirs(FIG, exist_ok=True)

WL = ["zipf0.8", "zipf1.0", "phase", "burst", "twitter"]
WL_LABEL = {"zipf0.8": "Zipf 0.8", "zipf1.0": "Zipf 1.0", "phase": "Phase shift",
            "burst": "Burst", "twitter": "Twitter"}
POL = ["lru5", "lru16", "lfu", "random", "agelfu"]
POL_LABEL = {"lru5": "LRU-5", "lru16": "LRU-16", "lfu": "LFU", "random": "Random", "agelfu": "AgeLFU"}

main = pd.read_csv(os.path.join(RES, "main.csv"))
assert len(main) == 175 and main.corrupt_values.sum() == 0

# ------------------------------------------------------------ system metrics
rows = []
for w in WL:
    for p in POL:
        d = main[(main.workload == w) & (main.method == p)]
        rows.append({
            "workload": w, "method": p, "runs": len(d),
            "hit_mean": d.hit_ratio.mean(),
            "miss_mean": d.miss_ratio.mean(),
            "post_shift_hit_mean": d.post_shift_hit_ratio.mean() if w == "phase" else np.nan,
            "thr_kops_mean": d.throughput_ops.mean() / 1000, "thr_kops_sd": d.throughput_ops.std(ddof=1) / 1000,
            "rtt_mean_ms": d.batch_rtt_mean_ms.mean(), "rtt_p95_ms": d.batch_rtt_p95_ms.mean(),
            "rtt_p99_ms": d.batch_rtt_p99_ms.mean(),
            "cpu_pct": d.server_cpu_pct.mean(), "mem_mb": d.used_memory_mb.mean(),
            "evicted_k": d.evicted_keys.mean() / 1000,
            "backend_fetches_k": d.server_keyspace_misses.mean() / 1000,
        })
sysm = pd.DataFrame(rows)
sysm.to_csv(os.path.join(TAB, "system_metrics.csv"), index=False)

# ------------------------------------------------------------ paired effect sizes
eff = []
for w in WL:
    a = main[(main.workload == w) & (main.method == "agelfu")].set_index("seed").sort_index()
    for b in ["lfu", "lru5", "lru16", "random"]:
        o = main[(main.workload == w) & (main.method == b)].set_index("seed").sort_index()
        assert list(a.index) == list(o.index)
        diff = a.hit_ratio - o.hit_ratio                 # percentage points
        n = len(diff); m = diff.mean(); s = diff.std(ddof=1)
        half = stats.t.ppf(0.975, n - 1) * s / np.sqrt(n)
        rmr = 100 * (o.miss_ratio.mean() - a.miss_ratio.mean()) / o.miss_ratio.mean()
        # fewer misses means fewer fetches from the backing store
        fetch_saved = (o.server_keyspace_misses.mean() - a.server_keyspace_misses.mean()) / 1000
        eff.append({"workload": w, "baseline": b, "n": n, "diff_pp": m, "sd_pp": s,
                    "ci_low": m - half, "ci_high": m + half, "cohen_dz": m / s,
                    "rel_miss_reduction_pct": rmr, "backend_fetches_saved_k": fetch_saved,
                    "agelfu_wins": int((diff > 0).sum())})
eff = pd.DataFrame(eff)
eff.to_csv(os.path.join(TAB, "effect_sizes.csv"), index=False)

# ------------------------------------------------------------ cost summary across all workloads
agg = main[main.method.isin(POL)].groupby("method").agg(
    thr=("throughput_ops", "mean"), cpu=("server_cpu_pct", "mean"),
    p99=("batch_rtt_p99_ms", "mean"), mem=("used_memory_mb", "mean"))

# ------------------------------------------------------------ Fig. 7
plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Arial", "DejaVu Sans"],
                     "font.size": 8, "axes.labelsize": 8, "legend.fontsize": 7,
                     "xtick.labelsize": 7, "ytick.labelsize": 7, "axes.grid": True,
                     "axes.grid.axis": "y", "grid.color": "#d0d0d0", "grid.linewidth": 0.5,
                     "axes.axisbelow": True, "legend.fancybox": False, "legend.edgecolor": "black",
                     "savefig.dpi": 300, "savefig.bbox": "tight"})
COL = {"lfu": "#ed7d31", "lru5": "#4472c4", "lru16": "#ffc000", "random": "#a5a5a5"}
fig, ax = plt.subplots(figsize=(3.5, 2.3))
x = np.arange(len(WL)); wd = 0.2
for i, b in enumerate(["lru5", "lru16", "lfu", "random"]):
    d = eff[eff.baseline == b].set_index("workload").loc[WL]
    # 95% CI of the relative reduction, from the CI of the hit-ratio difference
    base_miss = np.array([main[(main.workload == w) & (main.method == b)].miss_ratio.mean() for w in WL])
    lo = 100 * d.ci_low.values / base_miss; hi = 100 * d.ci_high.values / base_miss
    yv = d.rel_miss_reduction_pct.values
    ax.bar(x + (i - 1.5) * wd, yv, wd, color=COL[b], edgecolor="black", linewidth=0.3,
           label="vs " + POL_LABEL[b], yerr=[yv - lo, hi - yv], capsize=1.5,
           error_kw={"elinewidth": 0.6, "capthick": 0.6})
ax.axhline(0, color="black", linewidth=0.6)
ax.set_xticks(x); ax.set_xticklabels([WL_LABEL[w].replace(" ", "\n", 1) for w in WL])
ax.set_ylabel("Miss-ratio reduction by AgeLFU (%)")
ax.set_xlabel("Workload")
ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.32), handlelength=1.2, columnspacing=0.8)
for ext in ("png", "pdf"):
    fig.savefig(os.path.join(FIG, f"fig7_miss_ratio_reduction.{ext}"))
plt.close(fig)

# ------------------------------------------------------------ printout
pd.set_option("display.width", 200); pd.set_option("display.max_columns", 30)
print("== system metrics (mean of 5 runs)")
print(sysm.round(3).to_string(index=False))
print("\n== AgeLFU paired effect sizes (hit ratio, percentage points)")
print(eff.round(3).to_string(index=False))
print("\n== cost across all five workloads (mean of 25 runs per policy)")
print(agg.round(3).to_string())

# pooled paired test of cost metrics, AgeLFU vs LFU over all 25 (workload, seed) pairs
a = main[main.method == "agelfu"].sort_values(["workload", "seed"])
b = main[main.method == "lfu"].sort_values(["workload", "seed"])
print("\n== pooled paired t-test, AgeLFU vs LFU, 25 pairs")
for col in ("server_cpu_pct", "throughput_ops", "batch_rtt_p99_ms"):
    d = a[col].values - b[col].values
    t = stats.ttest_rel(a[col].values, b[col].values)
    print(f"{col:18s} mean diff {d.mean():+.4f}  t = {t.statistic:+.3f}  p = {t.pvalue:.4f}  AgeLFU higher in {(d > 0).sum()}/25")
print("\nwrote", os.path.join(TAB, "system_metrics.csv"), os.path.join(TAB, "effect_sizes.csv"),
      os.path.join(FIG, "fig7_miss_ratio_reduction.png"))
