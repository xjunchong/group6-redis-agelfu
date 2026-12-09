"""Fig. 1 of the report: (a) research methodology pipeline and
(b) where allkeys-agelfu hooks into Redis 7.2.17.

Usage: python scripts/draw_methodology_flowchart.py [figures]
Writes fig1_methodology_architecture.png (300 DPI) and .pdf.
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "figures")
plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"],
                     "font.size": 7})

INK = "#1f1f1f"
FILL = {"step": "#eef3fb", "ours": "#ebe6fb", "redis": "#f4f4f4", "decide": "#fff4d6", "out": "#e8f6ee"}
EDGE = {"step": "#257de0", "ours": "#6a4ce2", "redis": "#7a7a7a", "decide": "#c98a00", "out": "#008a17"}


def box(ax, x, y, w, h, text, kind="step", bold=False):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.012,rounding_size=0.02",
                                fc=FILL[kind], ec=EDGE[kind], lw=0.9))
    ax.text(x, y, text, ha="center", va="center", color=INK, fontsize=6.6,
            fontweight="bold" if bold else "normal", linespacing=1.25)


def arrow(ax, p, q, label=None, lpos=0.5, dx=0.0, dy=0.0):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle="-|>", mutation_scale=7, lw=0.8, color=INK,
                                 shrinkA=0, shrinkB=0))
    if label:
        ax.text(p[0] + (q[0] - p[0]) * lpos + dx, p[1] + (q[1] - p[1]) * lpos + dy, label,
                fontsize=6, color=INK, ha="center", va="center",
                bbox=dict(fc="white", ec="none", pad=0.4))


fig, (a, b) = plt.subplots(1, 2, figsize=(7.16, 4.05), gridspec_kw={"width_ratios": [1, 1.18]})
for ax in (a, b):
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")

# ---------------- (a) methodology pipeline ----------------
a.set_title("(a) Research methodology", fontsize=8, pad=4)
steps = [
    ("Literature review: 20 peer-reviewed papers\n+ Redis docs and Discussion #12340", "step"),
    ("Baseline reproduction (Stage 2): libCacheSim,\nTwitter cluster10/26/50, 33 published values", "step"),
    ("Design + implement allkeys-agelfu\nas a patch to Redis 7.2.17 (C)", "ours"),
    ("Correctness: stock test suites, 8 new Tcl\ntests, static assert sizeof(robj) = 16", "step"),
    ("Benchmark harness: 5 workloads x 7 methods\nx 5 seeds, look-aside, value integrity check", "step"),
    ("Sweeps: cache 1-20%, clients 1-32,\nburst window 0-4096; simulator replay", "step"),
    ("Analysis: mean +/- SD, paired t-test (Holm),\nWilcoxon; 300-DPI figures; public repo", "out"),
]
ys = [0.9 - i * 0.135 for i in range(len(steps))]
for (t, k), y in zip(steps, ys):
    box(a, 0.5, y, 0.86, 0.082, t, k)
for y0, y1 in zip(ys, ys[1:]):
    arrow(a, (0.5, y0 - 0.053), (0.5, y1 + 0.053))

# ---------------- (b) allkeys-agelfu inside Redis ----------------
b.set_title("(b) allkeys-agelfu inside Redis (single thread)", fontsize=8, pad=4)
# read path (left column)
box(b, 0.25, 0.905, 0.42, 0.085, "GET key  ->  lookupKey()\nagelfu_req_id += 1", "redis")
box(b, 0.25, 0.765, 0.42, 0.095, "Decay logc by elapsed time\n(ldt counted in seconds)", "ours")
box(b, 0.25, 0.605, 0.42, 0.12, "Burst table, 1024 slots\nslot = hash & 1023:\nsame key seen within window?", "decide")
box(b, 0.135, 0.425, 0.19, 0.095, "yes: skip\nLFULogIncr", "ours")
box(b, 0.37, 0.425, 0.2, 0.095, "no: LFULogIncr,\nrecord req_id", "ours")
box(b, 0.25, 0.275, 0.42, 0.08, "Always refresh ldt = now (s)", "ours")
arrow(b, (0.25, 0.862), (0.25, 0.813))
arrow(b, (0.25, 0.717), (0.25, 0.665))
arrow(b, (0.17, 0.545), (0.135, 0.473))
arrow(b, (0.33, 0.545), (0.37, 0.473))
arrow(b, (0.135, 0.377), (0.2, 0.315))
arrow(b, (0.37, 0.377), (0.3, 0.315))

# write / eviction path (right column)
box(b, 0.75, 0.905, 0.42, 0.085, "SET on miss: used_memory > maxmemory\n-> performEvictions()", "redis")
box(b, 0.75, 0.765, 0.42, 0.095, "evictionPoolPopulate(): sample\nk = maxmemory-samples keys", "redis")
box(b, 0.75, 0.605, 0.42, 0.12, "score = 255 - logc\nidle age >= T ?  score += 256\nT = f x keys / (miss x ops/s), >= 2 s", "decide")
box(b, 0.75, 0.425, 0.42, 0.095, "Insert into 16-entry pool,\nordered by score", "redis")
box(b, 0.75, 0.275, 0.42, 0.08, "Evict highest score; repeat", "redis")
arrow(b, (0.75, 0.862), (0.75, 0.813))
arrow(b, (0.75, 0.717), (0.75, 0.665))
arrow(b, (0.75, 0.545), (0.75, 0.473))
arrow(b, (0.75, 0.377), (0.75, 0.315))
# shared per-key metadata
box(b, 0.5, 0.095, 0.94, 0.115,
    "Per-key metadata unchanged: 24-bit robj.lru = 16-bit ldt + 8-bit logc (sizeof(robj) = 16)\n"
    "Global only: 16 KB burst table + 2 config knobs + 2 INFO counters", "out")
arrow(b, (0.25, 0.235), (0.35, 0.153))
arrow(b, (0.75, 0.235), (0.65, 0.153))

# legend for box kinds
handles = [plt.Rectangle((0, 0), 1, 1, fc=FILL[k], ec=EDGE[k], lw=0.9) for k in ("step", "redis", "ours", "decide", "out")]
fig.legend(handles, ["Method step", "Stock Redis code path", "New in this work", "Decision", "Output / invariant"],
           loc="lower center", ncol=5, frameon=False, fontsize=6.6, bbox_to_anchor=(0.5, -0.005))
fig.subplots_adjust(left=0.01, right=0.99, top=0.95, bottom=0.07, wspace=0.04)
os.makedirs(OUT, exist_ok=True)
for ext in ("png", "pdf"):
    fig.savefig(os.path.join(OUT, "fig1_methodology_architecture." + ext), dpi=300)
print("wrote fig1_methodology_architecture.{png,pdf}")
