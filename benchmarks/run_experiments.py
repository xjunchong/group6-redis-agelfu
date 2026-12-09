#!/usr/bin/env python3
"""Group 6 Stage 4 benchmark harness: drives a real Redis 7.2.17 server
(patched with allkeys-agelfu) over localhost TCP.

Experiments (each writes one raw CSV row per run to results/stage4/):
  main        7 methods x 5 workloads x 5 seeds, cache = 10% of working set
  cachesweep  4 methods x 2 workloads x cache {1,5,20}% x 5 seeds (10% comes from main)
  window      agelfu burst-window {16, 4096} x 3 workloads x 5 seeds (0 and 5% come from main)
  concurrency 4 methods x {1,8,16,32} clients x 5 seeds, depth-1 requests, latency per op

Every run starts a fresh redis-server (no persistence), replays a seeded
request sequence with the look-aside pattern (GET; on a miss, SET), discards
the first 20% as warm-up, and checks every hit's value (integrity).
Usage:  python3 run_experiments.py {calibrate,main,cachesweep,window,concurrency,all}
"""
import argparse, csv, json, multiprocessing as mp, os, statistics, subprocess, sys, time
from array import array
from functools import lru_cache

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import workloads as wl
from resp_client import RespClient, RespError

REDIS = os.path.expanduser(os.environ.get("REDIS_SERVER", "~/seg2102/redis/src/redis-server"))
TRACE = os.environ.get("TWITTER_TRACE", "/mnt/c/Users/User/seg2102_dl/traces/cluster50.oracleGeneral.zst")
VALUE_SIZE = 100          # bytes per value (fixed, like --ignore-obj-size in the simulator)
WARMUP = 0.20             # fraction of each request sequence used only to warm the cache
BATCH = 64                # pipelined GETs per round trip in the hit-ratio experiments
TWITTER_REQ = 1_000_000   # Twitter cluster50 prefix length (301,874 unique keys)
CLK = os.sysconf("SC_CLK_TCK")

# name -> redis config. "dfr" = burst window of 5% of the cache size in keys,
# i.e. D-FR's default delay ratio (0.05) from Chen et al.
METHODS = {
    "lru5":         {"label": "LRU k=5 (default)",       "maxmemory-policy": "allkeys-lru", "maxmemory-samples": 5},
    "lfu":          {"label": "LFU (default)",           "maxmemory-policy": "allkeys-lfu", "maxmemory-samples": 5},
    "random":       {"label": "Random (default)",        "maxmemory-policy": "allkeys-random", "maxmemory-samples": 5},
    "lru16":        {"label": "LRU k=16 (tuned, [1])",   "maxmemory-policy": "allkeys-lru", "maxmemory-samples": 16},
    "agelfu":       {"label": "AgeLFU full (proposed)",  "maxmemory-policy": "allkeys-agelfu", "maxmemory-samples": 5,
                     "agelfu-burst-window": "dfr", "agelfu-age-factor": 50},
    "agelfu_age":   {"label": "AgeLFU age-guard only",   "maxmemory-policy": "allkeys-agelfu", "maxmemory-samples": 5,
                     "agelfu-burst-window": 0, "agelfu-age-factor": 50},
    "agelfu_burst": {"label": "AgeLFU burst-filter only", "maxmemory-policy": "allkeys-agelfu", "maxmemory-samples": 5,
                     "agelfu-burst-window": "dfr", "agelfu-age-factor": 0},
}
WORKLOADS = ["zipf0.8", "zipf1.0", "phase", "burst", "twitter"]


# --------------------------------------------------------------------------- helpers
def value_of(k):
    return (b"%d|" % k).ljust(VALUE_SIZE, b"x")


def get_cmd(k):
    key = b"k%d" % k
    return b"*2\r\n$3\r\nGET\r\n$%d\r\n%s\r\n" % (len(key), key)


def set_cmd(k):
    key, val = b"k%d" % k, value_of(k)
    return b"*3\r\n$3\r\nSET\r\n$%d\r\n%s\r\n$%d\r\n%s\r\n" % (len(key), key, len(val), val)


def pct(sorted_vals, p):
    if not sorted_vals:
        return float("nan")
    i = min(len(sorted_vals) - 1, max(0, int(round(p / 100 * len(sorted_vals))) - 1))
    return sorted_vals[i]


def cpu_seconds(pid):
    with open(f"/proc/{pid}/stat") as f:
        fields = f.read().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / CLK  # utime + stime


class Server:
    """One fresh redis-server process per run (no RDB/AOF, so no disk I/O)."""
    def __init__(self, port, conf):
        args = [REDIS, "--port", str(port), "--bind", "127.0.0.1", "--save", "", "--appendonly", "no",
                "--daemonize", "no", "--protected-mode", "no", "--logfile", ""]
        for k, v in conf.items():
            args += ["--" + k, str(v)]
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.port = port
        for _ in range(200):
            try:
                c = RespClient(port=port); c.execute("PING"); c.close(); return
            except OSError:
                time.sleep(0.02)
        raise RuntimeError("redis-server did not start on port %d" % port)

    def stop(self):
        self.proc.terminate()
        self.proc.wait(timeout=10)


@lru_cache(maxsize=12)
def workload_ids(name, seed, n_req):
    if name == "zipf0.8":
        return wl.stationary(seed, n_req, 0.8)
    if name == "zipf1.0":
        return wl.stationary(seed, n_req, 1.0)
    if name == "phase":
        return wl.phase_shift(seed, n_req, 1.0)
    if name == "burst":
        return wl.burst_injected(seed, n_req)
    if name == "twitter":  # fixed trace: the 5 runs differ only in Redis's own sampling and timing
        return wl.twitter_prefix(TRACE, TWITTER_REQ)
    raise ValueError(name)


def working_set(name, meta):
    return meta["unique"] if name == "twitter" else wl.N_KEYS


def method_conf(method, cache_keys, per_key, empty, ratio_override=None):
    m = METHODS[method]
    conf = {k: v for k, v in m.items() if k != "label"}
    if conf.get("agelfu-burst-window") == "dfr":
        conf["agelfu-burst-window"] = max(1, round(0.05 * cache_keys))
    conf["maxmemory"] = int(empty + cache_keys * per_key)
    return conf


# --------------------------------------------------------------------------- one hit-ratio run
def replay(cli, ids, start, end, stats, measure):
    """Look-aside replay of ids[start:end] in pipelined batches."""
    rtts = stats["rtt_ms"]
    for i in range(start, end, BATCH):
        chunk = ids[i:min(i + BATCH, end)]
        t0 = time.perf_counter()
        replies = cli.pipeline(b"".join(map(get_cmd, chunk)), len(chunk))
        misses = []
        for k, r in zip(chunk, replies):
            if r is None:
                misses.append(k)
            elif r != value_of(k):
                stats["corrupt"] += 1          # integrity check on every hit
        stats["all_misses"] += len(misses)       # whole run, incl. warm-up (matches the simulator)
        stats["all_hits"] += len(chunk) - len(misses)
        if misses:
            for r in cli.pipeline(b"".join(map(set_cmd, misses)), len(misses)):
                if isinstance(r, RespError):
                    stats["set_errors"] += 1
        if measure:
            rtts.append((time.perf_counter() - t0) * 1000)
            stats["hits"] += len(chunk) - len(misses)
            stats["misses"] += len(misses)


def run_hit(job):
    exp, wname, method, seed, ratio, n_req, calib = job
    port = 7100 + mp.current_process()._identity[0] if mp.current_process()._identity else 7100
    ids, meta = workload_ids(wname, seed, n_req if wname != "twitter" else TWITTER_REQ)
    ws = working_set(wname, meta)
    cache_keys = max(1, int(ratio * ws))
    conf = method_conf(method, cache_keys, calib["per_key"], calib["empty"])
    srv = Server(port, conf)
    try:
        cli = RespClient(port=port)
        stats = {"hits": 0, "misses": 0, "corrupt": 0, "set_errors": 0, "rtt_ms": [], "all_hits": 0, "all_misses": 0}
        n = len(ids)
        w = int(WARMUP * n)
        replay(cli, ids, 0, w, stats, measure=False)
        i0, c0, t0 = cli.info(), cpu_seconds(srv.proc.pid), time.perf_counter()
        shift = meta.get("shift_at")
        if shift and shift > w:  # phase-shift: also report the hit ratio after the shift
            replay(cli, ids, w, shift, stats, measure=True)
            pre = dict(hits=stats["hits"], misses=stats["misses"])
            replay(cli, ids, shift, n, stats, measure=True)
            post_hits, post_miss = stats["hits"] - pre["hits"], stats["misses"] - pre["misses"]
        else:
            replay(cli, ids, w, n, stats, measure=True)
            post_hits = post_miss = None
        wall = time.perf_counter() - t0
        i1, c1 = cli.info(), cpu_seconds(srv.proc.pid)
        cli.close()
    finally:
        srv.stop()
    ops = stats["hits"] + stats["misses"]
    r = sorted(stats["rtt_ms"])
    return {
        "experiment": exp, "workload": wname, "method": method, "label": METHODS[method]["label"],
        "seed": seed, "cache_ratio": ratio, "cache_keys": cache_keys, "working_set": ws,
        "burst_window": conf.get("agelfu-burst-window", ""), "age_factor": conf.get("agelfu-age-factor", ""),
        "maxmemory": conf["maxmemory"], "requests_total": n, "requests_measured": ops,
        "hit_ratio": stats["hits"] / ops * 100, "miss_ratio": stats["misses"] / ops * 100,
        "miss_ratio_incl_warmup": stats["all_misses"] / (stats["all_hits"] + stats["all_misses"]) * 100,
        "post_shift_hit_ratio": (post_hits / (post_hits + post_miss) * 100) if post_hits is not None else "",
        "throughput_ops": ops / wall, "batch_rtt_mean_ms": statistics.fmean(r), "batch_rtt_p95_ms": pct(r, 95),
        "batch_rtt_p99_ms": pct(r, 99), "server_cpu_pct": (c1 - c0) / wall * 100,
        "used_memory_mb": i1["used_memory"] / 2**20, "evicted_keys": i1["evicted_keys"] - i0["evicted_keys"],
        "agelfu_skipped_promotions": i1["agelfu_skipped_promotions"] - i0["agelfu_skipped_promotions"],
        "agelfu_age_penalties": i1["agelfu_age_penalties"] - i0["agelfu_age_penalties"],
        "server_keyspace_misses": i1["keyspace_misses"] - i0["keyspace_misses"],
        "corrupt_values": stats["corrupt"], "set_errors": stats["set_errors"], "wall_s": wall,
    }


# --------------------------------------------------------------------------- concurrency run
def _conc_worker(port, seed, duration, q, ready, start):
    """One client process: depth-1 look-aside requests, latency per request.
    The request sequence is generated BEFORE the timed phase starts."""
    ids, _ = wl.stationary(seed, 150_000, 1.0)
    cli = RespClient(port=port)
    lat = array("f"); hits = misses = corrupt = 0
    ready.put(1)
    start.wait()
    end = time.perf_counter() + duration
    i = 0
    while time.perf_counter() < end:
        k = ids[i % len(ids)]; i += 1
        t0 = time.perf_counter_ns()
        v = cli.pipeline(get_cmd(k), 1)[0]
        if v is None:
            misses += 1
            cli.pipeline(set_cmd(k), 1)
        else:
            hits += 1
            corrupt += v != value_of(k)
        lat.append((time.perf_counter_ns() - t0) / 1e6)
    cli.close()
    q.put((hits, misses, corrupt, lat.tobytes()))


def run_conc(method, n_clients, seed, calib, duration, port=7300):
    cache_keys = int(0.10 * wl.N_KEYS)
    conf = method_conf(method, cache_keys, calib["per_key"], calib["empty"])
    srv = Server(port, conf)
    try:
        cli = RespClient(port=port)
        warm, _ = wl.stationary(seed, 200_000, 1.0)
        replay(cli, warm, 0, len(warm), {"hits": 0, "misses": 0, "corrupt": 0, "set_errors": 0, "rtt_ms": [],
                                         "all_hits": 0, "all_misses": 0}, False)
        q, ready, start = mp.Queue(), mp.Queue(), mp.Event()
        procs = [mp.Process(target=_conc_worker, args=(port, seed * 1000 + j, duration, q, ready, start))
                 for j in range(n_clients)]
        for p in procs: p.start()
        for _ in procs: ready.get()          # every client has its sequence and a connection
        i0, c0 = cli.info(), cpu_seconds(srv.proc.pid)
        t0 = time.perf_counter()
        start.set()
        res = [q.get() for _ in procs]
        for p in procs: p.join()
        wall = time.perf_counter() - t0
        i1, c1 = cli.info(), cpu_seconds(srv.proc.pid)
        cli.close()
    finally:
        srv.stop()
    hits = sum(r[0] for r in res); misses = sum(r[1] for r in res); corrupt = sum(r[2] for r in res)
    lat = array("f")
    for r in res:
        lat.frombytes(r[3])
    lat = sorted(lat)
    ops = hits + misses
    return {
        "experiment": "concurrency", "workload": "zipf1.0", "method": method, "label": METHODS[method]["label"],
        "seed": seed, "clients": n_clients, "cache_ratio": 0.10, "duration_s": duration,
        "requests_measured": ops, "hit_ratio": hits / ops * 100, "miss_ratio": misses / ops * 100,
        "throughput_ops": ops / wall, "lat_mean_ms": statistics.fmean(lat), "lat_p50_ms": pct(lat, 50),
        "lat_p95_ms": pct(lat, 95), "lat_p99_ms": pct(lat, 99), "server_cpu_pct": (c1 - c0) / wall * 100,
        "used_memory_mb": i1["used_memory"] / 2**20, "evicted_keys": i1["evicted_keys"] - i0["evicted_keys"],
        "agelfu_skipped_promotions": i1["agelfu_skipped_promotions"] - i0["agelfu_skipped_promotions"],
        "agelfu_age_penalties": i1["agelfu_age_penalties"] - i0["agelfu_age_penalties"],
        "corrupt_values": corrupt, "wall_s": wall,
    }


# --------------------------------------------------------------------------- calibration
def calibrate(out):
    """Measure Redis bytes per cached key (100-byte value) so that maxmemory
    can be set to an exact fraction of the working set."""
    srv = Server(7099, {"maxmemory": 0})
    try:
        cli = RespClient(port=7099)
        empty = cli.info("memory")["used_memory"]
        n = 50_000
        for i in range(0, n, 500):
            cli.pipeline(b"".join(set_cmd(k) for k in range(i, i + 500)), 500)
        full = cli.info("memory")["used_memory"]
        cli.close()
    finally:
        srv.stop()
    calib = {"empty": empty, "per_key": (full - empty) / n, "value_size": VALUE_SIZE,
             "redis": subprocess.run([REDIS, "--version"], capture_output=True, text=True).stdout.strip()}
    with open(os.path.join(out, "calibration.json"), "w") as f:
        json.dump(calib, f, indent=2)
    print("calibration:", calib)
    return calib


# --------------------------------------------------------------------------- experiment plans
def plan(exp, seeds, n_req):
    jobs = []
    if exp == "main":
        for w in WORKLOADS:
            for s in seeds:
                for m in METHODS:
                    jobs.append(("main", w, m, s, 0.10, n_req))
    elif exp == "cachesweep":
        for w in ["phase", "twitter"]:
            for ratio in [0.01, 0.05, 0.20]:
                for s in seeds:
                    for m in ["lru5", "lru16", "lfu", "agelfu"]:
                        jobs.append(("cachesweep", w, m, s, ratio, n_req))
    elif exp == "window":
        for w in ["burst", "phase", "zipf1.0"]:
            for win in [16, 4096]:
                for s in seeds:
                    jobs.append(("window", w, "agelfu", s, 0.10, n_req, win))
    return jobs


def done_keys(path):
    if not os.path.exists(path):
        return set()
    with open(path) as f:
        return {(r["workload"], r["method"], r["seed"], r["cache_ratio"], str(r.get("burst_window", "")))
                for r in csv.DictReader(f)}


def append_row(path, row):
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)


def run_window(job):
    """Window sweep: the full method with a fixed burst window."""
    exp, w, m, s, ratio, n_req, win, calib = job
    saved = METHODS["agelfu"]["agelfu-burst-window"]
    METHODS["agelfu"]["agelfu-burst-window"] = win
    try:
        return run_hit((exp, w, m, s, ratio, n_req, calib))
    finally:
        METHODS["agelfu"]["agelfu-burst-window"] = saved


def run_job(job):
    return run_window(job) if job[0] == "window" else run_hit(job)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("experiment", choices=["calibrate", "main", "cachesweep", "window", "concurrency", "all"])
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "results", "stage4"))
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--requests", type=int, default=1_000_000, help="requests per synthetic run")
    ap.add_argument("--workers", type=int, default=4, help="hit-ratio runs executed in parallel")
    ap.add_argument("--duration", type=float, default=3.0, help="seconds per concurrency run")
    ap.add_argument("--limit", type=int, default=0, help="run only the first N jobs (smoke test)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    try:
        subprocess.run(["sysctl", "-w", "vm.overcommit_memory=1"], check=True, capture_output=True)
    except Exception:
        print("note: could not set vm.overcommit_memory=1 (needs root); persistence is off, so this is harmless")
    calib_path = os.path.join(a.out, "calibration.json")
    calib = calibrate(a.out) if a.experiment == "calibrate" or not os.path.exists(calib_path) else json.load(open(calib_path))
    if a.experiment == "calibrate":
        return
    seeds = list(range(1, a.seeds + 1))
    exps = ["main", "cachesweep", "window", "concurrency"] if a.experiment == "all" else [a.experiment]
    for exp in exps:
        path = os.path.join(a.out, f"{exp}.csv")
        t0 = time.time()
        if exp == "concurrency":
            done = {(r["method"], r["seed"], r["clients"]) for r in csv.DictReader(open(path))} if os.path.exists(path) else set()
            jobs = [(m, c, s) for c in [1, 8, 16, 32] for s in seeds for m in ["lru5", "lru16", "lfu", "agelfu"]
                    if (m, str(s), str(c)) not in done]
            if a.limit: jobs = jobs[:a.limit]
            for i, (m, c, s) in enumerate(jobs, 1):
                row = run_conc(m, c, s, calib, a.duration)
                append_row(path, row)
                print(f"[{exp} {i}/{len(jobs)}] {m} clients={c} seed={s} ops/s={row['throughput_ops']:.0f} "
                      f"p95={row['lat_p95_ms']:.3f}ms hit={row['hit_ratio']:.2f}% corrupt={row['corrupt_values']}", flush=True)
        else:
            done = done_keys(path)
            jobs = []
            for j in plan(exp, seeds, a.requests):
                win = str(j[6]) if exp == "window" else None
                key = (j[1], j[2], str(j[3]), str(j[4]))
                if any(d[:4] == key and (win is None or d[4] == win) for d in done):
                    continue
                jobs.append(j + (calib,))
            if a.limit: jobs = jobs[:a.limit]
            with mp.Pool(a.workers, maxtasksperchild=20) as pool:
                for i, row in enumerate(pool.imap_unordered(run_job, jobs), 1):
                    append_row(path, row)
                    print(f"[{exp} {i}/{len(jobs)}] {row['workload']} {row['method']} seed={row['seed']} "
                          f"ratio={row['cache_ratio']} hit={row['hit_ratio']:.2f}% ops/s={row['throughput_ops']:.0f} "
                          f"evicted={row['evicted_keys']} corrupt={row['corrupt_values']} wall={row['wall_s']:.1f}s", flush=True)
        print(f"== {exp} finished in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    mp.set_start_method("fork")
    main()
