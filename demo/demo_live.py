"""Live demo: replay one workload through real Redis under several eviction policies, using the same
harness code as the 405-run experiment (benchmarks/run_experiments.py), and print the result next to the
value stored in results/stage4/main.csv for the same workload, policy and seed.

Usage: python3 demo/demo_live.py [workload] [seed] [policy ...]     e.g. burst 1 lru5 lfu agelfu
Needs REDIS_SERVER pointing at the patched redis-server. Writes nothing under results/."""
import csv, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "benchmarks"))
import run_experiments as rx  # noqa: E402

workload = sys.argv[1] if len(sys.argv) > 1 else "burst"
seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
policies = sys.argv[3:] or ["lru5", "lfu", "agelfu"]
calib = json.load(open(os.path.join(ROOT, "results", "stage4", "calibration.json")))
stored = {(r["workload"], r["method"], r["seed"]): r
          for r in csv.DictReader(open(os.path.join(ROOT, "results", "stage4", "main.csv")))}

print(f"workload={workload}  seed={seed}  cache=10% of working set  requests=1,000,000 (first 20% warm-up)\n", flush=True)
print(f"{'policy':8} {'hit ratio':>10} {'stored run':>11} {'evicted':>9} {'skipped incr':>13} {'age penalties':>14} {'corrupt':>8} {'wall':>6}", flush=True)
for p in policies:
    row = rx.run_hit(("demo", workload, p, seed, 0.10, 1_000_000, calib))
    ref = stored.get((workload, p, str(seed)))
    print(f"{p:8} {row['hit_ratio']:9.2f}% {float(ref['hit_ratio']):10.2f}% {row['evicted_keys']:9d} "
          f"{row['agelfu_skipped_promotions']:13d} {row['agelfu_age_penalties']:14d} {row['corrupt_values']:8d} "
          f"{row['wall_s']:5.1f}s", flush=True)
print("\n'stored run' = the same workload, policy and seed in results/stage4/main.csv (used in Table II).")
print("Redis samples eviction candidates at random, so a fresh run differs slightly from the stored one.")
