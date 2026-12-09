"""Print Tables II-IV of the final report from the Stage 4 summary CSVs.

The report builder formats these numbers the same way, so this output can be checked
cell by cell against the PDF.  Usage: python scripts/print_report_tables.py [results/stage4]
"""
import csv
import os
import sys

TAB = os.path.join(sys.argv[1] if len(sys.argv) > 1 else "results/stage4", "tables")


def load(name, *key):
    with open(os.path.join(TAB, name), newline="", encoding="utf-8") as fh:
        return {tuple(r[k] for k in key): r for r in csv.DictReader(fh)}


MAIN = load("main_summary.csv", "workload", "method")
PAIRED = load("paired_tests.csv", "workload", "baseline")
SWEEP = load("cache_sweep_summary.csv", "workload", "method", "cache_ratio")
CONC = load("concurrency_summary.csv", "method", "clients")
WL = ["zipf0.8", "zipf1.0", "phase", "burst", "twitter"]
NAMES = {"zipf0.8": "Zipf 0.8", "zipf1.0": "Zipf 1.0", "phase": "Phase shift", "burst": "Burst", "twitter": "Twitter"}


def pm(m, s, nd=2):
    return f"{float(m):.{nd}f} ± {float(s):.{nd}f}"


def sci(p):
    p = float(p)
    if p >= 0.001:
        return f"{p:.4f}"
    m, e = f"{p:.1e}".split("e")
    return f"{m}×10^{int(e)}"


print("TABLE II  Controlled comparison: hit ratio % (mean ± SD, 5 paired runs, cache = 10% of working set);")
print("          throughput (k ops/s) and p95 latency (ms) with 8 concurrent clients")
print(f"{'Method':<16}" + "".join(f"{NAMES[w]:>15}" for w in WL) + f"{'Thr. k ops/s':>16}{'p95 ms':>16}")
for m, name in [("lru5", "LRU, samples 5"), ("lfu", "LFU"), ("random", "Random"), ("lru16", "LRU, samples 16"), ("agelfu", "AgeLFU (ours)")]:
    row = f"{name:<16}" + "".join(f"{pm(MAIN[(w, m)]['hit_ratio_mean'], MAIN[(w, m)]['hit_ratio_sd']):>15}" for w in WL)
    c = CONC.get((m, "8"))
    if c:
        row += f"{pm(float(c['thr_mean']) / 1e3, float(c['thr_sd']) / 1e3):>16}{pm(c['p95_mean'], c['p95_sd'], 3):>16}"
    else:
        row += f"{'n/m':>16}{'n/m':>16}"
    print(row)

print("\nTABLE III  AgeLFU minus baseline, hit-ratio points (Holm-adjusted paired t-test p; Wilcoxon exact p; runs AgeLFU higher)")
print(f"{'Workload':<12}" + "".join(f"{'vs ' + b:>24}" for b in ["LFU", "LRU-5", "LRU-16"]) + f"{'Wilcoxon p':>12}{'wins':>6}")
for w in WL:
    cells = [PAIRED[(w, b)] for b in ["lfu", "lru5", "lru16"]]
    print(f"{NAMES[w]:<12}" + "".join(f"{'+%.2f (%s)' % (float(r['mean_diff_pp']), sci(r['p_ttest_holm'])):>24}" for r in cells)
          + f"{cells[0]['p_wilcoxon_exact']:>12}{min(int(r['agelfu_better_in_runs']) for r in cells):>4}/5")

print("\nTABLE IV  Miss ratio % after warm-up versus cache size (mean of 5 runs)")
print(f"{'Workload':<12}{'Method':<8}" + "".join(f"{r:>8}" for r in ["1%", "5%", "10%", "20%"]) + f"{'max SD':>9}")
for w in ["phase", "twitter"]:
    for m, name in [("lru5", "LRU-5"), ("lru16", "LRU-16"), ("lfu", "LFU"), ("agelfu", "AgeLFU")]:
        rs = [SWEEP[(w, m, r)] for r in ["0.01", "0.05", "0.1", "0.2"]]
        print(f"{NAMES[w]:<12}{name:<8}" + "".join(f"{float(r['miss_mean']):>8.2f}" for r in rs)
              + f"{max(float(r['miss_sd']) for r in rs):>9.2f}")
