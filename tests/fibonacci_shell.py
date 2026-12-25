#!/usr/bin/env python3
"""Deterministic shell for Bitty's Fibonacci tiling acceptance.

Each pane reads `BITTY_PANE` (the tab id Bitty sets on spawn), paints a
four-row truecolor background band so its rectangle is identifiable in pixels,
prints its id, then waits for the PTY to close. The band colours are unique per
id, which is how `tests/fibonacci_check.py` proves tiling, reorder and close
without OCR.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

COLORS = {
    1: (200, 40, 40),    # red: tile slot 0
    2: (40, 180, 80),    # green
    3: (40, 90, 220),    # blue
    4: (210, 180, 40),   # yellow
    5: (180, 60, 210),   # magenta
}


def color_for(pane_id: int) -> tuple[int, int, int]:
    if pane_id in COLORS:
        return COLORS[pane_id]
    return COLORS[((pane_id - 1) % 5) + 1]


def main() -> int:
    pane_id = int(os.environ.get("BITTY_PANE", "0"))
    ready_dir = Path(os.environ.get("BITTY_FIB_DIR", "/tmp"))
    r, g, b = color_for(pane_id)
    band = f"\x1b[48;2;{r};{g};{b}m" + " " * 32 + "\x1b[0m\r\n"
    out = sys.stdout
    out.write("\x1b[2J\x1b[H")
    for _ in range(4):
        out.write(band)
    out.write(f"PANE {pane_id}\r\n")
    out.flush()
    try:
        ready_dir.mkdir(parents=True, exist_ok=True)
        (ready_dir / f"ready-{pane_id}").write_text("ready", encoding="utf-8")
    except OSError:
        pass
    stdin = sys.stdin.buffer
    while True:
        chunk = stdin.read(1)
        if not chunk:
            break
        time.sleep(0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
