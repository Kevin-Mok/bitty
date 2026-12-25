#!/bin/sh
# Private tmux client launcher used by tests/tmux_check.py. Bitty spawns this as
# the pane program; exec keeps one pid, so the PTY's foreground process group is
# the tmux client and the owner configuration's bindings are the ones in effect.
set -eu
exec tmux -L "$BITTY_TMUX_SOCKET" -f "$BITTY_TMUX_CONF" \
    new-session -s bitty-tmux-check "$BITTY_TMUX_PANE"
