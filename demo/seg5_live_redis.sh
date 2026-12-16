#!/bin/bash
# Segment 5: the new policy inside a running Redis server, then a live LRU vs LFU vs AgeLFU comparison.
source "$(dirname "$0")/lib.sh"
begin "Segment 5: allkeys-agelfu running inside Redis"
cd "$R"
export REDIS_SERVER="$BUILD/src/redis-server"
CLI="$BUILD/src/redis-cli -p 7390"
sysctl -qw vm.overcommit_memory=1
rm -f /tmp/r7390.log
run '$REDIS_SERVER --port 7390 --save "" --appendonly no --daemonize yes --logfile /tmp/r7390.log; sleep 1; grep -oE "Redis version=[0-9.]+|Ready to accept connections tcp" /tmp/r7390.log'
run '$CLI CONFIG SET maxmemory 32mb; $CLI CONFIG SET maxmemory-policy allkeys-agelfu'
run '$CLI CONFIG GET maxmemory-policy | paste - -; $CLI CONFIG GET "agelfu-*" | paste - - | paste - -'
hdr "Fill the server past its memory limit (redis-benchmark, 2 million SET/GET)"
run '$BUILD/src/redis-benchmark -p 7390 -t set,get -n 2000000 -r 400000 -d 100 -P 16 -q'
run '$CLI INFO stats | grep -E "^(keyspace_hits|keyspace_misses|evicted_keys|agelfu_skipped_promotions|agelfu_age_penalties)" | tr -d "\r"'
run '$CLI SHUTDOWN NOSAVE 2>/dev/null; echo server stopped'
hdr "Same harness as the 405-run experiment: burst workload, seed 1, one fresh Redis server per policy"
run 'python3 demo/demo_live.py burst 1 lru5 lfu agelfu'
note "Table II (mean of 5 runs, burst): LRU-5 58.38%, LFU 61.36%, AgeLFU 65.05%"
finish
