# allkeys-agelfu: burst-aware, age-guided LFU eviction for Redis 7.2

Code, raw data and scripts for the SEG2102 (Database Management Systems) final assessment of Group 6, Sunway University:

> **Evaluating and Improving Cache Eviction Policies in Redis under Changing Workloads**
> Chong Xiang Jun (25026063), Choong Yuk Kit (25049321), Ong Wei Chuan (25038423)

We add one eviction policy, `allkeys-agelfu`, to Redis 7.2.17. It keeps the existing `allkeys-lfu` machinery and adds two things:

1. **Burst filter.** A repeated hit on the same key within a short window of lookups does not raise the key's frequency counter.
2. **Age guard.** When the eviction pool scores sampled keys, a key that has been idle longer than an adaptive threshold is pushed to the front of the eviction order.

The two ideas adapt *Delayed FIFO-reinsertion (D-FR)* and *Age-Guided Eviction (AGE)* from Chen et al., PVLDB 19(4), 2025 [doi:10.14778/3785297.3785299](https://doi.org/10.14778/3785297.3785299). No per-key memory is added: `sizeof(robj)` stays 16 bytes, and a compile-time assert checks this.

See [`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md) for a plain-English description of every change.

## Main results (cache = 10% of working set, mean of 5 seeded runs)

| Hit ratio (%) | Zipf 0.8 | Zipf 1.0 | Phase shift | Burst-injected | Twitter cl.50 |
|---|---|---|---|---|---|
| `allkeys-lru`, samples 5 (default) | 42.01 | 69.75 | 69.43 | 58.38 | 33.50 |
| `allkeys-lru`, samples 16 (tuned) | 41.86 | 69.73 | 69.27 | 58.26 | 33.59 |
| `allkeys-lfu` (default) | 52.46 | 76.78 | 72.95 | 61.36 | 33.60 |
| **`allkeys-agelfu` (this work)** | **53.18** | **77.22** | **74.58** | **65.05** | **34.93** |

There was no measurable change in throughput, p95/p99 latency, CPU or memory. All 405 runs had 0 corrupted values. LRU still beats `allkeys-agelfu` on the Twitter trace at 1% and 20% cache sizes. The full results, including every weakness we found, are in [`results/stage4/STAGE4_REPORT.md`](results/stage4/STAGE4_REPORT.md).

## Repository layout

```
patches/redis-7.2.17-agelfu.patch   the change, as a unified diff against Redis 7.2.17
scripts/apply_agelfu_patch.py       applies the same 17 edits; refuses to half-apply
scripts/plot_figures.py             statistics (paired t-test + Holm, Wilcoxon) and Fig. 2-6
scripts/draw_methodology_flowchart.py  Fig. 1 (methodology and architecture)
scripts/stage2/                     libCacheSim reproduction of the base paper (Stage 2)
tests/agelfu.tcl                    8 Redis test-suite cases for the new policy
tests/check_sizes.sh                static asserts: robj = 16 B, burst table = 16 KB
benchmarks/run_experiments.py       benchmark harness (fresh redis-server per run)
benchmarks/workloads.py             seeded workload generators + Twitter trace reader
benchmarks/resp_client.py           dependency-free pipelined RESP2 client
results/stage2/                     reproduction: raw logs, CSVs, report
results/stage3/                     build diff stat, stock test-suite and new-test logs
results/stage4/                     raw CSVs (main, cachesweep, window, concurrency),
                                    summary tables, simulator logs, STAGE4_REPORT.md
figures/                            Fig. 1-6, 300 DPI PNG + vector PDF
docs/HOW_IT_WORKS.md                design walk-through and limitations
docs/REFERENCES_VERIFIED.md         how each of the 20 references was verified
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

## Reproduce

### 1. Build Redis 7.2.17 with the patch (Linux or WSL2)

```bash
sudo apt-get install -y build-essential tcl pkg-config git python3
git clone --branch 7.2.17 --depth 1 https://github.com/redis/redis.git ~/seg2102/redis
cd ~/seg2102/redis
git apply /path/to/group6-redis-agelfu/patches/redis-7.2.17-agelfu.patch
#   (equivalent: python3 /path/to/group6-redis-agelfu/scripts/apply_agelfu_patch.py .)
make -j"$(nproc)"
./src/redis-server --version          # Redis server v=7.2.17 ...
```

Redis warns at start-up unless memory overcommit is enabled, because otherwise a background save can fail under memory pressure. The benchmark harness sets this itself when run as root; otherwise run it once:

```bash
sudo sysctl vm.overcommit_memory=1
```

### 2. Run the tests

```bash
cd ~/seg2102/redis
bash /path/to/group6-redis-agelfu/tests/check_sizes.sh .        # static size asserts
cp /path/to/group6-redis-agelfu/tests/agelfu.tcl tests/unit/agelfu.tcl
./runtest --single unit/agelfu --clients 1                        # 8 new tests
./runtest --single unit/maxmemory --single unit/info --single unit/keyspace --clients 8
```

The expected output is `All tests passed`. Our logs are in `results/stage3/`.

### 3. Try the policy by hand

```bash
./src/redis-server --maxmemory 50mb --maxmemory-policy allkeys-agelfu \
    --agelfu-burst-window 1024 --agelfu-age-factor 50
redis-cli INFO stats | grep agelfu     # agelfu_skipped_promotions, agelfu_age_penalties
```

- `agelfu-burst-window` is counted in key lookups. 0 disables the burst filter.
- `agelfu-age-factor` is an integer percent: 50 means 0.5, and 0 disables the age guard. Redis 7.2 has no floating-point config type.

### 4. Benchmarks (about 25 min with 4 parallel workers)

The Twitter workload needs `cluster50.oracleGeneral.zst` from the public CMU PDL dataset (https://ftp.pdl.cmu.edu/pub/datasets/twemcacheWorkload/cacheDatasets/twitter/). The trace is not redistributed here.

```bash
cd /path/to/group6-redis-agelfu
export REDIS_SERVER=~/seg2102/redis/src/redis-server
export TWITTER_TRACE=/path/to/cluster50.oracleGeneral.zst
python3 benchmarks/run_experiments.py all --out results/stage4      # resumable
# Optional: smoke test first
python3 benchmarks/run_experiments.py main --limit 3 --out /tmp/smoke
```

Every run starts a fresh server. Seed *i* produces the same request sequence for every method, so the comparisons are paired. Every cache hit is checked against the expected value.

### 5. Statistics and figures

```bash
pip install numpy scipy pandas matplotlib
python scripts/plot_figures.py results/stage4 figures
python scripts/draw_methodology_flowchart.py figures
```

### 6. Stage 2 base-paper reproduction (optional)

This step needs the authors' simulator, which we do **not** redistribute:
- Clone `https://github.com/cacheMon/Lazy-Promotions` (we used commit `7e503984e41994f03880a12153b86827aaf7e680`) into a local, git-ignored `external_baselines/` folder.
- Build `simulator/`, then follow `scripts/stage2/run_stage2_sims.sh`.

Exact provenance and results are in `results/stage2/stage2_reproduction_report.md`.

## Licences and attribution

- **Our code** (the patch, scripts, tests, benchmark harness, figures and documentation) is released under the BSD 3-Clause licence in [`LICENSE`](LICENSE), the same licence as Redis 7.2.17, which the patch modifies.
- **Redis 7.2.17** is BSD-3-Clause (© Redis Ltd. and contributors). Only our diff is included here, not the Redis source tree.
- **Base paper.** Q. Chen, M. H. M. Al-Araby, Z. Qiu, Z. Chen, R. Vinayak, and J. Yang, "Demystifying and Improving Lazy Promotion in Cache Eviction," *PVLDB* 19(4):549–562, 2025, is licensed **CC BY-NC-ND 4.0**. Its artifact (`cacheMon/Lazy-Promotions`, simulator under GPLv3) and libCacheSim (Apache-2.0) were used only locally to reproduce published numbers, and are **not included or redistributed** here (`external_baselines/` is git-ignored). Our D-FR and AGE adaptations are independent re-implementations inside Redis, written from the paper's description.
- **Twitter cache traces** come from J. Yang, Y. Yue and K. V. Rashmi, *ACM TOS* 17(3), 2021, and are distributed by CMU PDL. They are not redistributed here.
- Bringing lazy-promotion-style eviction to Redis was first suggested in Redis GitHub Discussion #12340 (June 2023, https://github.com/redis/redis/discussions/12340). That thread proposed a FIFO-based policy (QD-LP / S3-FIFO); a maintainer replied that lazy promotion might be possible without much memory or performance cost. No implementation or evaluation followed. Our design is different: it keeps Redis's sampled eviction pool and adds no per-key metadata.
