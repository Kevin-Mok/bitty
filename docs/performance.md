# Bitty performance

This document records how Bitty's startup is measured, the numbers observed so
far, the release gate that is still open, and how to reproduce or roll back a
performance run. Read the coverage table first: every automated number here
comes from a private Xvfb display, not from the owner's real desktop.

## Coverage at a glance

| Item | Status |
|---|---|
| Private-Xvfb startup runs | Measured, 0 rejected samples in both 100-sample gate runs |
| Median ≤ 80% of Kitty | Passes in both gate runs |
| p95 ≤ Kitty | Passes in both gate runs |
| Real-desktop runs with normal Fish config | **Open** — manual owner runs required |
| Blocking event loop | **Open** — current loop is a 10 ms poll slice |
| Typing latency | Not measured |
| Binary size, RSS, idle CPU | Measured |

The plan requires the real-desktop runs before the speed claim is final. The
automated runs are strong evidence, not the release gate itself.

## Release gate

From `plans/bitty.md` §5:

| Metric | Requirement |
|---|---|
| Median startup | ≤ 80% of Kitty |
| p95 startup | ≤ Kitty |
| Samples | 100 per terminal per run |
| Independent runs | Two passing runs |
| Build | Full daily-driver profile |
| Functional checks | All passing |
| Idle behavior | Blocking event loop |

## What is measured

A sample starts a fresh terminal process and records:

- **process startup** — spawn to process exit or window map, depending on the
  stage;
- **window mapping** — the mapped window's timestamp relative to spawn;
- **first usable prompt** — the time when an external X11 observer sees a
  responsive Fish prompt;
- **typing latency** — still unmeasured;
- **memory and idle cost** — RSS, idle CPU and binary size.

A prompt only counts when a frame has ≥ 500 non-background pixels, ≥ 3 content
rows and ≥ 8 distinct colours on two consecutive samples, and the private
`fish_prompt` writes a per-run nonce file. Responsiveness additionally needs a
`typed-proof` file created by window-directed typing. Blank or cursor-only
windows are rejected with exit `5`, and real text without a Fish nonce with
exit `8`.

## Environment

| Item | Value |
|---|---|
| CPU | AMD Ryzen 5 5500, 12 threads |
| OS / desktop | Linux x86-64, i3, picom on the owner's desktop (not used by automated runs) |
| Display for automated runs | `xvfb-run -a`, `1280x800x24`, no window manager |
| Terminals | Kitty 0.49.2 (`LIBGL_ALWAYS_SOFTWARE=1` on Xvfb), st 0.9, Bitty `target/bitty` |
| Shell | Fish 3.7.0 with a synthetic private prompt/title config |
| Geometry and font | 960x600, Hack Nerd Font Mono 19 pt for all terminals |
| Toolchain | Blood 0.0.22, Clang 19.1.1 |
| Build | Daily release profile |

The benchmark card's earlier 80x24/DejaVu 16 px numbers are not comparable with
these matched-appearance runs and are not used for the gate.

## Automated results

Two independent 100-sample gate runs, randomized launch order, 0 rejected
samples in each run. Times are milliseconds. These are the two runs the
optimize card recorded as the gate evidence; additional raw 100-sample runs
stay under the locally ignored `.harness/bitty/bench/` and are not claimed here.

| Run | Terminal | Median | p95 | Median map | Bitty % of Kitty median |
|---|---|---|---|---|---|
| seed 81 | Bitty | **67.30** | 91.84 | 27.4 | 11.9% |
| seed 81 | Kitty | 565.29 | 616.00 | 187.2 | — |
| seed 82 | Bitty | **65.95** | 88.15 | 27.49 | 11.6% |
| seed 82 | Kitty | 568.31 | 614.65 | 186.9 | — |

Pre-optimization baseline for the same harness (seed 7, 20 samples each):
Kitty 607.55 / 636.39, st 95.02 / 110.12, Bitty 81.29 / 103.16 (map 27.7).

## Optimization experiment

The one kept experiment overlaps shell startup with window and font
initialization. Control and candidate are 50 samples each, seed 13, Bitty only.

| Experiment | Hypothesis | Control median / p95 | Candidate median / p95 | Change | Decision |
|---|---|---|---|---|---|
| E1 | The first shell does not depend on X11 map or the ~13 ms Xft font open, so spawn it first and resize the pane once metrics exist | 82.47 / 117.44 | **68.74 / 99.03** | −16.6% / −15.7% | keep |

The same change removed a rare `no viewable window` rejection by reading the
window map state directly instead of trusting a single `MapNotify`. Afterwards
400 Bitty-only samples and both 100-sample gate runs had zero rejects.

## Other metrics

| Metric | Bitty | Kitty | Notes |
|---|---|---|---|
| Daily binary | 1,601,648 bytes, md5 `98916b7f23003b66f766a2075a7a74ea` | — | reproduce with `scripts/build --profile daily --check` |
| Minimal binary | 1,593,456 bytes | — | no libpng/zlib links; same tree, stub decoders |
| Idle RSS (3 Fish panes) | 14,824 kB | 190,932 kB | measured on Xvfb |
| Idle CPU (3 s) | 1.0% | 6.33% | Kitty with software GL |
| Typing latency | unmeasured | unmeasured | acceptance harness proves delivery, not latency |

The optimize card recorded 1,600,432 bytes for the daily binary. The current
build reproduces the same md5 at 1,601,648 bytes; treat the newer measured size
as authoritative. The difference is a recording error in that card's evidence,
not a code change.

## Reproducing an automated run

All automated measurement and input injection runs under a private Xvfb only.
`scripts/bench --xvfb` is the only path that sets `BITTY_BENCH_PRIVATE_X=1`,
and bare `scripts/bench` on the shared desktop refuses with exit `4`.

```bash
env -u DISPLAY scripts/build --profile daily --check --json
scripts/bench --xvfb --self-check
scripts/bench --xvfb --samples 100 --terminals kitty,bitty --json .harness/bitty/bench/gate-1.json --plain
scripts/bench --xvfb --samples 100 --terminals kitty,bitty --json .harness/bitty/bench/gate-2.json --plain
```

Keep raw JSON under `.harness/bitty/`; publish only sanitized summaries. A
passing pair of runs is evidence, not the final gate, until the manual
real-desktop protocol below is completed.

## Manual real-desktop protocol

Real-desktop measurement is a separate, owner-approved mode. The automated
tooling refuses it (`--real-desktop` exits `4`), so this is run by hand:

1. Use the owner's normal Fish configuration and starting directory. Never
   prewarm a shell, disable Fish initialization or remove a requested feature
   to manufacture a win.
2. Keep geometry, font baseline, Kitty settings and compositor state identical
   across terminals and unchanged during the run.
3. Launch fresh processes in randomized order and interleave terminals.
4. Detect a visible prompt with an external X11 observer that requires a Fish
   prompt nonce and a file created by typed input.
5. Collect 100 samples per terminal per run and repeat for two independent runs.
6. Record the full metric set: process startup, window mapping, first usable
   prompt, typing latency, RSS, idle CPU and binary size.
7. Fail the run if a window is blank or the prompt does not respond to input.
8. Record the results locally; publish sanitized summaries and this
   methodology, not private host data.

Passing requires median ≤ 80% of Kitty, p95 ≤ Kitty, and all functional
checks green on the full daily profile.

## Rollback

```bash
scripts/install --uninstall
```

Only the manifest-checked `bin/bitty` and `share/bitty/manifest` are removed;
Kitty, i3 and compositor settings are never edited. Raw benchmark JSON under
`.harness/` can be deleted separately, and reverting the relevant Bitty commit
restores the previous build behavior.
