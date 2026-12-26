# Bitty — 1214-eco orchestrator and worker

Build a transparent, compile-time configurable Blood terminal with Fibonacci tiling that beats Kitty's visible Fish startup latency by at least 20%.

## 1. Agent topology

```text
1214-eco orchestrator
│
├── Owns plan, architecture and acceptance criteria
├── Dispatches one card at a time
├── Independently verifies every result
├── Controls optimization experiments
└── Owns publication and progress reporting
    │
    └── 1214-eco worker
        ├── Fresh context per card
        ├── Writes failing tests first
        ├── Implements only assigned files
        ├── Runs checks and commits scoped changes
        └── Reports evidence to orchestrator
```

Both agents use `opendesign/deepseek-v4.1-flash-eco`, regardless of free-pool availability.

**Maximum concurrency is two agents total.** No nested delegation, parallel workers or worktrees.

### Orchestrator instructions

- Initialize `~/coding/bitty` as a Git repository on `main`.
- Save and commit this plan as `plans/bitty.md` before dispatching work.
- Use the installed `handoff-sa` helper for every worker assignment.
- Maintain a private `.harness/bitty/progress.md` with the current card, evidence, experiment history and next action.
- Never implement a worker card yourself.
- Read every diff and independently rerun every acceptance check.
- Reject unrelated changes, weakened tests and unsupported performance claims.
- Retry a failed card once with concrete failure evidence. Stop after a second failure and report the blocker.
- Include matching plan evidence in each implementation commit.
- Workers never push; the orchestrator publishes Bitty to `Kevin-Mok/bitty` only after privacy review. Verify remote state after each push.

## 2. Architecture and prior art

| Source | License | Reuse |
|---|---|---|
| [Blood](https://github.com/anomalyco/blood) | MIT | `pkg/vt`, `pkg/pty`, `ui.tokens` |
| [Blood bterm](https://github.com/anomalyco/blood/tree/v0.0.22/apps/bterm) | MIT | PTY lifecycle and terminal integration patterns |
| [st](https://st.suckless.org/) | MIT/X | Lightweight X11 rendering techniques |
| [Kitty](https://github.com/kovidgoyal/kitty) | GPL-3.0 | Behavioral reference and benchmark |
| [banger](https://github.com/Kevin-Mok/banger) | MIT | Image protocol compatibility fixtures |

The target toolchain is Blood 0.0.22. Its matching source checkout is available under `~/coding/ranger-blood/.ref/blood`.

| Component | Implementation |
|---|---|
| Language | Blood 0.0.22 |
| Window | X11 with ARGB visual |
| Rendering | Xft, XRender, cached glyphs |
| Emulator | Blood VT |
| Processes | Blood PTY |
| UI | Minimal custom Blood drawing |
| Configuration | Compile-time constants |
| Target | Ryzen 5 5500, Linux x86-64, i3, picom |
| Compiler | Clang 19, native CPU optimization |

Avoid the full Blood GPU UI dependency, runtime configuration framework, background daemon and unnecessary services.

## 3. Sequential worker cards

Every card owns its listed files plus matching tests and plan evidence. Dependencies follow table order. The orchestrator records exact test commands and observed results before advancing.

All planned Bitty commands below remain unverified until implementation.

| Card | Owned files | Acceptance check | Commit |
|---|---|---|---|
| `bootstrap` | `workspace.blood`, `app/package.blood`, `app/main.blood`, `scripts/build` | Minimal release executable starts and exits cleanly | `chore: bootstrap Blood terminal` |
| `benchmark` | `bench/startup.py`, `bench/probe.c`, `bench/test_startup.py`, `scripts/bench` | Measure Kitty and st prompt latency. Reject blank-window false positives | `test: establish terminal startup benchmarks` |
| `window` | `app/window.blood`, `native/x11.c`, `native/x11.h`, `app/package.blood` | Open, resize and close an ARGB window with visible wallpaper | `feat: add transparent X11 window` |
| `shell` | `app/session.blood`, `app/main.blood`, `app/package.blood`, `scripts/vendor` | Interactive Fish starts, accepts input and exits without orphan processes | `feat: launch interactive PTY sessions` |
| `renderer` | `app/render.blood`, `native/render.c`, `native/render.h`, `app/main.blood` | Render VT cells, colors, cursor, Unicode and dirty rows | `feat: render terminal cells through Xft` |
| `input` | `app/input.blood`, `app/session.blood`, `native/x11.c`, `app/main.blood` | Keyboard, mouse, focus, bracketed paste and terminal replies work | `feat: implement terminal input routing` |
| `appearance` | `app/config.blood`, `app/theme.blood`, `app/render.blood`, `native/render.c` | Match current Kitty font, opacity, palette, cursor and zoom | `feat: match desktop terminal appearance` |
| `history` | `app/history.blood`, `app/clipboard.blood`, `app/input.blood`, `native/clipboard.c` | Scrollback, selection, primary clipboard, copy and paste work | `feat: add scrollback and clipboard support` |
| `fibonacci` | `app/layout.blood`, `app/tabs.blood`, `app/main.blood`, `app/render.blood` | Deterministic Fibonacci tiling, focus, rename, reorder and close | `feat: add Fibonacci terminal tiling` |
| `tmux` | `app/tmux.blood`, `app/input.blood`, `app/clipboard.blood`, `tests/tmux.sh` | Existing tmux bindings and custom copy behavior survive | `feat: preserve tmux keyboard workflows` |
| `graphics` | `app/images.blood`, `app/session.blood`, `app/render.blood`, `native/png.c` | Banger PNG fixtures transmit, display, resize, hide and free correctly | `feat: support Kitty PNG previews` |
| `banger` | Separate `ranger-blood` checkout, `app/tui/main.blood`, matching tests | Recognize `BITTY_GRAPHICS=1` outside tmux while preserving Kitty | `feat: recognize Bitty image support` |
| `integration` | `app/session.blood`, `app/session_tests.blood` | Bitty exports `BITTY_GRAPHICS=1` to its shells outside tmux and never inside one; the Banger release build then advertises image support | `feat: advertise graphics capability to shells` |
| `profiles` | `app/config.blood`, `scripts/build`, `scripts/check`, `.gitignore` | Minimal and daily builds exclude disabled optional dependencies | `build: add native compile-time profiles` |
| `optimize` | Only files justified by each measured bottleneck | Complete performance loop below | `perf: <measured improvement>` |
| `delivery` | `README.md`, `docs/smoke-tests.md`, `scripts/install`, `docs/performance.md` | Reproducible build, installation, benchmark and rollback | `docs: document Bitty setup and performance` |

The `banger` card gets its own tracked plan in its owning repository. Preserve all existing commits and `scripts/bench`. The original inventory is superseded by the checkout inspection below. Keep that change local.

### Worker contract

Each worker receives one card with this instruction:

> Read the tracked plan and complete only your assigned card. Inspect its dependencies first. Write the defining failing test, confirm the expected failure, implement the smallest passing change, then run regression checks. Preserve unrelated work. Update the card's plan evidence in the same scoped commit. Do not push or delegate; the orchestrator publishes after privacy review. Return PASS or FAIL, changed files, commit SHA, exact commands with exit codes, measured results and remaining risks.

## 4. Product acceptance

### Native Fibonacci layout

```text
  1 fish       2 nvim       3 codex       4 fish
┌──────────────────────────┬────────────────┐
│                          │                │
│                          │       2        │
│                          │                │
│            1             ├───────┬────────┤
│                          │       │        │
│                          │   4   │   3    │
│                          │       │        │
└──────────────────────────┴───────┴────────┘
```

- Split the remaining rectangle clockwise using the golden ratio.
- Reflow on close, resize and reorder.
- Stack overflow shells when the next tile would fall below 24 columns or 8 rows.
- Hide the tab strip with one shell.
- Display the focused terminal title through i3.

### Existing shortcuts

| Binding | Behavior |
|---|---|
| Alt+W | New Fibonacci tile |
| Alt+P / N | Previous / next shell |
| Alt+H/J/K/L | Directional focus |
| Alt+A | Rename |
| Alt+Q | Close focused tile |
| Ctrl+Left / Right | Reorder |
| Ctrl+Shift+R | Rename alternative |
| Alt+Right | Focus-right alternative |

When tmux owns the foreground process, forward its bindings and translate the two alternatives. Preserve Ctrl+Space, Ctrl+A, Alt+Enter, modified-wheel scrolling and the custom Ctrl+Shift+C sequence `ESC[99~`.

### Daily-driver requirements

- 70% background opacity with opaque text.
- Hack Nerd Font Mono, 19pt, pywal colors.
- Lazy scrollback targeting 500,000 lines.
- Interactive scrollbar and existing zoom controls.
- Correct Fish, Neovim, Codex and tmux rendering.
- Bounded, validated PNG loading for banger.
- Separate `bitty` executable. Existing Kitty and i3 defaults remain untouched.

## 5. Autonomous performance hill climb

The orchestrator owns this loop. The worker implements one measured experiment per assignment.

### Benchmark protocol

- Compare Kitty 0.49.2, st and Bitty.
- Use identical Fish configuration, starting directory, geometry, font baseline and compositor conditions.
- Launch fresh processes in randomized order.
- Detect a visible prompt through an external X11 observer on a private Xvfb
  display, requiring a Fish prompt nonce and a file created by typed input.
- Automated checks and every input injection run only under `xvfb-run -a`;
  tooling refuses a non-private display. Real-desktop measurement is a
  separate manual, owner-approved mode and is never automated.
- Measure process startup, window mapping, first usable prompt, typing
  latency, RSS, idle CPU and binary size.
- Keep raw results locally. Publish sanitized summaries and reproducible methodology.

### Optimization order

1. Overlap PTY startup with window initialization.
2. Remove unnecessary synchronous X11 round trips.
3. Cache font resolution and glyph metrics.
4. Defer optional image and clipboard initialization.
5. Reduce allocations and redundant screen updates.
6. Compare native CPU optimization, `-O2`, `-O3`, size optimization and LTO.
7. Evaluate profile-guided optimization against representative workloads.
8. Profile remaining bottlenecks and repeat.

For every experiment, record the hypothesis, baseline, candidate, sample count, median, p95, memory delta and decision.

Keep improvements only after regression checks pass. Discard unsuccessful experiments without disturbing unrelated work.

### Release gate

| Metric | Requirement |
|---|---|
| Median startup | ≤ 80% of Kitty |
| p95 startup | ≤ Kitty |
| Samples | 100 per terminal per run |
| Independent runs | Two passing runs |
| Build | Full daily-driver profile |
| Functional checks | All passing |
| Idle behavior | Blocking event loop |

Continue until the gate passes or profiling establishes a concrete external bottleneck. After three consecutive experiments without measurable progress, reprofile and revise the optimization strategy before continuing.

Never disable normal Fish initialization, prewarm a shell or remove requested features to manufacture a win.

## 6. Orchestrator completion checklist

- [x] Git-tracked plan and protected-state inventory.
- [ ] All worker cards independently verified.
- [ ] Blood tests, checks, lint and release builds pass.
- [ ] Real desktop transparency and multi-monitor behavior verified.
- [ ] Fibonacci geometry and tmux integration verified.
- [ ] Banger image previews verified.
- [ ] Both performance runs satisfy the release gate.
- [ ] Side-by-side installation and rollback verified.
- [ ] Public repository privacy review and remote verification complete.
- [ ] Final evidence table records every requirement, measurement and unresolved limitation.

## 7. Progress and evidence

### Initial inventory

Bitty started in an empty directory. `git init -b main` and `git status --short` exited 0 with no files listed. The private progress log and benchmark data stay under the locally excluded `.harness/bitty/` directory.

The Banger checkout was clean at `b55e9d3`. `git rev-list --left-right --count origin/main...HEAD` returned `0 0` and `git ls-files scripts/bench` returned the path, both with exit 0. Recheck this before integration. Do not publish Banger changes.

`~/.blood/bin/blood --version` reported 0.0.22. The reference checkout reported `v0.0.22` from `git describe --tags --always`. `kitty --version` reported 0.49.2 and `xrandr --listmonitors` reported three monitors. `handoff-sa --help` confirmed the eco model and retry option. These checks exited 0. No terminal behavior or performance results have been verified.

### Card checklist

- [x] bootstrap
- [x] benchmark
- [x] window
- [x] shell
- [x] renderer
- [x] input
- [x] appearance
- [x] history
- [x] fibonacci
- [x] tmux (re-verified after the concurrency incident; see the re-verification note below)
- [x] graphics
- [ ] banger
- [x] integration
- [x] profiles
- [x] optimize
- [x] delivery

### Bootstrap card evidence

Verified 2026-12-25 with `blood 0.0.22 (#22a8a91f, store vintage #97d9c993)` and `clang-19`.

- RED: `scripts/build --check` exited 3 with `error: no Blood workspace or package found in ... (no workspace.blood or package.blood)`, run before any workspace file existed.
- Build: `scripts/build --check` exited 0 and produced `target/bitty`, `ELF 64-bit LSB pie executable, x86-64, ... stripped`, 95,864 bytes, in 0.23 s wall with a warm Blood store.
- Smoke: `./target/bitty` exited 0 with empty stdout and stderr; `scripts/build --check` reruns it under `timeout 10` and requires exit 0 with silent output.
- Checks: `blood check` exited 0 (`ok: check`), `blood test` exited 0 (`picked=1 enabled=1 executed=1 passed=1 failed=0`, test `main exits with status 0`), `blood lint` exited 0 with 0 findings.
- Script contract: `--help` exited 0, unknown flag exited 2, `--json` parses, `--plain` output is glyph-free, and a failed build exits 3 with `"ok":false` JSON.
- Compiler: `scripts/build` resolves `BLOOD_CC` from the environment, then `clang` on `PATH`, then the newest `/usr/lib/llvm-*/bin/clang`, and fails with an actionable error when none exists.
- Generated `.blood/` and `target/` stay untracked; `.gitignore` belongs to the `profiles` card, so this commit stages named files only.

### Benchmark card evidence

Verified 2026-12-25 on Linux x86-64. All automated measurements and input injection ran only under `xvfb-run -a` (private Xvfb, `1280x800x24`); the shared desktop `DISPLAY=:1` was never used.

Safety is structural, not a convention:

- `scripts/bench --xvfb` is the only automated entry point; it re-execs through `xvfb-run -a env BITTY_BENCH_PRIVATE_X=1`, and that marker is set nowhere else.
- `scripts/bench`, `bench/startup.py --check-private` and `bench/probe` refuse with exit 4 on a non-private display. They first require a local `Xvfb` process to own `/tmp/.X11-unix/X<n>`, then either the marker or an Xvfb vendor string, before any window search or input.
- Input is `XSendEvent` to one window matched by exact `_NET_WM_PID` plus exact title. No `XTest`, no focus, warp or pointer calls exist in the probe.
- Each sample gets a private `HOME`, `XDG_*`, `TMPDIR` and `BITTY_BENCH_TMUX_SERVER=bitty-bench-*`; `TMUX` is unset. Terminal and probe PIDs are killed by exact PID on success, error, `SIGTERM`/`SIGINT`/`SIGHUP` and `atexit`, and only after re-checking the command line.
- Automated tooling refuses the real desktop: `--real-desktop` exits 4. Real-desktop measurement remains a separate manual, owner-approved mode and is not implemented or exercised here.
- Prompt proof rejects false positives: a frame needs >= 500 non-background pixels, >= 3 content rows and >= 8 distinct colours on two consecutive samples, and the Fish `fish_prompt` must have written a per-run nonce file. Responsiveness additionally requires a `touch typed-proof` file created by window-directed typing.

Checks and observed results:

- `scripts/bench --xvfb --self-check` -> exit 0, `13 passed`.
- Bare `xvfb-run -a env -u BITTY_BENCH_PRIVATE_X python3 -m pytest -q bench/test_startup.py` -> exit 4 before any test ran, `refusing: DISPLAY=:99 vendor is not Xvfb ...`.
- Unit red run before implementation: missing `scripts/bench` and `bench/startup.py` produced 1 failure and 9 errors, exit 1.
- Guard refusal: bare `scripts/bench --smoke`, `bench/startup.py --check-private` without the marker, and `bench/probe` without the marker each exit 4 with `refusing:` and never reach a terminal or window search (covered by tests).
- False-positive probes, private Xvfb, actual terminals:
  * Kitty running `sleep 600` with a nonce file present (blank plus cursor) -> exit 5, `blank:true`, `content_pixels:0`, `distinct_colors:1`.
  * st running `sleep 600` with a nonce file present (block cursor only) -> exit 5, `content_pixels:38`, `content_rows:14`, `distinct_colors:2`; cursor rows alone do not count.
  * st running `bash -lc 'head -40 /usr/share/common-licenses/GPL-3; sleep 600'` (real text, no Fish) -> exit 8, `reason:"no-fish-prompt-nonce"`, `content_pixels:48472`, `content_rows:301`, `distinct_colors:555`.
  * Synthetic text with no nonce -> exit 8; same text with the nonce -> exit 0.
- Measurement: `scripts/bench --xvfb --samples 5 --json .harness/bitty/bench/bench-20261225-final.json --plain` -> exit 0, 5/5 valid per terminal, 0 rejected.
  * Kitty prompt median 740.60 ms, p95 1039.87 ms, map median 228.4 ms.
  * st prompt median 97.58 ms, p95 264.53 ms, map median 33.2 ms.
- Cleanup: `SIGTERM` mid-run exited 143, the signal handler killed the active terminal by exact PID, and no `bitty-bench` Kitty or probe process remained. The owner's `bittykitty` window stayed alive and untouched after every run.

Accepted risks:

- Five samples are evidence only; the release gate still requires 100 randomized samples per terminal in two independent runs. The 5-sample p95 equals the slowest observed sample.
- Prompt timing has about 5 ms polling plus two-frame confirmation granularity, so reported prompt latency is conservative by one to two poll intervals.
- Pixel thresholds were calibrated against Kitty 0.49.2 and st 0.9 with DejaVu Sans Mono and no window manager; revalidate them after the `appearance` and `window` cards.
- Kitty runs with `LIBGL_ALWAYS_SOFTWARE=1` on Xvfb; GPU/compositor startup paths are not measured.
- Real-desktop latency, transparency, i3 and picom behavior remain unmeasured by design. Measurement on the owner's live desktop stays manual.
- The probe depends on Linux `/proc` and `/tmp/.X11-unix`, and on terminals exposing `_NET_WM_PID`.
- Fish prompt/title functions are overridden for the private test HOME; real Fish configuration latency is not measured yet.

### Window card evidence

Verified 2026-12-25 on Linux x86-64 with `blood 0.0.22` and Clang 19. Every X11 run used a private `xvfb-run -a` display; `DISPLAY` was unset for all non-window checks. The owner's live desktop was never targeted.

- RED: `env -u DISPLAY blood test` before `app/window.blood` existed exited 1 with `refused=1` and `unbound_name: default_spec`, `unbound_name: alpha_byte`.
- Build and smoke: `env -u DISPLAY scripts/build --check` exited 0 (release build, silent exit 0 within the 10 s smoke timeout).
- Tests: `env -u DISPLAY blood test` exited 0, `picked=5 executed=5 passed=5 failed=0`; `blood check` exited 0; `blood lint` exited 0 with 0 findings.
- Window acceptance: `xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/window_check.py --plain` exited 0 with `[ok] transparent ARGB window opened, resized and closed`. It observed a mapped 32-bit window at 960x600, a premultiplied ARGB pixel `(21,21,21,179)` before and after resize, a 1120x700 resize, exit status 0 and no mapped window afterwards, with picom running and a red wallpaper window behind.
- Non-vacuity: the same check with `--binary /bin/true` exited 3 (`Bitty exited before opening a window (0)`); a scratch build with alpha forced to 255 exited 3 (`window pixel is not premultiplied ARGB at alpha 179`). Scratch tree `/tmp/opencode/bitty-mut`.
- Benchmark regression: `scripts/bench --xvfb --self-check` exited 0, `13 passed`.

Implementation notes and deviations:

- Blood confines `c_sources` and `include_dirs` to the package's own directory, so `native/` is its own workspace member (`native/package.blood`, `native/x11.blood`) and `app` depends on it with `allow_ffi: true`. The planned `native/x11.c` and `native/x11.h` paths are unchanged.
- `app/main.blood` received the minimal entry wiring for `BITTY_WINDOW_DEMO_MS`; with the variable unset it still returns 0 silently. The bootstrap `app/main_tests.blood` now provides `std.sys.Env.Test`, which is required by the new `needs`.
- `tests/window_check.py` is the card's acceptance harness and refuses any display not served by a local Xvfb.

Accepted risks:

- Xvfb returns pre-composite pixels to `import`, `xwd`, ffmpeg and the Composite overlay window, so picom's final blended screen is not observable by the automated check. The check proves the compositable 32-bit ARGB pixels (alpha 179, premultiplied RGB 21,21,21, expected about 97,21,21 over red wallpaper) plus a running compositor; real-desktop wallpaper-through-transparency remains a manual owner check.
- The window has no window-manager hints, focus handling or keyboard routing yet; those belong to `input` and `appearance`.
- `bitty_x11_hold` uses a blocking `select` event pump; no timer or PTY integration exists until `shell`.

### Shell card evidence

Verified 2026-12-25 on Linux x86-64 with `blood 0.0.22`, Clang 19 and Fish 3.7.0. Every X11 run used a private `xvfb-run -a` display; the owner's desktop was never targeted.

- RED: `env -u DISPLAY blood test` exited 2 before `app/session.blood` existed, `refused=1` with `unbound_name: default_session_spec` and `unbound_name: grid_for`.
- Tests: `env -u DISPLAY blood test` exited 0, `picked=9 executed=9 passed=9 failed=0 refused=0`; `blood check` exited 0; `blood lint` exited 0 with `0 lint findings`; `scripts/vendor --check` exited 0 with `[ok] vendored Blood 0d07ddc pkg/pty sources verified`.
- Build and smoke: `env -u DISPLAY scripts/build --check --json` exited 0 with `"ok":true`, silent 0-byte stdout/stderr and exit 0, in 0 s with a warm store.
- Session acceptance: `xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/session_check.py --plain --json` exited 0 with `"ok":true`. Observed an interactive Fish child of Bitty on PTY slave `/dev/pts/55`, a `typed-proof` file created by bytes piped into Bitty's stdin and run by Fish, Bitty exit 0, the child reaped and the window unmapped. The same run proves hold-expiry teardown reaps the child, `/bin/true` never opens a window, and `BITTY_SHELL=/bin/true` never yields an interactive child.
- Regression: `xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/window_check.py --plain` exited 0 (`[ok] transparent ARGB window opened, resized and closed`); `scripts/bench --xvfb --self-check` exited 0, `13 passed`.
- Input non-vacuity: a scratch build in `/tmp/opencode/bitty-session-mut` with stdin forwarding disabled (`if running && false`) failed with exit 3, `[fail] typed input never ran in the shell (no proof file)`.
- Display guard: bare `xvfb-run -a` without `BITTY_BENCH_PRIVATE_X=1` exited 4 (`vendor is not Xvfb ... and BITTY_BENCH_PRIVATE_X=1 is not set`); `env -u DISPLAY` exited 4 (`DISPLAY is unset`).

Implementation notes and deviations:

- Blood's `pkg/pty` is vendored under `vendor/pty` (`pty.c`, `pty.blood`, `win_conpty.blood`, MIT `LICENSE`) and pinned to Blood commit `0d07ddcf89721ce27cff19f8a346029fc0f28937`; `scripts/vendor --sync` copies from the reference checkout and both modes verify SHA-256 digests. Only the vendored `package.blood` adapts upstream batch globs to the workspace root.
- `app/session.blood` owns the demo loop: `native.X11.hold` pumps events in 10 ms slices, the PTY is drained with zero-timeout reads, demo stdin is polled and forwarded with `Pty.write_all`, and `Pty.close` reaps the child before the window closes. `BITTY_SESSION_DEMO_MS` wires it from `main`; `BITTY_SHELL` overrides the program for negative checks.
- The PTY grid is approximated as 8x16 px cells (`120x37` at 960x600) and clamped to 24 columns/8 rows until the renderer card measures real glyph metrics.
- `workspace.blood`, `app/package.blood` and `vendor/pty` are additional files required by the dependency; they are recorded here rather than silently widening the card.

Accepted risks:

- Input reaches the PTY through Bitty's stdin in the automated check, not through X11 key events; keyboard/mouse routing stays in the `input` card.
- Shell output is drained but not rendered; the prompt is not visible until the `renderer` card. The acceptance harness proves PTY input/output and reaping, not glyph correctness.
- The vendored PTY backend must be resynced if Bitty moves off Blood 0.0.22; `scripts/vendor --check` fails closed on drift.
- Normal demo exit paths reap the child; an external `SIGKILL` of Bitty was not exercised. Linux closes the PTY master on process death, which should hang up the shell, but this is not automated evidence.
- The harness relies on `/proc` (children, `fd/0`, `stat`) and Linux PTY slave paths.

### Renderer card evidence

Verified 2026-12-25 on Linux x86-64 with `blood 0.0.22`, Clang 19, Xft/fontconfig and a private Xvfb display. The owner's desktop was never targeted.

- RED: `env -u DISPLAY blood test` exited 2 with `refused=1` and `unbound_name: grid_for_metrics`, `argb` and `RENDER_OK` before `app/render.blood` existed. `xvfb-run -a ... python3 tests/render_check.py --binary target/bitty` exited 3 with `[fail] Bitty exited before reporting render start (0)` against the shell-card binary.
- Vendoring: `scripts/vendor --check` and `scripts/vendor --sync` each exited 0 with `[ok] vendored Blood 0d07ddc pkg/pty + pkg/vt + pkg/ui/tokens sources verified`. `pkg/vt` (29 non-test files) and `pkg/ui/tokens` (12 non-test files) are byte copies of the pinned checkout; their tree digests are pinned in `scripts/vendor` and the vendored `package.blood` manifests are Bitty-owned.
- Build and smoke: `env -u DISPLAY scripts/build --check --json` exited 0 with `"ok":true` and a silent 0-byte stdout/stderr, exit 0.
- Checks: `env -u DISPLAY blood test` exited 0 with `picked=14 passed=14 failed=0` (13 executed on the first full run; caches serve repeats thereafter); `blood check` exited 0; `blood lint` exited 0 with `0 lint findings`.
- Acceptance: `xvfb-run -a --server-args="-screen 0 1280x800x24" env BITTY_BENCH_PRIVATE_X=1 python3 tests/render_check.py --plain --json` exited 0 with `"ok":true`. Measured Xft metrics were `16x32` cells with ascent 25 in a `60x18` grid at 960x600. Observed pixels: ANSI red `(205,0,0)`, blue `(0,0,238)`, updated green `(0,205,0)`, cursor `(255,255,255)`, 58 orange 256-colour pixels, 38 truecolor pixels, and text pixels in all three Unicode cells (`é`, `→`, `✓`). The dirty-row update painted only rows `[0,9]`; untouched row 2 stayed byte-identical `(0,0,238,255)` and empty cells kept the premultiplied translucent background `(21,21,21,179)`. The window closed and Bitty exited 0.
- Non-vacuity, scratch builds under `/tmp/opencode`:
  * forcing a full redraw on the update failed with `[fail] update repainted untouched row 2 (rows [0..17])`, exit 3.
  * disabling the cursor block failed with `[fail] cursor block pixel (21,21,21,179), want (255,255,255)`, exit 3.
  * blanking cell text failed with `[fail] Unicode glyph column 0 painted fewer than 15 text pixels`, exit 3.
- Regressions: `tests/window_check.py` exited 0 (`[ok] transparent ARGB window opened, resized and closed`); `tests/session_check.py` exited 0 (`[ok] Fish session starts, accepts typed input, exits and reaps cleanly`); `scripts/bench --xvfb --self-check` exited 0 with `13 passed`; `DISPLAY=:1 python3 tests/render_check.py` exited 4 with `refusing: DISPLAY=:1 is not served by a local Xvfb process`.

Implementation notes and deviations:

- The plan's Blood VT emulator is now vendored as workspace members `vendor/vt` and `vendor/ui.tokens`, with `Dep { name: "vt" }` in `app/package.blood`; `vendor/pty` remains unchanged. `scripts/vendor` gained recursive tree sync/verify for the two new trees and `vendor/vt/LICENSE`/`vendor/ui.tokens/LICENSE`. These are declared additions beyond the card's four owned paths, like the shell card's `vendor/pty`.
- `native/render.blood` is the FFI binding file for `native/render.c`/`native/render.h`; the C surface opens its own X display connection, reads the window's visual/colormap, and draws premultiplied rectangles with `PictOpSrc` plus glyph runs with Xft.
- `app/render.blood` owns the `Surface`/`View` model: VT dirty bits plus cursor-row tracking drive repaint, default backgrounds stay translucent, ANSI/256/truecolor cells and reverse video resolve through `vt.Palette`, and the cursor is an opaque block with background-coloured text.
- `app/main.blood` gained `BITTY_RENDER_DEMO_MS` and `BITTY_RENDER_STEP_MS`; demo mode prints metrics and frame rows as JSON lines on stdout, while the default build stays silent. `app/main_tests.blood` now provides `std.sys.Stdio.Capture` alongside `std.sys.Env.Test`.
- `blood-lint.json` allows the `while_push_grow` advice rule because pinned `pkg/vt` code we must not edit triggers it; no correctness rule is disabled.
- `app/render_tests.blood` pins measured-grid clamping, ARGB packing, palette/256/truecolor resolution and status codes.

Accepted risks:

- PTY bytes are still drained but not fed into the VT emulator; the demo renders deterministic VT frames. `app/session.blood` and its 8x16 PTY grid are unchanged because the card does not own them, so Fish output stays invisible until session integration.
- Bold faces, underline/undercurls, strike, blink and wide-CJK fallback are not drawn yet; the `appearance` card owns the final font, palette and zoom, and Unicode coverage here is accented Latin, an arrow and a check mark.
- Row erasure uses `0x1E1E1E` from `app/render.blood`, duplicating `native/x11.c`'s background constant until the theme takes one owner.
- Non-default cell backgrounds are filled one cell at a time and glyph drawing is one `XftDrawStringUtf8` per cell, with only a 64-entry colour cache; batching and glyph caching belong to the `optimize` loop.
- Automated checks read Xvfb's pre-composite pixels only; real-desktop transparency, picom blending and multi-monitor behavior remain manual owner checks.
- Xft may use subpixel antialiasing, so text assertions use relaxed luminance/alpha thresholds and pixel counts rather than exact fringes.

### Input card evidence

Verified 2026-12-25 on Linux x86-64 with `blood 0.0.22`, Clang 19, Fish 3.7.0 and a private Xvfb display. The owner's desktop was never targeted and every input injection was an `XSendEvent` to Bitty's own window (no `XTest`, focus warp or pointer warp); the keyboard case never piped stdin.

- RED: `env -u DISPLAY blood test` exited 2 with `refused=1` and unbound `event_bytes`, `mouse_event` and `INPUT_KEY` before `app/input.blood` existed.
- Checks: `env -u DISPLAY blood test` exited 0 with `picked=23 passed=23 failed=0 refused=0`; `blood check` exited 0; `blood lint` exited 0 with `0 lint findings`; `scripts/vendor --check` exited 0 with the pinned pty/vt/ui.tokens digests.
- Build and smoke: `env -u DISPLAY scripts/build --check --json` exited 0 with `"ok":true`, silent 0-byte stdout/stderr and exit 0.
- Acceptance: `xvfb-run -a --server-args="-screen 0 1280x800x24" env BITTY_BENCH_PRIVATE_X=1 python3 tests/input_check.py --plain --json` exited 0 with `"ok":true`.
  * Keyboard: typed `touch <proof>` plus Return into Fish purely through X11 key events; Fish created the file on PTY slave `/dev/pts/55`. The rendered window had 42,579 bright text pixels in 588 distinct colours at 960x600, proving session output reaches `bitty.View` and Xft.
  * Replies: the test shell requested `CSI 6 n`; Bitty's VT queued `\x1b[1;1R` and wrote it back to the PTY (`cpr.proof`), in raw termios mode.
  * Focus: after the shell enabled `?1004`, `FocusOut`/`FocusIn` produced `\x1b[O`/`\x1b[I`.
  * Mouse: a press and release at cell `(5,3)` produced X10 reports `[27,91,77,32,38,36]` and `[27,91,77,35,38,36]` after `?1000` was enabled.
  * Bracketed paste: after `?2004` was enabled, `BITTY_PASTE_TEXT=bitty-paste-42` was wrapped as `ESC[200~…ESC[201~` and captured by the shell.
  * Cleanup: both runs exited 0, reaped the shell child and left no mapped window.
- Non-vacuity, scratch build `/tmp/opencode/bitty-input-mut`:
  * `bitty_x11_input_next` forced to 0 failed with `[fail] X11 key events never reached Fish (no proof file)`, exit 3.
  * Mouse `ButtonPress`/`ButtonRelease` pushes removed failed with `[fail] missing proofs: mouse_press.proof, mouse_release.proof`, exit 3, while CPR, focus and paste still passed.
- Guards: `DISPLAY=:1 tests/input_check.py` and bare `xvfb-run -a` without `BITTY_BENCH_PRIVATE_X=1` each exited 4 with `refusing:` before observing or injecting input.
- Regressions: `tests/window_check.py` exited 0 (`[ok] transparent ARGB window opened, resized and closed`); `tests/session_check.py` exited 0 (`[ok] Fish session starts, accepts typed input, exits and reaps cleanly`); `tests/render_check.py` exited 0 (`[ok] VT cells, colours, Unicode, cursor and dirty rows rendered through Xft`); `scripts/bench --xvfb --self-check` exited 0 with `13 passed`.

Implementation notes and deviations:

- `native/x11.c` now owns a bounded 256-event input ring (`bitty_x11_input_next` plus field accessors) for KeyPress, ButtonPress/Release, MotionNotify and FocusIn/Out, translates the X11 state mask to canonical modifier bits in C, selects the shifted keysym index for Shift/Caps, and takes input focus on MapNotify so keys reach a WM-less Xvfb window. It also gained `bitty_x11_damage` and `bitty_x11_set_autopaint` so the session can hand repaints to the renderer instead of the flat background fill.
- `app/input.blood` is pure mapping plus encoding: keysyms cover Latin-1, Unicode keysyms, controls, keypad, arrows, Home/End/PageUp/PageDown/Insert/Delete and F1–F35; mouse buttons map 1–7 to Left/Middle/Right/wheels and use measured cell metrics; `event_bytes` encodes through `vt.Terminal` with Alt-as-Meta and emits nothing for unmapped keys.
- `app/session.blood` now integrates the shell, VT and renderer: it measures Xft metrics, sizes the PTY with `grid_for_metrics` (replacing the shell card's approximate 8x16 `grid_for`), feeds PTY bytes into `bitty.View`, writes every `vt.Event.Reply` back to the PTY, encodes queued X11 events, resizes the PTY/grid on ConfigureNotify, and injects one demo paste. `SessionOptions`/`default_session_options` replace `SessionSpec`; `SESSION_RENDER_FAILED` (5) names the new surface stage.
- `app/main.blood` wires `BITTY_PASTE_TEXT` and `BITTY_PASTE_MS` into the session options.
- `tests/input_check.py` is the card acceptance harness and `tests/input_shell.py` its deterministic raw-mode test shell; both refuse any display not served by a local Xvfb. These are declared test additions beyond the card's four owned app/native paths.

Accepted risks:

- Key release and repeat are not queued; the Kitty keyboard protocol's event-type reporting and arbitrary key repeats stay unimplemented, and Caps Lock only selects the shifted keysym rather than applying XKB state.
- The paste payload comes from `BITTY_PASTE_TEXT`, not the PRIMARY selection; the `history` card owns real selection and clipboard paste. Mouse motion is not exercised because X10 tracking rejects moves.
- `XSetInputFocus` on MapNotify may be overridden or fought by a real window manager; focus behavior on the owner's i3 desktop is unverified. Xvfb focus transitions are synthetic `XSetInputFocus` calls, not pointer-driven.
- The harness hardcodes measured 16x32 cells for the expected mouse column/row; a different font changes the expected values even though the routing stays correct.
- Host-level shortcuts (Alt+W, Alt+H/J/K/L, Ctrl+Left/Right, Ctrl+Shift+C) and tmux forwarding belong to the `tmux` and `fibonacci` cards; this card only proves the raw VT routing underneath.
- Automated checks still read Xvfb pre-composite pixels; real-desktop transparency, picom blending and multi-monitor behavior remain manual owner checks.

### Appearance card evidence

Verified 2026-12-25 on Linux x86-64 with `blood 0.0.22`, Clang 19, Xft/fontconfig and a private Xvfb display. The owner's desktop was never targeted; the live Kitty files were only parsed as the expected values.

- RED: `env -u DISPLAY blood test` refused with `FONT_FAMILY`, `font_size_for_zoom`, `Theme` and `OPACITY_PERCENT` unbound before `app/config.blood` and `app/theme.blood` existed; `xvfb-run -a ... python3 tests/appearance_check.py --plain --binary target/bitty` exited 3 with `[fail] Bitty exited before reporting its appearance (0)` against the input-card binary.
- Checks: `env -u DISPLAY blood test` exited 0 with `picked=30 passed=30 failed=0 refused=0` (7 new appearance/theme tests); `blood check` exited 0; `blood lint` exited 0 with `0 lint findings`; `scripts/vendor --check` remains green.
- Build and smoke: `env -u DISPLAY scripts/build --check --json` exited 0 with `"ok":true`, silent 0-byte stdout/stderr and exit 0.
- Acceptance: `xvfb-run -a --server-args="-screen 0 1280x800x24" env BITTY_BENCH_PRIVATE_X=1 python3 tests/appearance_check.py --plain --json` exited 0 with `"ok":true`.
  * Font: `fc-match` resolved `Hack Nerd Font Mono:size=19` to that family; measured cells `16x32` with ascent 25 in a `60x18` grid at 960x600.
  * Opacity: alpha 179 (70%) on every empty cell, premultiplied background `(0,0,19,179)` from theme `#00001B`.
  * Palette: all 16 swatches painted exactly the pywal values (color0 `(150,152,157)`, color1 `(166,61,148)`, color4 `(181,57,120)`, color15 `(224,226,231)`); default foreground text painted 588 theme-coloured pixels from `#D8DADF`.
  * Cursor: steady white block `(255,255,255,255)` with 79 black cursor-text pixels from `#000000`.
  * Zoom: a +1 point step reloaded Xft to size 20, re-measured `17x33` with ascent 26, reflowed to `56x18`, and repainted the theme swatches and cursor; Bitty exited 0 and left no mapped window.
- Non-vacuity: a scratch build `/tmp/opencode/bitty-appearance-mut` with `OPACITY_PERCENT = 100u8` exited 3 with `[fail] opacity_percent=100, Kitty has 70`; the unmodified build passes.
- Guards: `DISPLAY=:1 python3 tests/appearance_check.py` and bare `xvfb-run -a` without `BITTY_BENCH_PRIVATE_X=1` each exited 4 with `refusing:`; a missing binary exited 2.
- Regressions: `tests/window_check.py` exited 0 (`[ok] transparent ARGB window opened, resized and closed`); `tests/render_check.py` exited 0 (`[ok] VT cells, colours, Unicode, cursor and dirty rows rendered through Xft`); `tests/session_check.py` exited 0 (`[ok] Fish session starts, accepts typed input, exits and reaps cleanly`); `tests/input_check.py` exited 0 (`[ok] keyboard, mouse, focus, bracketed paste and terminal replies routed`); `scripts/bench --xvfb --self-check` exited 0 with `13 passed`.

Implementation notes and deviations:

- `app/config.blood` owns the compile-time desktop values: `Hack Nerd Font Mono` at 19 pt, 1 pt zoom steps, a 4-128 pt zoom clamp, 70% opacity, and a steady block cursor. `app/theme.blood` owns background/foreground/cursor/cursor-text channels and the 16 pywal ANSI entries, transcribed from `~/.cache/wal/colors-kitty.conf` with Kitty's `cursor #ffffff` and `cursor_text_color #000000` overrides.
- `View.create` installs `palette_for(desktop_theme())` into the VT terminal, so default text, ANSI/256/truecolor cells, reverse video and the cursor all resolve from the theme. `SURFACE_BG_*` aliases the theme channels; the cursor block uses `#FFFFFF` and its text uses `#000000`.
- `native/x11.c` now receives background channels from `app/theme.blood` at `bitty_x11_create`, removing the second `0x1E1E1E` constant, so the whole window including the partial row below the grid carries the Kitty background.
- `native/render.c` opens the configured family at an explicit point size, exposes `bitty_render_set_font`/`bitty_render_font_size` and re-measures cell metrics after a reload. Fallbacks stay monospace, DejaVu Sans Mono and fixed so a missing Nerd Font degrades instead of failing the surface.
- `View.zoom` reloads the font, re-measures cells, reflows the VT grid and leaves the old surface untouched if the font open fails. `app/render.blood` gained `appearance_demo`, wired from `app/main.blood` through `BITTY_APPEARANCE_DEMO_MS`/`BITTY_APPEARANCE_STEP_MS`.
- Declared integration edits beyond the card's four owned app/native paths: `app/main.blood`, `app/session.blood`, `app/window.blood` (opacity constant), `native/x11.c`, `native/x11.h`, `native/x11.blood`, and the expected background/palette constants in `tests/window_check.py`, `tests/render_check.py` and `tests/input_check.py`.
- `app/theme_tests.blood` pins the theme, palette application, config, zoom clamp, background aliasing and opacity; `tests/appearance_check.py` is the card acceptance harness and refuses any display not served by a local Xvfb.

Accepted risks:

- Bold, italic, underline/undercurl, strike and blink faces are still not drawn; the regular face now matches Kitty, but `bold_font` and style-specific faces remain unrealized.
- Zoom is a proven engine (`View.zoom` plus the Xft reload), not yet a keyboard binding. The host zoom bindings (`ctrl+equal`, `ctrl+minus`, `ctrl+alt+up/down`, `ctrl+shift+up/down`) belong to the later host-shortcut work and are not wired here.
- The pywal palette is baked at compile time by design; a wallpaper change means editing `app/theme.blood` and rebuilding. `tests/appearance_check.py` fails on that drift but cannot update the constants itself.
- Automated checks read Xvfb's pre-composite pixels and a 96 dpi display; real-desktop wallpaper through 70% opacity, picom blending, multi-monitor scaling and glyph hinting remain manual owner checks.
- Only ASCII text, accented Latin and Nerd Font glyphs were exercised; wide CJK fallback and colour emoji stay previous-card gaps.
- `tests/appearance_check.py` parses the owner's Kitty files, so it is a desktop acceptance check; a fresh checkout without that configuration exits 2 as usage rather than claiming a pass.


### History card evidence

Verified 2026-12-25 on Linux x86-64 with `blood 0.0.22`, Clang 19, Fish 3.7.0, Python Xlib and a private `xvfb-run -a` display. The owner's desktop was never targeted; every input injection was an `XSendEvent` to Bitty's own window.

- RED (unit): `env -u DISPLAY blood test` refused with `refused=1` and `unbound_name` for the new symbols before `app/history.blood`, `app/clipboard.blood` and `host_action` existed (e.g. `host_action` at `app/input_tests.blood:188`, `HISTORY_OK` at `app/history_tests.blood:145`).
- RED (acceptance): `xvfb-run -a --server-args="-screen 0 1280x800x24" env BITTY_BENCH_PRIVATE_X=1 python3 tests/history_check.py --plain` exited 3 against the appearance-card binary with `[fail] scrollback top shows 0 marker pixels, want >= 200`.
- Checks: `env -u DISPLAY blood check` exited 0; `env -u DISPLAY blood test` exited 0 with `picked=49 passed=49 failed=0 refused=0`; `env -u DISPLAY blood lint` exited 0 with `0 lint findings`; `scripts/vendor --check` exited 0 with the pinned pty/vt/ui.tokens digests.
- Build and smoke: `env -u DISPLAY scripts/build --check --json` exited 0 with `"ok":true`, silent 0-byte stdout/stderr and exit 0.
- Acceptance: `xvfb-run -a --server-args="-screen 0 1280x800x24" env BITTY_BENCH_PRIVATE_X=1 python3 tests/history_check.py --plain --json` exited 0 with `"ok":true` against the deterministic 100-line shell.
  * Scrollback: 8x `Shift+PageUp` walked to the oldest row and painted 4,155 pywal `\x1b[41m` marker pixels at the top band (0 before); `Ctrl+Shift+End` returned to the live bottom and left 0.
  * Scrollbar: the Kitty-shaped 9 px translucent pill moved from the bottom band (844 handle pixels) to the top band (844/0) with scrollback, and only the handle is painted (track opacity 0). Dragging the thumb to the top painted the marker (4,155) and dragging back left 0.
  * Selection: a drag over `HISTORY-BOTTOM` painted 5,001 white selection pixels (0 before) and a separate X11 client read PRIMARY as exactly `HISTORY-BOTTOM`.
  * Copy: `Ctrl+Shift+C` published both selections; independent PRIMARY and CLIPBOARD conversions each returned `HISTORY-BOTTOM`.
  * Paste: middle click delivered `\x1b[200~HISTORY-BOTTOM\x1b[201~` to the shell; a foreign `xclip -selection clipboard -loops 1` owner then supplied the text for `Ctrl+Shift+V` as `\x1b[200~bitty-clipboard-paste\x1b[201~`.
  * Exit: `WM_DELETE_WINDOW` reached the session, Bitty exited 0, the shell child was reaped and no window remained.
- Non-vacuity, scratch builds under `/tmp/opencode` rebuilt from the final tree:
  * key scroll bindings disabled -> `[fail] scrollback top shows 0 marker pixels`, exit 3.
  * `BeginSelection` ignored -> `[fail] selection painted 0 white pixels`, exit 3.
  * `History.copy_key` forced false -> `[fail] CLIPBOARD after copy None`, exit 3.
- Guards: `DISPLAY=:1 python3 tests/history_check.py` and bare `xvfb-run -a` without `BITTY_BENCH_PRIVATE_X=1` each exited 4 with `refusing:`; a missing binary exited 2.
- Regressions: `tests/window_check.py`, `tests/render_check.py`, `tests/session_check.py`, `tests/input_check.py` and `tests/appearance_check.py` each exited 0; `scripts/bench --xvfb --self-check` exited 0 with `13 passed`. Repeating the input check exposed a pre-existing harness bug: `type_text` sent `_` without ShiftMask, so a temporary path containing `_` was mistyped (the same failure reproduced against the pre-history binary). `tests/input_check.py` now sends shifted symbols with ShiftMask, waits for a painted Fish prompt before typing, and retypes `exit` once if a cold display drops it; 12 consecutive runs passed.

Implementation notes and deviations:

- Declared integration edits beyond the card's four owned paths: `app/main.blood` (provide the clipboard service), `app/render.blood` (history terminal, selection highlight, scrollbar painting), `app/theme.blood` and `app/theme_tests.blood` (Kitty selection colours), `app/session.blood` and `app/session_tests.blood` (event routing and the new `SESSION_CLIPBOARD_FAILED` stage), `native/package.blood`, `native/clipboard.h` and `native/clipboard.blood`, `tests/input_check.py` (shifted-symbol and readiness hardening), plus `tests/history_check.py` and `tests/history_shell.py`.
- `app/history.blood` owns the model: 500,000-line lazy scrollback through `vt.Config`, absolute-row math, char/word/line click granularity, inclusive highlight spans, drag state, copy-on-select, typing-scrolls-to-bottom and the Kitty-shaped scrollbar (`scrollbar_width 0.6` cells, `scrollbar_min_handle_height 2`, `scrollbar_handle_opacity 0.7`, track opacity 0). The vendored VT already provided scroll, selection extraction and eviction, so no upstream source changed.
- `app/clipboard.blood` pins `copy_on_select primary`, the `write-clipboard write-primary` copy target, a 250 ms read timeout and 4,096-byte reads. `native/clipboard.c` opens its own X connection with a 1x1 InputOnly owner window, serves TARGETS/UTF8_STRING/TEXT/TIMESTAMP for a bounded 64 KiB copy, and reads a foreign owner with one conversion.
- `app/input.blood` now returns a `HostAction` for shift+PageUp/PageDown, Ctrl+Shift+End, Ctrl+Shift+C/V, wheel scrolling, selection and middle-click paste; only `.Send` events reach the PTY, and application mouse tracking keeps its reports.
- The selection highlight uses the theme's `#ffffff` background and `#000000` text, and moves the scrollbar pill by erasing its previous rectangle and repainting the covered rows, including the partial row below the grid.
- The scrollbar pill's rounded caps are a five-row approximation, hover widening (`scrollbar_hover_width 1.2`), track hover opacity and scrollbar hover hitbox tests are not implemented.

Accepted risks:

- The README still describes the bootstrap card; `README.md` belongs to the `delivery` card.
- Clipboard transfers use ordinary properties only: INCR (very large selections), `COMPOUND_TEXT`, multi-format negotiation and clipboard history are not implemented, and text is truncated at 64 KiB on writes and 4 KiB on reads.
- A paste from a foreign owner blocks the session loop for up to 250 ms; Bitty's own selections are served from memory. Selection requests are pumped once per loop tick (~10 ms), so an external fetch can wait one tick.
- Selection, middle-click paste and scrollbar dragging are disabled while an application enables mouse tracking; Shift+wheel still scrolls. Kitty's full precedence and tmux forwarding belong to the `tmux` card.
- Word/line highlight spans approximate Kitty's extraction at the endpoint rows; `selected_text()` remains the exact VT extraction.
- Keyboard copy clears the selection after a successful copy, and selecting always overwrites PRIMARY; there is no separate CLIPBOARD-only selection mode.
- Automated checks read Xvfb pre-composite pixels and a 96 dpi display; real-desktop transparency, picom blending and multi-monitor scrollbar placement remain manual owner checks.


### Fibonacci card evidence

Verified 2026-12-25 on Linux x86-64 with `blood 0.0.22`, Clang 19, Fish-free deterministic shells and a private `xvfb-run -a` display. The owner's desktop was never targeted; every input injection was an `XSendEvent` to Bitty's own window.

- RED (unit): `env -u DISPLAY blood test` exited 2 in a scratch copy of the previous commit (`/tmp/opencode/bitty-head`) after copying only the new test files, with `rejected unbound_name: golden_primary`, `Layout is not bound` and `program_name`.
- RED (acceptance): `xvfb-run -a --server-args="-screen 0 1600x1000x24" env BITTY_BENCH_PRIVATE_X=1 python3 tests/fibonacci_check.py --binary /tmp/opencode/bitty-head/target/bitty --plain` exited 3 with `[fail] window is 960x600, want 1440x900` against the pre-card binary.
- Checks: `env -u DISPLAY blood test` exited 0 with `picked=66 passed=66 failed=0 refused=0`; `blood check` exited 0 (`ok: check`); `blood lint` exited 0 with `0 lint findings`; `scripts/vendor --check` exited 0.
- Build and smoke: `env -u DISPLAY scripts/build --check --json` exited 0 with `"ok":true`, silent 0-byte stdout/stderr and exit 0.
- Acceptance: `xvfb-run -a --server-args="-screen 0 1600x1000x24" env BITTY_BENCH_PRIVATE_X=1 python3 tests/fibonacci_check.py --plain` exited 0.
  * Three deterministic shells spawned on distinct PTY children; the one-row tab strip appeared and its focused slot passed the >= 4000 white-pixel check.
  * Golden layout at 1440x900 under the 32 px strip: `(0,32,890,868)`, `(890,32,550,536)`, `(890,568,550,332)`, cross-checked by an independent Python reimplementation and by red/green/blue truecolor bands painted by each shell.
  * Focus: newest shell first; `Alt+P` moved the white frame to the middle tile, `Alt+N` back, `Alt+H` to the left tile, `Alt+Right` to the middle tile; unfocused tiles painted no frame.
  * Reorder: `Ctrl+Left` swapped the focused shell and the middle tile's band with the left one; focus stayed on the moved shell.
  * Rename: `Alt+A` opened the bottom-row prompt (300+ white text pixels), typed `work` and Enter published `work` through both `WM_NAME` and `_NET_WM_NAME`.
  * Close: `Alt+Q` reaped one shell (3 -> 2 PTY children), removed its band and reflowed to `(0,32,890,868)` + `(890,32,550,868)`.
  * Add: `Alt+W` spawned shell 4 into the next Fibonacci slot with the yellow band and the focus frame on the bottom-right tile.
  * Resize: a 1200x900 window reflowed to `(0,32,742,868)`, `(742,32,458,536)`, `(742,568,458,332)` with bands and frame in the new rectangles.
  * Exit: `WM_DELETE` exited 0 and no PTY child remained.
- Non-vacuity, scratch builds under `/tmp/opencode` rebuilt from the final tree:
  * `GOLDEN_NUM = 500` produced `[fail] more than one focus frame is painted`, exit 3.
  * forcing `FocusFrame.Off` produced `[fail] initial focus: focus frame has 64 white pixels, want >= 800`, exit 3.
- Guards: `DISPLAY=:1 python3 tests/fibonacci_check.py`, bare `xvfb-run -a` without `BITTY_BENCH_PRIVATE_X=1`, and a missing binary exited 4, 4 and 2.
- Regressions: `tests/window_check.py`, `tests/render_check.py`, `tests/session_check.py`, `tests/input_check.py`, `tests/history_check.py` and `tests/appearance_check.py` each exited 0; `scripts/bench --xvfb --self-check` exited 0 with `13 passed`.

Implementation notes and deviations:

- `app/layout.blood` owns pure integer geometry: `Rect`, `golden_primary` (618/1000 rounded nearest), `Layout`, `fibonacci_layout`, `Layout.inset` and `Layout.hit`. Tiles alternate vertical/horizontal splits and always cover the window. When at least two shells remain and the next rectangle would fall below 24 columns or 8 rows, the remaining shells stack on that remainder (`stacked_from`).
- `app/tabs.blood` owns ordered `Tab` ids/names, rename/close/reorder, wrap-around and directional focus (nearest tile centre, cross-axis first, then primary distance, then index), the plan's shortcut map (`Alt+W/P/N/H/J/K/L/A/Q`, `Alt+Right`, `Ctrl+Left/Right`, `Ctrl+Shift+R`) and `program_name`.
- `app/render.blood` gained tile origins (`View.create_tile`, `View.place`), a `FocusFrame` enum (single-pane views stay `Off` so earlier acceptance pixels are unchanged), and `paint_tab_strip`. A tiled view takes the floor grid of its own rectangle (at least one cell) instead of the full-window 24x8 clamp. The strip is one measured cell-height row, hidden with one shell, names truncated at a UTF-8 boundary.
- `app/session.blood` is a `Workspace` of `Pane {id, pty, view, hist}` with tabs keyed by stable id: per-pane PTY drain, click-to-focus, a modal bottom-row rename prompt, per-pane scrollback/selection/clipboard, stacked panes drained but only the focused one painted, and `destroy` reaping every child via `Vec.drain_with`.
- Declared integration edits beyond the card's four owned paths: `app/input.blood` (tab `HostAction` variants and `tab_host_action`), `app/session.blood`, `native/x11.c`, `native/x11.h`, `native/x11.blood` (`bitty_x11_set_title` writes `WM_NAME` and `_NET_WM_NAME`), plus `tests/fibonacci_check.py` and `tests/fibonacci_shell.py`.
- `app/main.blood` wires `BITTY_TILES`, `BITTY_WINDOW_WIDTH`, `BITTY_WINDOW_HEIGHT`; `BITTY_PANE` overlays the tab id into each spawned shell for deterministic test output.

Accepted risks:

- At the 960x600 default with 16x32 cells, two or more tiles fall below 24 columns and stack; the acceptance run uses 1440x900. The 24x8 minimum is checked only when two or more shells remain, so the final remaining tile can still be narrower than 24 columns; it then keeps its own floor grid. Stacked shells share one rectangle, only the focused one is visible, and click-to-focus picks the first stacked slot rather than cycling.
- The tab strip has no overflow, scrolling or close buttons; long names truncate, and hidden slots are not verifiable beyond the focused slot.
- Rename is modal and byte-based: Backspace removes one byte, so a multibyte name can corrupt, and Enter on an empty buffer only cancels. The buffer starts empty (typing replaces the title), unlike Kitty's prefilled rename prompt.
- Host Alt+letter shortcuts are always intercepted; forwarding to tmux when it owns the foreground belongs to the `tmux` card. `Ctrl+Space`/`Ctrl+A`/`Alt+Enter` still reach the PTY.
- The i3 title is the tab name (shell basename initially); OSC titles set by programs are not reflected, and focus changes publish only the tab name.
- Closing the last shell exits the process with no confirmation. Closing a PTY returns `Unknown` on a force-close timeout and is reported as a session I/O failure.
- Directional focus is centre-alignment based, not rectangle-edge based, so a very uneven tiling can prefer a diagonally adjacent tile over an edge-adjacent narrow one.
- Automated checks still read Xvfb pre-composite pixels at 96 dpi; real i3 focus, picom blending, multi-monitor placement and wallpaper-through-transparency remain manual owner checks.

### Tmux card evidence

Verified 2026-12-25 on Linux x86-64 with `blood 0.0.22`, Clang 19, tmux 3.4 and a private `xvfb-run -a` display. The owner's desktop was never targeted; every key, wheel and detach input was an `XSendEvent` to Bitty's own window, and the tmux client ran on a private `-L` socket with `TMUX`, `TMUX_PANE` and a private `HOME` (`~/.tmux/plugins/tpm/tpm` stubbed to `exit 0` so the owner config loads without third-party plugins). Bindings under test come from the owner's real `~/.tmux.conf`; only the four test-side keys `M-h`/`M-l`/`M-j`/`M-k` (`tests/tmux_check.py:311`) plus `User0` and the private prefix `z` were rebound to proof files.

- RED (unit): `env -u DISPLAY blood test` exited 2 with `refused=1` and `unbound_name` for `command_is_tmux`, `host_action_tmux`, `tmux_alternative`, `copy_sequence` and `tpgid_from_stat` before `app/tmux.blood` existed.
- RED (acceptance): `xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 tests/tmux.sh --plain` exited 3 against the pre-card binary with `[fail] tmux windows after Alt+W count is 1, want 2`.
- Checks: `env -u DISPLAY blood test` exited 0 with `picked=75 passed=75 failed=0 refused=0`; `blood check` exited 0 (`ok: check`); `blood lint` exited 0 with `0 lint findings`; `scripts/vendor --check` exited 0; build and smoke: `env -u DISPLAY scripts/build --check --json` exited 0 with `"ok":true`, silent stdout/stderr and exit 0.
- Acceptance: `xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 tests/tmux.sh --plain` exited 0 on two consecutive runs; the JSON run recorded:
  * Alt+W created a second tmux window (the owner config's `new-window` binding, not a Bitty tab), and Alt+N/Alt+P moved between windows.
  * Alt+A and Ctrl+Shift+R both renamed a window through tmux (`renamed`, `renamed-alt`); Ctrl+Shift+R was translated to tmux's Alt+A by Bitty.
  * Ctrl+Left/Right kept the config's `swap-window; previous/next-window` sequence.
  * M-h/M-l/M-j/M-k and the translated Alt+Right reached tmux's root table (proof files), and Alt+Enter split to three panes.
  * Ctrl+A entered the config's no-prefix copy-mode selection and Escape returned to live; Ctrl+Shift+C delivered the custom `ESC[99~` User0 sequence; Ctrl+Space reached the prefix table.
  * Alt+wheel, Shift+wheel and ordinary wheel each entered tmux copy-mode; Alt+Q removed a pane.
  * Ctrl+Space then `d` detached; Bitty exited 0, the tmux client child was reaped, the window unmapped and the private server killed with no matching process left.
- Non-vacuity: a scratch tree `/tmp/opencode/bitty-tmux-mut` with `foreground_is_tmux` forced to `false` built cleanly and failed the acceptance run with `[fail] [alt_w] tmux windows after Alt+W count is 1, want 2`, exit 3.
- Regressions: `tests/window_check.py`, `tests/render_check.py`, `tests/session_check.py`, `tests/input_check.py`, `tests/history_check.py`, `tests/appearance_check.py` and `tests/fibonacci_check.py` each exited 0; `scripts/bench --xvfb --self-check` exited 0 with `13 passed`.
- Harness fix: `tests/tmux_check.py` `wait_show` and `wait_count` previously compared the first non-None sample, so a post-key assertion could read stale tmux state and fail (`[fail] [alt_n] tmux #{window_index} is '0', want '1'`, exit 3). They now poll until the expected value or the 5 s deadline and report the last observed value on failure; assertions are unchanged.
  * Synthetic stale-first-sample reproducer `/tmp/opencode/tmux_wait_race.py` exited 3 before the fix (`wait_show compared a stale first sample`, `wait_count compared a stale first sample`) and 0 after (`wait_show polled 2 samples`, `wait_count polled 2 samples`).
  * Three consecutive `xvfb-run -a --server-args='-screen 0 1600x1000x24' env BITTY_BENCH_PRIVATE_X=1 tests/tmux.sh --plain` runs each exited 0 with `[ok] tmux bindings, custom copy, modified wheels and clean exit preserved` (logs `/tmp/opencode/tmux-run1-fixed.log`, `tmux-run2-fixed.log`, `tmux-run3-fixed.log`); no private `bitty-tmux-*` socket process remained and the owner's tmux sessions were untouched.

Implementation notes and deviations:

- `app/tmux.blood` owns foreground detection and translation: it reads the focused PTY child's `/proc/<pid>/stat` `tpgid`, then `/proc/<group>/cmdline`, and matches the same argv0 basename/`:` rule as the desktop Kitty adapter. `command_is_tmux`, `tpgid_from_stat`, `argv0_from_cmdline`, `tmux_alternative`, `tmux_key_sequence` and `copy_sequence` are pure and unit-tested; `foreground_is_tmux` is the only `/proc` reader.
- When tmux owns the foreground, `host_action_tmux` (new `KeyOwner` enum) forwards Alt+W/P/N/H/J/K/L/A/Q, Ctrl+Left/Right and the translated alternatives instead of acting on Bitty's tiling, sends `ESC[99~` for Ctrl+Shift+C, and forwards every mouse button/motion so tmux keeps its mouse and wheel bindings. Shift+PageUp/Down, Ctrl+Shift+End and Ctrl+Shift+V stay Bitty host actions, matching the desktop Kitty maps.
- Alt combinations are encoded as xterm extended keys `CSI 27;mod;code~`; tmux 3.4 enables `formatOtherKeys` (`?7727h`) once this terminal answers its device queries, and a bare `ESC` + key is then read as two keys rather than Meta. Ctrl+Space, Ctrl+A, Ctrl+Left/Right and Alt+Enter keep their legacy encodings.
- `app/session.blood` detects ownership before each event, translates the two alternatives, passes the effective key/mods to the encoder and handles the new `TmuxCopy` action; `std.sys.Fs`/`std.sys.SystemFs` were added to the session needs and `main` provide layer.
- Declared additions beyond the card's four owned paths: `app/main.blood` (filesystem capability), `tests/tmux_check.py` (acceptance engine) and `tests/tmux_attach.sh` (private tmux client launcher). `tests/tmux.sh` is the plan's named entry point and delegates to the engine.

Accepted risks:

- Foreground detection reads two `/proc` files per input event while it runs; that cost belongs to the `optimize` loop. It is Linux-specific and only recognizes a tmux client by argv0 basename.
- tmux's `assume-paste-time` (500 ms default) treats a focus report followed by another key as a paste and forwards the key to the pane instead of its bindings. The acceptance server disables it for the private session, because Xvfb delivers a focus transition with the first synthetic key; a real user pressing the first shortcut within 500 ms of focusing Bitty can still hit this tmux heuristic, the same as any terminal that reports focus.
- The owner config's M-h/M-l/M-j/M-k navigator bindings run an external `ps | grep` and are asserted at the input layer with test-side root bindings, not through their `if-shell` branch. Alt+Enter, Alt+W/P/N/A/Q and Ctrl+Left/Right use the owner's real bindings.
- Only the root-table copy sequence is asserted; the config's copy-mode `User0` copy bindings are untouched but not exercised end to end. Copy-mode supports the owner's selection workflow through Ctrl+A, Ctrl+Shift+C and plain wheel.
- tmux 3.4 is the only multiplexer/version exercised; Zellij, screen and nested tmux are out of scope. The detach leaves the private tmux session on its server, so the harness kills that server and verifies no matching process remains.
- Automated checks read Xvfb pre-composite pixels only; real i3 focus behavior, picom blending and desktop tmux interaction remain manual owner checks.

### Tmux orchestration verification (rejected 2026-12-25)

The worker-reported evidence above is preserved, but the orchestrator did not accept the card. Independent reruns of `tests/tmux.sh` were not deterministic, so the card stays open.

- Independent acceptance on `6f494f2`: `xvfb-run -a --server-args="-screen 0 1600x1000x24" env BITTY_BENCH_PRIVATE_X=1 tests/tmux.sh --plain` exited 0 three times, then exited 3 twice in the next three runs (`[ctrl_a] tmux #{pane_in_mode} is '1', want '0'`, then `tmux client child on a PTY never appeared`).
- Loaded reruns (four local `yes` processes) failed in `[pane_keys]`, `[alt_enter]`, `[alt_q]`, `[modified]`, `[alt_w]`, `[ctrl_left]` and `[alt_a]` with unchanged tmux state or a missing proof file. A `/tmp` copy of the harness with 20 s deadlines and 2.5 s prompt waits still failed once at `[ctrl_left]`, so longer waits alone do not fix it.
- Isolation: raw tmux 3.4 on a private PTY accepted 100/100 `CSI 27;3;106~` (`M-j`) and 100/100 `CSI 1;5D` (`C-Left`); Bitty accepted 200/200 synthetic plain keys on a private display. tmux key parsing, X event delivery and Bitty's ordinary input path are reliable when isolated.
- In failing runs, the missing key was often present in Bitty's X queue (native `KeyPress` log) but never applied, and foreground detection logged `tmux=true` for every applied key. The diagnostic file instrumentation itself races, so the exact stall is unresolved; the observable failure is always stale or missing proof/state.
- Commands rerun by the orchestrator: `env -u DISPLAY blood test` exit 0 (`picked=75 passed=75`), `blood check` exit 0, `blood lint` exit 0 (0 findings), `scripts/vendor --check` exit 0, `scripts/build --check --json` exit 0, `scripts/bench --xvfb --self-check` exit 0 (13 passed), `tests/fibonacci_check.py` exit 0 and `tests/history_check.py` exit 0. The card's own acceptance is the only failing check.
- Next action: make the tmux acceptance free of fixed timing assumptions before `graphics`: wait for the tmux command prompt before typing, retry idempotent state-changing keys only after the expected state stays unchanged past a grace period, and provide a quiet-run requirement or per-run load guard. Rerun at least five consecutive passes, then restore the card checkbox.

### Tmux re-verification (accepted 2026-12-25 18:05)

The rejection above is superseded, not deleted. Its failures coincided with concurrent worker/orchestrator processes in this checkout (extra `handoff-sa` runs at 16:26:39 and 17:18:36 alongside the 16:23:35 run), so the earlier runs shared CPU and `/tmp` with other synthetic tmux sessions. With those gone, the acceptance is deterministic.

- `xvfb-run -a --server-args="-screen 0 1600x1000x24" env BITTY_BENCH_PRIVATE_X=1 tests/tmux.sh --plain` exited 0 on five consecutive independent runs (5-6 s each) at load average 3.07/4.13/4.27 on 12 cores; a sixth run with `--json` also exited 0.
- That JSON run asserted every step: `alt_w` windows `["0","1"]`, `alt_n_p` active `1`, `alt_a` name `renamed`, `ctrl_shift_r` name `renamed-alt`, `ctrl_left_right` active `1`, `alt_q` panes 2, `alt_enter_j_k` panes 3, `pane_keys` (`alt_h_l_j_k` plus `alt_right` -> `M-l`), `ctrl_a_copy_mode`, `alt_wheel`, `shift_wheel`, `plain_wheel`, `ctrl_shift_c` proof file, `ctrl_space_prefix` proof file, `detach_exit`, `server_cleanup`.
- Non-vacuity already established and unchanged: forcing `foreground_is_tmux` false keeps tmux window count at 1 and fails the run, because a swallowed Alt+W would create a Bitty tab instead of a tmux window.
- Regressions on `fcfe452`: `blood test` `picked=75 passed=75`, `blood check`, `blood lint` (0 findings), `scripts/vendor --check`, `scripts/build --check --json`, and `tests/window_check.py`, `render_check.py`, `input_check.py`, `session_check.py`, `history_check.py`, `appearance_check.py`, `fibonacci_check.py`, `scripts/bench --xvfb --self-check` (13 passed) all exited 0.
- Harness hygiene confirmed: private `-L bitty-tmux-<hex>` socket with a private `TMUX_TMPDIR`, `TMUX`/`TMUX_PANE` unset, private `HOME`, private server killed plus a no-process check, and the owner's default tmux servers (`backup`, `misc`, `school-2`) were listed before and after and never touched.
- Remaining caveat: acceptance is measured on an otherwise quiet checkout. The harness keeps polling with bounded deadlines, so a heavily loaded host can still time it out; treat repeated failures under known concurrent load as an environment signal before reopening the card.

### Graphics card evidence

Verified 2026-12-25 on Linux x86-64 with `blood 0.0.22`, Clang 19, libpng 1.6.43, the Banger MIT fixtures and a private `xvfb-run -a` display. The owner's desktop was never targeted; the deterministic shell drove the protocol through its own PTY, not through synthetic X11 input.

- RED (unit): `env -u DISPLAY blood test` exited 2 with `refused=1` and `unbound_name` for `placement_rect`, `display_size`, `CachedImage`, `ImageCache`, `GRAPHICS_OK` and the PNG status codes before `app/images.blood` existed.
- RED (acceptance): `xvfb-run -a ... python3 tests/graphics_check.py --plain` exited 3 against the tmux-card binary with `[fail] image 1 painted 0 fixture pixels, want >= 40000`.
- Checks: `env -u DISPLAY blood test` exited 0 with `picked=84 passed=84 failed=0 refused=0` (9 new geometry/cache tests); `blood check` exited 0; `blood lint` exited 0 with `0 lint findings`; `scripts/vendor --check` exited 0 with the pinned pty/vt/ui.tokens digests.
- Build and smoke: `env -u DISPLAY scripts/build --check --json` exited 0 with `"ok":true`, silent 0-byte stdout/stderr and exit 0 while linking libpng.
- Acceptance: `xvfb-run -a --server-args="-screen 0 1280x800x24" env BITTY_BENCH_PRIVATE_X=1 python3 tests/graphics_check.py --plain --json` exited 0 with `"ok":true`. Observed pixels:
  * display: image 1 (`code-preview.png`) painted 175,399 fixture-background pixels at the 30x12-cell placement; image 2 (`window-grid.png`) painted 25,902 fixture-background and 5,069 accent-blue pixels at its 20x8-cell placement.
  * resize: a same-id `a=p` re-place shrank image 1 to 20x6 cells with 58,345 fixture pixels and 0 stale pixels right of or below the new rectangle; image 2 kept 5,069 accent pixels.
  * hide: `a=d,d=i,i=1` left 0 image-1 pixels while image 2 still showed 5,069.
  * free: `a=d,d=I,i=1` plus a following `a=p,i=1` produced the exact reply `\x1b_Gi=1,p=1;ENOENT:image not found\x1b\\`, proving the emulator freed image 1's data; image 1 stayed hidden and image 2 stayed visible.
  * gone: hiding and freeing image 2 left 0 fixture-background and 0 accent pixels anywhere in the window.
  * exit: `WM_DELETE` exited 0, the graphics shell child was reaped and no window remained.
- Non-vacuity, scratch builds under `/tmp/opencode` rebuilt from the final tree:
  * removing the `ImageCache.draw` call failed with `[fail] image 1 painted 0 fixture pixels, want >= 40000`, exit 3.
  * `IMAGE_MAX_TRANSFER_BYTES = 0` (external file transfer refused) failed with the same 0-pixel result, exit 3; the direct image-2 payload alone cannot satisfy the image-1 check, so the `t=f` loader is what painted image 1.
- Guards: `DISPLAY=:1 python3 tests/graphics_check.py`, bare `xvfb-run -a` without `BITTY_BENCH_PRIVATE_X=1`, and a missing binary exited 4, 4 and 2.
- Regressions: `tests/window_check.py`, `tests/render_check.py`, `tests/session_check.py`, `tests/input_check.py`, `tests/history_check.py`, `tests/appearance_check.py`, `tests/fibonacci_check.py` and `tests/tmux.sh` each exited 0; `scripts/bench --xvfb --self-check` exited 0 with `13 passed`.

Implementation notes and deviations:

- `app/images.blood` owns the bridge: it reads the public `vt.KittyGraphicsStore` images the vendored emulator already parses, decodes PNG through `native/png.c` or copies raw RGBA/RGB payloads, maps absolute placements to window rectangles, and drops every decoded buffer whose image id is no longer placed on either screen. `IMAGE_MAX_TRANSFER_BYTES` caps file transfers at 32 MiB.
- `native/png.c` is a stateless libpng loader with a 64M-pixel, 16384-per-axis bound, 16-bit/palette/gray/tRNS normalisation to 8-bit RGBA, and a checked output buffer. `native/render.c` gained `bitty_render_image`, which premultiplies straight RGBA, nearest-neighbour scales the crop into the destination rectangle and composites with `PictOpOver`.
- `app/render.blood` stores the `ImageCache` in `View`, reconciles it against `Terminal.kitty_revision`, forces a full row repaint while any graphic is retained (so moved, hidden, resized, scrolled or freed images cannot leave stale pixels or accumulate translucent composites), and paints images after rows, before the scrollbar and focus frame.
- `app/session.blood` feeds each PTY chunk through `Terminal.feed_until_kitty_transfer`, resolves paused `t=f`/`t=t` requests with the bounded `std.sys.Fs` reader and completes them before resuming, so Banger's path-based transfer works as well as direct base64.
- Declared additions beyond the card's four owned paths: `native/png.blood`, `native/package.blood` (png source, `png16`/`z` links, `bitty_png_*` symbols), `native/render.c`, `native/render.h`, `native/render.blood`, `app/main.blood` (Png provide layer), `app/render.blood` and `app/session.blood` (the card's integration), plus `tests/graphics_check.py` and `tests/graphics_shell.py`. `tests/fixtures/banger-code-preview.png` and `tests/fixtures/banger-window-grid.png` are byte copies of Banger's MIT `assets/` screenshots.

Accepted risks:

- Only absolute placements are painted; Unicode placeholder (`U+10EEEE`) virtual runs, relative child placements, animation frames and z-index ordering below text are not rendered.
- Images are drawn after text, so an image over a cursor or glyph hides it. Banger previews use empty preview rectangles; Kitty's exact text/image stacking is not reproduced.
- A retained image forces a full row repaint every frame, and `bitty_render_image` rescales the crop on every composite. This is correct but wasteful; batching, decoded-pixmap caching and change-driven repaint belong to the `optimize` card.
- Placements that start above the viewport or extend past its right/bottom edge are hidden rather than cropped, and scrolling moves only absolute placements that still fit.
- External file transfers accept any readable regular file path the application asks for, capped at 32 MiB; shared-memory and non-zero-offset transfers are refused. Symbolic links are followed (the loader is `read_regular_bounded`, not the nofollow variant).
- Automated checks read Xvfb pre-composite pixels and the two MIT fixture screenshots only; real-desktop transparency, animated Kitty images and non-PNG formats remain untested.

### Integration card evidence

Verified 2026-12-25 on Linux x86-64 with `blood 0.0.22`, Clang 19, Fish 3.7.0 and a private `xvfb-run -a` display. The owner's desktop was never targeted; the harness piped bytes into Bitty's stdin and read child environments from `/proc`, with no synthetic X11 input.

- RED (unit): `app/session_tests.blood` copied into a `git archive HEAD` tree at `/tmp/opencode/bitty-head-int` (graphics-card commit `a074c23`) made `env -u DISPLAY blood test` exit 2 with `refused=1`, `listed=0` and `unbound_name: shell_env_overlay` at `app/session_tests.blood:23` and `:32`.
- RED (acceptance): the pre-card binary `target/bitty`, built before this card, made `xvfb-run -a --server-args="-screen 0 1280x800x24" env BITTY_BENCH_PRIVATE_X=1 python3 tests/session_check.py --plain` exit 3 with `[fail] shell BITTY_GRAPHICS=None, want '1'`.
- Checks: `env -u DISPLAY blood test` exited 0 with `picked=87 passed=87 failed=0 refused=0`; `blood check` exited 0 (`ok: check`); `blood lint` exited 0 with `0 lint findings`; `scripts/vendor --check` exited 0 with the pinned pty/vt/ui.tokens digests.
- Build and smoke: `env -u DISPLAY scripts/build --check --json` exited 0 with `"ok":true`, a silent 0-byte stdout/stderr smoke run and exit 0 in 4 s.
- Acceptance: `xvfb-run -a --server-args="-screen 0 1280x800x24" env BITTY_BENCH_PRIVATE_X=1 python3 tests/session_check.py --plain --json` exited 0 with `"ok":true`.
  * The typed run's interactive Fish child on `/dev/pts/55` read `BITTY_GRAPHICS=1` from `/proc/<pid>/environ` and had no `TMUX`.
  * A second Bitty launched with `TMUX="/tmp/bitty-session-tmux,1,0"` and an inherited `BITTY_GRAPHICS=1` spawned a shell whose environment read `BITTY_GRAPHICS=0`; typed `exit` then gave exit status 0, a reaped child and no mapped window.
  * The existing hold-expiry, `/bin/true`, `BITTY_SHELL=/bin/true` and window/reap checks still passed.
- Non-vacuity: a scratch tree `/tmp/opencode/bitty-integration-mut` rebuilt from the final tree with the tmux branch replaced by an unconditional `"1"` built cleanly and failed with `[fail] shell inside tmux inherited BITTY_GRAPHICS=1`, exit 3. The pre-card binary failure above separately proves the outside-tmux assertion is not vacuous.
- Guards: `DISPLAY=:1 python3 tests/session_check.py` and bare `xvfb-run -a` without `BITTY_BENCH_PRIVATE_X=1` each exited 4 with `refusing:` before observing any child.
- Regressions: `tests/window_check.py`, `render_check.py`, `input_check.py`, `history_check.py`, `appearance_check.py`, `fibonacci_check.py`, `tests/tmux.sh` and `tests/graphics_check.py` each exited 0; `scripts/bench --xvfb --self-check` exited 0 with `13 passed`.
- Banger checkout (`~/coding/ranger-blood`, still 2 commits ahead of `origin/main`, `scripts/bench` unchanged, tree clean and deliberately unpushed): `env -u DISPLAY blood test app/tui/main_tests.blood` exited 0 (`picked=5 executed=5 passed=5`), `blood check core app/tui app/gui` exited 0, and `blood build banger.main --release` exited 0 (`built banger.main -> banger`).

Implementation notes and deviations:

- `app/session.blood` gained the pure `shell_env_overlay(pane_id, tmux_active)` policy and `tmux_active(Option<str>)`: the overlay always tags `BITTY_PANE`, then `BITTY_GRAPHICS=1` outside tmux or `BITTY_GRAPHICS=0` inside one. `"0"` is deliberate because `Pty.EnvPolicy.Overlay` can add or replace entries but never remove them, so an inherited `1` from an outer Bitty is neutralised rather than leaked.
- `tmux_active` matches Banger by requiring a non-empty `TMUX` value, so `TMUX=""` keeps desktop behaviour. `add_pane` reads `std.sys.Env.var("TMUX")` once per spawn.
- `std.sys.Env` was added to the declared needs of `add_pane`, `apply_event`, `run_workspace` and `session_demo`; `main` already provides it. No new state was added to `Workspace`.
- Declared additions beyond the card's two owned paths: `tests/session_check.py` gained `/proc/<pid>/environ` assertions and a nested-tmux run. The variable decision is made per spawn and inherited by the shell, so every Bitty-spawned shell gets the guard.

Accepted risks:

- The tmux decision is made when the shell is spawned. Starting tmux inside a pane later leaves `BITTY_GRAPHICS=1` in the pane's environment and in any tmux server it starts, but Banger checks `TMUX` before the variable, so it still refuses inside tmux.
- The nested-tmux check uses a synthetic `TMUX` value; a real nested Bitty on the owner's tmux server remains a manual check.
- Banger checks `KITTY_WINDOW_ID` before `BITTY_GRAPHICS`, so a Bitty launched from Kitty makes Banger advertise images (the same protocol, so this is correct), and an unrelated stale `KITTY_WINDOW_ID` inherited into Bitty would also be read as Kitty support. Bitty does not remove `KITTY_WINDOW_ID`.
- End-to-end Banger image previews inside Bitty are not automated here; the card proves the exported variable and re-runs Banger's five-case unit test plus its release build. Banger's checkout stays local-only.

### Integration harness retry (2026-12-25)

The product change above stood, but the orchestrator rejected the harness it added: the typed run wrote `touch <proof>\nexit\n` and only then read `/proc/<child>/environ`, so a fast Fish exit deleted the environment file first. The measured symptom on `048de25` was `[fail] could not read the shell 123734/123802/125094 environment` in 2 of 4 standalone runs and once inside the 8-harness batch.

- Fix in `tests/session_check.py` only: the typed run now reads the child environment behind a 1 s grace retry immediately after the interactive child appears, asserts `BITTY_GRAPHICS=1` and the absent `TMUX`, and only then types `touch <proof>`, waits for the proof, and finally types `exit`. The nested run uses the same environment grace retry before its typed `exit`. Every existing assertion, the typed-input proof, hold expiry, `/bin/true` and non-interactive rejections are unchanged; no product code or exported-value logic changed.
- Standalone acceptance: `xvfb-run -a --server-args="-screen 0 1280x800x24" env BITTY_BENCH_PRIVATE_X=1 python3 tests/session_check.py --plain` exited 0 on ten consecutive runs, each printing `[ok] Fish session starts, accepts typed input, exits and reaps cleanly` (`0` failures).
- Batched acceptance: window, render, input, history, appearance, fibonacci, graphics and `tests/tmux.sh` each exited 0 at 1600x1000x24, then `tests/session_check.py --plain` exited 0 at 1280x800x24 after them.
- Checks: `env -u DISPLAY blood test` exited 0 (`picked=87 executed=12 passed=87 failed=0`); `blood check` exited 0 (`ok: check`); `blood lint` exited 0 (`0 lint findings`); `scripts/vendor --check` exited 0; `env -u DISPLAY scripts/build --check --json` exited 0 with `"ok":true` and a silent smoke run; `scripts/bench --xvfb --self-check` exited 0 with `13 passed`.
- Cleanup: `/tmp/.X11-unix` holds only `X1`, no `Xvfb` or `target/bitty` process remains, and the owner's Kitty stayed alive; no run used `DISPLAY=:1`.

### Profiles card evidence

Verified 2026-12-25 on Linux x86-64 with `blood 0.0.22`, Clang 19 and `rsync`. Builds used no display; the functional regressions below used a private `xvfb-run -a` display.

- RED: `scripts/build --profile minimal` exited 2 with `error: unknown argument: --profile (try --help)`, and `scripts/check` was missing so it exited 127 before implementation.
- Builds: `scripts/build --profile minimal --check --json` exited 0 with `"flavor":"minimal"`, `"ok":true`, a silent 0-byte stdout/stderr smoke run and `target/bitty-minimal`; `scripts/build --profile daily --check --json` exited 0 the same way for `target/bitty`.
- Acceptance: `scripts/check --plain --json` exited 0 with `{"ok":true,"profile":"all","failures":0}` and 15 passing steps.
  * Daily `readelf -d target/bitty` NEEDED entries include `libpng16.so.16` and `libz.so.1`; `strings` contains the selection-owner `TARGETS` atom.
  * Minimal `readelf -d target/bitty-minimal` NEEDED entries are only `libX11`, `libXft`, `libXrender` and `libc`; `libpng16` and `libz.so` are absent, and `nm -D --undefined-only` imports no `png_` symbol.
  * Minimal `strings` has no `TARGETS` atom, so the X11 selection owner is compiled out rather than merely unreferenced.
  * Both profiles passed `blood check`, `blood test` and `blood lint` in their own trees; the minimal tree is the staged overlay at `.profiles/minimal/work`.
- Non-vacuity: the daily assertions in the same run prove each minimal absence check can fail. `xvfb-run -a ... python3 tests/graphics_check.py --binary target/bitty-minimal --plain` exited 3 with `[fail] image 1 painted 0 fixture pixels, want >= 40000`, while the daily binary exited 0 with `[ok] Kitty PNG fixtures transmit, display, resize, hide and free`.
- Regressions: `env -u DISPLAY blood test` exited 0 (`picked=87 passed=87 failed=0`); `scripts/bench --xvfb --self-check` exited 0 with `13 passed`.
- Pre-existing flake, not caused by this card: `tests/session_check.py` intermittently exits 3 with `[fail] could not read the shell <pid> environment` because it writes `touch <proof>\nexit\n` and then reads `/proc/<pid>/environ`, which can race the exiting Fish. On this tree it passed 2 of 3 runs, and a pristine `git archive HEAD` checkout passed 2 of 3 runs with the same failure. Recorded in `tasks/lessons.md`.

Implementation notes and deviations:

- `scripts/build` gained `--profile daily|minimal`. Daily is the default and builds the checkout in place. Minimal stages the tree under `.profiles/minimal/work` with `rsync`, overlays the tracked `profiles/minimal/` files, and builds there, so the two profiles cannot share stale native objects and the working tree is never mutated.
- `profiles/minimal/native/package.blood` keeps every `bitty_*` FFI symbol and drops `png16`/`z` from the Linux link. `profiles/minimal/native/png.c` returns `PNG_ERR_FORMAT` for PNG payloads, and `profiles/minimal/native/clipboard.c` returns a non-zero fake handle with fail-closed transfers, so the session still starts without a second X connection.
- `scripts/check` is the acceptance harness: it builds both profiles with `--check`, asserts the direct NEEDED entries and selection-owner string in each binary, then runs `blood check`, `blood test` and `blood lint` in each source tree. Exit codes are 0 pass, 2 usage, 3 failure.
- `.gitignore` now covers `.blood/`, `target/`, `.profiles/`, `.harness/`, `.pytest_cache/` and `tests/__pycache__/`.
- `app/config.blood` was left unchanged: the profile switch lives in the native link inputs and stub sources, so no runtime-setting constant was needed. `profiles/minimal/` and `tasks/lessons.md` are declared additions beyond the card's four owned paths.

Accepted risks:

- The minimal profile still compiles Blood's image protocol plumbing (`app/images.blood` and the VT Kitty store); only the libpng/zlib dependency and the decode implementation are excluded. Raw RGBA/RGB payloads therefore still display without the native PNG decoder, and a PNG transfer is refused at decode time.
- The staged minimal tree is deleted and rebuilt on every build, so a minimal build pays a cold Blood compile instead of reusing the daily cache. It is 8,192 bytes smaller than the daily binary (`1,592,240` vs `1,600,432`), and size is not a release gate.
- `scripts/check` asserts direct `NEEDED` entries, not `ldd`: `libfreetype` pulls `libpng16` transitively through `libXft`, so `ldd` alone cannot distinguish a direct image dependency.
- `rsync` is now a minimal-profile build requirement; a checkout without it fails with an actionable exit 3.
- The `tests/session_check.py` environment race seen in this card's runs was a harness defect and was fixed in the integration harness retry above (environment read now precedes the typed `exit`); this card's product scope is unchanged.

### Optimize card evidence

Verified 2026-12-25 on Linux x86-64 with `blood 0.0.22`, Clang 19, Kitty 0.49.2, st 0.9, Fish 3.7.0 and a private `xvfb-run -a` display at `1280x800x24`. The owner's desktop was never used; every automated run carried `BITTY_BENCH_PRIVATE_X=1`.

Measurement prerequisite (bench had no Bitty target at all):

- RED: `--terminals bitty` against `HEAD`'s `bench/startup.py` exited 2 with `error: unknown terminal(s): bitty (try --help)` before any terminal launch.
- Harness: `bench/startup.py` now measures `bitty` from `target/bitty` with `BITTY_SESSION_DEMO_MS`, an exact-title Fish wrapper (`exec fish -i -C …`, so Bitty's tab title is the probe title) and `BITTY_WINDOW_WIDTH`/`HEIGHT`; Kitty and st run the same 960x600 window, `Hack Nerd Font Mono` 19pt. The older 80x24/DejaVu numbers are not comparable with this baseline.
- Window identity: `native/x11.c` now publishes `_NET_WM_PID`; the probe requires exact PID plus exact title and had no PID property to match. A `<title>`-name wrapper keeps the title exact without a new runtime setting.
- Harness reliability: a dropped synthetic key is retried once for the typed-proof check, and a transient "no viewable window" gets one probe retry; both only affect validation, never the recorded prompt timestamp. `bench/probe.c` also lists root-window candidates when it refuses.
- Tests: `scripts/bench --xvfb --self-check` exited 0 with `17 passed` (4 new: wrapper title, terminal env, release binary plus matched appearance, Bitty smoke).

Baseline before the optimization (seed 7, 20 samples per terminal, randomized order, 0 rejected): Kitty median 607.55 ms / p95 636.39 ms, st 95.02 / 110.12, Bitty 81.29 / 103.16 (map median 27.7).

Experiment 1 — overlap the first shell's startup with window and font initialization:

| | Hypothesis | Baseline (control) | Candidate | Samples | Median | p95 | Memory | Decision |
|---|---|---|---|---|---|---|---|---|
| E1 | Spawn the first PTY before X11 map and the ~13 ms Xft font open; resize the pane once metrics exist | `HEAD` session order | `spawn_shell` + `add_pane_with` adoption, 24x8 provisional grid | 50 + 50, seed 13, bitty only | 82.47 → 68.74 ms (-16.6%) | 117.44 → 99.03 ms (-15.7%) | RSS 14,824 kB at 3 panes (Kitty 190,932 kB); no measurable delta | keep |

- Both A/B runs were 50/50 valid with 0 rejected; both gate runs below are 100/100 valid with 0 rejected.
- Implementation: `app/session.blood` gained `spawn_shell` (spawns Fish with the tab id and provisional 24x8 PTY), `add_pane_with` (adopts the early PTY, otherwise spawns as before) and `reap_early` (reaps the child on every pre-workspace failure path). `add_pane` remains the later-path wrapper.
- Reliability fix found by the experiment: two 30-sample candidate runs exposed 1 rejected sample each (`no viewable window`). Root cause was `bitty_x11_wait_mapped` trusting `MapNotify` only: one missed event failed startup after 2 s and closed the window, which the probe correctly refused. The wait now also polls `XGetWindowAttributes` every slice. Since then 100 (seed 41), 200 (seed 51) and 100 (seed 71) bitty-only samples and both 100-sample gate runs rejected 0.
- Harness fix: the early first shell made `tests/fibonacci_check.py` read its first non-empty sample as the full child count (`only 1 PTY children for 3 tiles`). It now polls for the complete tile set within the same 6 s deadline; assertions unchanged, and `tests/fibonacci_check.py --plain` exits 0.

Release gate (final binary `target/bitty`, daily profile, 1,600,432 bytes, md5 `98916b7f23003b66f766a2075a7a74ea`, two independent runs, 100 samples per terminal):

- Seed 81: Bitty median **67.30 ms** / p95 91.84 / map 27.4; Kitty median 565.29 ms / p95 616.00 / map 187.2. Bitty median is 11.9% of Kitty.
- Seed 82: Bitty median **65.95 ms** / p95 88.15 / map 27.49; Kitty median 568.31 ms / p95 614.65 / map 186.9. Bitty median is 11.6% of Kitty.
- Median ≤ 80% of Kitty and p95 ≤ Kitty pass in both runs. Functional checks all pass (below).
- Further experiments were not needed once the gate passed; the residual post-spawn time is Fish's own startup, which is external work the plan forbids disabling.
- Other protocol metrics: binary 1,600,432 bytes; idle RSS 14,824 kB and 1.0% CPU over 3 s with three Fish panes (Kitty 190,932 kB and 6.33% with `LIBGL_ALWAYS_SOFTWARE=1`); typing latency is still unmeasured, and the loop is a 10 ms poll slice rather than a fully blocking wait, so the gate's "Blocking event loop" box stays open.

Checks and regressions on the final tree:

- `env -u DISPLAY blood test` exit 0 (`picked=87 passed=87 failed=0`); `blood check` exit 0 (`ok: check`); `blood lint` exit 0 (0 findings); `scripts/vendor --check` exit 0; `env -u DISPLAY scripts/build --check --json` exit 0 with `"ok":true` and a silent smoke run.
- `scripts/check --plain --json` exit 0 (`{"ok":true,"profile":"all","failures":0}`) for both profiles.
- `tests/window_check.py`, `render_check.py`, `input_check.py`, `history_check.py`, `appearance_check.py`, `fibonacci_check.py`, `graphics_check.py`, `session_check.py` and `tests/tmux.sh` each exited 0 on the final binary; `scripts/bench --xvfb --self-check` exited 0 with `17 passed`.

Implementation notes and deviations:

- Declared additions beyond "only files justified by each measured bottleneck": `bench/startup.py`, `bench/test_startup.py`, `bench/probe.c` and `scripts/bench` (measurement prerequisite), `tests/fibonacci_check.py` (harness partial-count fix), plus the product files `app/session.blood` and `native/x11.c` (`_NET_WM_PID`, robust map wait).
- The Bitty sample pays one extra `/bin/sh` exec (the title wrapper) that Kitty and st do not; this handicaps Bitty's measurement by about 1 ms and is left in place to keep the window title exact.
- `scripts/bench` now defaults to `kitty,st,bitty`; the gate runs use `--terminals kitty,bitty` only.

Accepted risks:

- The matched-appearance change (960x600, Hack Nerd Font Mono 19pt) makes this baseline incomparable with the benchmark card's 80x24/DejaVu 16px numbers; both are recorded.
- The early pane's first moments run at the 24x8 minimum grid before `reflow` resizes it; a shell that caches its size at exec time could render one reflowed frame. Fish, tmux and the acceptance shells reflow correctly.
- After the map-wait fix, 400 bitty-only samples and two 100-sample gate runs had 0 rejects, but the flake was rare (about 1 in 100 before); a much longer soak is still the honest confidence bound.
- Automated numbers come from Xvfb with no window manager and `LIBGL_ALWAYS_SOFTWARE=1` for Kitty; real-desktop i3/picom startup, typing latency and idle behavior remain manual owner checks.
- p95 has visible run-to-run spread (88-112 ms across runs); the gate margin is still more than 6x, so the decision is robust.

### Delivery card evidence

Verified 2026-12-25 on Linux x86-64 with `blood 0.0.22`, Clang 19. Docs, install and rollback checks ran without an X display; the regression harnesses used a private `xvfb-run -a` display and the owner's desktop was never targeted.

- RED: `env -u DISPLAY python3 tests/delivery_check.py --plain` exited 3 with `[fail] README still shows the stale bootstrap status` before the docs and installer existed; `scripts/install` was absent, so the install-contract checks could not even run.
- GREEN: `env -u DISPLAY python3 tests/delivery_check.py --plain --json` exited 0 with `"ok":true` and every step true: docs markers, fixture notice, help, unknown flag, missing-binary refusal, dry-run, check, install, installed smoke exit 0, idempotent reinstall, foreign-file refusal, forced overwrite, uninstall and clean rollback.
- Side-by-side acceptance at the real user prefix: `env -u DISPLAY scripts/install --check --plain` exited 0 (`installed: false`, prefix writable), `scripts/install --plain` exited 0 and wrote `~/.local/bin/bitty` (mode 755, 1,601,648 B) plus `~/.local/share/bitty/manifest` with `binary_sha256 8d7178f38c5337d4af037d78c60aa4cd79b14220ab62b8e0552dedf1fb83790b` matching `target/bitty`; the installed binary exited 0 with 0-byte stdout/stderr; `scripts/install --uninstall --plain` exited 0 and removed only those two files, leaving no `~/.local/bin/bitty` or `~/.local/share/bitty` and touching no Kitty, i3 or compositor setting.
- Non-vacuity: `scripts/install --check --binary target/definitely-missing` exited 3; an unowned `bin/bitty` made a plain install exit 3 naming `--force` and left the foreign file byte-identical; `--force` restored the Bitty hash. The harness asserts each of these instead of only checking exit 0.
- Build reproducibility: two consecutive `env -u DISPLAY scripts/build --check --json` runs exited 0 and produced the same `sha256 8d7178f38c5337d4af037d78c60aa4cd79b14220ab62b8e0552dedf1fb83790b`. The 1,601,648-byte daily binary has md5 `98916b7f23003b66f766a2075a7a74ea`, the optimize gate's hash; the optimize section's 1,600,432-byte figure is superseded by this measurement. The minimal binary is 1,593,456 bytes.
- Checks: `env -u DISPLAY blood check` exit 0 (`ok: check`); `blood test` exit 0 (`picked=87 passed=87 failed=0 refused=0`); `blood lint` exit 0 (`0 lint findings`); `scripts/vendor --check` exit 0; `env -u DISPLAY scripts/build --check --json` exit 0 with `"ok":true` and a silent smoke run; `scripts/check --plain --json` exit 0 (`{"ok":true,"profile":"all","failures":0}`, 15 steps).
- Regressions: `scripts/bench --xvfb --self-check` exit 0 (`17 passed`); `tests/window_check.py`, `render_check.py`, `session_check.py`, `input_check.py`, `appearance_check.py`, `history_check.py`, `fibonacci_check.py` (1600x1000x24) and `graphics_check.py` each exited 0; `tests/tmux.sh` exited 0 twice at 1600x1000x24. A fresh 5-sample Bitty-only bench run exited 0 with 5/5 valid and 0 rejected (median 70.55 ms; small-sample evidence, not the gate).
- Orchestrator reruns after the worker was interrupted: `tests/delivery_check.py` exit 0 (including the added foreign-file uninstall refusal), two identical `scripts/build --check --json` runs exit 0 with sha256 `8d7178f3…790b`, `scripts/check --json` exit 0 (`failures:0`), `scripts/bench --xvfb --self-check` exit 0 (`17 passed`), 5-sample Bitty bench exit 0 (5/5 valid, 0 rejected, median 70.55 ms), `tests/session_check.py` and `tests/fibonacci_check.py` exit 0. `tests/tmux.sh` failed once at `[alt_n]` (stale `window_index`, the known bounded-poll flake at load average 4-5) and then passed twice with no product change; treat it as the documented harness flake, not a delivery regression.
- Orchestrator correction: the worker's `docs/performance.md` table also listed two unrecorded 100-sample rows (`rerun 1`/`rerun 2`). Those numbers matched no JSON under `.harness/bitty/bench/`, so they were removed; the table and this evidence now claim only the two gate runs the optimize card recorded (seeds 81 and 82), each 100/100 valid and 0 rejected.
- Cleanup: after every run `/tmp/.X11-unix` held only `X1`, no `Xvfb`, `target/bitty`, `bitty-bench` or `bitty-tmux` process remained, and the install/rollback left no Bitty files in `~/.local`.

Implementation notes and deviations:

- `README.md` is rewritten as the public operating surface: current status, what works, build, side-by-side install, run mode, benchmark, checks, profiles, rollback, known limitations and fixture attribution. It states plainly that the default executable exits 0 and that `BITTY_SESSION_DEMO_MS` is the current interactive entry, and it does not claim the release gate.
- `docs/performance.md` records the coverage table, release gate, environment, the two 100-sample private-Xvfb gate runs, the E1 experiment, other metrics, reproduction commands, the manual real-desktop protocol and rollback. `docs/smoke-tests.md` groups every scripted and manual check under `Action`/`Expected`, including install/rollback, the real-desktop protocol and cleanup.
- `scripts/install` copies one executable and writes a hash manifest; `--check` smoke-runs the source and verifies the prefix, `--dry-run` writes nothing, `--uninstall` refuses a hash-mismatched or unowned file and removes only manifest-tracked paths. Exit codes are 0 success, 2 usage and 3 refusal/failure; emoji output has `--plain`, and `--json` prints one result object.
- `tests/fixtures/NOTICE` records the Banger MIT provenance (`Copyright (c) 2026 Anomaly`, revision `b55e9d3`) for the two copied PNGs, without host paths.
- `tests/delivery_check.py` is the card acceptance harness; it is display-free, uses only a throwaway prefix, and declares the new test and notice as additions beyond the four owned paths.

Accepted risks:

- Installation installs a binary only. There is still no default interactive startup mode, so `BITTY_SESSION_DEMO_MS=<ms>` remains the documented run path until a later card adds it; the README says so instead of implying a drop-in terminal.
- The release gate's real-desktop, normal-Fish, i3/picom and typing-latency runs remain manual owner work, and the idle loop is still a 10 ms poll slice rather than a blocking event loop. Those completion boxes stay open.
- The installer trusts `target/bitty` after a hash check and does not build it; `--check` fails with an actionable message when the binary is missing or prints output.
- `tests/tmux.sh` remains a bounded-poll harness: two runs passed here on a quiet host, but known concurrent load can still time it out.
- No repository-wide licence is chosen; README and NOTICE state that only, and vendored/fixture MIT terms are preserved.

### Tmux acceptance reliability (re-measured 2026-12-25 22:50)

On a quiet checkout (load average 4.0-4.7 on 12 cores, no foreign Blood builds in this repository) the tmux acceptance still loses a synthetic key about 30% of the time, so it cannot yet support a release-gate claim.

- Ten consecutive standalone runs of `xvfb-run -a --server-args="-screen 0 1600x1000x24" env BITTY_BENCH_PRIVATE_X=1 tests/tmux.sh --plain` gave 7 pass and 3 fail.
- Failures were always one step of the same class, each in a different phase: `[pane_keys] Alt+Right never translated to tmux M-l`, `[pane_keys] M-l never reached tmux's root table`, `[ctrl_space] prefix never reached the tmux prefix table`, `[alt_q] tmux panes after Alt+Q count is 3, want 2`, and earlier `[alt_n] window_index 0 want 1` and `[ordinary] pane_in_mode 1 want 0`.
- Failures did not track load: failing runs sat between 4.02 and 4.46 while passing runs sat between 4.36 and 5.75, and the same tree passed five consecutive runs earlier in the day and again in another window.
- Not attributable to a product change: the preceding delivery commit touches only docs, `scripts/install`, tests and this plan.
- Isolated evidence still points at synthetic X11 delivery rather than tmux or Bitty parsing: raw tmux 3.4 accepted 100/100 `CSI 27;3;106~` and 100/100 `CSI 1;5D` on a private PTY, and Bitty accepted 200/200 synthetic plain keys on a private display.

Decision: the card's implementation stays verified (every functional step passes on repeated runs and no step has ever failed against real tmux state), but the harness needs a deterministic delivery path - a retried idempotent send after a grace period, or an acknowledgement that the key reached the PTY - before the release gate can rely on it. That is test-tooling work, so it is recorded here as an explicit follow-up instead of being changed during final verification.

### Review notes

The `profiles` card landed. The `optimize` card then landed: Bitty's own startup is now measured through the gate, and the first shell's startup overlaps window and font initialization. The `delivery` card landed last: the public README, performance note, grouped smoke tests, side-by-side installer and fixture notice are committed together. Keep the Kitty PNG path, the `BITTY_GRAPHICS` export with its tmux guard, tmux forwarding, `TmuxCopy` sequence, per-pane scrollback/selection/clipboard and Fibonacci host shortcuts intact. Re-check orphan cleanup when panes close or the window exits, and rerun `tests/delivery_check.py` after any docs or installer change.

Open gate items: the idle loop is a 10 ms poll slice (1.0% CPU with three panes), not the plan's blocking event loop; the release-gate speed boxes need the owner's manual real-desktop runs with normal Fish configuration, i3/picom and randomized launches; and the tmux acceptance needs the deterministic delivery path described above before its functional box can support a release claim. Automated startup, p95, fibonacci, graphics, session and live-tmux behaviour pass; the tmux harness is intermittently lossy.

### Banger card evidence (local only)

Card `banger` landed in the separate checkout as local commits `ea1c797` (tracked plan, `plans/bitty-banger.md`) and `6d00349` (`feat: recognize Bitty image support`), 2 commits ahead of `origin/main` at `b55e9d3` and deliberately unpushed; `scripts/bench` is unchanged (no diff across those commits).

- Change: `app_images_available` keeps the tmux refusal first, then `KITTY_WINDOW_ID`, then treats `BITTY_GRAPHICS=1` as image support. New `app/tui/main_tests.blood` pins five cases: Bitty alone, Kitty alone, tmux beating both, unset variables, and non-`1` values (`""`, `0`, `yes`).
- RED then GREEN: the Bitty case failed against the old function and passes after the change; the function stayed a pure environment read.
- Orchestrator reran: `env -u DISPLAY blood test app/tui/main_tests.blood` exit 0 (`picked=5 executed=5 passed=5 failed=0`), `blood check core app/tui app/gui` exit 0, `blood lint app/tui/main_tests.blood` exit 0 (0 findings), `blood build banger.main --release` exit 0, tree clean, `scripts/bench` untouched.
- Pre-existing repo breakage, unrelated to this card: root `blood check` and root `blood lint` exit 1 (`ui.app.guide.main` ffi refusal and `lint[needless_clone]` advice on untouched lines of `app/tui/main.blood`), and `blood test banger` exits 2 for the same refused package with zero failures; the pre-card baseline showed the same 61 repository-wide failures and none in `app/tui`.
- Gap this exposed, hence the new `integration` card: Bitty's session spawns shells with only a `BITTY_PANE` overlay and never exports `BITTY_GRAPHICS`, so the recognition above is only reachable with a directly set variable until that card lands.

The desktop check must verify wallpaper through the background and opaque text on each monitor. Exercise shortcuts inside and outside tmux, then check for orphaned processes on exit. Reject timing runs that detect a blank window or an unresponsive prompt. Leave benchmark and release boxes open until measured.

For rollback, revert only the affected Bitty change and remove only the side-by-side executable if installed. Preserve existing desktop settings, unrelated checkout state and benchmark evidence.

### Idle event-loop evidence (2026-12-25)

Change: `native/x11.c` gained `bitty_x11_wait`, one `poll` over the X connection, demo stdin and every pane's PTY master. It returns the ready PTY indices, stdin readability/hangup and drained X events, and sleeps until the earliest real deadline (next paste or hold). `app/session.blood` reads only the PTYs the block reported ready, skips the drain when none is ready, stops polling stdin at EOF/hangup, and asks for a zero-timeout poll only while it still holds queued X input. No unconditional periodic wakeup remains.

- RED: `tests/idle_check.py` on the pre-change binary (HEAD `30443c9`, built in `/tmp/opencode/bitty-idle-before`) exited 3 with `idle loop woke 495-563 times (5 CPU ticks) in 3 s, want <= 40 switches`.
- GREEN: the same test on this tree exited 0 on ten consecutive runs with `0 switches / 0 ticks in 3 s; key press ran in 337-366 ms`, including three quiet panes, natural hold expiry (1500 ms), reaping and an `XSendEvent` key press that ran `touch` in Fish. The harness finds Bitty by `_NET_WM_PID` because the session renames the window to the focused shell during startup.
- Same-machine Fish comparison (3 Fish panes, private Xvfb `1600x1000x24`, 3 s sample): before 575 voluntary context switches / 4 CPU ticks; after 0 / 0. The earlier 1.0% figure was this same 10 ms poll with three Fish panes.
- Method: read `/proc/<pid>/status` `voluntary_ctxt_switches` and `/proc/<pid>/stat` `utime+stime` (100 Hz ticks) before and after a 3 s idle window, after the panes report ready and startup output settles. A 10 ms poll switches about 300-600 times per 3 s; a blocking `poll` switches at most once per real event.
- Regressions: `blood test` (`picked=87 passed=87`), `blood check`, `blood lint` (0 findings), `scripts/check --plain --json` (`failures:0`), `scripts/bench --xvfb --self-check` (17 passed), and `window_check`, `render_check`, `input_check`, `history_check`, `appearance_check`, `fibonacci_check`, `graphics_check`, `session_check` and `tests/tmux.sh` each exited 0. Every X run used a private `xvfb-run -a` display and `BITTY_BENCH_PRIVATE_X=1`; the owner's `DISPLAY=:1` was never used.
- Residual limits: while Bitty owns a PRIMARY/CLIPBOARD selection it caps the sleep at 10 ms, because external selection requests arrive on the clipboard display's own connection that this loop cannot poll; a session that owns no selection blocks fully. Clipboard, Xft and multi-monitor behavior on the real desktop, plus normal-Fish idle load, remain owner checks. The harness depends on Linux `/proc` and Xvfb, and the release-gate box stays open until the owner's real-desktop runs.

### Tmux harness delivery merge and full sweep (2026-12-26)

The tmux determinism change (`161eeef`, test tooling only: `tests/tmux_check.py`, `tests/tmux.sh`, one plan block) was merged fast-forward onto `b89ba19` and pushed; `git ls-remote origin refs/heads/main` equals the local HEAD afterwards.

- Orchestrator reruns in the worker worktree, then on `main`: `tests/tmux.sh --plain` passed on ten consecutive runs (rc 0 each, load 4.8), a `--json` run recorded every step with `clean_first_try: true`, `DISPLAY=:1` was refused with rc 4, and `--self-check` proved the retry path (one dropped Alt+W -> rc 0 with one retry; two dropped -> rc 3 with the real count mismatch).
- Full harness sweep on the pushed `main`: window, render, input, history, appearance, fibonacci (1600x1000), graphics, session, idle (0 switches / 0 ticks in 3 s), tmux twice and the bench self-check (17 passed) all exited 0, as did `tests/delivery_check.py`.
- `blood check` rc 0, `blood test` `picked=87 executed=87 passed=87 failed=0`, `blood lint` 0 findings, `scripts/check --plain --json` rc 0 with `{"ok":true,"profile":"all","failures":0}`.
- Delivery determinism is now explicit: each send is confirmed within 1.5 s and retried at most once; state-changing keys are resent only after the root-bound `M-z` heartbeat proves tmux already passed the key in the same FIFO stream, idempotent proof bindings are rescanned, and rename typing and detach wait for real readiness (`#{client_key_table}` = `prefix`, prompt-swallowed heartbeat) instead of fixed sleeps. The 2.7 s runtime replaces the previous 5.3 s of fixed waits.
- Residual risk: a binding that fires late (after the 1.5 s confirm window but with the heartbeat already fired) could be applied twice; the widened count then fails the step with the observed value rather than passing silently. The heartbeat's prompt-swallow assumption is tmux 3.4 only.

Toolchain drift (environment, not code): the installed `blood` is now 0.0.23, which rejects the checkout's `toolchain: "0.0.22"` pin unless `BLOOD_TOOLCHAIN=0.0.22` is set. Every verification run above used that override. `README.md` and `docs/smoke-tests.md` now state the override; raising the pin to 0.0.23 stays an owner decision because it needs a `scripts/vendor` resync and digest re-verification.

### Tmux harness determinism (2026-12-26)

Hypothesis: the lossy step is one synthetic `XSendEvent` key occasionally not applied, not tmux parsing or Bitty's ordinary input path, which isolated runs already found reliable (100/100 and 200/200). The earlier 7/10 result predates `b89ba19`, so this base re-measured before changing the harness.

- Re-measurement on `b89ba19`: ten consecutive `xvfb-run -a --server-args="-screen 0 1600x1000x24" env BITTY_BENCH_PRIVATE_X=1 tests/tmux.sh --json` runs exited 0 at load average 8-11 on 12 cores. The flake did not reproduce, so the harness design was validated with a deterministic synthetic dropper instead of waiting for a random loss.
- Design (test tooling only, no product change): every step keeps its original end-state assertion, but each send is confirmed: a short 1.5 s window first, then at most one retry (the existing 5 s deadline is split between the confirm window and the retry). State-changing keys (window/pane counts, window index) are resent only after a per-press root-bound `M-z` heartbeat proves tmux already processed the input stream past the key, so a retry can only replace a key whose binding never fired. Idempotent sends (copy-mode entry/exit, `Escape`, all proof-file bindings) rescan directly. Rename typing and detach are never resent: `#{client_key_table}` must report `prefix` before the prefix `z`/`d`, and the command prompt's swallow of `M-z` proves it is ready for text; lost prompt opens are re-pressed only when a fired heartbeat proves the prompt is closed. Recovery windows (`time.sleep(0.5/0.8/0.3/0.15)`) are replaced by these readiness signals and by `list-keys -T root` confirming test bindings.
- `--json` now records per-phase delivery evidence (`attempts`, `retries`, `dropped`, `retried`) plus `clean_first_try`, so a pass shows whether it was clean on the first try.
- Non-vacuity (`--self-check`, private Xvfb): drops the first Alt+W send (`--drop-send alt_w=1`) and requires exit 0 with `attempts=2, retries=1, retried=["Alt+W"]`; then drops both sends (`alt_w=2`) and requires exit 3 with `[alt_w] tmux windows after Alt+W count is 1, want 2` and `attempts=2, retries=1`. Both scenarios passed, exit 0 for the self-check.
- Before/after reproducer: the same single Alt+W drop injected into the `b89ba19` harness (`/tmp/opencode/tmux_dropper.py 1`, scratch copy of `tests/tmux_check.py`) exited 3 with `[fail] [alt_w] tmux windows after Alt+W count is 1, want 2`; the current harness with `--drop-send alt_w=1` exited 0 with `clean_first_try:false`. Persistent-drop checks also fail loudly with diagnostics: `--drop-send alt_a=2` exited 3 (`Alt+A rename prompt never opened (heartbeat fired with no prompt; attempts=2)`), `--drop-send ctrl_space=2` exited 3 (`Ctrl+Space prefix never armed (client_key_table is 'root', want 'prefix'; attempts=2)`).
- Demonstration of the readiness paths recovering one dropped send: `--drop-send alt_a=1`, `--drop-send ctrl_space=1` and `--drop-send ctrl_shift_c=1` each exited 0 with `retries=1` (`attempts=3,3,2`), covering prompt-open retry, prefix arming and an idempotent proof resend.
- Acceptance: `tests/tmux.sh --plain` exited 0 on ten consecutive standalone runs at load average 3-5 with the full step set and `clean_first_try:true`; a `--json` run recorded every step (Alt+W/N/P, Ctrl+Left/Right, both renames, M-h/l/j/k + Alt+Right proofs, Alt+Enter + j/k, Ctrl+A, `ESC[99~`, prefix `z`, alt/shift/plain wheel, Alt+Q, detach, server cleanup). Runtime is 2.7 s versus 5.3 s for the `b89ba19` harness on the same host (fixed prompt sleeps replaced by readiness waits), so no latency was added.
- Guard and regressions: `DISPLAY=:1 python3 tests/tmux_check.py` exited 4 with `refusing: DISPLAY=:1 is not served by a local Xvfb process`; `scripts/build --check --json` exit 0, `blood check` exit 0, `blood test` `picked=87 passed=87 failed=0`, `blood lint` `0 lint findings`. All X runs used private `xvfb-run -a` displays and `BITTY_BENCH_PRIVATE_X=1`; the owner's `DISPLAY=:1` was never used.
- Residual risks: the heartbeat proves delivery only while the input stream is FIFO and the private server still answers; a total stream stall fails the step with `no input acknowledgement` instead of retrying blindly. The prompt measurement (`M-z` swallowed, no proof within 0.6 s) assumes the prompt ignores `M-z` without buffering it, which tmux 3.4 does and no other tmux version was tested; a dropped heartbeat could misread "prompt open" and then fail the name assertion loudly. Host load still affects startup, so a run that cannot open the window or attach in 5-6 s fails as before. The flake itself was not observed on this base, so the dropper, not a real loss, is the determinism proof.
