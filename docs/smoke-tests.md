# Bitty smoke tests

These are the manual and scripted checks that prove a Bitty change works before
delivery. Each group lists an `Action` and the `Expected` result, so a failed
step names the behavior that broke instead of only a script exit code. Run
everything from the checkout root; no step needs `sudo`.

## Prerequisites

| Action | Expected |
|---|---|
| `blood --version` | `blood 0.0.22 (...)` and exit 0; a newer install (0.0.23+) also builds, but every build/check command then needs `BLOOD_TOOLCHAIN=0.0.22` until the checkout pin is raised |
| `/usr/lib/llvm-19/bin/clang --version` (or `clang`) | Clang 16+ and exit 0 |
| `echo "$DISPLAY"` | The real display for manual checks; automated GUI checks supply their own private Xvfb |

## Build and profiles

| Action | Expected |
|---|---|
| `env -u DISPLAY scripts/build --check --json` | `{"ok":true,...}` with `exit_code:0`, `stdout_bytes:0`, `stderr_bytes:0` |
| `env -u DISPLAY scripts/build --profile minimal --check` | Exit 0, a silent run and `target/bitty-minimal` |
| `scripts/check --plain --json` | `{"ok":true,"profile":"all","failures":0}` and 15 passing steps |
| `scripts/vendor --check` | `[ok]` for the pinned `pty`, `vt` and `ui.tokens` digests |

## Unit, check and lint

| Action | Expected |
|---|---|
| `env -u DISPLAY blood check` | `ok: check` and exit 0 |
| `env -u DISPLAY blood test` | `passed=87 failed=0 refused=0` (or a larger passed count after new tests) |
| `env -u DISPLAY blood lint` | `0 lint findings` and exit 0 |

## Window, rendering and sessions

Each GUI harness refuses a non-private display with exit `4`.

| Action | Expected |
|---|---|
| `xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/window_check.py --plain` | `[ok] transparent ARGB window opened, resized and closed` |
| `xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/render_check.py --plain` | `[ok] VT cells, colours, Unicode, cursor and dirty rows rendered through Xft` |
| `xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/session_check.py --plain` | `[ok] Fish session starts, accepts typed input, exits and reaps cleanly` |
| `xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/input_check.py --plain` | `[ok] keyboard, mouse, focus, bracketed paste and terminal replies routed` |
| `xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/appearance_check.py --plain` | `[ok] Kitty font, opacity, palette, cursor and zoom matched in pixels` |

`tests/appearance_check.py` reads the owner's Kitty files, so it is a desktop
acceptance check; on a machine without that configuration it exits `2` as usage.

## History, layout, tmux and images

| Action | Expected |
|---|---|
| `xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/history_check.py --plain` | `[ok] scrollback, selection, primary clipboard, copy and paste work` |
| `xvfb-run -a --server-args="-screen 0 1600x1000x24" env BITTY_BENCH_PRIVATE_X=1 python3 tests/fibonacci_check.py --plain` | `[ok] Fibonacci tiling, focus, rename, reorder, close, add and resize reflow` |
| `xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 tests/tmux.sh --plain` | `[ok] tmux bindings, custom copy, modified wheels and clean exit preserved` |
| `xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/graphics_check.py --plain` | `[ok] Kitty PNG fixtures transmit, display, resize, hide and free` |
| `xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/graphics_check.py --binary target/bitty-minimal --plain` | Exit 3 with `image 1 painted 0 fixture pixels` (the minimal profile has no PNG path) |

The tmux harness needs tmux 3.4 and the owner's `~/.tmux.conf`. Repeated
failures under known concurrent load are an environment signal first; rerun on
a quiet host before reopening the card.

## Installation and rollback

| Action | Expected |
|---|---|
| `scripts/install --help` | Usage text with `--prefix`, `--uninstall` and `--check`; exit 0 |
| `scripts/install --check` | Exit 0, reports the binary runs silently and the prefix is writable |
| `scripts/install --dry-run` | Prints the planned paths and hash; writes nothing |
| `scripts/install` | `~/.local/bin/bitty` plus `~/.local/share/bitty/manifest`; hash matches `target/bitty` |
| `BITTY_SESSION_DEMO_MS=3600000 ~/.local/bin/bitty` | The tiled Fish window opens; close it with the window manager or `Alt+Q` |
| `scripts/install --uninstall` | Removes only the installed binary and manifest; Kitty and i3 settings stay untouched |
| `env -u DISPLAY python3 tests/delivery_check.py --plain` | `[ok] delivery docs, side-by-side install and rollback verified` |

## Benchmark

| Action | Expected |
|---|---|
| `scripts/bench --xvfb --self-check` | `17 passed` and exit 0 |
| `scripts/bench --smoke` (no `--xvfb`) | Exit 4 with `refusing:` before any terminal starts |
| `scripts/bench --xvfb --smoke --plain` | One valid sample per terminal, 0 rejected |
| `scripts/bench --xvfb --samples 100 --terminals kitty,bitty --json .harness/bitty/bench/gate-1.json --plain` | 100/100 valid per terminal, 0 rejected, Bitty median ≤ 80% of Kitty |
| Repeat the 100-sample run with a second seed | A second independent passing run |

### Real desktop (manual, owner-approved)

| Action | Expected |
|---|---|
| Configure identical Fish config, starting directory, geometry, font and compositor for Kitty, st and Bitty; launch fresh processes in randomized order | Same conditions for every terminal |
| Watch for the Fish prompt nonce and type a proof command | Prompt appears and input responds; a blank window fails the run |
| Collect 100 samples per terminal per run and repeat twice | Median ≤ 80% of Kitty and p95 ≤ Kitty, plus typing latency, RSS and idle CPU |

The automated tooling refuses `--real-desktop` on purpose; this section is run
by hand. See `docs/performance.md` for the full protocol.

## Desktop behavior

| Action | Expected |
|---|---|
| Open Bitty over the wallpaper and inspect every monitor | 70% background transparency, opaque text, wallpaper visible through the background |
| Focus, split, rename, reorder and close tiles with the documented shortcuts | Fibonacci rectangles reflow and the focused title reaches i3 |
| Enter tmux and use `Alt+W/P/N`, `Ctrl+Left/Right`, modified wheels, `Ctrl+Space` and `Ctrl+Shift+C` | tmux bindings survive and the custom `ESC[99~` sequence arrives |
| Preview a PNG through Banger (`BITTY_GRAPHICS=1`) | The image transmits, displays, resizes, hides and frees without stale pixels |
| Close panes and then the window | No orphaned Fish, tmux, Bitty or Xvfb process remains |

## Cleanup

| Action | Expected |
|---|---|
| `pgrep -fa 'target/bitty|xvfb-run|bitty-bench|bitty-tmux'` | No match from the checks |
| `ls /tmp/.X11-unix` | Only the owner's normal X sockets; no leftover `X99` from a wrapper race |

Finish with `env -u DISPLAY python3 tests/delivery_check.py --plain` after any
docs or installer change so the README, performance note, smoke tests and
install contract stay in sync.
