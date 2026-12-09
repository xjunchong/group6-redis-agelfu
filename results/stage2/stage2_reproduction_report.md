# Stage 2: Base-paper reproduction in libCacheSim (Group 6, 8 Dec 2026)

## Setup
| Item | Value |
|---|---|
| Simulator | `cachesim`, built from `cacheMon/Lazy-Promotions/simulator` at commit `7e503984e41994f03880a12153b86827aaf7e680`. Built with GCC 15.2 in Release mode, without tcmalloc |
| Upstream libCacheSim (cloned for reference, not used for these runs) | `1a1a11a/libCacheSim` at commit `9fb64effd98517b3939f64b1da806be0ade518fa` (Apache-2.0) |
| Licences | Paper: CC BY-NC-ND 4.0. `Lazy-Promotions/simulator/LICENSE`: GPLv3. The repo has no top-level licence. Both repos are kept locally in `~/seg2102/external_baselines` (WSL) and are **not redistributed** |
| Traces | Twitter `cluster10`, `cluster26`, `cluster50` (`oracleGeneral.zst`) from `ftp.pdl.cmu.edu/pub/datasets/twemcacheWorkload/cacheDatasets/twitter/`. Sizes 861 MB / 822 MB / 1,096 MB; byte counts match the server. Request counts: 139,150,615 / 156,594,627 / 139,655,585 |
| Why these traces | These are the three smallest full Twitter KV traces for which the artifact ships the authors' own per-trace results (`scripts/data/lazy_promotions_data.tar.gz`). That lets us compare like for like on the same trace and cache size, not only against averages read off the figures |
| Cache size | The authors' cache size for each trace: 695,612 / 122,310 / 26,609 objects. `--ignore-obj-size 1`, as in the artifact README |
| Algorithms | LRU, FIFO, FR (`clock n-bit-counter=1`), Random-LRU k = 4, **5**, 8, **16**, D-FR (`delay-ratio=0.05`, paper default), AGE (`scaler=0.5` as in Fig. 11, and `0.4` as in the README) |
| Repeats | The simulator seeds its RNG from `time(NULL)` (`bin/cachesim/sim.c:16`), so each Random-LRU setting was run 3 times with starts 3 s apart. The other policies are deterministic and were run once |
| Resources | Up to 12 runs in parallel on 12 threads, within 7.4 GiB of WSL RAM. Throughput (MQPS) therefore reflects a loaded machine and is **not** compared with the paper |

## Provenance (exact identifiers)
| Item | Exact value |
|---|---|
| Base paper | Q. Chen et al., PVLDB 19(4):549–562, 2025, doi:10.14778/3785297.3785299 |
| Artifact repo | https://github.com/cacheMon/Lazy-Promotions, commit `7e503984e41994f03880a12153b86827aaf7e680` (6 Jan 2026) |
| libCacheSim repo | https://github.com/1a1a11a/libCacheSim, commit `9fb64effd98517b3939f64b1da806be0ade518fa` (2 Dec 2026). Cloned for reference; the runs used the artifact's own fork in `Lazy-Promotions/simulator` |
| Published per-trace data | `Lazy-Promotions/scripts/data/lazy_promotions_data.tar.gz` (folders `lru`, `fifo`, `clock`, `random_lru`, `delayfr`, `age`) |
| Trace source | https://ftp.pdl.cmu.edu/pub/datasets/twemcacheWorkload/cacheDatasets/twitter/ (`cluster10`, `cluster26`, `cluster50` `.oracleGeneral.zst`; 861,235,477 / 822,265,463 / 1,095,556,692 bytes) |
| AGE scaler | **0.5** (main value, as in the paper's Fig. 11) and **0.4** (the artifact README's example). Both are in the published data |
| D-FR | `delay-ratio=0.05`, `n-bit-counter=1` (paper default; Fig. 11 setting) |
| Command form | `cachesim <trace> oracleGeneral <algo> [-e <params>] <cache_size> --ignore-obj-size 1` |
| `.gitignore` | `group6-redis-agelfu/.gitignore` excludes `external_baselines/`, traces and `*.zst` |

## Discrepancies from the authors' published numbers (complete list)
1. **Random-LRU k=8 on cluster50:** miss ratio 0.5768 (mean of 3 runs) vs 0.5767 published, a difference of +0.0001. The cause is that the simulator seeds its RNG from `time(NULL)`, so the runs are not deterministic.
2. **Random-LRU k=5:** no published value exists (the authors used k = 1, 2, 4, 8, 16, 32, 64, 128). Ours cannot be checked directly. It falls between the published k=4 and k=8 values on every trace, which is consistent.
3. **Throughput (MQPS):** not comparable. Our runs were up to 12 at a time in parallel, on a laptop under WSL2, built without tcmalloc. The paper ran one job per core on servers.
4. **Paper-level claim not reproduced on these traces:** the paper finds AGE removes more promotions than D-FR; here AGE-0.5 removes fewer (see Result 3). This is a difference in *trends*, not a numerical mismatch: on these exact traces our numbers equal the authors' own.

Every other one of the 33 published (trace, policy) values matches exactly: request count, promotion count, and miss ratio to 4 decimals.

## Result 1: exact numerical reproduction
In 33 of 36 (trace, policy) pairs the authors published a value. For all 33:
- the request counts match exactly;
- every deterministic policy matches the published **promotion count exactly**;
- every miss ratio is within **0.0001** of the published value. The only non-zero difference is Random-LRU-8 on cluster50 (0.5768 vs 0.5767), which is consistent with the time-based seed.

Random-LRU k=5 has no published row, because the authors ran k = 1, 2, 4, 8, 16, 32, 64, 128. It is our addition, since k=5 is Redis's default `maxmemory-samples`. Across the 3 runs of each Random-LRU setting, the miss-ratio SD was below the simulator's 4-decimal print resolution (< 0.00005).

## Result 2: reproduced values (miss ratio / promotions)
| Policy | cluster10 | cluster26 | cluster50 |
|---|---|---|---|
| LRU | 0.4999 / 69,589,334 | 0.0790 / 144,230,815 | 0.5697 / 60,088,681 |
| FIFO | 0.4999 / 0 | 0.0799 / 0 | 0.5963 / 0 |
| FR (CLOCK, 1-bit) | 0.4999 / 68,863,004 | 0.0789 / 12,752,282 | 0.5651 / 49,958,216 |
| Random-LRU k=4 | 0.4999 | 0.0790 | 0.5813 |
| **Random-LRU k=5 (Redis default)** | 0.4999 | 0.0789 | **0.5795** |
| Random-LRU k=8 | 0.4999 | 0.0789 | 0.5768 |
| **Random-LRU k=16 (paper's recommendation)** | 0.4999 | 0.0789 | **0.5746** |
| D-FR (δ = 0.05) | 0.4999 / 2 | 0.0792 / 8,890,021 | 0.5624 / 17,997,469 |
| AGE (0.5) | 0.4999 / 0 | 0.0789 / 11,557,632 | 0.5686 / 21,616,226 |
| AGE (0.4) | 0.4999 / 0 | 0.0789 / 9,733,719 | 0.5734 / 18,016,843 |

The simulator reports 0 promotions for Random-LRU and FIFO by design. Random-LRU never reorders a list, but it **does** write an access timestamp on every hit, and Redis does the same with the `robj->lru` write.

## Result 3: the paper's findings checked on our traces
| Paper claim (p549-yang.pdf) | Our evidence | Verdict |
|---|---|---|
| §3.5: Random-LRU's miss ratio falls as k grows; k=16 is about the same as LRU | cluster50: k=4 is +2.04% vs LRU, k=5 +1.72%, k=8 +1.25%, k=16 +0.86% (relative). cluster26: within 0.13% at every k. cluster10: identical | **Trend confirmed.** k=16 still trails LRU by 0.86% on cluster50, so "similar" holds loosely |
| Going from Redis's default k=5 to k=16 helps | cluster50: 0.5795 → 0.5746, i.e. 0.85% fewer misses. No change on the other two traces | **Confirmed, but the gain is small and depends on the workload** |
| §3 summary: lazy promotion (FR) removes most of LRU's promotions without hurting the miss ratio | cluster26: FR keeps 8.8% of LRU's promotions, MR 0.0789 vs 0.0790. cluster50: FR keeps 83.1%, MR −0.8%. cluster10: 99.0% | **Trace-dependent.** Large cut on cluster26, small on cluster50 and cluster10 |
| §5.1: D-FR cuts promotions vs FR (−60% median) and lowers the miss ratio | cluster50: −64.0% promotions, MR −0.48% vs FR. cluster26: −30.3% promotions, MR +0.38% vs FR | **Confirmed on cluster50, partly on cluster26** (fewer promotions, slightly more misses) |
| §5.2: AGE has fewer promotions than FR, with a similar or slightly higher MR | cluster50 AGE-0.5: −56.7% promotions, MR +0.62%. cluster26: −9.4%, MR equal | **Confirmed** |
| §5.2 / Fig. 11: AGE removes *more* promotions than D-FR | AGE-0.5 has *more* promotions than D-FR on both cluster50 (21.6M vs 18.0M) and cluster26 (11.6M vs 8.9M). AGE-0.4 roughly ties D-FR on cluster50 | **Not reproduced on these traces.** The paper's claim is an aggregate over 6,357 traces, so a few traces can differ; we will report this honestly |
| AGE / Fig. 13: a larger factor filters less | Going from 0.4 to 0.5 raises promotions (18.0M → 21.6M on cluster50) and lowers MR (0.5734 → 0.5686) | **Confirmed** |

cluster10 is **insensitive to the policy**: every policy has MR 0.4999, and D-FR/AGE make almost no promotions. Our *hypothesis* (not yet checked against trace statistics) is that misses at this cache size come mostly from first-time and rarely reused keys, so the eviction order hardly matters. It stays in the study as a negative control.

## What this means for Stage 3 and Stage 4
1. **Expect small hit-ratio differences on real Twitter replay.** At the paper's cache sizes the policies differ by about 2% (relative) or less. Our Redis results should therefore lean on the synthetic phase-shift and burst workloads, where LFU's stale retention is actually exercised, and treat the Twitter replay as a realism check. A cache-size sweep (as planned for 1%, 5%, 10%, 20%) is needed to find where the policies diverge.
2. **The Random-LRU k=5 → k=16 gap is real but small** (−0.85% misses on cluster50). The tuned `allkeys-lru k=16` baseline in Table I is justified, and the report should not overstate it.
3. **"Promotion" must be defined honestly for Redis.** In the simulator, Random-LRU has 0 promotions even though it writes on every hit. Under our locked design (decision 2), `allkeys-agelfu` still refreshes `ldt` on every hit. So `agelfu_skipped_promotions` counts **skipped frequency (`logc`) increments**, not skipped memory writes. The Methodology must say exactly this.
4. **D-FR beat AGE on promotion reduction for these traces.** This supports making the D-FR-style burst filter the primary component, and it makes the ablation (burst-only vs age-only) a meaningful test, not a formality.

## Files (`results/stage2/` in the repository)
- `reproduced_raw.csv`: one row per simulator run (54 runs), including wall time.
- `published_vs_reproduced.csv`: per (trace, policy): runs, mean MR, SD, published MR, abs diff, promotions (reproduced vs published), and values relative to LRU.
- `raw_logs/`: the 54 unedited `cachesim` logs.
- `../../scripts/stage2/run_stage2_sims.sh`, `compare_published.py`, `parse_published_artifact.py`: exact commands to rerun.
- `cachesim_summaries/`: the simulator's own one-line summary output for each trace.
- The authors' result tarball, the traces and the simulator source are **not** included (licence and size). The published numbers in the comparison CSV are cited facts from [1] and its artifact.

## Not yet done
- No trace statistics (unique keys, one-hit-wonder ratio) yet, so the cluster10 explanation is still a hypothesis.
- Only the authors' cache size was tested. No cache-size sweep in the simulator yet.
- Simulator throughput was measured under parallel load and is not used.
- WSL could not reach the internet during this stage (Windows could), so the clones and downloads were done from Windows and copied into WSL. This needs fixing before Stage 4 if `pip install` inside WSL is required.
