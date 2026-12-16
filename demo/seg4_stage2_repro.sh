#!/bin/bash
# Segment 4: Stage 2 reproduction of the base paper's simulator results, and a live simulator run.
source "$(dirname "$0")/lib.sh"
begin "Segment 4: reproducing the base paper (libCacheSim simulator)"
cd "$R"
PUB=/mnt/c/Users/User/seg2102_dl
hdr "Our 54 simulator logs vs the 33 values published by the authors"
run 'ls results/stage2/raw_logs | wc -l'
run "python3 scripts/stage2/compare_published.py results/stage2/raw_logs $PUB/pub_3traces.csv /tmp/stage2_check | tail -n 12"
run 'diff -s /tmp/stage2_check/published_vs_reproduced.csv results/stage2/published_vs_reproduced.csv'
hdr "Live: the simulator on the first 1 million Twitter cluster50 requests, cache = 10% (Fig. 6)"
run 'cd /tmp   # the simulator writes a result file into the current folder'
run '$SIM $PREFIX_TRACE oracleGeneral lru 0.1 --ignore-obj-size 1 2>/dev/null | grep "miss ratio" | sed "s#.*/##"'
run '$SIM $PREFIX_TRACE oracleGeneral lfu 0.1 --ignore-obj-size 1 2>/dev/null | grep "miss ratio" | sed "s#.*/##"'
note "Fig. 6 / analysis output: simulator LRU 63.29%, simulator LFU 83.23% at 10%"
finish
