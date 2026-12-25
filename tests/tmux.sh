#!/bin/sh
# Tmux card acceptance entry point (plan card `tmux`).
#
# Usage:
#   xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 tests/tmux.sh [--plain] [--json]
#
# Exits 0 on pass, 2 on usage, 3 on a failed check and 4 when the display is
# not a private Xvfb one.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
exec python3 "$root/tests/tmux_check.py" "$@"
