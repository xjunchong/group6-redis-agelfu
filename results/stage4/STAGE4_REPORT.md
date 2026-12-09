# Stage 4 report: benchmarking `allkeys-agelfu` against the stock Redis policies

Group 6, SEG2102. Redis 7.2.17 with our patch, built in WSL2 (Ubuntu 26.04, gcc 15.2), on a single host over loopback.
Every number below comes from the raw CSVs in this folder (`main.csv`, `cachesweep.csv`, `window.csv`, `concurrency.csv`), via `scripts/plot_figures.py`. The full text output is in `analysis_output.txt`.

## 1. Setup

| Item | Value |
|---|---|
| Methods | `lru5` = allkeys-lru, samples 5 (default); `lru16` = allkeys-lru, samples 16 (tuned); `lfu` = allkeys-lfu (default log-factor 10, decay 1); `random` = allkeys-random; `agelfu` = allkeys-agelfu (burst window = 5% of cache keys, age factor 50%); `agelfu_age` (burst window 0); `agelfu_burst` (age factor 0) |
| Workloads | Zipf α=0.8; Zipf α=1.0; phase shift (Zipf 1.0, hot set replaced at 50%); burst-injected (Zipf 0.9, 20% of requests go to one-shot ephemeral keys in bursts of 32); Twitter cluster50, first 1 M requests (301,874 unique keys) |
| Access pattern | Look-aside: GET, and on a miss SET a 100-byte value. Pipelined in batches of 64. The first 20% of requests are warm-up and are excluded from the hit ratio. |
| Cache size | `maxmemory` = empty-server memory + ratio × keys × 171.47 B (calibrated per-key cost, `calibration.json`). Main experiment: 10% of the working set. |
| Repetitions | 5 seeds per cell. Seed *i* produces the same request sequence for every method, so the comparisons are paired. |
| Integrity | Every hit is checked against the expected value. Over 405 runs: **0 corrupted values, 0 SET errors**. |
| Environment | A fresh `redis-server` per run, with persistence off. The harness runs `sysctl vm.overcommit_memory=1` (as root in WSL). |

## 2. Main result: hit ratio at a cache size of 10% (mean ± SD, n=5)

**Table I. Hit ratio (%) by method and workload**

| Method | Zipf 0.8 | Zipf 1.0 | Phase shift | Burst-injected | Twitter cl.50 |
|---|---|---|---|---|---|
| LRU k=5 (default) | 42.01 ± 0.09 | 69.75 ± 0.10 | 69.43 ± 0.09 | 58.38 ± 0.08 | 33.50 ± 0.02 |
| LRU k=16 (tuned) | 41.86 | 69.73 | 69.27 | 58.26 | 33.59 |
| Random (default) | 41.69 | 69.18 | 68.91 | 58.01 | 32.80 |
| LFU (default) | 52.46 ± 0.11 | 76.78 ± 0.04 | 72.95 ± 0.23 | 61.36 ± 0.08 | 33.60 ± 0.23 |
| **AgeLFU full (proposed)** | **53.18 ± 0.08** | **77.22 ± 0.10** | **74.58 ± 0.21** | **65.05 ± 0.09** | 34.93 ± 0.08 |
| AgeLFU age-only | 53.13 | 77.22 | 74.58 | 64.44 | **35.04** |
| AgeLFU burst-only | 52.45 | 76.77 | 72.83 | 64.46 | 33.44 |

In the phase-shift workload, the hit ratio measured after the shift only is 73.21% for AgeLFU, against 70.76% for LFU and 69.29% for LRU k=5.

**Table II. Paired difference, AgeLFU full minus baseline (percentage points)**

| Baseline | Zipf 0.8 | Zipf 1.0 | Phase shift | Burst-injected | Twitter |
|---|---|---|---|---|---|
| LFU | +0.72 | +0.44 | +1.63 | +3.69 | +1.33 |
| LRU k=5 | +11.17 | +7.47 | +5.15 | +6.67 | +1.44 |
| LRU k=16 | +11.32 | +7.49 | +5.31 | +6.79 | +1.35 |

Statistics:
- **Paired t-test, Holm-corrected over all 15 comparisons:** every comparison is significant. The largest adjusted p is 0.0007.
- **Wilcoxon signed-rank (exact):** p = 0.0625 for every comparison. That is the smallest p-value possible with n=5, so Wilcoxon cannot reach significance at α=0.05 with this many runs. We report this as a limitation.
- **Sign:** AgeLFU beat each baseline in 5 of 5 paired runs on every workload.

Full test output is in `tables/paired_tests.csv`.

## 3. Ablation and burst-window sensitivity (Fig. 5)

- **Age guard.** On stationary Zipf, phase shift and Twitter, almost all of AgeLFU's gain over LFU comes from the age guard: age-only scores the same as full AgeLFU on these workloads.
- **Burst filter.** The burst filter matters only on the burst-injected workload (burst-only 64.46 vs LFU 61.36). There, both parts contribute about equally, and the full design is best (65.05).
- **Burst filter elsewhere.** On phase shift and Twitter the filter is neutral or slightly harmful (Twitter: burst-only 33.44 vs LFU 33.60).

**Table III. Hit ratio (%) as `agelfu-burst-window` varies, in lookups (n=5)**

| Workload | 0 (off) | 16 | 500 (≈5% of cache, D-FR) | 4096 |
|---|---|---|---|---|
| Burst-injected | 64.44 | 64.78 | 65.05 | 65.02 |
| Phase shift | 74.58 | 74.32 | 74.58 | 74.42 |
| Zipf 1.0 | 77.22 | 77.13 | 77.22 | 77.09 |

The setting is not sensitive. The D-FR-style choice of 5% of the cache is the best or tied for best on all three workloads.

## 4. Cache-size sweep (Fig. 3): miss ratio (%), mean over n=5

**Table IV. Miss ratio (%) by cache size**

| Workload | Method | 1% | 5% | 10% | 20% |
|---|---|---|---|---|---|
| Phase shift | LRU k=5 | 60.60 | 39.07 | 30.57 | 21.79 |
| | LRU k=16 | 61.34 | 39.49 | 30.73 | 21.57 |
| | LFU | 52.53 | 34.34 | 27.05 | 20.50 |
| | **AgeLFU** | **50.40** | **32.43** | **25.42** | **19.17** |
| Twitter | LRU k=5 | **80.00** | 73.79 | 66.50 | 53.75 |
| | LRU k=16 | 80.16 | 73.76 | 66.41 | **53.35** |
| | LFU | 81.69 | 73.01 | 66.40 | 56.81 |
| | AgeLFU | 81.62 | **72.45** | **65.07** | 53.92 |

Miss ratio after warm-up. Standard deviations are in `tables/cache_sweep_summary.csv`; all are ≤ 0.65 pp.

## 5. Throughput, latency, CPU and memory

**Pipelined replay (main experiment, all workloads).** No method costs measurably more than another.

| Method | Throughput (ops/s, range of workload means) | Server CPU % | Batch RTT p95 (ms) |
|---|---|---|---|
| LRU k=5 | 104.8k – 145.1k | 46.7 – 52.3 | 0.63 – 1.08 |
| LFU | 109.1k – 147.6k | 46.2 – 52.1 | 0.62 – 0.99 |
| AgeLFU full | 107.5k – 145.4k | 46.7 – 52.7 | 0.61 – 1.04 |

At a given cache size, `used_memory` is the same for every method (2.52–5.82 MB, depending on the workload). The patch adds one global 16 KB table and nothing per key; `sizeof(robj)` is still 16, which a compile-time static assert checks.

**Table V. Concurrency, Zipf 1.0, depth-1 clients, 3 s per run (n=5)**

| Clients | Method | Throughput (k ops/s) | p95 (ms) | p99 (ms) | Server CPU % |
|---|---|---|---|---|---|
| 1 | LRU k=5 | 9.43 ± 0.08 | 0.210 | 0.283 | 47.0 |
| 1 | LFU | 9.09 ± 0.13 | 0.216 | 0.290 | 47.1 |
| 1 | AgeLFU | 9.32 ± 0.08 | 0.211 | 0.283 | 47.2 |
| 8 | LRU k=5 | 29.73 ± 0.58 | 0.435 | 0.570 | 99.7 |
| 8 | LFU | 28.96 ± 0.32 | 0.442 | 0.589 | 99.7 |
| 8 | AgeLFU | 29.79 ± 0.52 | 0.436 | 0.564 | 99.7 |
| 32 | LRU k=5 | 25.41 ± 1.07 | 1.821 | 2.444 | 99.2 |
| 32 | LFU | 25.83 ± 0.72 | 1.796 | 2.401 | 99.2 |
| 32 | AgeLFU | 26.61 ± 0.30 | 1.763 | 2.387 | 99.6 |

At 8 clients the server is CPU-saturated (≈99.7%) in every policy. Because each request is a separate round trip, the per-request system-call and WSL loopback cost dominates, so the eviction policy does not change throughput or tail latency beyond the run-to-run SD. This supports our framing: Redis executes commands on a single thread, so policy work sits on the command path but costs little, and lock contention is not the bottleneck.

## 6. Simulator vs real Redis, Twitter prefix (Fig. 6)

**Table VI. Miss ratio (%) including warm-up, on the same 1 M requests**

| Source | Policy | 1% | 5% | 10% | 20% |
|---|---|---|---|---|---|
| libCacheSim | exact LRU | 76.66 | 70.52 | 63.29 | 50.18 |
| libCacheSim | Random-LRU k=5 | 76.66 | 71.18 | 63.58 | 52.43 |
| libCacheSim | Random-LRU k=16 | 76.66 | 70.99 | 63.37 | 52.10 |
| libCacheSim | exact LFU | 97.97 | 91.21 | 83.23 | 70.66 |
| Redis | LRU k=5 | 79.50 | 73.24 | 66.09 | 54.15 |
| Redis | LRU k=16 | 79.67 | 73.23 | 66.00 | 53.81 |
| Redis | LFU | 81.29 | 72.45 | 65.72 | 56.48 |
| Redis | AgeLFU | 81.24 | 72.00 | 64.64 | 54.17 |

- **LRU gap.** Real Redis LRU misses about 2.7–4.0 pp more than the simulator's LRU at the same nominal size.
  - Likely causes:
    - Redis tracks recency with a 1-second clock, so many keys look equally old within a fast replay.
    - The cache is sized by `maxmemory` bytes using an average per-key cost, not an exact object count.
    - Real keys have variable lengths.
  - We did not isolate these causes, so they remain hypotheses.
- **LFU gap.** The simulator's exact, never-decaying LFU is far worse (up to +19 pp) than Redis's logarithmic, decaying LFU. Simulator conclusions about "LFU" therefore do not carry over directly to Redis.
- **Sample size k.** In Redis, k=16 is almost the same as k=5 (≤0.35 pp). In the simulator, the corresponding gap (Random-LRU k=5 vs k=16) is ≤0.33 pp. Redis's 16-entry eviction pool, which carries good candidates across evictions, probably explains why k=5 already works well.

## 7. Strengths

1. AgeLFU has a higher hit ratio than default LFU on **all five** workloads, and than both LRU configurations on all five at a 10% cache. The paired t-tests are significant after Holm correction, and the sign is consistent in 5/5 runs.
2. The largest gains appear where they were designed to: on bursts, +3.69 pp over LFU; on phase shifts, +1.63 pp overall and +2.45 pp after the shift.
3. On the phase-shift workload, AgeLFU has the lowest miss ratio at **every** cache size from 1% to 20%.
4. There is no measurable cost in throughput, tail latency, CPU or memory. Per-key memory is unchanged (robj stays 16 bytes).
5. No correctness problems: 0 corrupted values in 405 runs, and the stock Redis test suites pass (Stage 3).

## 8. Weaknesses, regressions and threats to validity

1. **Small gains on stationary workloads.** On stationary Zipf the gain over LFU is only 0.44–0.72 pp, and it comes from the age guard, not the burst filter.
2. **The burst filter helps only on burst-heavy traffic.** On Twitter, burst-only is slightly *worse* than LFU (33.44 vs 33.60).
3. **Regressions against LRU on Twitter.**
   - At a 1% cache, LRU k=5 beats AgeLFU (miss ratio 80.00 vs 81.62).
   - At 20%, both LRU configurations beat AgeLFU (k=16: 53.35, k=5: 53.75, AgeLFU: 53.92), though AgeLFU still beats LFU (56.81).
   - Frequency-based policies do not dominate on this real trace.
4. **The age threshold probably sits at its floor.** At these request rates the computed threshold is very likely at its 2-second minimum, so the guard effectively means "idle longer than 2 s".
   - We did not log the threshold. This is an estimate from the formula and the measured ops/s.
   - The `agelfu-age-factor` knob therefore probably did little in these runs.
5. **Time compression.** The 1 M-request Twitter prefix spans about 5,300 s of real trace time but replays in about 8 s. Every second-based mechanism (the LRU clock, LFU decay, our seconds ldt) sees a compressed timeline.
6. **Hit ratios across client counts are not comparable.** In the concurrency test, each client uses its own key permutation, so the hit ratio falls as clients increase (Table V excludes it). Compare methods only within one client count.
7. **The environment limits throughput.** Concurrency throughput is bounded by WSL2 loopback and the Python client, not by Redis. Absolute ops/s numbers will not transfer to native Linux or multi-host setups.
8. **Statistical power.** With n=5, the exact Wilcoxon test cannot fall below p = 0.0625. Only the parametric test is significant.
9. **Burst-table collisions.** The 1024-slot direct-mapped table loses information on collisions. This is a deliberate trade-off for O(1) memory and time, and we did not measure the false-skip rate separately.
10. **Single host, single Redis version (7.2.17), synthetic values.** Every value is 100 bytes, so size-aware effects are not studied.

### Diagnostic counters (agelfu full, mean per run)

| Workload | evicted_keys | agelfu_skipped_promotions | agelfu_age_penalties |
|---|---|---|---|
| Zipf 0.8 | 374,647 | 80,565 | 5,148 |
| Zipf 1.0 | 182,378 | 264,489 | 4,743 |
| Phase shift | 203,430 | 264,385 | 6,949 |
| Burst-injected | 236,591 | 266,976 | 5,064 |
| Twitter | 506,656 | 24,235 | 36,812 |

## 9. Figures (300 DPI, PNG and PDF in `figures/`)

- Fig. 1: methodology and allkeys-agelfu architecture (`scripts/draw_methodology_flowchart.py`).
- Fig. 2: hit ratio by method and workload, ± SD (bars start at zero).
- Fig. 3: miss ratio vs cache size, for phase shift and Twitter.
- Fig. 4: concurrency throughput and p95 latency.
- Fig. 5: (a) ablation; (b) burst-window sensitivity.
- Fig. 6: simulator vs Redis on the Twitter prefix.

Figure numbers match the final report.

The palette passed the colour-vision-deficiency validator. Every series also has its own marker or hatch, so no figure relies on colour alone.

## 10. Reproduce

```bash
# In WSL, as root (the harness runs `sysctl vm.overcommit_memory=1`)
cd group6-redis-agelfu
export REDIS_SERVER=~/seg2102/redis/src/redis-server          # the patched build
export TWITTER_TRACE=/path/to/cluster50.oracleGeneral.zst
python3 benchmarks/run_experiments.py all --out results/stage4  # 4 workers by default; resumable
# On any machine with numpy/scipy/pandas/matplotlib
python scripts/plot_figures.py results/stage4 figures
```
