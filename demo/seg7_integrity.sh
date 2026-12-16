#!/bin/bash
# Segment 7: what the stored results contain (run counts, integrity, timing log, calibration).
source "$(dirname "$0")/lib.sh"
begin "Segment 7: the stored results behind the report"
cd "$R/results/stage4"
run 'for f in main cachesweep window concurrency; do echo "$f.csv: $(( $(wc -l < $f.csv) - 1 )) runs"; done'
run "python3 -c \"import csv; rows=[r for f in ['main','cachesweep','window','concurrency'] for r in csv.DictReader(open(f+'.csv'))]; print('total runs:', len(rows), '| corrupted values:', sum(int(r['corrupt_values']) for r in rows))\""
hdr "Harness log written while the experiments ran"
run 'head -n 3 run_all.log | cut -c1-120; echo ...; grep "finished in" run_all.log'
run 'cat calibration.json'
finish
