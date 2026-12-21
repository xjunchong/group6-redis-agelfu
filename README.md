# allkeys-agelfu: burst-aware, age-guided LFU eviction for Redis 7.2

Code, raw data and scripts for the SEG2102 (Database Management Systems) final assessment of Group 6, Sunway University:

> **Evaluating and Improving Cache Eviction Policies in Redis under Changing Workloads**<br>
> Chong Xiang Jun (25026063), Choong Yuk Kit (25049321), Ong Wei Chuan (25038423)

We add one eviction policy, `allkeys-agelfu`, to Redis 7.2.17. It keeps the existing `allkeys-lfu` machinery and adds two things:

1. **Burst filter.** A repeated hit on the same key within a short window of lookups does not raise the key's frequency counter.
2. **Age guard.** When the eviction pool scores sampled keys, a key that has been idle longer than an adaptive threshold is pushed to the front of the eviction order.

The two ideas adapt *Delayed FIFO-reinsertion (D-FR)* and *Age-Guided Eviction (AGE)* from Chen et al., PVLDB 19(4), 2025 [doi:10.14778/3785297.3785299](https://doi.org/10.14778/3785297.3785299). No per-key memory is added: `sizeof(robj)` stays 16 bytes, and a compile-time assert checks this.

**Quick links:** [Code demonstration video](#code-demonstration-video) · [Repository contents](#repository-contents) · [Execution and reproduction](#step-by-step-execution-and-reproduction) · [Execution evidence (screenshots)](#execution-evidence-and-verification-screenshots) · [Key results and figures](#key-experimental-results-and-figures) · [Licences](#licences-and-attribution)

See [`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md) for a plain-English description of every change.

## Code demonstration video

A full narrated walkthrough (8 min 43 s, with subtitles) showing the environment, patch application, build, unit tests, Stage 2 simulator reproduction, live `allkeys-agelfu` Redis run, statistical analysis, and stored results on our test machine:

[![SEG2102 Group 6 — Code Demonstration](https://img.youtube.com/vi/TVY3pOGNgwE/maxresdefault.jpg)](https://youtu.be/TVY3pOGNgwE)

**Watch on YouTube:** https://youtu.be/TVY3pOGNgwE

| Timestamp | Section | Presenter |
|---|---|---|
| [0:00](https://youtu.be/TVY3pOGNgwE?t=0) | Title and overview | Chong Xiang Jun |
| [0:22](https://youtu.be/TVY3pOGNgwE?t=22) | 1. Experimental environment (WSL2, Ubuntu 26.04, gcc 15.2, Redis 7.2.17) | Chong Xiang Jun |
| [1:09](https://youtu.be/TVY3pOGNgwE?t=69) | 2. Patching and building `allkeys-agelfu` (`sizeof(robj) == 16` bytes) | Chong Xiang Jun |
| [2:54](https://youtu.be/TVY3pOGNgwE?t=174) | 3. Correctness tests (8 new Tcl tests + 80 stock Redis tests) | Chong Xiang Jun |
| [3:55](https://youtu.be/TVY3pOGNgwE?t=235) | 4. Reproducing the base paper (libCacheSim, 33 published values, Twitter traces) | Choong Yuk Kit |
| [5:04](https://youtu.be/TVY3pOGNgwE?t=304) | 5. `allkeys-agelfu` inside a running Redis server & burst-workload harness | Choong Yuk Kit |
| [6:31](https://youtu.be/TVY3pOGNgwE?t=391) | 6. Statistics, tables and figures (405 runs, Tables II–IV) | Ong Wei Chuan |
| [7:24](https://youtu.be/TVY3pOGNgwE?t=444) | Key results (Fig. 2 & Fig. 5) | Ong Wei Chuan |
| [7:57](https://youtu.be/TVY3pOGNgwE?t=477) | 7. Stored results integrity (405 runs, 0 corrupted values, harness log) | Choong Yuk Kit |
| [8:33](https://youtu.be/TVY3pOGNgwE?t=513) | Outro and repository link | Ong Wei Chuan |

## Repository contents

```
patches/redis-7.2.17-agelfu.patch     the change, as a unified diff against Redis 7.2.17 (5 files, +100/-2 lines)
scripts/apply_agelfu_patch.py         applies the same edits without git; refuses to half-apply
tests/agelfu.tcl                      8 Redis test-suite cases for the new policy
tests/check_sizes.sh                  compile-time asserts: robj = 16 B, LRU_BITS = 24, burst table = 16 KB
benchmarks/run_experiments.py         benchmark harness (fresh redis-server per run, integrity check on every hit)
benchmarks/workloads.py               seeded workload generators + Twitter trace reader
benchmarks/resp_client.py             dependency-free pipelined RESP2 client
scripts/plot_figures.py               Stage 4 statistics (paired t-test + Holm, Wilcoxon) and Fig. 2-6
scripts/print_report_tables.py        prints Tables II-IV of the report from the summary CSVs
scripts/extended_analysis.py          Tables V–VI and Fig. 7 (effect sizes, per-workload cost)
scripts/draw_methodology_flowchart.py Fig. 1 (methodology and architecture)
scripts/stage2/                       libCacheSim reproduction of the base paper (Stage 2)
results/stage2/                       reproduction: 54 raw simulator logs, CSVs, report
results/stage3/                       build diff stat, size-check output, stock and new test-suite logs
results/stage4/                       raw CSVs for all 405 runs (main, cachesweep, window, concurrency),
                                      summary tables, simulator logs, analysis output, STAGE4_REPORT.md
figures/                              Fig. 1-7, 300 DPI PNG + vector PDF
screenshots/                          5 captures of the real commands running on our machine
docs/HOW_IT_WORKS.md                  design walk-through and limitations
docs/REFERENCES_VERIFIED.md           how each of the 20 references was verified
```

## Environment used for the reported numbers

| Item | Value |
|---|---|
| Host | AMD Ryzen 5 7640HS (6 cores / 12 threads), 15.3 GB RAM, Windows 11 (10.0.26300) |
| Linux | WSL2, kernel 6.18.33.2-microsoft-standard-WSL2, Ubuntu 26.04 LTS, 12 vCPU, 7.4 GiB RAM |
| Compiler | gcc 15.2.0; Redis built with its default `make` (jemalloc 5.3.0) |
| Redis | 7.2.17 (tag `7.2.17`, BSD-3-Clause) + `patches/redis-7.2.17-agelfu.patch` |
| Benchmark | Python 3.14.4 standard library only (uses `compression.zstd`, new in 3.14) |
| Analysis | Python 3.13 with numpy, scipy, pandas, matplotlib (any recent versions) |
| Topology | One redis-server per run on 127.0.0.1, no persistence (`--save "" --appendonly no`) |

## Step-by-step execution and reproduction

### 0. Prerequisites (Linux or WSL2)
Clone this repository first:

```bash
git clone https://github.com/xjunchong/group6-redis-agelfu.git
cd group6-redis-agelfu
```

```bash
sudo apt-get install -y build-essential tcl pkg-config git python3
sudo sysctl vm.overcommit_memory=1     # Redis warns at start-up without it; the harness also sets it when run as root
```

### 1. Patch and build Redis 7.2.17

```bash
git clone --branch 7.2.17 --depth 1 https://github.com/redis/redis.git ~/seg2102/redis
cd ~/seg2102/redis
git apply --check /path/to/group6-redis-agelfu/patches/redis-7.2.17-agelfu.patch   # prints nothing if it applies
git apply /path/to/group6-redis-agelfu/patches/redis-7.2.17-agelfu.patch
#   (equivalent without git: python3 /path/to/group6-redis-agelfu/scripts/apply_agelfu_patch.py .)
make -j"$(nproc)"
./src/redis-server --version                                   # Redis server v=7.2.17 ...
bash /path/to/group6-redis-agelfu/tests/check_sizes.sh .       # PASS: sizeof(robj)==16, LRU_BITS==24, agelfu_table==16384 bytes
```

### 2. Run the tests

```bash
cd ~/seg2102/redis
cp /path/to/group6-redis-agelfu/tests/agelfu.tcl tests/unit/agelfu.tcl
./runtest --single unit/agelfu --clients 1                                   # 8 new tests
./runtest --single unit/maxmemory --single unit/dump --single unit/info --clients 8   # stock eviction/LFU suites
```

Both runs should end with `All tests passed without errors!`. Our logs are in `results/stage3/`.

### 3. Try the policy by hand

```bash
./src/redis-server --maxmemory 50mb --maxmemory-policy allkeys-agelfu \
    --agelfu-burst-window 1024 --agelfu-age-factor 50
redis-cli CONFIG SET maxmemory-policy allkeys-agelfu   # it can also be switched at runtime
redis-cli INFO stats | grep agelfu                     # agelfu_skipped_promotions, agelfu_age_penalties
```

- `agelfu-burst-window` is counted in key lookups. 0 disables the burst filter.
- `agelfu-age-factor` is an integer percent: 50 means 0.5, and 0 disables the age guard. Redis 7.2 has no floating-point config type.

### 4. Benchmarks (about 25 min with 4 parallel workers)

The Twitter workload needs `cluster50.oracleGeneral.zst` from the public CMU PDL dataset (https://ftp.pdl.cmu.edu/pub/datasets/twemcacheWorkload/cacheDatasets/twitter/). The trace is not redistributed here.

```bash
cd /path/to/group6-redis-agelfu
export REDIS_SERVER=~/seg2102/redis/src/redis-server
export TWITTER_TRACE=/path/to/cluster50.oracleGeneral.zst
python3 benchmarks/run_experiments.py all --out results/stage4      # full 405-run study; resumable
# Short check first (7 runs, about 15 s; writes only to the scratch folder):
python3 benchmarks/run_experiments.py main --seeds 1 --limit 7 --out /tmp/agelfu_smoke
```

Every run starts a fresh server. Seed *i* produces the same request sequence for every method, so the comparisons are paired. Every cache hit is checked against the expected value, and the number of corrupted values is recorded for each run. The harness resumes: rerunning with the same `--out` skips runs that are already in the CSV.

### 5. Statistics, figures and report tables

```bash
pip install numpy scipy pandas matplotlib
python scripts/plot_figures.py results/stage4 figures         # summary tables, paired tests, Fig. 2-6
python scripts/draw_methodology_flowchart.py figures          # Fig. 1
python scripts/print_report_tables.py results/stage4          # Tables II-IV exactly as in the report
python scripts/extended_analysis.py results/stage4 figures    # Tables V-VI data and Fig. 7
```

### 6. Stage 2 base-paper reproduction (optional)

This step needs the authors' simulator, which we do **not** redistribute:
- Clone `https://github.com/cacheMon/Lazy-Promotions` (we used commit `7e503984e41994f03880a12153b86827aaf7e680`) into a local, git-ignored `external_baselines/` folder.
- Build `simulator/`, then follow `scripts/stage2/run_stage2_sims.sh`.
- `python3 scripts/stage2/compare_published.py results/stage2/raw_logs <published rows CSV> <out dir>` joins our runs with the authors' published per-trace rows.

Exact provenance and results are in `results/stage2/stage2_reproduction_report.md`.

## Execution evidence and verification screenshots

Each image below is a capture of a real Windows Terminal window on our machine (9 Dec 2026), running the commands shown in it. The commands use only this repository, a pristine Redis 7.2.17 checkout and, for Stage 2, the authors' published results file kept outside the repository.

### 1. Patch applies cleanly, build succeeds, size asserts pass

![Patch applied to pristine Redis 7.2.17, make -j12, check_sizes.sh](screenshots/01_patch_and_build.png)

This screenshot shows:
- The patch applies to an unmodified 7.2.17 tree (5 files, +100/−2 lines).
- `make -j12` exits with code 0.
- None of the build's 16 warnings is in the five files we changed. All 16 come from unmodified Redis files (`resp_parser.c`, `module.c`, `networking.c`) and a system header.
- `tests/check_sizes.sh` compiles the asserts `sizeof(robj) == 16`, `LRU_BITS == 24` and burst table = 16,384 bytes.

### 2. New tests and the stock eviction/LFU suites pass

![8 new agelfu Tcl tests and stock maxmemory/dump/info suites](screenshots/02_redis_unit_tests.png)

- **Our 8 Tcl tests (`tests/agelfu.tcl`):** all pass with 0 errors.
- **Workload-shift test:** `allkeys-agelfu` evicts the stale, formerly hot keys (13 of 300 left), keeps all 300 currently hot keys, and has 0 corrupted values. Under stock `allkeys-lfu` all 300 stale keys survive.
- **Redis's own `unit/maxmemory`, `unit/dump` and `unit/info` suites:** 80 tests, 0 errors, 0 exceptions.

### 3. Stage 2: the simulator reproduces the base paper's published rows

![Stage 2 reproduction vs PVLDB 2025 published rows](screenshots/03_stage2_simulator_repro.png)

The top block shows the authors' own result lines for Twitter cluster10, cluster26 and cluster50. Below it, `compare_published.py` joins our 54 simulator logs with the authors' per-trace rows:
- Miss ratios and promotion counts match exactly for every algorithm that has a published row.
- The one exception is RandomLRU-8 on cluster50, which uses a time-seeded RNG: 0.5768 against 0.5767.
- RandomLRU-5 has no published row.
- The regenerated CSV is identical to `results/stage2/published_vs_reproduced.csv`.

### 4. Live Redis with `allkeys-agelfu` and a short harness run

![Live redis-server, CONFIG SET allkeys-agelfu, redis-benchmark, INFO stats, 7-run harness](screenshots/04_benchmark_execution.png)

**Part 1: a live server, set up by hand.**
- `redis-server` starts.
- `CONFIG SET maxmemory-policy allkeys-agelfu` and the two knobs are applied.
- `redis-benchmark` runs about 0.5M SET/s and 0.87M GET/s, pipelined.
- `INFO stats` reports nonzero `agelfu_skipped_promotions` and `agelfu_age_penalties`.

**Part 2: the harness.** `run_experiments.py` runs the 7 methods on Zipf 0.8 with seed 1 into a scratch folder, with 0 corrupted values and 0 SET errors.

The checksums of the committed Stage 4 CSVs are the same before and after.

Hit ratios from this single fresh run are within 0.6 points of the seed-1 rows in `results/stage4/main.csv`. They are not identical because Redis picks eviction candidates by random sampling. Throughput is higher than in the full study because fewer servers ran at once.

### 5. Stage 4 analysis reproduces the report's numbers

![plot_figures.py and print_report_tables.py on results/stage4](screenshots/05_analysis_and_stats_output.png)

- `plot_figures.py` reruns on the committed CSVs of all 405 runs, which contain 0 corrupted values and 0 SET errors.
- Its output is identical to `results/stage4/analysis_output.txt`. It regenerates Fig. 2–6 and leaves `results/stage4` unchanged.
- `print_report_tables.py` prints Tables II–IV with the same values as the final report: mean ± SD hit ratios, Holm-adjusted paired t-test p-values, and miss ratio against cache size.

## Key experimental results and figures

**Table II (from the report): controlled comparison.**
- **Hit ratio (%):** mean ± SD of 5 paired runs, with the cache set to 10% of the working set.
- **Throughput and p95 latency:** 8 concurrent clients with one outstanding GET/SET each, Zipf 1.0, 3 s per run. n/m means not measured.

| Method | Role | Zipf 0.8 | Zipf 1.0 | Phase shift | Burst | Twitter | Thr. (k ops/s) | p95 (ms) |
|---|---|---|---|---|---|---|---|---|
| LRU, samples 5 | Default | 42.01 ± 0.09 | 69.75 ± 0.10 | 69.43 ± 0.09 | 58.38 ± 0.08 | 33.50 ± 0.02 | 29.73 ± 0.58 | 0.435 ± 0.008 |
| LFU | Default | 52.46 ± 0.11 | 76.78 ± 0.04 | 72.95 ± 0.23 | 61.36 ± 0.08 | 33.60 ± 0.23 | 28.96 ± 0.32 | 0.442 ± 0.002 |
| Random | Default | 41.69 ± 0.08 | 69.18 ± 0.07 | 68.91 ± 0.06 | 58.01 ± 0.08 | 32.80 ± 0.04 | n/m | n/m |
| LRU, samples 16 | Tuned baseline | 41.86 ± 0.14 | 69.73 ± 0.17 | 69.27 ± 0.16 | 58.26 ± 0.07 | 33.59 ± 0.03 | 29.07 ± 0.30 | 0.447 ± 0.006 |
| **AgeLFU (ours)** | **Proposed** | **53.18 ± 0.08** | **77.22 ± 0.10** | **74.58 ± 0.21** | **65.05 ± 0.09** | **34.93 ± 0.08** | **29.79 ± 0.52** | **0.436 ± 0.006** |

**Gains against LFU.** AgeLFU gains 0.72, 0.44, 1.63, 3.69 and 1.33 points on the five workloads.

**Significance.**
- All 15 comparisons against LFU, LRU-5 and LRU-16 are significant by paired t-test after Holm adjustment. The largest adjusted p is 0.0007.
- AgeLFU was ahead in 5 of 5 runs of every comparison.
- The exact Wilcoxon p is 0.0625 in every cell. That is the smallest value possible with 5 pairs.

**Overhead and integrity.** We measured no change in throughput, p95/p99 latency, CPU or memory. All 405 runs had 0 corrupted values.

**Weaknesses.** On the Twitter trace, LRU still beats `allkeys-agelfu` at 1% and 20% cache sizes. Full results and every weakness we found are in [`results/stage4/STAGE4_REPORT.md`](results/stage4/STAGE4_REPORT.md).

**Fig. 1.** Research methodology (a), and the read and eviction paths of `allkeys-agelfu` inside Redis 7.2.17 (b).

![Fig. 1](figures/fig1_methodology_architecture.png)

**Fig. 2.** Hit ratio by policy and workload, with the cache at 10% of the working set (mean ± SD of five paired runs).

![Fig. 2](figures/fig2_hit_ratio_by_workload.png)

**Fig. 3.** Miss ratio against cache size for the phase-shift workload and the Twitter cluster50 trace (mean of five runs; logarithmic x-axis).

![Fig. 3](figures/fig3_cache_size_vs_miss_ratio.png)

**Fig. 4.** Throughput and p95 latency against the number of concurrent clients (Zipf 1.0, one outstanding request per client, mean ± SD of five runs).

![Fig. 4](figures/fig4_concurrency.png)

**Fig. 5.** Ablation of the two components with a 10% cache (a), and hit ratio as the burst window varies (b).

![Fig. 5](figures/fig5_ablation_window.png)

**Fig. 6.** Miss ratio, including warm-up, of simulator policies (dashed) and Redis policies (solid) on the same one-million-request Twitter prefix.

![Fig. 6](figures/fig6_simulator_vs_redis.png)

**Fig. 7.** Relative miss-ratio reduction of AgeLFU against each baseline at a 10% cache (mean of five paired runs; error bars: 95% CI).

![Fig. 7](figures/fig7_miss_ratio_reduction.png)

## Team contributions

| Member | Student ID | Main responsibilities |
|---|---|---|
| Chong Xiang Jun | 25026063 | Redis C patch implementation (`allkeys-agelfu`), Tcl test suite, repository packaging |
| Choong Yuk Kit | 25049321 | Stage 2 simulator reproduction, benchmark harness & workload execution |
| Ong Wei Chuan | 25038423 | Statistical analysis, figure generation, report writing & verification |

## Licences and attribution

- **Our code** (the patch, scripts, tests, benchmark harness, figures, screenshots and documentation) is released under the BSD 3-Clause licence in [`LICENSE`](LICENSE). This is the same licence as Redis 7.2.17, which the patch modifies.
- **Redis 7.2.17** is BSD-3-Clause (© Redis Ltd. and contributors). Only our diff is included here, not the Redis source tree.
- **Base paper.** Q. Chen, M. H. M. Al-Araby, Z. Qiu, Z. Chen, R. Vinayak, and J. Yang, "Demystifying and Improving Lazy Promotion in Cache Eviction," *PVLDB* 19(4):549–562, 2025.
  - The paper is licensed **CC BY-NC-ND 4.0**.
  - Its artifact (`cacheMon/Lazy-Promotions`, simulator under GPLv3) and libCacheSim (Apache-2.0) were used only on our own machine to reproduce the published numbers. They are **not included or redistributed** here; `external_baselines/` is git-ignored.
  - Our D-FR and AGE adaptations are independent re-implementations inside Redis, written from the paper's description.
- **Twitter cache traces** come from J. Yang, Y. Yue and K. V. Rashmi, *ACM TOS* 17(3), 2021, and are distributed by CMU PDL. They are not redistributed here.
- **Redis GitHub Discussion #12340** (June 2023, https://github.com/redis/redis/discussions/12340) first suggested bringing lazy-promotion-style eviction to Redis.
  - The thread proposed a FIFO-based policy (QD-LP / S3-FIFO).
  - A maintainer replied that lazy promotion might be possible without much memory or performance cost.
  - No implementation or evaluation followed.
  - Our design is different: it keeps Redis's sampled eviction pool and adds no per-key metadata.
