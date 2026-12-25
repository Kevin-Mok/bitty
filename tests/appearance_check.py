#!/usr/bin/env python3
"""Appearance card acceptance: match the live Kitty font, opacity, palette,
cursor and zoom in real rendered pixels.

The desktop Kitty configuration is the source of truth: this harness parses
`kitty.conf` (following `include`) and compares it with the values Bitty
reports and the pixels it paints on a private Xvfb display. The shared desktop
is refused.

Checks:
  * font family and size equal Kitty's, and fontconfig resolves that family;
  * background/foreground/cursor/cursor_text and all 16 ANSI colours equal the
    pywal palette plus Kitty's overrides;
  * every empty cell keeps the premultiplied translucent Kitty background at
    alpha 179 (70%);
  * all 16 ANSI swatches paint opaque theme colours;
  * default foreground text paints theme-coloured glyph pixels;
  * the block cursor is white with black text;
  * zoom +1 point reloads the font, changes cell metrics and reflows the grid;
  * Bitty exits 0 and its window is gone.

Usage:
  xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/appearance_check.py [--plain] [--json]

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

ANSI_KEYS = [f"color{i}" for i in range(16)]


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


def rgb(text):
    text = text.strip().lstrip("#")
    if len(text) == 3:
        text = "".join(c * 2 for c in text)
    if len(text) != 6:
        raise ValueError(f"not a #rrggbb colour: {text!r}")
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


def load_kitty(path):
    """Parse kitty.conf, expanding includes in order (later entries win)."""
    settings = {}
    seen = set()

    def read(file):
        file = file.expanduser()
        if file in seen or not file.is_file():
            return
        seen.add(file)
        for raw in file.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            key, _, rest = line.partition(" ")
            value = rest.strip()
            if key == "include":
                for token in value.split():
                    include = Path(token).expanduser()
                    if not include.is_absolute():
                        include = file.parent / include
                    read(include)
                continue
            if not value:
                continue
            settings[key] = value.split(" #")[0].strip()

    read(path)
    return settings


def expected_appearance(settings):
    percent = int(round(float(settings["background_opacity"]) * 100.0))
    return {
        "font_family": settings["font_family"],
        "font_size": int(float(settings["font_size"])),
        "opacity_percent": percent,
        "alpha": (percent * 255 + 50) // 100,
        "cursor_shape": settings.get("cursor_shape", "block"),
        "cursor_blink": float(settings.get("cursor_blink_interval", "0")) != 0.0,
        "background": rgb(settings["background"]),
        "foreground": rgb(settings["foreground"]),
        "cursor": rgb(settings["cursor"]),
        "cursor_text": rgb(settings["cursor_text_color"]),
        "ansi": [rgb(settings[key]) for key in ANSI_KEYS],
    }


class Lines:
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

    def cell(self, col, row, cell_w, cell_h):
        pixels = []
        for x in range(col * cell_w, (col + 1) * cell_w):
            for y in range(row * cell_h, (row + 1) * cell_h):
                pixels.append(self.pixel(x, y))
        return pixels


def expected_background(app):
    a = app["alpha"]
    return tuple(((channel * a + 127) // 255) for channel in app["background"]) + (a,)


def detect_order(data, width, height, expected):
    """Pick the byte order whose bottom-right pixel is the translucent background."""
    for order in ("little", "big"):
        at = ((height - 2) * width + (width - 2)) * 4
        raw = data[at:at + 4]
        if len(raw) != 4:
            continue
        value = int.from_bytes(raw, order)
        got = (value >> 16 & 0xFF, value >> 8 & 0xFF, value & 0xFF, value >> 24)
        if got == expected:
            return order
    return None


def fail(message, plain):
    prefix = "[fail]" if plain else "❌"
    print(f"{prefix} {message}", file=sys.stderr)
    return EXIT_FAIL


def same(a, b):
    def normalize(value):
        if isinstance(value, (list, tuple)):
            return tuple(normalize(item) for item in value)
        return value
    return normalize(a) == normalize(b)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check Bitty's appearance against the live Kitty configuration.",
        epilog="example: xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/appearance_check.py",
    )
    parser.add_argument("--binary", default=str(ROOT / "target" / "bitty"),
                        help="Bitty executable (default: target/bitty)")
    parser.add_argument("--kitty-conf", default="~/.config/kitty/kitty.conf",
                        help="Kitty configuration (default: ~/.config/kitty/kitty.conf)")
    parser.add_argument("--hold-ms", type=int, default=6000, help="demo lifetime (default: 6000)")
    parser.add_argument("--step-ms", type=int, default=1200, help="zoom step delay (default: 1200)")
    parser.add_argument("--json", action="store_true", help="print one JSON result object")
    parser.add_argument("--plain", action="store_true", help="ASCII output without glyphs")
    parser.add_argument("--keep", action="store_true", help="keep the log directory")
    args = parser.parse_args(argv)

    binary = Path(args.binary)
    if not binary.is_file():
        print(f"[usage] missing Bitty executable: {binary}", file=sys.stderr)
        return EXIT_USAGE
    conf = Path(args.kitty_conf).expanduser()
    if not conf.is_file():
        print(f"[usage] missing Kitty configuration: {conf}", file=sys.stderr)
        return EXIT_USAGE
    settings = load_kitty(conf)
    try:
        expected = expected_appearance(settings)
    except (KeyError, ValueError) as exc:
        print(f"[usage] Kitty configuration is incomplete: {exc}", file=sys.stderr)
        return EXIT_USAGE

    ok, message = check_private_display()
    if not ok:
        print(message, file=sys.stderr)
        return EXIT_REFUSED
    if not args.plain and not args.json:
        print(f"🔒 {message}", file=sys.stderr)

    env = dict(os.environ)
    env["BITTY_APPEARANCE_DEMO_MS"] = str(args.hold_ms)
    env["BITTY_APPEARANCE_STEP_MS"] = str(args.step_ms)
    tmp = Path(tempfile.mkdtemp(prefix="bitty-appearance-"))
    bitty = None
    dpy = display.Display()
    result = {"ok": False, "kitty_conf": str(conf), "expected": expected, "steps": {},
              "error": None}
    try:
        bitty = subprocess.Popen(
            [str(binary)], env=env, stdout=subprocess.PIPE,
            stderr=open(tmp / "bitty.log", "w", encoding="utf-8"),
        )
        lines = Lines(bitty.stdout)

        start = next_event(lines, time.monotonic() + 8.0, "appearance")
        if start is None:
            return fail(f"Bitty exited before reporting its appearance ({bitty.poll()})",
                        args.plain)
        result["steps"]["appearance"] = start
        for key in ("width", "height", "cell_w", "cell_h", "ascent", "cols", "rows",
                    "font_size", "opacity_percent", "alpha"):
            if not isinstance(start.get(key), int) or start[key] <= 0:
                return fail(f"appearance metric {key}={start.get(key)!r}, want a positive integer",
                            args.plain)

        for key in ("font_family", "font_size", "opacity_percent", "alpha",
                    "cursor_shape", "cursor_blink"):
            if start.get(key) != expected[key]:
                return fail(f"{key}={start.get(key)!r}, Kitty has {expected[key]!r}", args.plain)
        for key in ("background", "foreground", "cursor", "cursor_text", "ansi"):
            if not same(start.get(key), expected[key]):
                return fail(f"{key}={start.get(key)!r}, Kitty has {expected[key]!r}",
                            args.plain)

        family = expected["font_family"]
        size = expected["font_size"]
        try:
            matched = subprocess.run(
                ["fc-match", "-f", "%{family}", f"{family}:size={size}"],
                check=True, capture_output=True, text=True,
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError) as exc:
            return fail(f"fontconfig could not resolve {family!r}: {exc}", args.plain)
        if matched != family:
            return fail(f"fontconfig resolves {family!r}:size={size} to {matched!r}",
                        args.plain)
        result["steps"]["font_match"] = matched

        deadline = time.monotonic() + 5.0
        window = None
        while time.monotonic() < deadline:
            dpy.sync()
            window = find_bitty(dpy.screen().root)
            if window is not None:
                break
            if bitty.poll() is not None:
                return fail(f"Bitty exited before opening a window ({bitty.returncode})",
                            args.plain)
            time.sleep(0.02)
        if window is None:
            return fail("Bitty window never appeared", args.plain)
        geo = window.get_geometry()
        if geo.depth != 32:
            return fail(f"window depth {geo.depth}, want 32-bit ARGB", args.plain)
        if (geo.width, geo.height) != (start["width"], start["height"]):
            return fail(f"window geometry {(geo.width, geo.height)}, "
                        f"demo reported {(start['width'], start['height'])}", args.plain)

        frame1 = next_event(lines, time.monotonic() + 5.0, "frame")
        if frame1 is None or frame1.get("frame") != 1:
            return fail("first appearance frame was not reported", args.plain)

        width, height = geo.width, geo.height
        cw, ch = start["cell_w"], start["cell_h"]
        if width < cw * 16 or height < ch * 3:
            return fail(f"window {width}x{height} too small for the appearance grid", args.plain)
        image = window.get_image(0, 0, width, height, X.ZPixmap, 0xFFFFFFFF)
        order = detect_order(image.data, width, height, expected_background(expected))
        if order is None:
            return fail("bottom-right pixel is not the premultiplied translucent Kitty background",
                        args.plain)
        a = Frame(image.data, width, height, order)

        got = a.pixel(20 * cw + cw // 2, 5 * ch + ch // 2)
        if got != expected_background(expected):
            return fail(f"empty cell pixel {got}, want {expected_background(expected)}",
                        args.plain)

        swatch = {}
        for idx, colour in enumerate(expected["ansi"]):
            cell = a.cell(idx * 2, 0, cw, ch)
            opaque = [p for p in cell if p is not None and p[3] == 255]
            hits = sum(1 for p in opaque if p[:3] == colour)
            if hits * 2 < len(cell):
                return fail(f"ANSI swatch {idx} painted {hits} {colour} pixels of {len(cell)}",
                            args.plain)
            swatch[idx] = colour
        result["steps"]["swatches"] = swatch

        text_pixels = 0
        for col in range(12):
            for p in a.cell(col, 1, cw, ch):
                if p is not None and p[3] >= 250 and sum(p[:3]) > 450:
                    text_pixels += 1
        if text_pixels < 100:
            return fail(f"default foreground text painted {text_pixels} theme pixels, want >= 100",
                        args.plain)
        result["steps"]["text_pixels"] = text_pixels

        cursor = a.cell(0, 2, cw, ch)
        white = sum(1 for p in cursor if p is not None and p[3] == 255 and min(p[:3]) >= 240)
        dark = sum(1 for p in cursor if p is not None and p[3] == 255 and max(p[:3]) <= 60)
        if white * 2 < len(cursor):
            return fail(f"cursor cell painted {white} opaque white pixels of {len(cursor)}",
                        args.plain)
        if dark < 5:
            return fail(f"cursor text painted {dark} black pixels, want >= 5", args.plain)
        result["steps"]["cursor"] = {"white": white, "black": dark}

        zoom = next_event(lines, time.monotonic() + max(3.0, (args.hold_ms / 1000.0) + 2.0),
                          "zoom")
        if zoom is None:
            return fail("zoom step was not reported", args.plain)
        result["steps"]["zoom"] = zoom
        if zoom.get("font_size") != expected["font_size"] + 1:
            return fail(f"zoom font_size {zoom.get('font_size')!r}, "
                        f"want {expected['font_size'] + 1}", args.plain)
        if (zoom.get("cell_w"), zoom.get("cell_h"), zoom.get("ascent")) == (cw, ch, start["ascent"]):
            return fail("zoom step did not change the cell metrics", args.plain)
        if zoom.get("cell_w", 0) < cw or zoom.get("cell_h", 0) < ch:
            return fail(f"zoom cell metrics {(zoom.get('cell_w'), zoom.get('cell_h'))} "
                        f"shrank from {(cw, ch)}", args.plain)
        want_cols = max(24, width // zoom["cell_w"])
        want_rows = max(8, height // zoom["cell_h"])
        if (zoom.get("cols"), zoom.get("rows")) != (want_cols, want_rows):
            return fail(f"zoom grid {(zoom.get('cols'), zoom.get('rows'))}, "
                        f"want {(want_cols, want_rows)}", args.plain)

        frame2 = next_event(lines, time.monotonic() + 5.0, "frame")
        if frame2 is None or frame2.get("frame") != 2:
            return fail("zoomed frame was not reported", args.plain)

        time.sleep(0.08)
        image = window.get_image(0, 0, width, height, X.ZPixmap, 0xFFFFFFFF)
        b = Frame(image.data, width, height, order)
        if b.pixel(width - 2, height - 2) != expected_background(expected):
            return fail("zoomed repaint lost the translucent Kitty background", args.plain)
        zoom_cw, zoom_ch = zoom["cell_w"], zoom["cell_h"]
        cursor = b.cell(0, 2, zoom_cw, zoom_ch)
        white = sum(1 for p in cursor if p is not None and p[3] == 255 and min(p[:3]) >= 240)
        if white * 2 < len(cursor):
            return fail(f"zoomed cursor painted {white} white pixels of {len(cursor)}",
                        args.plain)
        for idx, colour in enumerate(expected["ansi"]):
            cell = b.cell(idx * 2, 0, zoom_cw, zoom_ch)
            hits = sum(1 for p in cell if p is not None and p[3] == 255 and p[:3] == colour)
            if hits * 2 < len(cell):
                return fail(f"zoomed ANSI swatch {idx} painted {hits} {colour} pixels",
                            args.plain)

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
            print("[ok] Kitty font, opacity, palette, cursor and zoom matched in pixels")
        else:
            print("✅ Kitty font, opacity, palette, cursor and zoom matched in pixels")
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
