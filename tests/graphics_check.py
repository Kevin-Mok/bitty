#!/usr/bin/env python3
"""Graphics card acceptance: Kitty PNG previews transmit, display, resize,
hide and free on a private Xvfb display.

The deterministic shell (`tests/graphics_shell.py`) sends two Banger PNG
fixtures through the terminal:

  * image 1 (code-preview) uses Banger's `t=f` file transfer medium;
  * image 2 (window-grid) uses a direct base64 `f=100` payload.

The harness samples real window pixels after each stage file and requires:

  * both fixtures visible at their placed cell rectangles;
  * a re-place of image 1 shrinking its painted area with no stale pixels;
  * `d=i` hiding image 1 while image 2 stays visible;
  * `d=I` freeing image 1's data, proven by an `ENOENT` place reply;
  * image 2 hidden and freed, leaving only the translucent background.

Usage:
  xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/graphics_check.py [--plain] [--json]

Exit codes: 0 pass, 2 usage, 3 failed check, 4 non-private display refused.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bench.startup import check_private_display  # noqa: E402

from Xlib import X, display  # noqa: E402
from Xlib.protocol import event as xevent  # noqa: E402

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_FAIL = 3
EXIT_REFUSED = 4

BG_ALPHA = 179
BG_RGB = (0, 0, 19)
CELL_W = 16
CELL_H = 32
FIXTURE_BG = (13, 17, 23)  # code-preview.png dominant background
FIXTURE_BG2 = (22, 24, 27)  # window-grid.png dominant background
FIXTURE_BLUE = (76, 141, 255)  # window-grid.png accent bars
TOLERANCE = 3

# Cell rectangles (x0, y0, x1, y1) in window pixels.
IMG1_OLD = (1 * CELL_W, 1 * CELL_H, 31 * CELL_W, 13 * CELL_H)
IMG1_NEW = (1 * CELL_W, 1 * CELL_H, 21 * CELL_W, 7 * CELL_H)
IMG1_OLD_RIGHT = (21 * CELL_W, 1 * CELL_H, 31 * CELL_W, 13 * CELL_H)
IMG1_OLD_BOTTOM = (1 * CELL_W, 7 * CELL_H, 21 * CELL_W, 13 * CELL_H)
IMG2 = (33 * CELL_W, 1 * CELL_H, 53 * CELL_W, 9 * CELL_H)


def walk(window):
    yield window
    for child in window.query_tree().children:
        yield from walk(child)


def find_bitty(root):
    for window in walk(root):
        try:
            name = window.get_wm_name()
        except Exception:
            continue
        if name in ("Bitty", b"Bitty"):
            return window
    return None


def proc_stat(pid):
    try:
        text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return None
    rest = text[text.rfind(")") + 1:].split()
    return text[text.find("(") + 1:text.rfind(")")], int(rest[1])


def children(pid):
    try:
        text = Path(f"/proc/{pid}/task/{pid}/children").read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    return [int(part) for part in text.split() if part.isdigit()]


def pty_child(pid):
    for child in children(pid):
        stat = proc_stat(child)
        if stat is None or stat[1] != pid:
            continue
        try:
            tty = os.readlink(f"/proc/{child}/fd/0")
        except (FileNotFoundError, PermissionError):
            continue
        if "/dev/pts/" in tty:
            return child
    return None


def wait_for(test, deadline_s, step_s=0.02):
    deadline = time.monotonic() + deadline_s
    while time.monotonic() < deadline:
        value = test()
        if value is not None:
            return value
        time.sleep(step_s)
    return None


def fail(message, plain):
    prefix = "[fail]" if plain else "❌"
    print(f"{prefix} {message}", file=sys.stderr)
    return EXIT_FAIL


def ok(message, plain, result, as_json):
    if as_json:
        print(json.dumps(result, sort_keys=True))
    elif plain:
        print(f"[ok] {message}")
    else:
        print(f"✅ {message}")
    return EXIT_OK


def pixel_reader(window):
    geo = window.get_geometry()
    image = window.get_image(0, 0, geo.width, geo.height, X.ZPixmap, 0xFFFFFFFF)
    data = image.data
    if len(data) < 8:
        return None
    for order in ("little", "big"):
        anchor = (0 * geo.width + 100) * 4
        raw = data[anchor:anchor + 4]
        value = int.from_bytes(raw, order)
        got = (value >> 16 & 0xFF, value >> 8 & 0xFF, value & 0xFF, value >> 24)
        if got == (*BG_RGB, BG_ALPHA):
            def read(x, y):
                at = (y * geo.width + x) * 4
                raw = data[at:at + 4]
                if len(raw) != 4:
                    return None
                value = int.from_bytes(raw, order)
                return (value >> 16 & 0xFF, value >> 8 & 0xFF,
                        value & 0xFF, value >> 24)

            return read
    return None


def count_band(window, target, box, tolerance=TOLERANCE):
    """Count near-`target` opaque pixels inside one (x0, y0, x1, y1) box."""
    reader = pixel_reader(window)
    if reader is None:
        return None
    geo = window.get_geometry()
    x0, y0, x1, y1 = box
    x1 = min(x1, geo.width)
    y1 = min(y1, geo.height)
    count = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            p = reader(x, y)
            if p is None or p[3] < 200:
                continue
            if all(abs(p[i] - target[i]) <= tolerance for i in range(3)):
                count += 1
    return count


def count_boxes(window, target, boxes):
    total = 0
    for box in boxes:
        part = count_band(window, target, box)
        if part is None:
            return None
        total += part
    return total


def poll_count(window, target, boxes, want, deadline_s=3.0):
    """Poll pixels until `want(count)` holds; return the last observed count."""
    last = None
    deadline = time.monotonic() + deadline_s
    while time.monotonic() < deadline:
        last = count_boxes(window, target, boxes)
        if last is not None and want(last):
            return last
        time.sleep(0.05)
    return last


def send_delete(dpy, window):
    atom = dpy.intern_atom("WM_DELETE_WINDOW")
    event = xevent.ClientMessage(
        window=window,
        client_type=atom,
        data=(32, [atom, X.CurrentTime, 0, 0, 0]),
    )
    window.send_event(event, event_mask=0, propagate=False)
    dpy.sync()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check Bitty's Kitty PNG previews on a private Xvfb display.",
        epilog="example: xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/graphics_check.py",
    )
    parser.add_argument("--binary", default=str(ROOT / "target" / "bitty"),
                        help="Bitty executable (default: target/bitty)")
    parser.add_argument("--hold-ms", type=int, default=20000, help="demo lifetime (default: 20000)")
    parser.add_argument("--json", action="store_true", help="print one JSON result object")
    parser.add_argument("--plain", action="store_true", help="ASCII output without glyphs")
    args = parser.parse_args(argv)

    binary = Path(args.binary)
    shell_script = ROOT / "tests" / "graphics_shell.py"
    fixture1 = ROOT / "tests" / "fixtures" / "banger-code-preview.png"
    fixture2 = ROOT / "tests" / "fixtures" / "banger-window-grid.png"
    if not binary.is_file():
        print(f"[usage] missing Bitty executable: {binary}", file=sys.stderr)
        return EXIT_USAGE
    for path in (shell_script, fixture1, fixture2):
        if not path.is_file():
            print(f"[usage] missing graphics input: {path}", file=sys.stderr)
            return EXIT_USAGE
    if not os.access(shell_script, os.X_OK):
        print(f"[usage] graphics shell is not executable: {shell_script}", file=sys.stderr)
        return EXIT_USAGE

    ok_display, message = check_private_display()
    if not ok_display:
        print(message, file=sys.stderr)
        return EXIT_REFUSED
    if not args.plain and not args.json:
        print(f"🔒 {message}", file=sys.stderr)

    tmp = Path(tempfile.mkdtemp(prefix="bitty-graphics-"))
    stage_dir = tmp / "stages"
    ready_path = tmp / "ready"
    proof_path = tmp / "free.proof"
    env = dict(os.environ)
    env.update({
        "BITTY_SESSION_DEMO_MS": str(args.hold_ms),
        "BITTY_SHELL": str(shell_script),
        "BITTY_GRAPHICS_STAGE": str(stage_dir),
        "BITTY_GRAPHICS_FIXTURE1": str(fixture1),
        "BITTY_GRAPHICS_FIXTURE2": str(fixture2),
        "BITTY_GRAPHICS_READY": str(ready_path),
        "BITTY_GRAPHICS_FREE_PROOF": str(proof_path),
        "BITTY_GRAPHICS_TIMEOUT": "20",
    })
    dpy = display.Display()
    result = {"ok": False, "steps": {}, "error": None}
    bitty = None
    try:
        bitty = subprocess.Popen(
            [str(binary)],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=open(tmp / "bitty.log", "w", encoding="utf-8"),
        )
        window = wait_for(lambda: find_bitty(dpy.screen().root), 4.0)
        if window is None:
            if bitty.poll() is not None:
                return fail(f"Bitty exited before opening a window ({bitty.returncode})", args.plain)
            return fail("Bitty window never appeared", args.plain)
        geo = window.get_geometry()
        if (geo.width, geo.height) != (960, 600):
            return fail(f"window is {geo.width}x{geo.height}, want 960x600", args.plain)
        child = wait_for(lambda: pty_child(bitty.pid), 5.0)
        if child is None:
            return fail("graphics shell child on a PTY never appeared", args.plain)
        if wait_for(lambda: ready_path.exists() or None, 6.0) is None:
            return fail("graphics shell never reached its ready marker", args.plain)
        if pixel_reader(window) is None:
            return fail("window is not a premultiplied ARGB surface", args.plain)

        def wait_stage(name):
            marker = stage_dir / f"{name}.stage"
            if wait_for(lambda: marker.exists() or None, 8.0) is None:
                fail(f"graphics shell never reached stage {name}", args.plain)
                return False
            time.sleep(0.15)
            return True

        if not wait_stage("displayed"):
            return EXIT_FAIL

        observed = {}

        def step(name, fn):
            value = fn()
            observed[name] = value
            return value

        # 1. Both fixtures are really painted.
        img1_bg = step("displayed_image1_bg", lambda: poll_count(
            window, FIXTURE_BG, [IMG1_OLD], lambda n: n >= 40000))
        img2_bg = step("displayed_image2_bg", lambda: poll_count(
            window, FIXTURE_BG2, [IMG2], lambda n: n >= 2000))
        img2_blue = step("displayed_image2_blue", lambda: poll_count(
            window, FIXTURE_BLUE, [IMG2], lambda n: n >= 1000))
        if img1_bg is None or img1_bg < 40000:
            return fail(f"image 1 painted {img1_bg} fixture pixels, want >= 40000", args.plain)
        if img2_bg is None or img2_bg < 2000:
            return fail(f"image 2 painted {img2_bg} fixture pixels, want >= 2000", args.plain)
        if img2_blue is None or img2_blue < 1000:
            return fail(f"image 2 painted {img2_blue} accent pixels, want >= 1000", args.plain)

        # 2. Re-place must shrink image 1 with no stale pixels to the right/below.
        if not wait_stage("resized"):
            return EXIT_FAIL
        new_bg = step("resized_new_bg", lambda: poll_count(
            window, FIXTURE_BG, [IMG1_NEW], lambda n: n >= 10000))
        stale_right = step("resized_stale_right", lambda: poll_count(
            window, FIXTURE_BG, [IMG1_OLD_RIGHT], lambda n: n <= 50))
        stale_bottom = step("resized_stale_bottom", lambda: poll_count(
            window, FIXTURE_BG, [IMG1_OLD_BOTTOM], lambda n: n <= 50))
        keep_img2 = step("resized_image2_blue", lambda: poll_count(
            window, FIXTURE_BLUE, [IMG2], lambda n: n >= 1000))
        if new_bg is None or new_bg < 10000:
            return fail(f"resized image 1 painted {new_bg} fixture pixels, want >= 10000", args.plain)
        if stale_right is None or stale_right > 50:
            return fail(f"resize left {stale_right} stale pixels right of the new rect", args.plain)
        if stale_bottom is None or stale_bottom > 50:
            return fail(f"resize left {stale_bottom} stale pixels below the new rect", args.plain)
        if keep_img2 is None or keep_img2 < 1000:
            return fail(f"image 2 lost pixels during image 1 resize ({keep_img2})", args.plain)

        # 3. Hiding image 1 clears its rectangle; image 2 is untouched.
        if not wait_stage("hidden"):
            return EXIT_FAIL
        hidden_bg = step("hidden_image1_bg", lambda: poll_count(
            window, FIXTURE_BG, [IMG1_OLD], lambda n: n <= 50))
        still_img2 = step("hidden_image2_blue", lambda: poll_count(
            window, FIXTURE_BLUE, [IMG2], lambda n: n >= 1000))
        if hidden_bg is None or hidden_bg > 50:
            return fail(f"hidden image 1 left {hidden_bg} fixture pixels", args.plain)
        if still_img2 is None or still_img2 < 1000:
            return fail(f"image 2 disappeared while image 1 was hidden ({still_img2})", args.plain)

        # 4. Freeing image 1's data must make a re-place fail with ENOENT.
        if not wait_stage("freed"):
            return EXIT_FAIL
        if not wait_for(lambda: proof_path.exists() and b"ENOENT" in proof_path.read_bytes()
                        or None, 3.0):
            reply = proof_path.read_bytes() if proof_path.exists() else b""
            return fail(f"place after free did not reply ENOENT (reply {reply!r})", args.plain)
        freed_bg = step("freed_image1_bg", lambda: poll_count(
            window, FIXTURE_BG, [IMG1_OLD], lambda n: n <= 50))
        still_img2_after_free = step("freed_image2_blue", lambda: poll_count(
            window, FIXTURE_BLUE, [IMG2], lambda n: n >= 1000))
        if freed_bg is None or freed_bg > 50:
            return fail(f"freed image 1 left {freed_bg} fixture pixels", args.plain)
        if still_img2_after_free is None or still_img2_after_free < 1000:
            return fail(f"image 2 disappeared when image 1 was freed ({still_img2_after_free})",
                        args.plain)

        # 5. Both images gone: no fixture pixels survive anywhere.
        if not wait_stage("gone"):
            return EXIT_FAIL
        gone_bg = step("gone_fixture_bg", lambda: poll_count(
            window, FIXTURE_BG, [(0, 0, 960, 600)], lambda n: n <= 50))
        gone_blue = step("gone_fixture_blue", lambda: poll_count(
            window, FIXTURE_BLUE, [(0, 0, 960, 600)], lambda n: n <= 50))
        if gone_bg is None or gone_bg > 50:
            return fail(f"{gone_bg} fixture pixels survived after both images were freed", args.plain)
        if gone_blue is None or gone_blue > 50:
            return fail(f"{gone_blue} accent pixels survived after both images were freed", args.plain)

        send_delete(dpy, window)
        status = bitty.wait(timeout=10)
        if status != 0:
            return fail(f"Bitty exited {status} after WM_DELETE", args.plain)
        if proc_stat(child) is not None:
            return fail(f"graphics shell child {child} still alive after exit", args.plain)
        if find_bitty(dpy.screen().root) is not None:
            return fail("Bitty window still mapped after exit", args.plain)

        result["steps"] = observed
        result["ok"] = True
        return ok("Kitty PNG fixtures transmit, display, resize, hide and free", args.plain,
                  result, args.json)
    finally:
        if bitty is not None and bitty.poll() is None:
            bitty.terminate()
            try:
                bitty.wait(timeout=5)
            except subprocess.TimeoutExpired:
                bitty.kill()
        dpy.close()


if __name__ == "__main__":
    raise SystemExit(main())
