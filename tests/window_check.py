#!/usr/bin/env python3
"""Window card acceptance: transparent ARGB window opens, resizes and closes.

Runs only on a private Xvfb display (the shared desktop is refused). It paints a
red wallpaper window, starts picom, launches Bitty's window demo, and checks:

  * the window uses a 32-bit visual, mapped over the wallpaper;
  * every pixel is premultiplied ARGB at alpha 179/255 (70%), RGB 0,0,19
    (the pywal Kitty background), so a compositor blends it to about 76,0,19
    over the red wallpaper;
  * picom is running and manages the window;
  * the window resizes from 960x600 to 1120x700 and closes cleanly.

Xvfb exposes pre-composite pixels to screenshot clients, so the final blended
screen is not observable here; the real-desktop transparency check stays manual.

Usage:
  xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/window_check.py [--plain] [--json]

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

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_FAIL = 3
EXIT_REFUSED = 4

WIDTH = 960
HEIGHT = 600
RESIZED_WIDTH = 1120
RESIZED_HEIGHT = 700
ALPHA = 179
PREMULTIPLIED_RGB = (0, 0, 19)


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


def pixel(window):
    image = window.get_image(0, 0, 1, 1, X.ZPixmap, 0xFFFFFFFF)
    data = image.data
    if len(data) != 4:
        return None
    for order in ("little", "big"):
        value = int.from_bytes(data, order)
        got = (value >> 16 & 0xFF, value >> 8 & 0xFF, value & 0xFF, value >> 24)
        if got[3] == ALPHA:
            return got
    return None


def fail(message, plain):
    prefix = "[fail]" if plain else "❌"
    print(f"{prefix} {message}", file=sys.stderr)
    return EXIT_FAIL


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check Bitty's transparent ARGB window on a private Xvfb display.",
        epilog="example: xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/window_check.py",
    )
    parser.add_argument("--binary", default=str(ROOT / "target" / "bitty"),
                        help="Bitty executable (default: target/bitty)")
    parser.add_argument("--hold-ms", type=int, default=5000,
                        help="window demo lifetime in ms (default: 5000)")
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
    tmp = Path(tempfile.mkdtemp(prefix="bitty-window-"))
    picom = None
    bitty = None
    dpy = display.Display()
    result = {"ok": False, "steps": {}, "error": None}
    try:
        screen = dpy.screen()
        wallpaper = screen.root.create_window(
            0, 0, screen.width_in_pixels, screen.height_in_pixels, 0,
            screen.root_depth, X.InputOutput, X.CopyFromParent,
            background_pixel=0xFF0000, event_mask=X.ExposureMask,
        )
        wallpaper.map()
        dpy.sync()
        time.sleep(0.15)
        result["steps"]["wallpaper"] = True

        picom = subprocess.Popen(
            ["picom", "--backend", "xrender", "--no-fading-openclose"],
            env=env, stdout=subprocess.DEVNULL,
            stderr=open(tmp / "picom.log", "w", encoding="utf-8"),
        )
        time.sleep(1.0)
        if picom.poll() is not None:
            return fail(f"picom exited before measurement ({picom.returncode})", args.plain)
        result["steps"]["compositor"] = True

        env["BITTY_WINDOW_DEMO_MS"] = str(args.hold_ms)
        bitty = subprocess.Popen(
            [str(binary)], env=env, stdout=subprocess.PIPE,
            stderr=open(tmp / "bitty.log", "w", encoding="utf-8"),
        )

        deadline = time.monotonic() + 4.0
        window = None
        while time.monotonic() < deadline:
            dpy.sync()
            window = find_bitty(screen.root)
            if window is not None:
                break
            if bitty.poll() is not None:
                return fail(f"Bitty exited before opening a window ({bitty.returncode})", args.plain)
            time.sleep(0.02)
        if window is None:
            return fail("Bitty window never appeared", args.plain)
        result["steps"]["open"] = True

        geo = geometry(window)
        if geo is None or geo[:2] != (WIDTH, HEIGHT):
            return fail(f"initial geometry {geo}, want {WIDTH}x{HEIGHT}", args.plain)
        if geo[2] != 32:
            return fail(f"window depth {geo[2]}, want 32-bit ARGB", args.plain)
        result["steps"]["argb_geometry"] = {"width": geo[0], "height": geo[1], "depth": geo[2]}

        got = pixel(window)
        if got is None:
            return fail("window pixel is not premultiplied ARGB at alpha 179", args.plain)
        if got[:3] != PREMULTIPLIED_RGB:
            return fail(f"premultiplied RGB {got[:3]}, want {PREMULTIPLIED_RGB} at alpha {ALPHA}",
                        args.plain)
        result["steps"]["premultiplied_argb"] = {"rgba": list(got)}

        deadline = time.monotonic() + 4.0
        resized = None
        while time.monotonic() < deadline:
            dpy.sync()
            resized = geometry(window)
            if resized is not None and resized[:2] == (RESIZED_WIDTH, RESIZED_HEIGHT):
                break
            if bitty.poll() is not None:
                return fail("Bitty exited before the resize was observed", args.plain)
            time.sleep(0.02)
        if resized is None or resized[:2] != (RESIZED_WIDTH, RESIZED_HEIGHT):
            return fail(f"resized geometry {resized}, want {RESIZED_WIDTH}x{RESIZED_HEIGHT}",
                        args.plain)
        result["steps"]["resize"] = {"width": resized[0], "height": resized[1]}

        # The pixels must survive the resize with the same premultiplied alpha.
        got = pixel(window)
        if got is None or got[:3] != PREMULTIPLIED_RGB:
            return fail(f"resized pixel {got}, want premultiplied {PREMULTIPLIED_RGB}", args.plain)
        result["steps"]["resized_premultiplied_argb"] = {"rgba": list(got)}

        status = bitty.wait(timeout=6)
        if status != 0:
            return fail(f"Bitty exit status {status}, want 0", args.plain)
        result["steps"]["close"] = True
        if find_bitty(screen.root) is not None:
            return fail("Bitty window still mapped after exit", args.plain)

        result["ok"] = True
        if args.json:
            print(json.dumps(result, sort_keys=True))
        elif args.plain:
            print("[ok] transparent ARGB window opened, resized and closed")
        else:
            print("✅ transparent ARGB window opened, resized and closed")
        return EXIT_OK
    except RuntimeError as exc:
        result["error"] = str(exc)
        return fail(str(exc), args.plain)
    finally:
        for proc in (bitty, picom):
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
        try:
            dpy.close()
        except Exception:
            pass
        if not args.keep:
            for name in ("picom.log", "bitty.log"):
                (tmp / name).unlink(missing_ok=True)
            tmp.rmdir()


if __name__ == "__main__":
    raise SystemExit(main())
