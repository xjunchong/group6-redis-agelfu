#!/bin/bash
# Segment 2: apply our patch to a fresh Redis 7.2.17 checkout, build it, and run the static size checks.
source "$(dirname "$0")/lib.sh"
begin "Segment 2: apply the allkeys-agelfu patch to Redis 7.2.17 and build"
cd "$(dirname "$BUILD")"
run "rm -rf $(basename "$BUILD") && git -c advice.detachedHead=false clone -q $PRISTINE $(basename "$BUILD")   # fresh copy of pristine Redis"
cd "$BUILD"
run 'git describe --tags; echo "modified files before patch: $(git status --short | wc -l)"'
run 'git apply --check $R/patches/redis-7.2.17-agelfu.patch && echo PATCH_APPLIES_CLEANLY'
run 'git apply $R/patches/redis-7.2.17-agelfu.patch && git diff --stat'
hdr "Compile (output saved to build.log)"
run 'time make -j12 > build.log 2>&1; echo "make exit code: $?"'
run "sed 's/\x1b\[[0-9;]*m//g' build.log | grep -E 'CC (evict|db|config|server)\.o|LINK redis-server'"
run "grep -E '^(evict|db|config|server)\.[ch]:[0-9]+:[0-9]+: warning' build.log | wc -l   # warnings in the files we changed"
run './src/redis-server --version'
hdr "Static checks: the object header stays 16 bytes"
run 'bash $R/tests/check_sizes.sh .'
finish
