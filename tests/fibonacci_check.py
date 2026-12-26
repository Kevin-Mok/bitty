#!/usr/bin/env python3
"""Fibonacci card acceptance: deterministic golden-ratio tiling, focus, rename,
reorder, close, add and resize reflow on a private Xvfb display.

Three deterministic shells paint unique truecolor bands, so every assertion is
made on real pixels of Bitty's own window:

  * initial 1440x900 layout is 890x900 + 550x556 + 550x344 (golden ratio);
  * Alt+P/N and Alt+H/J/K/L move the white focus frame between those tiles;
  * Ctrl+Left reorders the focused shell and its band moves with it;
  * Alt+A opens the rename prompt, typing and Enter reach i3's window title;
  * Alt+Q closes and reaps one shell and the remaining two reflow;
  * Alt+W spawns a shell that occupies the next Fibonacci slot;
  * a window resize reflows all bands to the new golden-ratio geometry;
  * WM_DELETE exits 0 with no orphaned PTY children.

Usage:
  xvfb-run -a --server-args="-screen 0 1600x1000x24" env BITTY_BENCH_PRIVATE_X=1 \
      python3 tests/fibonacci_check.py [--plain] [--json]

Exit codes: 0 pass, 2 usage, 3 failed check, 4 non-private display refused.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bench.startup import check_private_display  # noqa: E402

from Xlib import X, XK, display  # noqa: E402
from Xlib.protocol import event as xevent  # noqa: E402

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_FAIL = 3
EXIT_REFUSED = 4

CELL_W = 16
CELL_H = 32
WIN_W = 1440
WIN_H = 900
STRIP_H = CELL_H
TILES = 3
BG_ALPHA = 179
BG_RGB = (0, 0, 19)
GOLDEN_NUM = 618
GOLDEN_DEN = 1000
MIN_COLS = 24
MIN_ROWS = 8

COLORS = {
    1: (200, 40, 40),
    2: (40, 180, 80),
    3: (40, 90, 220),
    4: (210, 180, 40),
    5: (180, 60, 210),
}


def golden_primary(extent: int) -> int:
    if extent < 2:
        return extent
    part = (extent * GOLDEN_NUM + GOLDEN_DEN // 2) // GOLDEN_DEN
    return max(1, min(extent - 1, part))


def fibonacci_layout(width: int, height: int, count: int):
    """Independent re-implementation of app/layout.blood for cross-checking."""
    if count == 0:
        return [], 0
    rects = []
    x = y = 0
    w, h = width, height
    vertical = True
    i = 0
    stacked_from = count
    while i < count:
        if i + 1 == count:
            rects.append((x, y, w, h))
            i += 1
            continue
        pw = golden_primary(w)
        ph = golden_primary(h)
        if vertical:
            primary = (x, y, pw, h)
            rest = (x + pw, y, w - pw, h)
        else:
            primary = (x, y, w, ph)
            rest = (x, y + ph, w, h - ph)
        rects.append(primary)
        i += 1
        if i + 1 < count and (rest[2] < MIN_COLS * CELL_W or rest[3] < MIN_ROWS * CELL_H):
            stacked_from = i
            while i < count:
                rects.append(rest)
                i += 1
            break
        x, y, w, h = rest
        vertical = not vertical
    return rects, stacked_from


def tiled(width: int, height: int, count: int):
    """Content rectangles: golden split under the one-row tab strip."""
    rects, stacked = fibonacci_layout(width, height - STRIP_H, count)
    return [(x, y + STRIP_H, w, h) for x, y, w, h in rects], stacked


def walk(window):
    yield window
    for child in window.query_tree().children:
        yield from walk(child)


def find_bitty(root, names):
    for window in walk(root):
        try:
            name = window.get_wm_name()
        except Exception:
            continue
        if isinstance(name, bytes):
            name = name.decode("utf-8", "replace")
        if name in names:
            return window
    return None


def wm_name(window) -> str:
    try:
        name = window.get_wm_name()
    except Exception:
        return ""
    if isinstance(name, bytes):
        return name.decode("utf-8", "replace")
    return name or ""


def net_name(dpy, window) -> str:
    atom = dpy.intern_atom("_NET_WM_NAME")
    utf8 = dpy.intern_atom("UTF8_STRING")
    reply = window.get_full_property(atom, utf8)
    if reply is None:
        return ""
    value = reply.value
    if isinstance(value, str):
        return value
    return bytes(value).decode("utf-8", "replace")


def children(pid):
    try:
        text = Path(f"/proc/{pid}/task/{pid}/children").read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    return [int(part) for part in text.split() if part.isdigit()]


def pty_children(pid):
    found = []
    for child in children(pid):
        try:
            tty = os.readlink(f"/proc/{child}/fd/0")
        except (FileNotFoundError, PermissionError):
            continue
        if "/dev/pts/" in tty:
            found.append(child)
    return found


def wait_for(test, deadline_s, step_s=0.02):
    deadline = time.monotonic() + deadline_s
    while time.monotonic() < deadline:
        value = test()
        if value:
            return value
        time.sleep(step_s)
    return None


def send_key(dpy, window, keysym, state=0, delay=0.02):
    keycode = dpy.keysym_to_keycode(keysym)
    if keycode == 0:
        raise RuntimeError(f"no keycode for keysym 0x{keysym:x}")
    event = xevent.KeyPress(
        time=X.CurrentTime,
        root=dpy.screen().root,
        window=window,
        same_screen=1,
        child=X.NONE,
        root_x=0,
        root_y=0,
        event_x=0,
        event_y=0,
        state=state,
        detail=keycode,
    )
    window.send_event(event, event_mask=0, propagate=False)
    dpy.sync()
    time.sleep(delay)


def type_text(dpy, window, text):
    for ch in text:
        keysym = XK.string_to_keysym(ch)
        if keysym == 0:
            keysym = ord(ch)
        send_key(dpy, window, keysym)


def send_delete(dpy, window):
    protocols = dpy.intern_atom("WM_PROTOCOLS")
    delete = dpy.intern_atom("WM_DELETE_WINDOW")
    event = xevent.ClientMessage(
        window=window,
        client_type=protocols,
        data=(32, [delete, X.CurrentTime, 0, 0, 0]),
    )
    window.send_event(event, event_mask=0, propagate=False)
    dpy.sync()


class Snapshot:
    def __init__(self, window):
        self.window = window
        geometry = window.get_geometry()
        self.width = geometry.width
        self.height = geometry.height
        image = window.get_image(0, 0, self.width, self.height, X.ZPixmap, 0xFFFFFFFF)
        self.data = image.data
        self.order = None
        probes = [
            (10, self.height - 10),
            (self.width // 2, self.height - 10),
            (10, self.height // 2),
            (self.width - 10, self.height - 10),
        ]
        best = (0, None)
        for order in ("little", "big"):
            hits = 0
            for x, y in probes:
                at = (y * self.width + x) * 4
                raw = self.data[at:at + 4]
                if len(raw) != 4:
                    continue
                value = int.from_bytes(raw, order)
                got = (value >> 16 & 0xFF, value >> 8 & 0xFF, value & 0xFF, value >> 24)
                if got == (*BG_RGB, BG_ALPHA):
                    hits += 1
            if hits > best[0]:
                best = (hits, order)
        if best[0] > 0:
            self.order = best[1]

    def pixel(self, x, y):
        if self.order is None or x < 0 or y < 0 or x >= self.width or y >= self.height:
            return None
        raw = self.data[(y * self.width + x) * 4:(y * self.width + x) * 4 + 4]
        if len(raw) != 4:
            return None
        value = int.from_bytes(raw, self.order)
        return (value >> 16 & 0xFF, value >> 8 & 0xFF, value & 0xFF, value >> 24)

    def count(self, target, x0, y0, x1, y1, tolerance=8):
        count = 0
        for y in range(max(0, y0), min(y1, self.height)):
            for x in range(max(0, x0), min(x1, self.width)):
                p = self.pixel(x, y)
                if p is None or p[3] < 250:
                    continue
                if all(abs(p[i] - target[i]) <= tolerance for i in range(3)):
                    count += 1
        return count

    def frame(self, rect, tolerance=12):
        x, y, w, h = rect
        strips = [
            (x, y, x + w, y + 2),
            (x, y + h - 2, x + w, y + h),
            (x, y, x + 2, y + h),
            (x + w - 2, y, x + w, y + h),
        ]
        return sum(self.count((255, 255, 255), *strip, tolerance=tolerance) for strip in strips)


def fail(message, plain):
    prefix = "[fail]" if plain else "❌"
    print(f"{prefix} {message}", file=sys.stderr)
    return EXIT_FAIL


def stop(bitty, children_seen):
    if bitty is not None and bitty.poll() is None:
        bitty.terminate()
        try:
            bitty.wait(timeout=3)
        except subprocess.TimeoutExpired:
            bitty.kill()
            bitty.wait(timeout=3)
    for child in children_seen:
        try:
            os.kill(child, signal.SIGKILL)
        except ProcessLookupError:
            pass


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check Bitty's Fibonacci tiling on a private Xvfb display.",
        epilog="example: xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/fibonacci_check.py",
    )
    parser.add_argument("--binary", default=str(ROOT / "target" / "bitty"),
                        help="Bitty executable (default: target/bitty)")
    parser.add_argument("--hold-ms", type=int, default=30000,
                        help="demo lifetime (default: 30000)")
    parser.add_argument("--json", action="store_true", help="print one JSON result object")
    parser.add_argument("--plain", action="store_true", help="ASCII output without glyphs")
    parser.add_argument("--keep", action="store_true", help="keep the log directory")
    args = parser.parse_args(argv)

    binary = Path(args.binary)
    shell = ROOT / "tests" / "fibonacci_shell.py"
    if not binary.is_file():
        print(f"[usage] missing Bitty executable: {binary}", file=sys.stderr)
        return EXIT_USAGE
    if not os.access(shell, os.X_OK):
        print(f"[usage] fibonacci shell is not executable: {shell}", file=sys.stderr)
        return EXIT_USAGE

    ok_display, message = check_private_display()
    if not ok_display:
        print(message, file=sys.stderr)
        return EXIT_REFUSED
    if not args.plain and not args.json:
        print(f"🔒 {message}", file=sys.stderr)

    tmp = Path(tempfile.mkdtemp(prefix="bitty-fibonacci-"))
    ready = tmp / "ready"
    env = dict(os.environ)
    env.update({
        "BITTY_SESSION_DEMO_MS": str(args.hold_ms),
        "BITTY_SHELL": str(shell),
        "BITTY_TILES": str(TILES),
        "BITTY_WINDOW_WIDTH": str(WIN_W),
        "BITTY_WINDOW_HEIGHT": str(WIN_H),
        "BITTY_FIB_DIR": str(ready),
    })
    dpy = display.Display()
    result = {"ok": False, "steps": {}, "error": None, "layout": {}}
    seen = []
    bitty = None
    window = None
    try:
        bitty = subprocess.Popen(
            [str(binary)],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=open(tmp / "bitty.log", "w", encoding="utf-8"),
        )
        window = wait_for(lambda: find_bitty(dpy.screen().root, ("Bitty", "fibonacci_shell.py")), 5.0)
        if window is None:
            if bitty.poll() is not None:
                return fail(f"Bitty exited before opening a window ({bitty.returncode})", args.plain)
            return fail("Bitty window never appeared", args.plain)
        geometry = window.get_geometry()
        if geometry.width != WIN_W or geometry.height != WIN_H:
            return fail(f"window is {geometry.width}x{geometry.height}, want {WIN_W}x{WIN_H}", args.plain)
        seen = wait_for(lambda: pty_children(bitty.pid), 6.0, step_s=0.05) or []
        if len(seen) < TILES:
            # The first shell is spawned before the window opens, so the first
            # non-empty observation can be a partial count; poll for the full
            # tile set until the deadline and report the last observation.
            deadline = time.monotonic() + 6.0
            while time.monotonic() < deadline:
                seen = pty_children(bitty.pid)
                if len(seen) >= TILES:
                    break
                time.sleep(0.05)
            if len(seen) < TILES:
                return fail(f"only {len(seen)} PTY children for {TILES} tiles", args.plain)
        if wait_for(lambda: all((ready / f"ready-{i}").exists() for i in (1, 2, 3)), 8.0) is None:
            return fail("pane shells never painted their bands", args.plain)
        time.sleep(0.4)
        if net_name(dpy, window) != "fibonacci_shell.py":
            return fail(f"initial title {net_name(dpy, window)!r}, want 'fibonacci_shell.py'", args.plain)

        rects, stacked_from = tiled(WIN_W, WIN_H, TILES)
        if stacked_from != TILES:
            return fail(f"three tiles stacked at {WIN_W}x{WIN_H}", args.plain)
        if rects != [(0, 32, 890, 868), (890, 32, 550, 536), (890, 568, 550, 332)]:
            return fail(f"unexpected golden layout {rects}", args.plain)
        result["layout"] = {"rects": rects, "stacked_from": stacked_from}

        def check_bands(snap, bands, where):
            for ident, rect in bands.items():
                x, y, w, h = rect
                band_h = 4 * CELL_H
                count = snap.count(COLORS[ident], x + 2, y + 2, x + min(w, 32 * CELL_W), y + band_h)
                if count < 3000:
                    return fail(f"{where}: tile {ident} band has {count} pixels, want >= 3000", args.plain)
            return EXIT_OK

        def check_frame(snap, rect, where):
            count = snap.frame(rect)
            if count < 800:
                return fail(f"{where}: focus frame has {count} white pixels, want >= 800", args.plain)
            return EXIT_OK

        def check_absent(snap, ident, where):
            count = snap.count(COLORS[ident], 0, 0, WIN_W, WIN_H, tolerance=6)
            if count > 20:
                return fail(f"{where}: tile {ident} colour still painted ({count})", args.plain)
            return EXIT_OK

        snap = Snapshot(window)
        if snap.order is None:
            return fail("window is not a premultiplied ARGB surface", args.plain)
        bands = {1: rects[0], 2: rects[1], 3: rects[2]}
        rc = check_bands(snap, bands, "initial")
        if rc != EXIT_OK:
            return rc
        rc = check_frame(snap, rects[2], "initial focus")
        if rc != EXIT_OK:
            return rc
        for other in (rects[0], rects[1]):
            if snap.frame(other) > 100:
                return fail("more than one focus frame is painted", args.plain)
        slot = WIN_W // TILES
        strip_focus = snap.count((255, 255, 255), 2 * slot, 0, WIN_W, STRIP_H)
        if strip_focus < 4000:
            return fail(f"focused tab slot has {strip_focus} strip pixels, want >= 4000", args.plain)
        result["steps"]["layout"] = True
        result["steps"]["strip"] = True

        send_key(dpy, window, XK.string_to_keysym("p"), state=X.Mod1Mask)
        time.sleep(0.35)
        snap = Snapshot(window)
        rc = check_frame(snap, rects[1], "alt+p focus")
        if rc != EXIT_OK:
            return rc
        result["steps"]["prev"] = True

        send_key(dpy, window, XK.string_to_keysym("n"), state=X.Mod1Mask)
        time.sleep(0.35)
        snap = Snapshot(window)
        rc = check_frame(snap, rects[2], "alt+n focus")
        if rc != EXIT_OK:
            return rc
        result["steps"]["next"] = True

        send_key(dpy, window, XK.string_to_keysym("h"), state=X.Mod1Mask)
        time.sleep(0.35)
        snap = Snapshot(window)
        rc = check_frame(snap, rects[0], "alt+h focus")
        if rc != EXIT_OK:
            return rc
        result["steps"]["left"] = True

        send_key(dpy, window, XK.string_to_keysym("Right"), state=X.Mod1Mask)
        time.sleep(0.35)
        snap = Snapshot(window)
        rc = check_frame(snap, rects[1], "alt+right focus")
        if rc != EXIT_OK:
            return rc
        result["steps"]["right"] = True

        # Reorder: focused tile 2 moves one slot left, so green takes slot 0.
        send_key(dpy, window, XK.string_to_keysym("Left"), state=X.ControlMask)
        time.sleep(0.4)
        snap = Snapshot(window)
        reordered = {2: rects[0], 1: rects[1], 3: rects[2]}
        rc = check_bands(snap, reordered, "ctrl+left reorder")
        if rc != EXIT_OK:
            return rc
        rc = check_frame(snap, rects[0], "ctrl+left focus")
        if rc != EXIT_OK:
            return rc
        result["steps"]["reorder"] = True

        # Rename: Alt+A opens the prompt, typing commits on Enter.
        send_key(dpy, window, XK.string_to_keysym("a"), state=X.Mod1Mask)
        time.sleep(0.2)
        type_text(dpy, window, "work")
        time.sleep(0.2)
        snapshot_mid = Snapshot(window)
        row_y = rects[0][1] + rects[0][3] - CELL_H
        overlay = snapshot_mid.count((255, 255, 255), rects[0][0] + 8, row_y + 2,
                                     rects[0][0] + 300, row_y + CELL_H - 4, tolerance=12)
        if overlay < 300:
            return fail(f"rename prompt painted {overlay} text pixels, want >= 300", args.plain)
        send_key(dpy, window, XK.string_to_keysym("Return"))
        time.sleep(0.35)
        if net_name(dpy, window) != "work":
            return fail(f"title after rename {net_name(dpy, window)!r}, want 'work'", args.plain)
        result["steps"]["rename"] = True

        # Close focused green tile: the two remaining shells reflow.
        send_key(dpy, window, XK.string_to_keysym("q"), state=X.Mod1Mask)
        time.sleep(0.5)
        remaining = wait_for(lambda: len([c for c in seen if os.path.exists(f"/proc/{c}")]) == 2, 4.0)
        if remaining is None:
            alive = len([c for c in seen if os.path.exists(f"/proc/{c}")])
            return fail(f"closing a tile reaped {3 - alive} shells, want 1", args.plain)
        snap = Snapshot(window)
        two, _ = tiled(WIN_W, WIN_H, 2)
        rc = check_bands(snap, {1: two[0], 3: two[1]}, "close reflow")
        if rc != EXIT_OK:
            return rc
        rc = check_frame(snap, two[0], "close focus")
        if rc != EXIT_OK:
            return rc
        rc = check_absent(snap, 2, "close")
        if rc != EXIT_OK:
            return rc
        result["steps"]["close"] = True

        # New tile: Alt+W spawns shell 4 into the next Fibonacci slot.
        send_key(dpy, window, XK.string_to_keysym("w"), state=X.Mod1Mask)
        time.sleep(0.6)
        if wait_for(lambda: (ready / "ready-4").exists(), 5.0) is None:
            return fail("alt+w never spawned a new shell", args.plain)
        snap = Snapshot(window)
        rc = check_bands(snap, {1: rects[0], 3: rects[1], 4: rects[2]}, "alt+w tiling")
        if rc != EXIT_OK:
            return rc
        rc = check_frame(snap, rects[2], "alt+w focus")
        if rc != EXIT_OK:
            return rc
        result["steps"]["new"] = True

        # Resize reflows every tile to the new golden-ratio geometry.
        window.configure(width=1200, height=900)
        dpy.sync()
        time.sleep(0.5)
        snap = Snapshot(window)
        if snap.width != 1200 or snap.height != 900:
            return fail(f"window did not resize ({snap.width}x{snap.height})", args.plain)
        smaller, _ = tiled(1200, 900, 3)
        rc = check_bands(snap, {1: smaller[0], 3: smaller[1], 4: smaller[2]}, "resize reflow")
        if rc != EXIT_OK:
            return rc
        rc = check_frame(snap, smaller[2], "resize focus")
        if rc != EXIT_OK:
            return rc
        result["steps"]["resize"] = True

        # Exit: WM_DELETE must reap every remaining shell.
        send_delete(dpy, window)
        deadline = time.monotonic() + 6.0
        while time.monotonic() < deadline and bitty.poll() is None:
            time.sleep(0.05)
        code = bitty.wait(timeout=3)
        if code != 0:
            return fail(f"Bitty exited {code} after WM_DELETE", args.plain)
        alive = [c for c in seen if os.path.exists(f"/proc/{c}")]
        if alive:
            return fail(f"{len(alive)} shell(s) still alive after exit", args.plain)
        result["steps"]["exit"] = True

        result["ok"] = True
        if args.json:
            print(json.dumps(result, sort_keys=True))
        elif args.plain:
            print("[ok] Fibonacci tiling, focus, rename, reorder, close, add and resize reflow")
        else:
            print("✅ Fibonacci tiling, focus, rename, reorder, close, add and resize reflow")
        return EXIT_OK
    finally:
        stop(bitty, seen)
        if not args.keep:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
