#!/usr/bin/env python3
"""Deterministic test shell for Bitty's history card.

Prints a fixed 100-line history so the acceptance harness knows exactly which
row lives in scrollback and which row is visible:

  * line 1 is a red-background `HISTORY-TOP` marker (oldest scrollback row);
  * lines 2-99 are `line-001`..`line-098`;
  * line 100 is `HISTORY-BOTTOM` (visible at viewport row 16 on a 60x18 grid);
  * a trailing newline leaves the cursor on the empty viewport row 17.

It enables bracketed paste only (no mouse tracking), so mouse drags reach
Bitty's own selection model. Every byte it receives is appended verbatim to
`BITTY_HISTORY_INPUT`, which is how copy/paste reaches the shell as proof.
"""

from __future__ import annotations

import os
import sys
import termios
import time
from pathlib import Path


def main() -> int:
    input_path = Path(os.environ["BITTY_HISTORY_INPUT"])
    ready = Path(os.environ["BITTY_HISTORY_READY"])
    timeout = float(os.environ.get("BITTY_HISTORY_TIMEOUT", "25"))
    input_path.parent.mkdir(parents=True, exist_ok=True)
    input_path.write_bytes(b"")

    attrs = termios.tcgetattr(sys.stdin.fileno())
    attrs[3] &= ~(termios.ICANON | termios.ECHO)
    attrs[6][termios.VMIN] = 1
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(sys.stdin.fileno(), termios.TCSANOW, attrs)

    stdout = sys.stdout
    stdout.write("\x1b[?2004h")
    stdout.write("\x1b[41mHISTORY-TOP\x1b[0m\r\n")
    for index in range(1, 99):
        stdout.write(f"line-{index:03d}\r\n")
    stdout.write("HISTORY-BOTTOM\r\n")
    stdout.flush()
    ready.write_text("ready", encoding="utf-8")

    deadline = time.monotonic() + timeout
    stdin = sys.stdin.buffer
    with input_path.open("ab") as sink:
        while time.monotonic() < deadline:
            chunk = stdin.read(1)
            if not chunk:
                break
            sink.write(chunk)
            sink.flush()
            if chunk == b"\x04":
                break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
