#!/bin/bash
# Segment 3: our 8 new Tcl tests and Redis's own eviction/LFU test suites on the patched build.
source "$(dirname "$0")/lib.sh"
begin "Segment 3: correctness tests"
cd "$BUILD"
run 'cp $R/tests/agelfu.tcl tests/unit/agelfu.tcl'
hdr "Our 8 new tests (tests/agelfu.tcl)"
run './runtest --single unit/agelfu --clients 1 2>&1 | sed "s/\x1b\[[0-9;]*m//g" > /tmp/agelfu.log; grep -E "^\[(ok|err|exception)\]|All tests passed" /tmp/agelfu.log'
run 'echo "unit/agelfu   ok: $(grep -c "^\[ok\]" /tmp/agelfu.log)   err: $(grep -c "^\[err\]" /tmp/agelfu.log)   exception: $(grep -c "^\[exception\]" /tmp/agelfu.log)"'
hdr "Redis's own maxmemory / dump / info suites"
run './runtest --single unit/maxmemory --single unit/dump --single unit/info --clients 8 2>&1 | sed "s/\x1b\[[0-9;]*m//g" > /tmp/stock.log; grep -E "seconds - unit|All tests passed" /tmp/stock.log'
run 'echo "stock suites  ok: $(grep -c "^\[ok\]" /tmp/stock.log)   err: $(grep -c "^\[err\]" /tmp/stock.log)   exception: $(grep -c "^\[exception\]" /tmp/stock.log)"'
finish
