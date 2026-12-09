#!/bin/bash
# Stage 2 reproduction: run each algorithm at the authors' published cache size for each trace.
SIM=~/seg2102/external_baselines/Lazy-Promotions/simulator/_build/bin/cachesim
T=/mnt/c/Users/User/seg2102_dl/traces
OUT=~/seg2102/stage2_raw; mkdir -p $OUT
declare -A CS=( [cluster10]=695612 [cluster26]=122310 [cluster50]=26609 )
jobs=()
for tr in ${TRACES:-cluster26 cluster10 cluster50}; do
  for a in "lru|" "fifo|" "clock|n-bit-counter=1" "randomLRU|n-samples=4" "randomLRU|n-samples=5" "randomLRU|n-samples=8" "randomLRU|n-samples=16" "delayfr|delay-ratio=0.05" "age|scaler=0.5" "age|scaler=0.4"; do
    algo=${a%%|*}; p=${a#*|}
    if [ "$algo" = randomLRU ]; then for r in 1 2 3; do jobs+=("$tr|$algo|$p|$r"); done
    else jobs+=("$tr|$algo|$p|1"); fi
  done
done
run(){ IFS='|' read tr algo p rep <<<"$1"; tag="${tr}_${algo}_${p//[=,]/-}_r${rep}"; sleep $(( (rep-1)*3 )); 
  args=("$T/$tr.oracleGeneral.zst" oracleGeneral "$algo"); [ -n "$p" ] && args+=(-e "$p"); args+=("${CS[$tr]}" --ignore-obj-size 1)
  s=$(date +%s.%N); "$SIM" "${args[@]}" > "$OUT/$tag.log" 2>&1; echo "wall=$(echo "$(date +%s.%N) - $s" | bc)" >> "$OUT/$tag.log"; echo "done $tag"; }
export -f run; export SIM T OUT; export CS_cluster10=695612
declare -p CS > $OUT/.cs
printf '%s\n' "${jobs[@]}" | xargs -P 6 -I{} bash -c 'source '"$OUT"'/.cs; run "$@"' _ {}
echo ALL_DONE
grep -h "miss ratio" $OUT/*.log | sed 's#.*/##' | sort
grep -h "wall=" $OUT/*.log | sort -t= -k2 -n | tail -2
