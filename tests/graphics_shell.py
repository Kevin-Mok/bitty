#!/usr/bin/env python3
"""Deterministic Kitty-graphics shell for Bitty's graphics card acceptance.

Transmits two Banger PNG fixtures, displays them, resizes one placement, hides
image 1, frees its data (and proves the free with an `ENOENT` place reply),
then hides and frees image 2. Each transition writes a stage file after a short
settle delay so the harness samples a stable frame:

  * image 1 (code-preview) arrives through a Banger-style `t=f` file transfer;
  * image 2 (window-grid) arrives as a direct base64 `f=100` transfer;
  * `displayed`, `resized`, `hidden`, `freed`, `gone` mark the stages.

The shell keeps reading stdin raw so Bitty's APC replies reach `free.proof`.
"""

from __future__ import annotations

import base64
import os
import select
import sys
import termios
import time
from pathlib import Path


def set_raw() -> None:
    attrs = termios.tcgetattr(sys.stdin.fileno())
    attrs[3] &= ~(termios.ICANON | termios.ECHO)
    attrs[6][termios.VMIN] = 1
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(sys.stdin.fileno(), termios.TCSANOW, attrs)


def emit(text: str) -> None:
    sys.stdout.buffer.write(text.encode("utf-8"))
    sys.stdout.buffer.flush()


def stage(path: Path, name: str, settle: float = 0.35) -> None:
    time.sleep(settle)
    (path / f"{name}.stage").write_text(name, encoding="utf-8")


def apc(control: str, payload: str) -> str:
    return f"\x1b_G{control};{payload}\x1b\\"


def main() -> int:
    stage_dir = Path(os.environ["BITTY_GRAPHICS_STAGE"])
    fixture1 = Path(os.environ["BITTY_GRAPHICS_FIXTURE1"])
    fixture2 = Path(os.environ["BITTY_GRAPHICS_FIXTURE2"])
    proof = Path(os.environ["BITTY_GRAPHICS_FREE_PROOF"])
    ready = Path(os.environ["BITTY_GRAPHICS_READY"])
    timeout = float(os.environ.get("BITTY_GRAPHICS_TIMEOUT", "20"))
    stage_dir.mkdir(parents=True, exist_ok=True)
    proof.write_bytes(b"")
    set_raw()

    # Banger transmits a PNG by path: `a=T,f=100,t=f,i=1;BASE64(path)`.
    path_payload = base64.b64encode(str(fixture1).encode("utf-8")).decode("ascii")
    image_payload = base64.b64encode(fixture2.read_bytes()).decode("ascii")
    emit("\x1b[2J\x1b[1;1H")
    ready.write_text("ready", encoding="utf-8")

    # 1. Display image 1 (30x12 cells, external file) and image 2 (20x8 cells).
    emit("\x1b[2;2H" + apc("a=T,f=100,t=f,q=2,i=1,c=30,r=12,C=1", path_payload))
    emit("\x1b[2;34H" + apc("a=T,f=100,q=2,i=2,c=20,r=8,C=1", image_payload))
    stage(stage_dir, "displayed", 0.6)
    time.sleep(1.0)

    # 2. Re-place image 1 at 20x6 cells without moving the cursor.
    emit("\x1b[2;2H" + apc("a=p,i=1,p=1,c=20,r=6,C=1,q=2", ""))
    stage(stage_dir, "resized")
    time.sleep(1.0)

    # 3. Delete image 1's placement but keep its data.
    emit(apc("a=d,d=i,i=1,q=2", ""))
    stage(stage_dir, "hidden")
    time.sleep(1.0)

    # 4. Free image 1's data, then a place must fail with ENOENT.
    emit(apc("a=d,d=I,i=1,q=2", ""))
    emit(apc("a=p,i=1,p=1,q=0", ""))
    deadline = time.monotonic() + 3.0
    replies = b""
    fd = sys.stdin.fileno()
    while time.monotonic() < deadline and b"ENOENT" not in replies:
        ready_read, _, _ = select.select([fd], [], [], 0.2)
        if not ready_read:
            continue
        chunk = os.read(fd, 4096)
        if not chunk:
            break
        replies += chunk
        proof.write_bytes(replies)
    proof.write_bytes(replies)
    stage(stage_dir, "freed")
    time.sleep(1.0)

    # 5. Remove image 2 too; the window must return to the plain background.
    emit(apc("a=d,d=i,i=2,q=2", ""))
    emit(apc("a=d,d=I,i=2,q=2", ""))
    stage(stage_dir, "gone")
    time.sleep(0.5)

    deadline = time.monotonic() + timeout
    fd = sys.stdin.fileno()
    while time.monotonic() < deadline:
        ready_read, _, _ = select.select([fd], [], [], 0.5)
        if not ready_read:
            continue
        if not os.read(fd, 256):
            break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
