#!/bin/bash
# Group 6: compile-time proof of the memory claims, against the patched headers.
# Usage: bash tests/check_sizes.sh /path/to/redis
set -e
SRC="$1/src"
cat > /tmp/agelfu_sizes.c <<'C'
#include "server.h"
_Static_assert(sizeof(robj) == 16, "robj must stay 16 bytes (zero per-key overhead)");
_Static_assert(LRU_BITS == 24, "lru field is 24 bits");
_Static_assert(sizeof(((struct redisServer *)0)->agelfu_table) == 16384, "burst table is 16 KB, global");
_Static_assert((AGELFU_TABLE_SIZE & (AGELFU_TABLE_SIZE - 1)) == 0, "table size is a power of two");
C
gcc -I"$SRC" -I"$1/deps/hiredis" -I"$1/deps/lua/src" -I"$1/deps/hdr_histogram" -I"$1/deps/fpconv" \
    -c /tmp/agelfu_sizes.c -o /tmp/agelfu_sizes.o
echo "PASS: sizeof(robj)==16, LRU_BITS==24, agelfu_table==16384 bytes, table size power of two"
