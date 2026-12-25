# Bitty

Bitty is a transparent, Fibonacci-tiled terminal written in Blood for Linux X11 desktops. It exists to answer one practical question: can a terminal open a usable Fish prompt faster than Kitty while still giving you 70% background opacity, Nerd Font glyphs, lazy scrollback and golden-ratio tiling? If you care about terminal startup latency, hackable native code, or a tiling layout that adapts instead of pinning you to a fixed grid, this repository is the work in progress to watch.

The plan is deliberately narrow: match the desktop terminal you already use, preserve its shortcuts, and only then measure whether Bitty is genuinely faster. Nothing here is a claim about speed until a measured run says so.

## Current status

Bitty is at the bootstrap card. `app/main.blood` builds and exits cleanly, and the workspace, build script and test harness are green. The X11 window, renderer, PTY sessions, Fibonacci layout and benchmark cards are still to come, so there is no window to screenshot yet: `capture: unavailable (no rendering surface until the window card lands)`.

Every card, acceptance check and committed subject lives in [`plans/bitty.md`](plans/bitty.md), including the release gate that requires median startup below 80% of Kitty with 100 samples per terminal across two independent runs.

## Tech Stack And Why Chosen

| Layer | Evidence in this repo | Why chosen |
|---|---|---|
| Blood 0.0.22 | `workspace.blood` pins `toolchain: "0.0.22"`; `app/main.blood` is Blood | Compile-time configuration and no runtime framework keep the executable small and the startup path short, which is exactly the budget this project is trying to win. |
| X11 with an ARGB visual | `plans/bitty.md` §2 target table | Transparency and Nerd Font rendering already work on the desktop this replaces; an ARGB window avoids a compositor shim of its own. |
| Xft and XRender | `plans/bitty.md` §2 | Cached glyphs and XRender compositing are the cheapest path to crisp text over a translucent background. |
| Blood VT and Blood PTY | `plans/bitty.md` §2 prior art | Reusing the vendored emulator and PTY lifecycle avoids writing a second terminal state machine and its escape-sequence bugs. |
| clang-19 | `scripts/build` resolves `$BLOOD_CC`, then `clang` on `PATH`, then the newest `/usr/lib/llvm-*/bin/clang` | Native code generation with actionable failure when no compiler exists, so a fresh checkout cannot build the wrong thing silently. |
| Bash build wrapper | `scripts/build` | One command produces `target/bitty`, optionally runs it under a timeout and reports machine-readable JSON, which keeps CI and manual checks identical. |

## Build and run

Bootstrap from a checkout with the pinned Blood toolchain on `PATH`:

```bash
export PATH="$HOME/.blood/bin:$PATH"
scripts/build            # release build -> target/bitty
scripts/build --check    # build, run the binary, require exit 0 with silent output
```

`scripts/build` exit codes are `0` success, `2` usage error and `3` build or smoke-check failure. Its documented flags are:

| Flag | Effect |
|---|---|
| `--check` | After the build, run the binary and require exit 0 with no output. |
| `--dev` | Unoptimized build instead of the default release build. |
| `--json` | Print one JSON result object on stdout. |
| `--quiet` | Suppress success lines; errors still print. |
| `--plain` | ASCII output instead of emoji glyphs. |
| `--details` | Echo the full Blood build log to stderr. |
| `-o PATH` | Output path (default `target/bitty`). |
| `-h`, `--help` | Show help. |

Day-to-day checks run against the Blood workspace:

```bash
blood check              # type/effect check
blood test               # unit tests
blood lint               # lint findings
```

`target/bitty` currently exits 0 and prints nothing; there is no interactive surface until the window and session cards land.

## Roadmap

The sequential cards and their acceptance checks are in [`plans/bitty.md`](plans/bitty.md):

1. bootstrap (done)
2. startup benchmark against Kitty and st
3. transparent X11 window
4. interactive Fish sessions over the vendored PTY
5. VT cell rendering through Xft
6. input routing, then appearance parity
7. scrollback and clipboard
8. Fibonacci tiling
9. tmux workflow preservation
10. Kitty-compatible PNG previews, then banger recognition
11. compile-time profiles, measured optimization loop and delivery docs

## License

No license has been added to this repository yet.
