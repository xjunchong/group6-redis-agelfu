"""Fig. 1 of the report: (a) our research steps and (b) how allkeys-agelfu
works inside Redis 7.2.17. Drawn as a plain black-and-white flowchart.

Usage: python scripts/draw_methodology_flowchart.py [figures]
Writes fig1_methodology_architecture.png (300 DPI) and .pdf.
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon, Rectangle

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "figures")
plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Arial", "DejaVu Sans"]})

FS = 6.4          # text size in the shapes
LW = 0.7          # line width
SHADE = "#d9d9d9"  # boxes for code we added


def rect(ax, x, y, w, h, text, shaded=False):
    ax.add_patch(Rectangle((x - w / 2, y - h / 2), w, h, fc=SHADE if shaded else "white", ec="black", lw=LW))
    ax.text(x, y, text, ha="center", va="center", fontsize=FS, linespacing=1.2)


def oval(ax, x, y, w, h, text):
    ax.add_patch(FancyBboxPatch((x - w / 2 + h / 2, y - h / 2), w - h, h,
                                boxstyle="round,pad=0,rounding_size=%f" % (h / 2), fc="white", ec="black", lw=LW))
    ax.text(x, y, text, ha="center", va="center", fontsize=FS)


def diamond(ax, x, y, w, h, text, shaded=False):
    ax.add_patch(Polygon([(x, y + h / 2), (x + w / 2, y), (x, y - h / 2), (x - w / 2, y)], closed=True,
                         fc=SHADE if shaded else "white", ec="black", lw=LW))
    ax.text(x, y, text, ha="center", va="center", fontsize=FS - 0.2, linespacing=1.15)


def line(ax, pts, head=True, label=None, lpos=None):
    """Polyline through pts; arrow head on the last segment."""
    xs, ys = zip(*pts)
    if len(pts) > 2:
        ax.plot(xs[:-1], ys[:-1], color="black", lw=LW, solid_capstyle="butt")
    ax.annotate("", xy=pts[-1], xytext=pts[-2],
                arrowprops=dict(arrowstyle="-|>" if head else "-", color="black", lw=LW,
                                mutation_scale=6, shrinkA=0, shrinkB=0))
    if label:
        ax.text(lpos[0], lpos[1], label, fontsize=FS - 0.4, ha="center", va="center")


fig = plt.figure(figsize=(7.16, 4.05))
ax = fig.add_axes([0, 0, 1, 1])
ax.set_xlim(0, 7.16); ax.set_ylim(0, 4.05); ax.set_aspect("equal"); ax.axis("off")

# ---------------- (a) research steps ----------------
ax.text(1.65, 3.93, "(a) Research methodology", ha="center", va="center", fontsize=7.5, fontweight="bold")
cx, bw, bh = 1.65, 2.75, 0.31
oval(ax, cx, 3.62, 0.9, 0.22, "Start")
rect(ax, cx, 3.22, bw, bh, "Step 1: Literature review\n(20 papers, Redis docs)")
rect(ax, cx, 2.79, bw, bh, "Step 2: Reproduce the paper's results\n(libCacheSim, Twitter cluster10/26/50)")
rect(ax, cx, 2.36, bw, bh, "Step 3: Implement allkeys-agelfu\n(C patch for Redis 7.2.17)")
diamond(ax, cx, 1.86, 1.55, 0.48, "Tests pass and\nsizeof(robj) = 16?")
rect(ax, cx, 1.36, bw, bh, "Step 4: Run benchmarks\n(5 workloads x 7 policies x 5 seeds)")
rect(ax, cx, 0.93, bw, bh, "Step 5: Analyse results\n(mean ± SD, paired t-test, Wilcoxon)")
oval(ax, cx, 0.53, 0.9, 0.22, "End")
for y0, y1 in [(3.51, 3.375), (3.065, 2.945), (2.635, 2.515), (2.205, 2.10), (1.62, 1.515), (1.205, 1.085), (0.775, 0.64)]:
    line(ax, [(cx, y0), (cx, y1)])
ax.text(cx + 0.1, 1.565, "Yes", fontsize=FS - 0.4, ha="left", va="center")
# "No" goes back to step 3
line(ax, [(cx + 0.775, 1.86), (cx + 1.45, 1.86), (cx + 1.45, 2.36), (cx + bw / 2, 2.36)], label="No",
     lpos=(cx + 0.98, 1.93))

# divider between the two parts
ax.plot([3.18, 3.18], [0.3, 3.95], color="black", lw=0.4, ls=(0, (3, 3)))

# ---------------- (b) inside Redis ----------------
ax.text(5.25, 3.93, "(b) allkeys-agelfu inside Redis", ha="center", va="center", fontsize=7.5, fontweight="bold")
L, R = 4.3, 6.3
# read path
ax.text(L, 3.76, "Read path", ha="center", va="center", fontsize=FS, style="italic")
oval(ax, L, 3.5, 1.2, 0.22, "GET key")
rect(ax, L, 3.07, 1.6, 0.31, "Decay counter by\nidle time (in seconds)", shaded=True)
diamond(ax, L, 2.43, 1.3, 0.62, "Same key\nseen in burst\nwindow?", shaded=True)
rect(ax, 3.65, 1.68, 0.78, 0.31, "Skip counter\nincrease", shaded=True)
rect(ax, 4.95, 1.68, 0.78, 0.31, "Counter + 1\n(LFULogIncr)")
rect(ax, L, 1.08, 1.6, 0.31, "Save last access\ntime = now", shaded=True)
line(ax, [(L, 3.39), (L, 3.225)])
line(ax, [(L, 2.915), (L, 2.74)])
line(ax, [(3.65, 2.43), (3.65, 1.835)], label="Yes", lpos=(3.52, 2.25))
line(ax, [(4.95, 2.43), (4.95, 1.835)], label="No", lpos=(5.07, 2.25))
line(ax, [(3.65, 1.525), (3.65, 1.38), (L - 0.3, 1.38), (L - 0.3, 1.235)])
line(ax, [(4.95, 1.525), (4.95, 1.38), (L + 0.3, 1.38), (L + 0.3, 1.235)])

# eviction path
ax.text(R, 3.76, "Eviction path", ha="center", va="center", fontsize=FS, style="italic")
oval(ax, R, 3.5, 1.4, 0.22, "SET when memory is full")
rect(ax, R, 3.07, 1.3, 0.31, "Sample keys\n(maxmemory-samples)")
rect(ax, R, 2.6, 1.3, 0.25, "score = 255 − counter")
diamond(ax, R, 2.02, 1.2, 0.56, "Idle time ≥ θ ?", shaded=True)
rect(ax, R, 1.47, 1.2, 0.31, "Add age penalty\n(score + 256)", shaded=True)
rect(ax, R, 0.92, 1.3, 0.31, "Evict key with the\nhighest score")
line(ax, [(R, 3.39), (R, 3.225)])
line(ax, [(R, 2.915), (R, 2.725)])
line(ax, [(R, 2.475), (R, 2.30)])
line(ax, [(R, 1.74), (R, 1.625)])
ax.text(R + 0.1, 1.69, "Yes", fontsize=FS - 0.4, ha="left", va="center")
line(ax, [(R, 1.315), (R, 1.075)])
line(ax, [(R + 0.6, 2.02), (7.08, 2.02), (7.08, 0.92), (R + 0.65, 0.92)], label="No", lpos=(6.98, 2.09))

# notes under part (b)
ax.text(5.25, 0.6, "Per-key size is unchanged: robj stays 16 bytes (24-bit lru field reused)",
        ha="center", va="center", fontsize=FS - 0.2)
ax.add_patch(Rectangle((3.62, 0.3), 0.16, 0.1, fc=SHADE, ec="black", lw=LW))
ax.text(3.83, 0.35, "= added by us", ha="left", va="center", fontsize=FS - 0.2)
ax.add_patch(Rectangle((4.85, 0.3), 0.16, 0.1, fc="white", ec="black", lw=LW))
ax.text(5.06, 0.35, "= unchanged Redis code", ha="left", va="center", fontsize=FS - 0.2)

os.makedirs(OUT, exist_ok=True)
for ext in ("png", "pdf"):
    fig.savefig(os.path.join(OUT, "fig1_methodology_architecture." + ext), dpi=300)
print("wrote fig1_methodology_architecture.{png,pdf}")
