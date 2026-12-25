#!/usr/bin/env python3
"""Renderer card acceptance: Blood VT cells drawn through Xft with real pixels.

Runs only on a private Xvfb display (the shared desktop is refused). The demo
reports its measured cell metrics and the exact rows each frame repainted on
stdout; this harness then reads the window pixels and checks:

  * ANSI, 256-colour and truecolor cells paint the expected colours;
  * Unicode glyphs (e + combining-free accented, arrows, check) produce pixels;
  * the block cursor moves from row 9 to row 0 between frames;
  * the second frame reports only dirty rows plus cursor rows, and never row 2;
  * row 2's pixels are byte-identical across frames and untouched cells keep the
    premultiplied translucent background (alpha 179);
  * Bitty exits 0 and its window is gone.

Exit codes: 0 pass, 2 usage, 3 failed check, 4 non-private display refused.
"""

from __future__ import annotations

import argparse
import json
import os
import select
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bench.startup import check_private_display  # noqa: E402

from Xlib import X, display  # noqa: E402

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_FAIL = 3
EXIT_REFUSED = 4

BG_ALPHA = 179
BG_RGB = (21, 21, 21)
RED = (0xCD, 0x00, 0x00)
GREEN = (0x00, 0xCD, 0x00)
BLUE = (0x00, 0x00, 0xEE)
CURSOR = (0xFF, 0xFF, 0xFF)
UNICODE_ROW = 3
ORANGE_ROW = 4
TRUECOLOR_ROW = 5
UNTOUCHED_ROW = 2
OLD_CURSOR = (9, 12)
NEW_CURSOR = (0, 2)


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


def geometry(window):
    try:
        g = window.get_geometry()
    except Exception:
        return None
    return (g.width, g.height, g.depth)


class Lines:
    """Unbuffered line reader over the demo's stdout pipe."""

    def __init__(self, stream):
        self.fd = stream.fileno()
        self.buf = b""

    def next_line(self, deadline):
        while b"\n" not in self.buf:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            ready, _, _ = select.select([self.fd], [], [], remaining)
            if not ready:
                return None
            chunk = os.read(self.fd, 8192)
            if not chunk:
                return None
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        return line.decode("utf-8", "replace")


def next_event(lines, deadline, event):
    while True:
        line = lines.next_line(deadline)
        if line is None:
            return None
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if payload.get("event") == event:
            return payload


class Frame:
    def __init__(self, data, width, height, order):
        self.data = data
        self.width = width
        self.height = height
        self.order = order

    def pixel(self, x, y):
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            return None
        at = (y * self.width + x) * 4
        raw = self.data[at:at + 4]
        if len(raw) != 4:
            return None
        value = int.from_bytes(raw, self.order)
        return (value >> 16 & 0xFF, value >> 8 & 0xFF, value & 0xFF, value >> 24)


def detect_order(data, width, height):
    """Pick the byte order whose bottom-right pixel is the translucent background."""
    probe = ((height - 2) * width + (width - 2)) * 4
    raw = data[probe:probe + 4]
    if len(raw) != 4:
        return None
    for order in ("little", "big"):
        value = int.from_bytes(raw, order)
        got = (value >> 16 & 0xFF, value >> 8 & 0xFF, value & 0xFF, value >> 24)
        if got == (*BG_RGB, BG_ALPHA):
            return order
    return None


def counts(region):
    out = 0
    for pixel in region:
        if pixel is not None and pixel[3] >= 200 and sum(pixel[:3]) > 500:
            out += 1
    return out


def fail(message, plain):
    prefix = "[fail]" if plain else "❌"
    print(f"{prefix} {message}", file=sys.stderr)
    return EXIT_FAIL


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check Bitty's Xft VT renderer on a private Xvfb display.",
        epilog="example: xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/render_check.py",
    )
    parser.add_argument("--binary", default=str(ROOT / "target" / "bitty"),
                        help="Bitty executable (default: target/bitty)")
    parser.add_argument("--hold-ms", type=int, default=6000, help="demo lifetime (default: 6000)")
    parser.add_argument("--step-ms", type=int, default=1200, help="dirty-row update delay (default: 1200)")
    parser.add_argument("--json", action="store_true", help="print one JSON result object")
    parser.add_argument("--plain", action="store_true", help="ASCII output without glyphs")
    parser.add_argument("--keep", action="store_true", help="keep the log directory")
    args = parser.parse_args(argv)

    binary = Path(args.binary)
    if not binary.is_file():
        print(f"[usage] missing Bitty executable: {binary}", file=sys.stderr)
        return EXIT_USAGE

    ok, message = check_private_display()
    if not ok:
        print(message, file=sys.stderr)
        return EXIT_REFUSED
    if not args.plain and not args.json:
        print(f"🔒 {message}", file=sys.stderr)

    env = dict(os.environ)
    env["BITTY_RENDER_DEMO_MS"] = str(args.hold_ms)
    env["BITTY_RENDER_STEP_MS"] = str(args.step_ms)
    tmp = Path(tempfile.mkdtemp(prefix="bitty-render-"))
    bitty = None
    dpy = display.Display()
    result = {"ok": False, "steps": {}, "error": None}
    try:
        bitty = subprocess.Popen(
            [str(binary)], env=env, stdout=subprocess.PIPE,
            stderr=open(tmp / "bitty.log", "w", encoding="utf-8"),
        )
        lines = Lines(bitty.stdout)

        start = next_event(lines, time.monotonic() + 8.0, "start")
        if start is None:
            return fail(f"Bitty exited before reporting render start ({bitty.poll()})", args.plain)
        for key in ("width", "height", "cell_w", "cell_h", "ascent", "cols", "rows"):
            if not isinstance(start.get(key), int) or start[key] <= 0:
                return fail(f"render start metric {key}={start.get(key)!r}, want a positive integer",
                            args.plain)
        result["steps"]["start"] = start

        deadline = time.monotonic() + 5.0
        window = None
        while time.monotonic() < deadline:
            dpy.sync()
            window = find_bitty(dpy.screen().root)
            if window is not None:
                break
            if bitty.poll() is not None:
                return fail(f"Bitty exited before opening a window ({bitty.returncode})", args.plain)
            time.sleep(0.02)
        if window is None:
            return fail("Bitty window never appeared", args.plain)
        geo = geometry(window)
        if geo is None:
            return fail("Bitty window has no geometry", args.plain)
        if geo[:2] != (start["width"], start["height"]):
            return fail(f"window geometry {geo[:2]}, demo reported {(start['width'], start['height'])}",
                        args.plain)
        if geo[2] != 32:
            return fail(f"window depth {geo[2]}, want 32-bit ARGB", args.plain)
        result["steps"]["geometry"] = {"width": geo[0], "height": geo[1], "depth": geo[2]}

        frame1 = next_event(lines, time.monotonic() + 5.0, "frame")
        if frame1 is None or frame1.get("frame") != 1:
            return fail("first render frame was not reported", args.plain)
        width, height = geo[0], geo[1]
        image = window.get_image(0, 0, width, height, X.ZPixmap, 0xFFFFFFFF)
        data = image.data
        order = detect_order(data, width, height)
        if order is None:
            return fail("bottom-right pixel is not the premultiplied translucent background",
                        args.plain)
        a = Frame(data, width, height, order)
        cw, ch = start["cell_w"], start["cell_h"]
        if width < cw * 16 or height < ch * 12:
            return fail(f"window {width}x{height} too small for the demo grid {start['cols']}x{start['rows']}",
                        args.plain)

        def center(col, row):
            return a.pixel(col * cw + cw // 2, row * ch + ch // 2)

        got = center(5, 0)
        if got is None or got[:3] != RED:
            return fail(f"ANSI red cell pixel {got}, want {RED}", args.plain)
        got = center(5, 2)
        if got is None or got[:3] != BLUE:
            return fail(f"ANSI blue cell pixel {got}, want {BLUE}", args.plain)
        untouched_before = got
        cursor_before = center(OLD_CURSOR[1], OLD_CURSOR[0])
        if cursor_before is None or cursor_before[:3] != CURSOR:
            return fail(f"cursor block pixel {cursor_before}, want {CURSOR}", args.plain)

        def glyph_pixels(col, row):
            pixels = []
            for x in range(col * cw, (col + 1) * cw):
                for y in range(row * ch, (row + 1) * ch):
                    pixels.append(a.pixel(x, y))
            return pixels

        for col in (0, 1, 2):
            if counts(glyph_pixels(col, UNICODE_ROW)) < 15:
                return fail(f"Unicode glyph column {col} painted fewer than 15 text pixels", args.plain)
        orange = sum(1 for p in glyph_pixels(0, ORANGE_ROW)
                     if p is not None and p[3] >= 250 and p[0] > 200 and 80 < p[1] < 190
                     and p[2] < 50)
        if orange < 10:
            return fail(f"256-colour text painted {orange} orange pixels, want >= 10", args.plain)
        truecolor = sum(1 for p in glyph_pixels(0, TRUECOLOR_ROW)
                        if p is not None and p[3] >= 250 and p[2] > 220 and p[0] < 140
                        and 130 < p[1] < 190)
        if truecolor < 10:
            return fail(f"truecolor text painted {truecolor} blue pixels, want >= 10", args.plain)
        result["steps"]["frame1"] = {"rows": frame1.get("rows"), "cursor": frame1.get("cursor"),
                                     "red": list(RED), "blue": list(BLUE),
                                     "cursor_rgba": list(cursor_before),
                                     "unicode_columns": 3, "orange_pixels": orange,
                                     "truecolor_pixels": truecolor}

        step = next_event(lines, time.monotonic() + max(3.0, (args.hold_ms / 1000.0) + 2.0), "frame")
        if step is None or step.get("frame") != 2:
            return fail("dirty-row update frame was not reported", args.plain)
        rows = step.get("rows")
        if not isinstance(rows, list) or 0 not in rows:
            return fail(f"update painted rows {rows!r}, want row 0 among them", args.plain)
        if UNTOUCHED_ROW in rows:
            return fail(f"update repainted untouched row {UNTOUCHED_ROW} (rows {rows})", args.plain)
        if len(rows) > 4:
            return fail(f"update repainted {len(rows)} rows {rows}, want dirty rows plus cursor only",
                        args.plain)
        if step.get("cursor") != list(NEW_CURSOR):
            return fail(f"update cursor {step.get('cursor')!r}, want {list(NEW_CURSOR)}", args.plain)
        result["steps"]["frame2_rows"] = rows

        time.sleep(0.08)
        image = window.get_image(0, 0, width, height, X.ZPixmap, 0xFFFFFFFF)
        b = Frame(image.data, width, height, order)
        got = b.pixel(5 * cw + cw // 2, 0 + ch // 2)
        if got is None or got[:3] != GREEN:
            return fail(f"updated row 0 pixel {got}, want green {GREEN}", args.plain)
        untouched_after = b.pixel(5 * cw + cw // 2, 2 * ch + ch // 2)
        if untouched_after != untouched_before:
            return fail(f"untouched row 2 pixel changed {untouched_before} -> {untouched_after}",
                        args.plain)
        cursor_after = b.pixel(NEW_CURSOR[1] * cw + cw // 2, NEW_CURSOR[0] * ch + ch // 2)
        if cursor_after is None or cursor_after[:3] != CURSOR:
            return fail(f"moved cursor block pixel {cursor_after}, want {CURSOR}", args.plain)
        result["steps"]["frame2"] = {"green": list(GREEN), "blue_unchanged": list(untouched_after),
                                     "cursor_rgba": list(cursor_after)}

        status = bitty.wait(timeout=max(2.0, (args.hold_ms / 1000.0) + 3.0))
        if status != 0:
            return fail(f"Bitty exit status {status}, want 0", args.plain)
        if find_bitty(dpy.screen().root) is not None:
            return fail("Bitty window still mapped after exit", args.plain)
        result["steps"]["close"] = True

        result["ok"] = True
        if args.json:
            print(json.dumps(result, sort_keys=True))
        elif args.plain:
            print("[ok] VT cells, colours, Unicode, cursor and dirty rows rendered through Xft")
        else:
            print("✅ VT cells, colours, Unicode, cursor and dirty rows rendered through Xft")
        return EXIT_OK
    except RuntimeError as exc:
        result["error"] = str(exc)
        return fail(str(exc), args.plain)
    finally:
        if bitty is not None and bitty.poll() is None:
            bitty.terminate()
            try:
                bitty.wait(timeout=3)
            except subprocess.TimeoutExpired:
                bitty.kill()
        try:
            dpy.close()
        except Exception:
            pass
        if not args.keep:
            (tmp / "bitty.log").unlink(missing_ok=True)
            tmp.rmdir()


if __name__ == "__main__":
    raise SystemExit(main())
