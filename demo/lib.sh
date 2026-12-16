# Shared helpers for the demo segments (WSL / bash).
# Each command is printed as a prompt line, then executed for real; the pauses give the narrator time to talk.
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"          # repository root
BUILD="${BUILD:-$HOME/seg2102/shot_build}"                       # patched Redis 7.2.17 tree (segment 2 creates it)
PRISTINE="${PRISTINE:-$HOME/seg2102/redis}"                      # pristine Redis 7.2.17 git checkout
SIM="${SIM:-$HOME/seg2102/external_baselines/Lazy-Promotions/simulator/_build/bin/cachesim}"
PREFIX_TRACE="${PREFIX_TRACE:-$HOME/seg2102/traces_local/cluster50_prefix1M.oracleGeneral.bin}"
PAUSE="${PAUSE:-2.5}"
export R BUILD PRISTINE SIM PREFIX_TRACE

run() {
  printf '\033[1;32m%s@%s\033[0m:\033[1;34m%s\033[0m$ \033[1m%s\033[0m\n' "$(whoami)" "$(hostname)" "${PWD/#$HOME/\~}" "$*"
  sleep 1.2
  eval "$@"
  sleep "$PAUSE"
}
hdr()  { printf '\n\033[1;36m# %s\033[0m\n' "$*"; sleep 1.5; }
note() { printf '\033[0;33m# %s\033[0m\n' "$*"; sleep 1; }
begin() {
  clear
  printf '\033[1;35m==================================================================================\033[0m\n'
  printf '\033[1;35m SEG2102 Group 6 | %s\033[0m\n' "$1"
  printf '\033[0;35m automated demo script: demo/%s   (%s)\033[0m\n' "$(basename "$0")" "$(date '+%Y-%m-%d %H:%M:%S')"
  printf '\033[1;35m==================================================================================\033[0m\n'
  sleep 3
}
finish() {
  printf '\n\033[1;35m# end of segment\033[0m\n'
  if [ -n "$DEMO_MARK" ]; then touch "$DEMO_MARK"; sleep infinity; fi
}
