# How `allkeys-agelfu` works: a plain-English guide

This is for all three of us (Chong Xiang Jun, Choong Yuk Kit, Ong Wei Chuan): every line we changed in Redis 7.2.17, what it does, and why. The full diff is in [`patches/redis-7.2.17-agelfu.patch`](../patches/redis-7.2.17-agelfu.patch): **5 files, 100 lines added, 2 lines changed**. Every block we added is marked with the comment `/* Group 6 */`.

---

## 1. Background: how stock Redis LFU works

When memory reaches `maxmemory`, Redis must delete (evict) keys. With `allkeys-lfu` it tries to delete the **least frequently used** key.

**Where the data lives.** Every value in Redis is a `robj` (Redis object), 16 bytes in size. Inside it, a 24-bit field called `lru` stores the eviction information. In LFU mode these 24 bits are split in two:

```
 lru (24 bits) =  [ ldt : 16 bits ]  [ logc : 8 bits ]
                   last access time    frequency counter (0..255)
                   (in MINUTES)        (grows slowly, logarithmically)
```

**On every read of a key**, `lookupKey()` (db.c) calls `updateLFU()`, which does three things:
1. **Decay.** If minutes have passed since `ldt`, shrink `logc` a little. `LFUDecrAndReturn()` does this.
2. **Count the hit.** Increase `logc` with a probability that gets smaller as `logc` grows. `LFULogIncr()` does this.
3. **Stamp the time.** Write the current minute into `ldt`.

**On eviction**, Redis does **not** sort every key. `evictionPoolPopulate()` (evict.c) picks `maxmemory-samples` random keys (default 5) and gives each a score:

```
score = 255 - logc        (higher score = better candidate to evict)
```

The best candidates are kept in a 16-entry "eviction pool", and the key with the highest score is deleted.

**Two weaknesses we target:**
- **Burst inflation.** If a key is hit 50 times in one second (a burst), `logc` climbs as if the key were popular for a long time.
- **Stale keys.** A key that *was* very popular keeps its high `logc` long after people stop asking for it. Decay is slow (minutes) and coarse. When the workload changes, these "formerly hot" keys block newer hot keys from staying in memory.

Our base paper (Chen et al., PVLDB 2025) proposes two fixes for simulated caches:
- **D-FR:** ignore hits that come too soon after the last counted hit.
- **AGE:** treat objects whose age is above a threshold as not worth keeping.

We adapt both to the real Redis server, **without adding a single byte per key**.

---

## 2. The new policy in one picture

```
GET key ──► lookupKey()  (db.c)
              │  agelfu_req_id++            (logical clock, counts every lookup)
              ▼
          agelfuUpdate(key, val)            ◄── Component B: burst filter
              │ 1. decay logc as usual
              │ 2. look up slot = hash(key) & 1023 in a 1024-slot table
              │    same key promoted < burst-window lookups ago?  ── yes ─► skip +1  (count it in agelfu_skipped_promotions)
              │                                                     no ─► logc +1, remember (hash, req_id) in the slot
              │ 3. ALWAYS write the current SECOND into ldt
              ▼
memory full ──► evictionPoolPopulate()  (evict.c)
              │ threshold = age-factor × keys / (miss_ratio × ops_per_sec)   ◄── Component A: age guard
              │ for each sampled key:
              │     score = 255 - logc
              │     if (now - ldt) >= threshold:  score += 256  (count it in agelfu_age_penalties)
              ▼
          evict the highest score → stale keys go first, then the least frequent
```

Setting either knob to `0` turns that component off. That gives us our ablation variants for free:

| Variant | `agelfu-burst-window` | `agelfu-age-factor` |
|---|---|---|
| Full method | > 0 (default 1024) | > 0 (default 50 = 0.5) |
| Burst-filter only | > 0 | **0** |
| Age-guard only | **0** | > 0 |
| Behaves like `allkeys-lfu` (but with a seconds clock) | 0 | 0 |

---

## 3. File by file

### 3.1 `src/server.h`: definitions (23 lines)

| What we added | Plain-English meaning |
|---|---|
| `#define MAXMEMORY_ALLKEYS_AGELFU ((8<<8)\|MAXMEMORY_FLAG_LFU\|MAXMEMORY_FLAG_ALLKEYS)` | The new policy's ID. `8<<8` is the next unused number after `noeviction` (`7<<8`). Because it carries the **LFU flag**, all existing Redis code that asks "is this an LFU policy?" (for example `OBJECT FREQ`, RDB save/load, shared-integer handling) treats it as LFU automatically. The **ALLKEYS flag** means any key may be evicted, not only keys with a TTL. |
| `AGELFU_TABLE_SIZE 1024` | Number of slots in the burst-filter table. It must be a power of two so `hash & 1023` picks a slot. |
| `AGELFU_AGE_PENALTY 256` | Added to a stale key's score. The normal LFU score is at most 255, so any stale key outranks any non-stale key. |
| `AGELFU_MIN_AGE_SECS 2` | The smallest age threshold. Our clock ticks once per second, so an age of "1" could really be 0.01 s if the key was touched just before a tick. Requiring at least 2 ticks avoids wrongly calling a just-used key stale. |
| `_Static_assert(sizeof(struct redisObject) == 16, ...)` | A **compile-time check**. If anyone ever makes `robj` bigger, Redis will refuse to compile. This proves the "zero per-key overhead" claim. |
| `typedef struct agelfuSlot { uint64_t key_hash; uint64_t last_seen_req_id; }` | One slot of the burst table: which key was last promoted here (its 64-bit hash), and when (as a lookup count). 16 bytes per slot. |
| Fields in `struct redisServer`: `agelfu_burst_window`, `agelfu_age_factor`, `agelfu_req_id`, `agelfu_table[1024]` | The two settings, the logical clock and the table. `server` is one global struct, so this memory is **16 KB in total for the whole server**, not per key. |
| `stat_agelfu_skipped_promotions`, `stat_agelfu_age_penalties` | Counters shown by `INFO stats`. |
| Prototypes for `LFUTimeElapsed` and `getInstantaneousMetric` | These are existing Redis functions. We only announce them so `evict.c` can call them. |

### 3.2 `src/db.c`: Component B, the burst filter (33 lines)

**Change 1, in `lookupKey()`:** `if (policy == agelfu) server.agelfu_req_id++;`
- Every key lookup, hit or miss, ticks our **logical clock** by one.
- The burst window is measured in these ticks ("requests"), as in the paper's D-FR.

**Change 2, in `lookupKey()`:** when the policy is agelfu, call `agelfuUpdate(key, val)` instead of `updateLFU(val)`. Every other policy still calls the original code, so `allkeys-lru` and `allkeys-lfu` are untouched.

**New function `agelfuUpdate(key, val)`**, step by step:
1. `counter = LFUDecrAndReturn(val);` Apply normal time decay first, exactly as `updateLFU()` does.
2. If the burst filter is on (`agelfu-burst-window > 0`):
   - `h = dictGenHashFunction(key)`: a 64-bit hash of the key name, using the same hash function Redis uses for its main dictionary.
   - `s = &server.agelfu_table[h & 1023]`: jump straight to one slot. This is **O(1)**, with no loop and no search.
   - If the slot holds **this same key** (`s->key_hash == h`) and it was promoted at most `burst-window` lookups ago, this hit is a **burst hit** (`burst = 1`).
   - Otherwise, write `(h, current req_id)` into the slot. This hit will be promoted.
3. A burst hit leaves the counter alone and adds 1 to `agelfu_skipped_promotions`. A normal hit adds to the counter with `LFULogIncr()`, as stock LFU does.
4. `val->lru = (now << 8) | counter;` **Always** stamp the current time.

**Why we always refresh `ldt` (our deliberate change from D-FR).** In the paper's D-FR, a burst hit updates nothing. In Redis, `ldt` is also what our age guard reads. If burst hits did not refresh it, a key being hammered right now would look idle and the age guard would evict our hottest key. So we skip only the **counter increment** and still record the **time**.

**Why the slot keeps the time of the last *promotion*, not the last hit.** A key that is hit continuously is still promoted once per window, so it keeps earning frequency, just like D-FR. If we updated the slot on every hit, a constantly hit key would never be promoted again.

**Collisions.** Two different keys can land in the same slot. Then the newer one overwrites the older one. Because we compare the full 64-bit hash, a collision can only cause an **extra promotion** (a missed burst), never a wrongly skipped one. With 1024 slots this happens more often when many keys are hot at once. That is an honest trade-off we report.

### 3.3 `src/evict.c`: the seconds clock and Component A, the age guard (36 lines)

**Change 1, `LFUGetTimeInMinutes()`:**
- Under agelfu it returns `unixtime & 65535` (**seconds**). Every other policy still gets minutes.
- Why: with a minute clock, every key in a 3-minute benchmark has age 0, 1 or 2, so the age guard cannot tell keys apart.
- We kept the function name so the other callers did not need changing, and added a comment saying so.
- Limit: 16 bits of seconds wrap after 65,536 s (about 18.2 hours). `LFUTimeElapsed()` already handles one wrap. A key idle for more than 18.2 hours could look younger than it is. That is a documented limitation.

**Change 2, `LFUDecrAndReturn()`:**
- `lfu-decay-time` is configured in **minutes**. Under agelfu the clock is in seconds, so we multiply the period by 60.
- Result: the counter decays at exactly the same real-world speed as stock LFU.

**Change 3, new function `agelfuAgeThreshold()`:** how old is "stale"?
- The paper's AGE threshold is `factor × cache_size / miss_ratio`, measured in requests. `cache_size / miss_ratio` is roughly how many requests a key survives in the cache before eviction.
- Redis measures time in seconds, so we divide by the request rate:
  ```
  threshold (s) = (age-factor / 100) × number_of_keys / (miss_ratio × ops_per_second)
  ```
- `miss_ratio = keyspace_misses / (keyspace_hits + keyspace_misses)`: Redis's own running statistics.
- `ops_per_second` = Redis's own `instantaneous_ops_per_sec`, the average over the last ~1.6 s.
- It returns 0 (guard off) when the factor is 0, when there have been no misses, or when the server is idle (no ops). This avoids dividing by zero and avoids calling everything stale on a quiet server.
- The result is never below 2 seconds (`AGELFU_MIN_AGE_SECS`).
- It is computed **once per sampling round**, not once per key.

**Change 4, inside `evictionPoolPopulate()`:** after the normal `idle = 255 - logc`, if the sampled key's age (`now - ldt`, in seconds) is at least the threshold, add 256 to its score and count one `agelfu_age_penalty`. Stale keys therefore go to the front of the eviction queue. Among stale keys, the less frequent one still goes first.

Note: `agelfu_age_penalties` counts **sampled candidates marked stale**, not keys actually evicted. The same stale key can be sampled several times. Use `evicted_keys` for evictions.

### 3.4 `src/config.c`: runtime settings (4 lines)
- `{"allkeys-agelfu", MAXMEMORY_ALLKEYS_AGELFU}` lets `CONFIG SET maxmemory-policy allkeys-agelfu` and `redis.conf` recognise the name.
- `agelfu-burst-window`: integer, 0 to 2147483647, default 1024 (counted in key lookups).
- `agelfu-age-factor`: integer **in percent**, 0 to 100000, default 50 (= 0.5, the paper's AGE setting). It is an integer because Redis 7.2's config system has no decimal setting type.
- Both can be changed while the server runs (`MODIFIABLE_CONFIG`).

### 3.5 `src/server.c`: statistics (6 lines)
- `CONFIG RESETSTAT` sets both new counters back to 0 (in `resetServerStats()`).
- `INFO stats` prints `agelfu_skipped_promotions` and `agelfu_age_penalties`, right after `keyspace_misses`.

---

## 4. How we know it works (`tests/agelfu.tcl`, `tests/check_sizes.sh`)

| Test | What it proves |
|---|---|
| `check_sizes.sh` | `sizeof(robj)==16`, `LRU_BITS==24`, the burst table is exactly 16,384 bytes, and the table size is a power of two. It is checked by the compiler, not at runtime. |
| Runtime knobs | `CONFIG SET/GET` works for the policy and both knobs. Invalid values are rejected. Both counters appear in INFO. |
| Burst filter | 50 quick GETs with window 1000 give exactly **49 skipped** hits and `OBJECT FREQ` = 6 (5 + 1). The key's `ldt` (read from `DEBUG OBJECT`) equals the current second even though the key was created 2 s earlier, which proves ldt stays fresh. |
| Window expiry | With window 10, 25 GETs promote at hits 1, 12 and 23, giving exactly 22 skipped and frequency 8. |
| Window 0 | Filter off: 0 skipped, frequency 25. |
| Stock `allkeys-lfu` / `allkeys-lru` | Same 50 GETs give frequency 55 and a minute-resolution `ldt` under stock LFU. LRU idle time works. Our counters stay at 0. |
| Workload shift (agelfu vs stock LFU) | 300 formerly hot keys go idle for 4.5 s, 300 new hot keys appear, then memory fills. **agelfu** evicted about 91–97% of the stale keys and **kept all 300 hot keys**. **Stock LFU** kept all 300 stale keys and lost 107–126 hot keys. Both had **0 corrupted values**: every surviving key was read back and compared. Across 5 repeated runs, all passed. |
| Redis's own suites | `unit/maxmemory`, `introspection` (includes a sanity test of every config), `introspection-2` (LFU/OBJECT FREQ), `info`, `keyspace`, `lazyfree`, `type/string`: **290 passed, 0 failed**. |

---

## 5. Limitations to state honestly in the report
1. **Switching policy at runtime:** if you switch from `allkeys-lfu` to `allkeys-agelfu` while keys exist, their old `ldt` values (in minutes) are read as seconds until each key is accessed again. Our benchmark sets the policy **before** loading data.
2. **The age threshold depends on live traffic** (`instantaneous_ops_per_sec`). On an idle server the guard switches itself off. A sudden traffic spike lowers the threshold for about 1.6 s.
3. **"Skipped promotion" ≠ "saved memory write".** Because we always refresh `ldt`, every hit still writes the 24-bit field. What we save is the *counter growth* from bursts. In a single-threaded Redis there is no lock contention to save, unlike the multi-threaded setting the paper targets.
4. **The logical clock counts all lookups**, including internal no-touch lookups such as `OBJECT FREQ` and `EXISTS`. That makes the window very slightly shorter in requests.
5. **The 16-bit seconds clock wraps every ~18.2 h** (see 3.3).
6. **Collisions in the 1024-slot table** can let a burst through (an extra promotion), but can never cause a wrong skip.

## 6. Rebuild from scratch
```bash
git clone --branch 7.2.17 --depth 1 https://github.com/redis/redis.git && cd redis
git apply ../group6-redis-agelfu/patches/redis-7.2.17-agelfu.patch
make -j$(nproc)
bash ../group6-redis-agelfu/tests/check_sizes.sh .
cp ../group6-redis-agelfu/tests/agelfu.tcl tests/unit/ && ./runtest --single unit/agelfu --verbose
```
