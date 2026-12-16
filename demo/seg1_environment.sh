#!/bin/bash
# Segment 1: the test machine and software versions used in the report (Section III-C).
source "$(dirname "$0")/lib.sh"
begin "Segment 1: experimental environment"
cd "$R"
run 'grep -m1 "model name" /proc/cpuinfo; echo "vCPUs: $(nproc)"; free -h | head -2'
run 'grep PRETTY_NAME /etc/os-release; uname -r'
run 'gcc --version | head -1; python3 --version'
run '$BUILD/src/redis-server --version'
run 'sysctl -w vm.overcommit_memory=1'
hdr "Repository contents"
run 'ls; ls patches tests benchmarks scripts'
finish
