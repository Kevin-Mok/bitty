# Vendored `pty`

Bitty's shell card reuses Blood's cross-platform pseudo-terminal package
instead of reimplementing PTY allocation, `fork`/`exec`, `TIOCSWINSZ`,
session signaling and child reaping.

- Upstream: `https://github.com/anomalyco/blood`, path `pkg/pty`
- Pinned: `v0.0.22`, commit `0d07ddcf89721ce27cff19f8a346029fc0f28937`
- License: MIT, copyright (c) 2026 Anomaly (see `LICENSE`)

`scripts/vendor --sync` copies the upstream `pty.c`, `pty.blood`,
`win_conpty.blood` and `LICENSE` from `~/coding/ranger-blood/.ref/blood`
(override with `BITTY_BLOOD_REF`), then verifies their SHA-256 digests.
`scripts/vendor --check` verifies the copies without touching them.

Only `package.blood` is Bitty's adaptation: upstream batch globs start with
`pkg/pty/`, while workspace batch paths start at this workspace root.
