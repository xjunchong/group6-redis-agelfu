#!/usr/bin/env python3
"""Stage 4 analysis: summary tables (mean ± SD over 5 runs), paired
statistical tests, and 300-DPI IEEE-style figures.

Usage: python scripts/plot_figures.py [results/stage4] [figures]
Needs numpy, scipy, pandas, matplotlib (run on the Windows side)."""
import glob, os, re, sys
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy import stats

sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
RES = sys.argv[1] if len(sys.argv) > 1 else "results/stage4"
FIG = sys.argv[2] if len(sys.argv) > 2 else "figures"
os.makedirs(FIG, exist_ok=True)
TAB = os.path.join(RES, "tables"); os.makedirs(TAB, exist_ok=True)

# Fixed colour per method (validated colourblind-safe palette), plus a marker
# and hatch per method so the figures also read in greyscale print.
STYLE = {
    "lru5":         ("LRU k=5 (default)",      "#257de0", "o", ""),
    "lfu":          ("LFU (default)",          "#f47230", "s", "//"),
    "random":       ("Random (default)",       "#00b894", "^", ".."),
    "lru16":        ("LRU k=16 (tuned)",       "#f2a600", "D", "\\\\"),
    "agelfu":       ("AgeLFU full (proposed)", "#6a4ce2", "*", "xx"),
    "agelfu_age":   ("AgeLFU age-only",        "#ee7fac", "v", "--"),
    "agelfu_burst": ("AgeLFU burst-only",      "#008a17", "P", "++"),
}
ORDER = list(STYLE)
WL_LABEL = {"zipf0.8": "Zipf α=0.8", "zipf1.0": "Zipf α=1.0", "phase": "Phase shift",
            "burst": "Burst-injected", "twitter": "Twitter cl.50"}
WL_ORDER = list(WL_LABEL)

plt.rcParams.update({"font.family": "serif", "font.size": 8, "axes.titlesize": 8, "axes.labelsize": 8,
                     "legend.fontsize": 7, "xtick.labelsize": 7, "ytick.labelsize": 7,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
                     "grid.color": "#dddddd", "grid.linewidth": 0.5, "axes.axisbelow": True,
                     "savefig.dpi": 300, "savefig.bbox": "tight"})
ONE_COL, TWO_COL = 3.5, 7.16   # IEEE column widths in inches

# Figs. 2 and 5 use a plain spreadsheet-style look: solid bars, thin black
# outlines, sans-serif text, boxed legend, horizontal grid lines only.
PLAIN_COL = {"lru5": "#4472c4", "lfu": "#ed7d31", "random": "#a5a5a5", "lru16": "#ffc000",
             "agelfu": "#5b9bd5", "agelfu_age": "#70ad47", "agelfu_burst": "#264478"}
PLAIN_RC = {"font.family": "sans-serif", "font.sans-serif": ["Arial", "DejaVu Sans"],
            "axes.spines.top": True, "axes.spines.right": True, "axes.grid.axis": "y",
            "grid.color": "#d0d0d0", "legend.fancybox": False, "legend.edgecolor": "black"}
BASE_RC = {k: plt.rcParams[k] for k in PLAIN_RC}   # restored after each plain figure


def ms(series):
    return series.mean(), series.std(ddof=1)


def fmt(m, s, d=2):
    return f"{m:.{d}f} ± {s:.{d}f}"


main = pd.read_csv(os.path.join(RES, "main.csv"))
sweep = pd.read_csv(os.path.join(RES, "cachesweep.csv"))
window = pd.read_csv(os.path.join(RES, "window.csv"))
conc = pd.read_csv(os.path.join(RES, "concurrency.csv"))

# ------------------------------------------------------------------ integrity
integrity = {name: int(df["corrupt_values"].sum()) for name, df in
             [("main", main), ("cachesweep", sweep), ("window", window), ("concurrency", conc)]}
set_err = int(main["set_errors"].sum() + sweep["set_errors"].sum() + window["set_errors"].sum())
runs = {name: len(df) for name, df in [("main", main), ("cachesweep", sweep), ("window", window), ("concurrency", conc)]}

# ------------------------------------------------------------------ Table: main matrix
rows = []
for w in WL_ORDER:
    for m in ORDER:
        d = main[(main.workload == w) & (main.method == m)]
        if d.empty:
            continue
        r = {"workload": w, "method": m, "runs": len(d)}
        for col in ["hit_ratio", "miss_ratio", "post_shift_hit_ratio", "throughput_ops", "server_cpu_pct",
                    "used_memory_mb", "evicted_keys", "agelfu_skipped_promotions", "agelfu_age_penalties",
                    "batch_rtt_p95_ms", "batch_rtt_p99_ms"]:
            v = pd.to_numeric(d[col], errors="coerce")
            r[col + "_mean"], r[col + "_sd"] = ms(v)
        rows.append(r)
summary = pd.DataFrame(rows)
summary.to_csv(os.path.join(TAB, "main_summary.csv"), index=False)

hit_tbl = summary.pivot(index="method", columns="workload", values="hit_ratio_mean").loc[ORDER, WL_ORDER]
hit_sd = summary.pivot(index="method", columns="workload", values="hit_ratio_sd").loc[ORDER, WL_ORDER]

# ------------------------------------------------------------------ paired tests
def paired(df, w, a, b, col="hit_ratio"):
    x = df[(df.workload == w) & (df.method == a)].sort_values("seed")[col].to_numpy()
    y = df[(df.workload == w) & (df.method == b)].sort_values("seed")[col].to_numpy()
    d = x - y
    n = len(d)
    t = stats.ttest_rel(x, y)
    ci = stats.t.interval(0.95, n - 1, loc=d.mean(), scale=d.std(ddof=1) / np.sqrt(n)) if d.std(ddof=1) > 0 else (d.mean(), d.mean())
    try:
        wil = stats.wilcoxon(x, y, method="exact").pvalue
    except ValueError:
        wil = float("nan")
    return {"workload": w, "proposed": a, "baseline": b, "n": n, "mean_diff_pp": d.mean(),
            "ci95_low": ci[0], "ci95_high": ci[1], "t_stat": t.statistic, "p_ttest": t.pvalue,
            "p_wilcoxon_exact": wil, "agelfu_better_in_runs": int((d > 0).sum())}

tests = pd.DataFrame([paired(main, w, "agelfu", b) for w in WL_ORDER for b in ["lfu", "lru5", "lru16"]])
# Holm correction across the 15 comparisons (family-wise error control)
order_idx = np.argsort(tests.p_ttest.to_numpy())
holm = np.empty(len(tests)); running = 0
for rank, i in enumerate(order_idx):
    running = max(running, min(1, (len(tests) - rank) * tests.p_ttest.iloc[i]))
    holm[i] = running
tests["p_ttest_holm"] = holm
tests["significant_holm_0.05"] = tests.p_ttest_holm < 0.05
tests.to_csv(os.path.join(TAB, "paired_tests.csv"), index=False)

# ------------------------------------------------------------------ cache sweep (+10% from main)
sw = pd.concat([sweep, main[main.workload.isin(["phase", "twitter"]) & main.method.isin(["lru5", "lru16", "lfu", "agelfu"])]])
sw_sum = sw.groupby(["workload", "method", "cache_ratio"]).agg(
    miss_mean=("miss_ratio", "mean"), miss_sd=("miss_ratio", "std"),
    missall_mean=("miss_ratio_incl_warmup", "mean"), missall_sd=("miss_ratio_incl_warmup", "std"),
    runs=("seed", "count")).reset_index()
sw_sum.to_csv(os.path.join(TAB, "cache_sweep_summary.csv"), index=False)

# ------------------------------------------------------------------ window sensitivity (+0 and 5% from main)
win = pd.concat([window,
                 main[(main.method == "agelfu_age") & main.workload.isin(["burst", "phase", "zipf1.0"])].assign(burst_window=0),
                 main[(main.method == "agelfu") & main.workload.isin(["burst", "phase", "zipf1.0"])]])
win["burst_window"] = pd.to_numeric(win["burst_window"])
win_sum = win.groupby(["workload", "burst_window"]).agg(
    hit_mean=("hit_ratio", "mean"), hit_sd=("hit_ratio", "std"),
    skipped_mean=("agelfu_skipped_promotions", "mean"), runs=("seed", "count")).reset_index()
win_sum.to_csv(os.path.join(TAB, "window_sensitivity.csv"), index=False)

# ------------------------------------------------------------------ concurrency
c_sum = conc.groupby(["method", "clients"]).agg(
    thr_mean=("throughput_ops", "mean"), thr_sd=("throughput_ops", "std"),
    p50_mean=("lat_p50_ms", "mean"), p95_mean=("lat_p95_ms", "mean"), p95_sd=("lat_p95_ms", "std"),
    p99_mean=("lat_p99_ms", "mean"), p99_sd=("lat_p99_ms", "std"), mean_lat=("lat_mean_ms", "mean"),
    cpu_mean=("server_cpu_pct", "mean"), cpu_sd=("server_cpu_pct", "std"),
    hit_mean=("hit_ratio", "mean"), hit_sd=("hit_ratio", "std"), runs=("seed", "count")).reset_index()
c_sum.to_csv(os.path.join(TAB, "concurrency_summary.csv"), index=False)

# ------------------------------------------------------------------ simulator (same 1M-request prefix)
sim_rows = []
pat = re.compile(r"\S+ (\S+) cache size\s+(\d+),\s+(\d+) req, miss ratio ([\d.]+)")
for f in glob.glob(os.path.join(RES, "sim_logs", "*.log")):
    m = pat.search(open(f).read())
    ratio = float(re.search(r"r([\d.]+)_", os.path.basename(f)).group(1))
    if m:
        sim_rows.append({"algo": m.group(1), "cache_ratio": ratio, "cache_size": int(m.group(2)),
                         "miss_ratio": float(m.group(4)) * 100})
sim = pd.DataFrame(sim_rows).sort_values(["algo", "cache_ratio"])
sim.to_csv(os.path.join(TAB, "simulator_prefix.csv"), index=False)


# ================================================================== FIGURES
def save(fig, name):
    fig.savefig(os.path.join(FIG, name + ".png"))
    fig.savefig(os.path.join(FIG, name + ".pdf"))
    plt.close(fig)


# Fig. 1 — hit ratio per workload, all 7 methods, ±SD error bars
plt.rcParams.update(PLAIN_RC)
fig, ax = plt.subplots(figsize=(TWO_COL, 2.4))
xw = np.arange(len(WL_ORDER)); bw = 0.11
for i, m in enumerate(ORDER):
    ax.bar(xw + (i - 3) * bw, hit_tbl.loc[m], bw, yerr=hit_sd.loc[m], color=PLAIN_COL[m],
           edgecolor="black", linewidth=0.3, error_kw={"elinewidth": 0.6, "capsize": 1.5}, label=STYLE[m][0])
ax.set_xticks(xw, [WL_LABEL[w] for w in WL_ORDER])
ax.set_xlabel("Workload"); ax.set_ylabel("Hit ratio (%)")
ax.set_ylim(0, 90)  # bars start at zero
ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.2))
save(fig, "fig2_hit_ratio_by_workload")
plt.rcParams.update(BASE_RC)

# Fig. 2 — cache size vs miss ratio (phase shift, Twitter)
fig, axes = plt.subplots(1, 2, figsize=(TWO_COL, 2.2))
for ax, w in zip(axes, ["phase", "twitter"]):
    for m in ["lru5", "lru16", "lfu", "agelfu"]:
        d = sw_sum[(sw_sum.workload == w) & (sw_sum.method == m)].sort_values("cache_ratio")
        lab, col, mk, _ = STYLE[m]
        ax.errorbar(d.cache_ratio * 100, d.miss_mean, yerr=d.miss_sd, color=col, marker=mk, markersize=4,
                    linewidth=1.2, capsize=2, label=lab)
    ax.set_xscale("log"); ax.set_xticks([1, 5, 10, 20], ["1", "5", "10", "20"])
    ax.set_xlabel("Cache size (% of working set)"); ax.set_ylabel("Miss ratio (%)"); ax.set_title(WL_LABEL[w])
axes[0].legend(frameon=False)
save(fig, "fig3_cache_size_vs_miss_ratio")

# Fig. 3 — concurrency: throughput and p95 latency (two separate panels, one axis each)
fig, axes = plt.subplots(1, 2, figsize=(TWO_COL, 2.2))
for m in ["lru5", "lru16", "lfu", "agelfu"]:
    d = c_sum[c_sum.method == m].sort_values("clients")
    lab, col, mk, _ = STYLE[m]
    axes[0].errorbar(d.clients, d.thr_mean / 1000, yerr=d.thr_sd / 1000, color=col, marker=mk, markersize=4,
                     linewidth=1.2, capsize=2, label=lab)
    axes[1].errorbar(d.clients, d.p95_mean, yerr=d.p95_sd, color=col, marker=mk, markersize=4,
                     linewidth=1.2, capsize=2, label=lab)
for ax in axes:
    ax.set_xscale("log", base=2); ax.set_xticks([1, 8, 16, 32], ["1", "8", "16", "32"]); ax.set_xlabel("Concurrent clients")
axes[0].set_ylabel("Throughput (k ops/s)"); axes[1].set_ylabel("p95 latency (ms)")
axes[0].legend(frameon=False)
save(fig, "fig4_concurrency")

# Fig. 4 — (a) ablation, (b) burst-window sensitivity
plt.rcParams.update(PLAIN_RC)
fig, axes = plt.subplots(1, 2, figsize=(TWO_COL, 2.3), gridspec_kw={"width_ratios": [1.6, 1]})
abl = ["lfu", "agelfu", "agelfu_age", "agelfu_burst"]; bw = 0.2
for i, m in enumerate(abl):
    axes[0].bar(xw + (i - 1.5) * bw, hit_tbl.loc[m], bw, yerr=hit_sd.loc[m], color=PLAIN_COL[m],
                edgecolor="black", linewidth=0.3, error_kw={"elinewidth": 0.6, "capsize": 1.5}, label=STYLE[m][0])
axes[0].set_xticks(xw, ["Zipf\nα=0.8", "Zipf\nα=1.0", "Phase\nshift", "Burst-\ninjected", "Twitter\ncl.50"])
axes[0].set_ylabel("Hit ratio (%)"); axes[0].set_title("(a) Ablation")
axes[0].set_ylim(0, 90)  # bars start at zero
axes[0].legend(ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.2))
wins = sorted(win_sum.burst_window.unique())
for w, col, mk in [("burst", "#4472c4", "o"), ("phase", "#ed7d31", "s"), ("zipf1.0", "#70ad47", "^")]:
    d = win_sum[win_sum.workload == w].sort_values("burst_window")
    axes[1].errorbar(range(len(d)), d.hit_mean, yerr=d.hit_sd, color=col, marker=mk, markersize=4,
                     linewidth=1.2, capsize=2, label=WL_LABEL[w])
axes[1].set_xticks(range(len(wins)), [("0 (off)" if v == 0 else ("500\n(5%, D-FR)" if v == 500 else str(int(v)))) for v in wins])
axes[1].set_xlabel("agelfu-burst-window (lookups)"); axes[1].set_ylabel("Hit ratio (%)")
axes[1].set_title("(b) Burst-window sensitivity"); axes[1].legend(loc="center right")
save(fig, "fig5_ablation_window")
plt.rcParams.update(BASE_RC)

# Fig. 5 — simulator vs real Redis on the same Twitter prefix (miss ratio incl. warm-up, like the simulator)
fig, ax = plt.subplots(figsize=(ONE_COL, 2.4))
sim_map = [("LRU", "Sim: exact LRU", "#257de0"), ("RandomLRU-5", "Sim: Random-LRU k=5", "#f2a600"),
           ("RandomLRU-16", "Sim: Random-LRU k=16", "#00b894"), ("LFU", "Sim: exact LFU", "#f47230")]
for algo, lab, col in sim_map:
    d = sim[sim.algo == algo].sort_values("cache_ratio")
    ax.plot(d.cache_ratio * 100, d.miss_ratio, color=col, linestyle="--", marker="x", markersize=4, linewidth=1, label=lab)
for m in ["lru5", "lru16", "lfu", "agelfu"]:
    d = sw_sum[(sw_sum.workload == "twitter") & (sw_sum.method == m)].sort_values("cache_ratio")
    lab, col, mk, _ = STYLE[m]
    ax.errorbar(d.cache_ratio * 100, d.missall_mean, yerr=d.missall_sd, color=col, marker=mk, markersize=4,
                linewidth=1.2, capsize=2, label="Redis: " + lab)
ax.set_xscale("log"); ax.set_xticks([1, 5, 10, 20], ["1", "5", "10", "20"])
ax.set_xlabel("Cache size (% of unique keys)"); ax.set_ylabel("Miss ratio (%)")
ax.legend(frameon=False, fontsize=6, ncol=2, loc="upper center", bbox_to_anchor=(0.5, 1.42))
save(fig, "fig6_simulator_vs_redis")

# ------------------------------------------------------------------ console report
pd.set_option("display.width", 200, "display.max_columns", 30)
print("RUNS:", runs, "| corrupted values:", integrity, "| SET errors:", set_err)
print("\nHIT RATIO % (mean ± SD, 5 runs, cache = 10% of working set)")
print(pd.DataFrame({w: [fmt(hit_tbl.loc[m, w], hit_sd.loc[m, w]) for m in ORDER] for w in WL_ORDER}, index=ORDER).to_string())
ps = summary[summary.workload == "phase"].set_index("method")
print("\nPHASE SHIFT, hit ratio after the shift:", {m: fmt(ps.loc[m, "post_shift_hit_ratio_mean"], ps.loc[m, "post_shift_hit_ratio_sd"]) for m in ORDER})
print("\nTHROUGHPUT (pipelined, k ops/s) and server CPU %:")
for w in WL_ORDER:
    s = summary[summary.workload == w].set_index("method")
    print(f"  {w:8s}", {m: f"{s.loc[m,'throughput_ops_mean']/1000:.1f}k / {s.loc[m,'server_cpu_pct_mean']:.0f}%" for m in ORDER})
print("\nAGELFU COUNTERS (mean): ")
for w in WL_ORDER:
    s = summary[summary.workload == w].set_index("method")
    print(f"  {w:8s}", {m: (int(s.loc[m, 'agelfu_skipped_promotions_mean']), int(s.loc[m, 'agelfu_age_penalties_mean']), int(s.loc[m, 'evicted_keys_mean'])) for m in ["lfu", "agelfu", "agelfu_age", "agelfu_burst"]})
print("\nPAIRED TESTS (agelfu − baseline, hit-ratio percentage points):")
print(tests[["workload", "baseline", "mean_diff_pp", "ci95_low", "ci95_high", "p_ttest", "p_ttest_holm", "p_wilcoxon_exact", "agelfu_better_in_runs"]].round(4).to_string(index=False))
print("\nWINDOW SENSITIVITY:"); print(win_sum.round(3).to_string(index=False))
print("\nCACHE SWEEP (miss % mean ± SD):")
print(sw_sum.assign(v=lambda d: d.miss_mean.round(2).astype(str) + " ± " + d.miss_sd.round(2).astype(str))
      .pivot(index=["workload", "method"], columns="cache_ratio", values="v").to_string())
print("\nCONCURRENCY:"); print(c_sum[["method", "clients", "thr_mean", "thr_sd", "p95_mean", "p99_mean", "cpu_mean", "hit_mean"]].round(3).to_string(index=False))
print("\nSIMULATOR vs REDIS (Twitter prefix, miss % incl. warm-up):")
print(sim.pivot(index="algo", columns="cache_ratio", values="miss_ratio").round(2).to_string())
print(sw_sum[sw_sum.workload == "twitter"].pivot(index="method", columns="cache_ratio", values="missall_mean").round(2).to_string())
