# Demo segments

Short scripts that rerun the key evidence for the report, one segment at a time. Each command is printed as a
prompt line, then executed for real. Nothing under `results/` or `figures/` is changed.

| Segment | Command | Time | Shows |
|---|---|---|---|
| 1 | `bash demo/seg1_environment.sh` | ~35 s | CPU, memory, OS, gcc, Python, Redis versions |
| 2 | `bash demo/seg2_patch_build.sh` | ~1.5 min | patch applies to pristine Redis 7.2.17, build, `sizeof(robj) == 16` |
| 3 | `bash demo/seg3_tests.sh` | ~1.5 min | 8 new Tcl tests and 80 stock Redis tests pass |
| 4 | `bash demo/seg4_stage2_repro.sh` | ~40 s | Stage 2 reproduction vs published values; live simulator run (Fig. 6) |
| 5 | `bash demo/seg5_live_redis.sh` | ~1 min | allkeys-agelfu inside a running server; live LRU vs LFU vs AgeLFU (burst) |
| 6 | `powershell -File demo\seg6_analysis.ps1` | ~40 s | analysis rerun identical, figures byte-identical, Tables II–IV |
| 7 | `bash demo/seg7_integrity.sh` | ~25 s | 405 stored runs, 0 corrupted values, harness log, calibration |

Segments 1–5 and 7 run in WSL from the repository root. Segment 6 runs in Windows PowerShell. Run segment 2 before 3 and 5.

Paths can be overridden with environment variables: `BUILD` (patched Redis tree, default `~/seg2102/shot_build`),
`PRISTINE` (pristine Redis 7.2.17 checkout), `SIM` (libCacheSim `cachesim` binary) and `PREFIX_TRACE`
(first million Twitter cluster50 requests). `PAUSE=0` removes the pauses between commands.

`demo/demo_live.py <workload> <seed> <policy...>` replays one workload through real Redis with the same harness
code as the experiment, and prints each result beside the stored run for the same workload, policy and seed.
