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
- Publish Bitty to `Kevin-Mok/bitty` after privacy review. Verify remote state after each push.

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
| `profiles` | `app/config.blood`, `scripts/build`, `scripts/check`, `.gitignore` | Minimal and daily builds exclude disabled optional dependencies | `build: add native compile-time profiles` |
| `optimize` | Only files justified by each measured bottleneck | Complete performance loop below | `perf: <measured improvement>` |
| `delivery` | `README.md`, `docs/smoke-tests.md`, `scripts/install`, `docs/performance.md` | Reproducible build, installation, benchmark and rollback | `docs: document Bitty setup and performance` |

The `banger` card gets its own tracked plan in its owning repository. Preserve all existing commits and `scripts/bench`. The original inventory is superseded by the checkout inspection below. Keep that change local.

### Worker contract

Each worker receives one card with this instruction:

> Read the tracked plan and complete only your assigned card. Inspect its dependencies first. Write the defining failing test, confirm the expected failure, implement the smallest passing change, then run regression checks. Preserve unrelated work. Update the card's plan evidence in the same scoped commit. Do not push or delegate. Return PASS or FAIL, changed files, commit SHA, exact commands with exit codes, measured results and remaining risks.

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
- Detect a visible prompt through an external X11 observer and confirm shell responsiveness.
- Measure process startup, window mapping, first usable prompt, typing latency, RSS, idle CPU and binary size.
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
- [ ] benchmark
- [ ] window
- [ ] shell
- [ ] renderer
- [ ] input
- [ ] appearance
- [ ] history
- [ ] fibonacci
- [ ] tmux
- [ ] graphics
- [ ] banger
- [ ] profiles
- [ ] optimize
- [ ] delivery

### Bootstrap card evidence

Verified 2026-12-25 with `blood 0.0.22 (#22a8a91f, store vintage #97d9c993)` and `clang-19`.

- RED: `scripts/build --check` exited 3 with `error: no Blood workspace or package found in ... (no workspace.blood or package.blood)`, run before any workspace file existed.
- Build: `scripts/build --check` exited 0 and produced `target/bitty`, `ELF 64-bit LSB pie executable, x86-64, ... stripped`, 95,864 bytes, in 0.23 s wall with a warm Blood store.
- Smoke: `./target/bitty` exited 0 with empty stdout and stderr; `scripts/build --check` reruns it under `timeout 10` and requires exit 0 with silent output.
- Checks: `blood check` exited 0 (`ok: check`), `blood test` exited 0 (`picked=1 enabled=1 executed=1 passed=1 failed=0`, test `main exits with status 0`), `blood lint` exited 0 with 0 findings.
- Script contract: `--help` exited 0, unknown flag exited 2, `--json` parses, `--plain` output is glyph-free, and a failed build exits 3 with `"ok":false` JSON.
- Compiler: `scripts/build` resolves `BLOOD_CC` from the environment, then `clang` on `PATH`, then the newest `/usr/lib/llvm-*/bin/clang`, and fails with an actionable error when none exists.
- Generated `.blood/` and `target/` stay untracked; `.gitignore` belongs to the `profiles` card, so this commit stages named files only.

### Review notes

Next, implement the `benchmark` card: measure Kitty and st prompt latency and reject blank-window false positives before any optimization claim.

The desktop check must verify wallpaper through the background and opaque text on each monitor. Exercise shortcuts inside and outside tmux, then check for orphaned processes on exit. Reject timing runs that detect a blank window or an unresponsive prompt. Leave benchmark and release boxes open until measured.

For rollback, revert only the affected Bitty change and remove only the side-by-side executable if installed. Preserve existing desktop settings, unrelated checkout state and benchmark evidence.
