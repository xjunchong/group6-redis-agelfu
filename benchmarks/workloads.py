"""Workload generators. Every generator is deterministic for a given seed,
so run i of every method replays exactly the same request sequence
(this is what makes the per-seed comparisons *paired*)."""
import itertools
import random
import struct
from array import array

N_KEYS = 100_000          # working set of the synthetic workloads (keys)


def _zipf_cum(n, alpha):
    return list(itertools.accumulate(1.0 / (i ** alpha) for i in range(1, n + 1)))


def zipf_ids(rng, n_req, n_keys, alpha, perm=None):
    """n_req key ids drawn from Zipf(alpha) over n_keys keys. `perm` maps
    popularity rank -> key id, so the hottest keys are not simply 0, 1, 2..."""
    if perm is None:
        perm = list(range(n_keys))
        rng.shuffle(perm)
    cum = _zipf_cum(n_keys, alpha)
    ranks = rng.choices(range(n_keys), cum_weights=cum, k=n_req)
    return array("I", (perm[r] for r in ranks))


def stationary(seed, n_req, alpha):
    rng = random.Random(seed)
    return zipf_ids(rng, n_req, N_KEYS, alpha), {}


def phase_shift(seed, n_req, alpha=1.0):
    """Zipf traffic whose hot set is replaced by an unrelated one halfway
    through: keys that were hot in phase 1 receive (almost) no traffic in
    phase 2. Tests whether old frequency counters keep stale keys alive."""
    rng = random.Random(seed)
    half = n_req // 2
    a = zipf_ids(rng, half, N_KEYS, alpha)
    b = zipf_ids(rng, n_req - half, N_KEYS, alpha)  # new random rank->key mapping
    a.extend(b)
    return a, {"shift_at": half}


def burst_injected(seed, n_req, alpha=0.9, seg=160, burst_len=32):
    """Zipf base traffic; in every segment of `seg` requests, `burst_len`
    requests (20%) go to one brand-new ephemeral key that is never requested
    again. Ephemeral keys get ~31 hits in a short burst, which inflates LFU
    counters, then they only pollute the cache."""
    rng = random.Random(seed)
    base_per_seg = seg - burst_len
    n_seg = n_req // seg
    base = zipf_ids(rng, n_seg * base_per_seg, N_KEYS, alpha)
    out = array("I")
    eph = N_KEYS  # ephemeral ids start after the stable key space
    bi = 0
    for _ in range(n_seg):
        slots = [False] * seg
        for p in rng.sample(range(seg), burst_len):
            slots[p] = True
        for is_burst in slots:
            if is_burst:
                out.append(eph)
            else:
                out.append(base[bi]); bi += 1
        eph += 1
    return out, {"ephemeral_keys": eph - N_KEYS}


_REC = struct.Struct("<IQIq")  # libCacheSim oracleGeneral record


def twitter_prefix(path, n_req):
    """First n_req requests of a Twitter oracleGeneral trace, object ids
    remapped to dense ints 0..U-1 (sizes ignored, as in Stage 2)."""
    from compression import zstd  # Python 3.14 standard library
    with zstd.open(path, "rb") as f:
        data = f.read(_REC.size * n_req)
    dense, out = {}, array("I")
    for off in range(0, len(data), _REC.size):
        oid = _REC.unpack_from(data, off)[1]
        out.append(dense.setdefault(oid, len(dense)))
    return out, {"unique": len(dense)}


def write_oracle_bin(path, trace_path, n_req):
    """Write the same prefix as an uncompressed oracleGeneral file so the
    libCacheSim simulator replays exactly the requests Redis sees."""
    from compression import zstd
    with zstd.open(trace_path, "rb") as f:
        data = f.read(_REC.size * n_req)
    with open(path, "wb") as g:
        g.write(data)
