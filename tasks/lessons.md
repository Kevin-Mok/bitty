# Lessons

- `tests/session_check.py` (2026-12-25): the typed run writes `touch <proof>\nexit\n` and only then reads `/proc/<child>/environ`, so a fast Fish exit can make the environment read fail with `could not read the shell <pid> environment`. The failure reproduces on a pristine `git archive HEAD` checkout and is a harness race, not a terminal regression. Read the child environment before sending `exit`, or re-read it while the proof wait is still pending.
