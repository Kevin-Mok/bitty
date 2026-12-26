#!/bin/sh
# Tmux card acceptance entry point (plan card `tmux`).
#
# Usage:
#   xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 tests/tmux.sh [--plain] [--json]
#   xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 tests/tmux.sh --self-check
#
# Exits 0 on pass, 2 on usage, 3 on a failed check and 4 when the display is
# not a private Xvfb one. `--self-check` proves the delivery retry path with a
# synthetic dropper (`--drop-send PHASE=N`, self-test only).
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
exec python3 "$root/tests/tmux_check.py" "$@"
