#!/usr/bin/env python3
"""Apply Group 6's allkeys-agelfu changes to a clean Redis 7.2.17 source tree.

Usage: python3 apply_agelfu_patch.py /path/to/redis
Each edit replaces text that must occur exactly once; otherwise the script
stops without writing anything, so it can never half-apply.
(The same change is also exported as patches/redis-7.2.17-agelfu.patch.)
"""
import sys, pathlib

ROOT = pathlib.Path(sys.argv[1]) / "src"

EDITS = {
"server.h": [
# 1. New policy id. It carries the LFU flag, so all existing LFU code paths apply.
("#define MAXMEMORY_NO_EVICTION (7<<8)\n",
"""#define MAXMEMORY_NO_EVICTION (7<<8)
/* Group 6 (SEG2102): allkeys-agelfu = allkeys-lfu + burst filter + age guard.
 * It sets MAXMEMORY_FLAG_LFU, so every place that checks that flag treats it
 * like allkeys-lfu (24-bit lru field = 16-bit time + 8-bit counter). */
#define MAXMEMORY_ALLKEYS_AGELFU ((8<<8)|MAXMEMORY_FLAG_LFU|MAXMEMORY_FLAG_ALLKEYS)
#define AGELFU_TABLE_SIZE 1024  /* Burst-filter slots (power of two). */
#define AGELFU_AGE_PENALTY 256  /* Added to a stale key's eviction score (> 255). */
#define AGELFU_MIN_AGE_SECS 2   /* Smallest age threshold: the clock ticks once per second. */
"""),
# 2. Compile-time proof that we add zero bytes per key.
("""    int refcount;
    void *ptr;
};
""",
"""    int refcount;
    void *ptr;
};
/* Group 6: allkeys-agelfu must not grow the per-key object header. */
_Static_assert(sizeof(struct redisObject) == 16, "robj must stay 16 bytes");
/* Group 6: one burst-filter slot (lives in the global server struct, not per key). */
typedef struct agelfuSlot {
    uint64_t key_hash;          /* 64-bit hash of the key last promoted in this slot */
    uint64_t last_seen_req_id;  /* Value of server.agelfu_req_id at that promotion */
} agelfuSlot;
"""),
# 3. Global knobs and state.
("""    int lfu_decay_time;             /* LFU counter decay factor. */
""",
"""    int lfu_decay_time;             /* LFU counter decay factor. */
    /* Group 6: allkeys-agelfu knobs and state (global, never per key). */
    int agelfu_burst_window;        /* Burst window in key lookups; 0 = burst filter off */
    int agelfu_age_factor;          /* Age factor in percent (50 = 0.5); 0 = age guard off */
    unsigned long long agelfu_req_id; /* Logical clock: key lookups seen so far */
    agelfuSlot agelfu_table[AGELFU_TABLE_SIZE]; /* Direct-mapped burst table, 16 KB */
"""),
# 4. Counters shown in INFO stats.
("""    long long stat_keyspace_misses; /* Number of failed lookups of keys */
""",
"""    long long stat_keyspace_misses; /* Number of failed lookups of keys */
    long long stat_agelfu_skipped_promotions; /* Group 6: counter increments skipped as bursts */
    long long stat_agelfu_age_penalties;      /* Group 6: sampled keys found stale by the age guard */
"""),
# 5. Prototypes used across files.
("unsigned long LFUGetTimeInMinutes(void);\n",
"""unsigned long LFUGetTimeInMinutes(void);
unsigned long LFUTimeElapsed(unsigned long ldt);   /* Group 6: used before its definition */
long long getInstantaneousMetric(int metric);      /* Group 6: read in evict.c */
"""),
],

"evict.c": [
# 6. Age-guard threshold, then the penalty inside the sampling loop.
("""void evictionPoolPopulate(int dbid, dict *sampledict, dict *keydict, struct evictionPoolEntry *pool) {
    int j, k, count;
    dictEntry *samples[server.maxmemory_samples];
""",
"""/* Group 6: age-guard threshold in seconds for allkeys-agelfu (0 = guard off).
 * Chen et al. (PVLDB 2025, AGE) use  factor * cache_size / miss_ratio  measured
 * in requests: a fraction of how long a key normally survives in the cache.
 * Redis keeps time in seconds, so we divide by the current request rate:
 *     threshold = factor * keys / (miss_ratio * ops_per_sec)   seconds. */
static unsigned long long agelfuAgeThreshold(void) {
    if (server.maxmemory_policy != MAXMEMORY_ALLKEYS_AGELFU || server.agelfu_age_factor == 0)
        return 0;
    long long hits = server.stat_keyspace_hits, misses = server.stat_keyspace_misses;
    long long ops = getInstantaneousMetric(STATS_METRIC_COMMAND);
    if (misses == 0 || ops <= 0) return 0;  /* No misses or an idle server: nothing is stale. */
    double miss_ratio = (double)misses / (double)(hits + misses);
    double secs = (server.agelfu_age_factor / 100.0) *
                  (double)dbTotalServerKeyCount() / (miss_ratio * (double)ops);
    if (secs < AGELFU_MIN_AGE_SECS) return AGELFU_MIN_AGE_SECS;
    return (unsigned long long)secs;
}

void evictionPoolPopulate(int dbid, dict *sampledict, dict *keydict, struct evictionPoolEntry *pool) {
    int j, k, count;
    dictEntry *samples[server.maxmemory_samples];
    unsigned long long age_threshold = agelfuAgeThreshold(); /* Group 6: once per round */
"""),
("""            idle = 255-LFUDecrAndReturn(o);
""",
"""            idle = 255-LFUDecrAndReturn(o);
            /* Group 6: a key idle for longer than the age threshold is stale.
             * +256 puts it ahead of every non-stale key (whose score is <= 255),
             * while stale keys stay ordered by frequency among themselves. */
            if (age_threshold && LFUTimeElapsed(o->lru >> 8) >= age_threshold) {
                idle += AGELFU_AGE_PENALTY;
                server.stat_agelfu_age_penalties++;
            }
"""),
# 7. Seconds clock under allkeys-agelfu only.
("""unsigned long LFUGetTimeInMinutes(void) {
    return (server.unixtime/60) & 65535;
}
""",
"""unsigned long LFUGetTimeInMinutes(void) {
    /* Group 6: under allkeys-agelfu the same 16 bits count seconds, so the
     * age guard can tell 5 s from 50 s. 65536 s is about 18.2 hours; one wrap
     * is handled by LFUTimeElapsed(). Every other policy still uses minutes. */
    if (server.maxmemory_policy == MAXMEMORY_ALLKEYS_AGELFU)
        return server.unixtime & 65535;
    return (server.unixtime/60) & 65535;
}
"""),
# 8. Keep the decay speed the same: lfu-decay-time is in minutes.
("""    unsigned long num_periods = server.lfu_decay_time ? LFUTimeElapsed(ldt) / server.lfu_decay_time : 0;
""",
"""    unsigned long period = server.lfu_decay_time;
    /* Group 6: lfu-decay-time is in minutes; our clock counts seconds. */
    if (server.maxmemory_policy == MAXMEMORY_ALLKEYS_AGELFU) period *= 60;
    unsigned long num_periods = period ? LFUTimeElapsed(ldt) / period : 0;
"""),
],

"db.c": [
# 9. Burst filter: replaces updateLFU() for allkeys-agelfu.
("""    val->lru = (LFUGetTimeInMinutes()<<8) | counter;
}
""",
"""    val->lru = (LFUGetTimeInMinutes()<<8) | counter;
}

/* Group 6: allkeys-agelfu version of updateLFU().
 * Burst filter (idea from Delayed FIFO-reinsertion, Chen et al. 2025): if this
 * key was promoted fewer than agelfu-burst-window lookups ago, the hit is part
 * of a burst, so its frequency counter is NOT increased. Unlike D-FR we still
 * refresh the access time (ldt), so a key that is hit all the time never looks
 * stale to the age guard. Lookup is O(1): slot = hash & (size-1). Two keys that
 * share a slot overwrite each other; because the full 64-bit hash is compared,
 * that can only cause an extra promotion, never a wrongly skipped one. */
static void agelfuUpdate(robj *key, robj *val) {
    unsigned long counter = LFUDecrAndReturn(val);   /* Apply time decay first. */
    int burst = 0;
    if (server.agelfu_burst_window > 0) {
        uint64_t h = dictGenHashFunction(key->ptr, sdslen(key->ptr));
        agelfuSlot *s = &server.agelfu_table[h & (AGELFU_TABLE_SIZE-1)];
        if (s->key_hash == h &&
            server.agelfu_req_id - s->last_seen_req_id <= (unsigned long long)server.agelfu_burst_window) {
            burst = 1;
        } else {
            s->key_hash = h;                         /* Remember this promotion. */
            s->last_seen_req_id = server.agelfu_req_id;
        }
    }
    if (burst) server.stat_agelfu_skipped_promotions++;
    else counter = LFULogIncr(counter);
    val->lru = (LFUGetTimeInMinutes()<<8) | counter; /* Always refresh ldt. */
}
"""),
("""    dictEntry *de = dictFind(db->dict,key->ptr);
    robj *val = NULL;
    if (de) {
        val = dictGetVal(de);
""",
"""    dictEntry *de = dictFind(db->dict,key->ptr);
    robj *val = NULL;
    /* Group 6: the burst window counts every key lookup, hit or miss. */
    if (server.maxmemory_policy == MAXMEMORY_ALLKEYS_AGELFU) server.agelfu_req_id++;
    if (de) {
        val = dictGetVal(de);
"""),
("""            if (server.maxmemory_policy & MAXMEMORY_FLAG_LFU) {
                updateLFU(val);
""",
"""            if (server.maxmemory_policy == MAXMEMORY_ALLKEYS_AGELFU) {
                agelfuUpdate(key, val);     /* Group 6 */
            } else if (server.maxmemory_policy & MAXMEMORY_FLAG_LFU) {
                updateLFU(val);
"""),
],

"config.c": [
# 10. Policy name and the two runtime knobs.
("""    {"allkeys-lfu",MAXMEMORY_ALLKEYS_LFU},
""",
"""    {"allkeys-lfu",MAXMEMORY_ALLKEYS_LFU},
    {"allkeys-agelfu",MAXMEMORY_ALLKEYS_AGELFU}, /* Group 6 */
"""),
("""    createIntConfig("maxmemory-samples", NULL, MODIFIABLE_CONFIG, 1, INT_MAX, server.maxmemory_samples, 5, INTEGER_CONFIG, NULL, NULL),
""",
"""    createIntConfig("maxmemory-samples", NULL, MODIFIABLE_CONFIG, 1, INT_MAX, server.maxmemory_samples, 5, INTEGER_CONFIG, NULL, NULL),
    /* Group 6: allkeys-agelfu knobs; 0 turns that component off (ablation). */
    createIntConfig("agelfu-burst-window", NULL, MODIFIABLE_CONFIG, 0, INT_MAX, server.agelfu_burst_window, 1024, INTEGER_CONFIG, NULL, NULL),
    createIntConfig("agelfu-age-factor", NULL, MODIFIABLE_CONFIG, 0, 100000, server.agelfu_age_factor, 50, INTEGER_CONFIG, NULL, NULL),
"""),
],

"server.c": [
# 11. Reset with CONFIG RESETSTAT, and report in INFO stats.
("""    server.stat_keyspace_misses = 0;
""",
"""    server.stat_keyspace_misses = 0;
    server.stat_agelfu_skipped_promotions = 0; /* Group 6 */
    server.stat_agelfu_age_penalties = 0;      /* Group 6 */
"""),
("""            "keyspace_misses:%lld\\r\\n"
""",
"""            "keyspace_misses:%lld\\r\\n"
            "agelfu_skipped_promotions:%lld\\r\\n"
            "agelfu_age_penalties:%lld\\r\\n"
"""),
("""            server.stat_keyspace_misses,
""",
"""            server.stat_keyspace_misses,
            server.stat_agelfu_skipped_promotions,
            server.stat_agelfu_age_penalties,
"""),
],
}

new = {}
for fname, edits in EDITS.items():
    text = (ROOT / fname).read_text()
    for old, rep in edits:
        n = text.count(old)
        if n != 1:
            sys.exit(f"ABORT: {fname}: expected 1 match, found {n}:\n{old}")
        text = text.replace(old, rep)
    new[fname] = text
for fname, text in new.items():
    (ROOT / fname).write_text(text)
print("applied", sum(len(e) for e in EDITS.values()), "edits to", ", ".join(EDITS))
