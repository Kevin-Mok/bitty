# Run Bitty with one eco orchestrator and one eco worker

One 1214-eco orchestrator owns the entire queue. It starts one fresh 1214-eco worker at a time, verifies the result, then publishes or stops. Use [the approved Bitty plan](bitty.md) for card ownership, commit subjects, product behavior and performance requirements.

## Start or resume

**Check for an existing run first.** From the Bitty root, inspect `opencode session list`, the latest worker log under `~/.local/state/handoff-sa/`, and `.harness/bitty/progress.md`. Match the session directory and live job to the card. An idle orchestrator can still have a running background job.

| Observed state | Action |
|---|---|
| Orchestrator running or waiting on a job | Follow that session. Do not launch another. |
| Worker still running after the orchestrator exited | Wait for its exit. Save its log and inspect its commit before dispatching anything. |
| Worker finished but verification or push is missing | Resume at verification. A checked box alone does not establish acceptance. |
| Neither process active and work remains | Resume the existing orchestrator session with its session ID. Use a fresh orchestrator only if the original is unavailable. |
| Retry already failed | Report the blocker. No third dispatch. |

For a cold start **only when idle**, run this from the checkout. To resume, add `--session <existing-orchestrator-id>` after `run` and omit `--title`. These launch forms use the installed CLI flags. They have not been rerun against an active checkout.

```fish
env PATH="$HOME/.blood/bin:$PATH" opencode run -m opendesign/deepseek-v4.1-flash-eco --title "Orchestrate Bitty implementation" "Act as the sole Bitty orchestrator. Read plans/bitty-eco.md and plans/bitty.md. Reconcile live work and private progress first. Execute the remaining queue one card at a time through handoff-sa. Verify each result independently. Continue until the release gate passes or a stop condition applies."
```

Both roles use `opendesign/deepseek-v4.1-flash-eco` regardless of pool availability. Check `handoff-sa --help` before dispatch. Stop if the selected model differs. Use the current checkout. Never start a parallel worker, review agent, nested agent or worktree.

## Checkpoint on 2026-12-25

- [x] Track the product plan at `691439d` and verify public `origin/main`.
- [x] Verify bootstrap at `f28c021`. A clean Git archive passed `scripts/build --check --json`, `./target/bitty`, `blood test`, `blood check` and `blood lint` with Blood 0.0.22 on PATH. Exit 0 throughout, one test passed, zero lint findings and no executable output.
- [ ] Finish the **existing benchmark retry**. The first attempt stopped after compiling an input probe. The replacement was already running when this plan was written. The retry budget is spent. See the [display incident](../docs/postmortem/2026-12-25-benchmark-display.md).
- [ ] Verify and publish each remaining card in the order below. Keep Banger local.
- [ ] Complete the two desktop runs, installation check and rollback. Publish the sanitized evidence.

The main checklist in [bitty.md](bitty.md#card-checklist) and the Git history supersede this dated snapshot. The private log records attempts, including interruptions that produced no commit. Never restart at bootstrap just because a session ended.

## One card at a time

| Role | Owns | Must leave to the other role |
|---|---|---|
| Orchestrator | Queue, acceptance checks, private log, experiment decisions, publication and status | Writing or fixing worker code |
| Worker | One card's listed files, regression tests and evidence in its owning plan | Dispatch, independent acceptance and pushes |

1. **Check state.** Record `git status --short`, `git rev-parse HEAD`, upstream and the card's owned paths. Verify `git ls-files --error-unmatch plans/bitty.md`. Preserve existing user files, private logs, generated output and unfinished work. Inspect any overlapping changes before proceeding.
2. **Dispatch once.** Replace `CARD` with the next unchecked card ID. Run `env -u DISPLAY handoff-sa plans/bitty.md CARD`. Capture the printed log path, process ID and exit status. Wait for that job to finish. A background launch or a quiet log does not mean the work passed.
3. **Worker contract.** Read the card and dependencies. Write the failing regression first, record its expected failure, make the smallest passing change and rerun affected checks. Keep the test. Include card evidence in the same scoped commit as the implementation. Stage named paths only. Report PASS or FAIL, SHA, changed files, exact commands and exits, measurements and residual risks. Do not push or delegate.
4. **Verify independently.** Compare the original base to the worker commit. Review the full diff, untracked files, tests and plan evidence. Exclude unrelated commits from attribution. Reproduce the card's acceptance check and relevant regressions. Reject out-of-scope edits, weakened tests, unverified timing claims or leftover children.
5. **On failure**, preserve the diff and log. For a first failure only, run `env -u DISPLAY handoff-sa plans/bitty.md CARD --retry-note "Failing command, exit code, expected result and actual result"` with actual evidence. Recheck from the original base. After a second failure, stop with the card, SHA, logs, failing command, observed result and next decision in at most eight lines. Never discard user changes or silently restart the card.
6. **On pass**, check repository visibility and inspect public changes for private paths, secrets and raw results. Fetch and rebase onto `origin/main`, rerun checks on the rebased tree, then push Bitty. Compare `git rev-parse HEAD` with `git ls-remote origin refs/heads/main`. Record the verified SHA and next action before starting another worker. Never force-push.

Keep `.harness/bitty/progress.md` private and append each transition. Record card, attempt, base, worker log, status, commit, independent checks with exits, remote SHA, risks and next action. Keep experiment data and logs outside Git.

## Remaining queue and acceptance

| Order | Cards in strict sequence | Evidence required to advance |
|---|---|---|
| 1 | `benchmark` | Kitty and st show a visible prompt and execute a unique challenge. Reject blank, cursor-only and unresponsive windows. |
| 2 | `window`, `shell`, `renderer`, `input` | ARGB resize and close, clean Fish PTY lifecycle, correct VT cells and replies, input and paste. |
| 3 | `appearance`, `history`, `fibonacci`, `tmux` | Match the desktop theme, verify scrollback and selection, tile overflow and reflow, then tmux forwarding and copy. |
| 4 | `graphics`, `banger`, `profiles` | Validate bounded PNG lifecycle, preserve Kitty detection, verify minimal and daily dependencies. |
| 5 | `optimize`, `delivery` | One measured change per worker. Verify the full release gate before claiming the speed target. Test side-by-side installation and rollback. |

**Benchmark checks.** The candidate commands `scripts/bench --xvfb --self-check` and `scripts/bench --xvfb --smoke` remain unverified at this checkpoint. Require exit 0 and inspect each sample. Verify the probe matches the exact test PID and unique title. Confirm cleanup on success, timeout and failure. Use private Xvfb for automated input. Never target an existing desktop session. A screen change or echoed key alone cannot prove Fish executed a command.

**Banger exception.** Recheck the separate checkout and protect its full history and `scripts/bench`. Commit a scoped plan there first. Run the same helper from that repository with its tracked plan and the `banger` ID. Verify locally and do not push that repository.

**Release measurements.** Isolated smoke runs cannot establish desktop latency. Use the full daily build with normal Fish initialization, identical geometry, working directory, font and compositor. Randomize fresh launches of Kitty, st and Bitty. Record mapping, visible usable prompt, typing latency, RSS, idle CPU and binary size. Require two independent runs of 100 samples per terminal each. In each run Bitty median must be at most 80% of Kitty and p95 no higher than Kitty. Require blocking idle behavior and all functional checks.

For each optimization, log the hypothesis, baseline, candidate, sample count, median, p95, memory delta and decision. Reprofile after three consecutive misses. If profiling proves an external bottleneck, record evidence and leave the gate open. Reject regressions and revert only the experiment's own changes. Preserve existing Kitty and i3 defaults throughout.
