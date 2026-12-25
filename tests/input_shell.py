#!/usr/bin/env python3
"""Deterministic test shell for Bitty's input card.

Starts by asking the terminal for a cursor position report and enabling mouse,
focus and bracketed-paste reporting. It then records one proof file per reply
class it receives from Bitty's VT/input routing:

  * cpr.proof        -- the cursor position report (terminal reply path)
  * focus_in.proof   -- ESC[I after FocusIn
  * focus_out.proof  -- ESC[O after FocusOut
  * mouse_press.proof  -- the first ESC[M report (button press)
  * mouse_release.proof -- the second ESC[M report (button release)
  * paste.proof      -- the payload between ESC[200~ and ESC[201~

It writes BITTY_INPUT_READY after the CPR arrives (which proves the terminal
processed the preceding mode changes), then exits once every proof exists or
BITTY_INPUT_TIMEOUT seconds pass. The input check runs it as BITTY_SHELL.
"""

from __future__ import annotations

import os
import re
import sys
import termios
import time
from pathlib import Path

EXPECTED = ("cpr", "focus_in", "focus_out", "mouse_press", "mouse_release", "paste")
CPR = re.compile(rb"\x1b\[([0-9]+);([0-9]+)R")
PASTE = re.compile(rb"\x1b\[200~(.*?)\x1b\[201~", re.S)


def write(path: Path, data: bytes) -> None:
    path.write_bytes(data)


def main() -> int:
    proof_dir = Path(os.environ["BITTY_INPUT_PROOF_DIR"])
    ready = Path(os.environ["BITTY_INPUT_READY"])
    timeout = float(os.environ.get("BITTY_INPUT_TIMEOUT", "12"))
    proof_dir.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    # The PTY starts in canonical mode; disable it so replies arrive byte-wise.
    attrs = termios.tcgetattr(sys.stdin.fileno())
    attrs[3] &= ~(termios.ICANON | termios.ECHO)
    attrs[6][termios.VMIN] = 1
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(sys.stdin.fileno(), termios.TCSANOW, attrs)
    stdout = sys.stdout
    stdout.write("\x1b[?1000h\x1b[?1004h\x1b[?2004h\x1b[6n")
    stdout.flush()
    buf = bytearray()
    found: set[str] = set()
    mouse_reports = 0
    mouse_scan = 0
    stdin = sys.stdin.buffer
    while time.monotonic() < deadline and len(found) < len(EXPECTED):
        chunk = stdin.read(1)
        if not chunk:
            break
        buf.extend(chunk)
        data = bytes(buf)
        if "cpr" not in found:
            match = CPR.search(data)
            if match:
                write(proof_dir / "cpr.proof", match.group(0))
                ready.write_text("ready", encoding="utf-8")
                found.add("cpr")
        if "focus_in" not in found and b"\x1b[I" in data:
            write(proof_dir / "focus_in.proof", b"\x1b[I")
            found.add("focus_in")
        if "focus_out" not in found and b"\x1b[O" in data:
            write(proof_dir / "focus_out.proof", b"\x1b[O")
            found.add("focus_out")
        while mouse_reports < 2:
            at = data.find(b"\x1b[M", mouse_scan)
            if at < 0 or at + 6 > len(data):
                break
            report = data[at:at + 6]
            name = "mouse_press.proof" if mouse_reports == 0 else "mouse_release.proof"
            write(proof_dir / name, report)
            found.add("mouse_press" if mouse_reports == 0 else "mouse_release")
            mouse_reports += 1
            mouse_scan = at + 6
        if "paste" not in found:
            match = PASTE.search(data)
            if match:
                write(proof_dir / "paste.proof", match.group(1))
                found.add("paste")
    missing = [name for name in EXPECTED if name not in found]
    print(f"found={sorted(found)} missing={missing}", file=sys.stderr)
    return 0 if not missing else 1


if __name__ == "__main__":
    raise SystemExit(main())
