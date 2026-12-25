#!/usr/bin/env python3
"""History card acceptance: scrollback, selection, primary clipboard, copy,
paste and the rendered selection on a private Xvfb display.

The deterministic shell (`tests/history_shell.py`) prints 100 lines of known
history. The harness then drives Bitty only through X11 events:

  * Shift+PageUp walks the viewport into scrollback until the oldest row's red
    `HISTORY-TOP` background is visible at the top; Ctrl+Shift+End returns to
    the live bottom and the red marker disappears;
  * a mouse drag over the visible `HISTORY-BOTTOM` row selects it, paints the
    white selection background and owns the PRIMARY selection;
  * Ctrl+Shift+C copies the selection to PRIMARY and CLIPBOARD, both readable
    by an independent X11 client;
  * middle click pastes PRIMARY and Ctrl+Shift+V pastes a foreign CLIPBOARD
    owner's text into the shell as bracketed-paste bytes.

Usage:
  xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/history_check.py [--plain] [--json]

Exit codes: 0 pass, 2 usage, 3 failed check, 4 non-private display refused.
"""

from __future__ import annotations

import argparse
import json
import os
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

BG_ALPHA = 179
BG_RGB = (0, 0, 19)
CELL_W = 16
CELL_H = 32
ROWS = 18
COLS = 60
TOP_MARKER_RGB = (166, 61, 148)  # pywal ANSI colour 1, `\x1b[41m`
SELECTION_RGB = (255, 255, 255)  # Kitty `selection_background #ffffff`
SELECTED_TEXT = b"HISTORY-BOTTOM"
FOREIGN_CLIP = b"bitty-clipboard-paste"
MIDDLE_ROW = 16
MIDDLE_COL = 0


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


def pty_child(pid, comm=None):
    for child in children(pid):
        stat = proc_stat(child)
        if stat is None or stat[1] != pid:
            continue
        name, _ = stat
        try:
            tty = os.readlink(f"/proc/{child}/fd/0")
            raw_argv0 = Path(f"/proc/{child}/cmdline").read_bytes().split(b"\0")[0]
            argv0 = Path(raw_argv0.decode("utf-8", "replace")).name
        except (FileNotFoundError, PermissionError, IndexError):
            continue
        if "/dev/pts/" not in tty:
            continue
        if comm is None or comm in name or comm in argv0:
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


def send_key(dpy, window, keysym, state=0, delay=0.01):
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


def send_button(dpy, window, detail, x, y, state=0):
    event = xevent.ButtonPress(
        time=X.CurrentTime,
        root=dpy.screen().root,
        window=window,
        same_screen=1,
        child=X.NONE,
        root_x=0,
        root_y=0,
        event_x=x,
        event_y=y,
        state=state,
        detail=detail,
    )
    window.send_event(event, event_mask=0, propagate=False)
    dpy.sync()


def send_release(dpy, window, detail, x, y, state=0):
    event = xevent.ButtonRelease(
        time=X.CurrentTime,
        root=dpy.screen().root,
        window=window,
        same_screen=1,
        child=X.NONE,
        root_x=0,
        root_y=0,
        event_x=x,
        event_y=y,
        state=state,
        detail=detail,
    )
    window.send_event(event, event_mask=0, propagate=False)
    dpy.sync()


def send_motion(dpy, window, x, y, state=0):
    event = xevent.MotionNotify(
        time=X.CurrentTime,
        root=dpy.screen().root,
        window=window,
        same_screen=1,
        child=X.NONE,
        root_x=0,
        root_y=0,
        event_x=x,
        event_y=y,
        state=state,
        detail=0,
    )
    window.send_event(event, event_mask=0, propagate=False)
    dpy.sync()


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


def parse_pixels(data):
    if len(data) < 8:
        return None
    for order in ("little", "big"):
        value = int.from_bytes(data[-4:], order)
        got = (value >> 16 & 0xFF, value >> 8 & 0xFF, value & 0xFF, value >> 24)
        if got == (*BG_RGB, BG_ALPHA):
            def pixel(at, order=order):
                raw = data[at:at + 4]
                if len(raw) != 4:
                    return None
                value = int.from_bytes(raw, order)
                return (value >> 16 & 0xFF, value >> 8 & 0xFF,
                        value & 0xFF, value >> 24)
            return pixel
    return None


def count_color(window, target, tolerance=12, y0=0, y1=None, x0=0, x1=None):
    """Count near-`target` opaque pixels in the requested band."""
    geo = window.get_geometry()
    if y1 is None:
        y1 = geo.height
    if x1 is None:
        x1 = geo.width
    image = window.get_image(0, 0, geo.width, geo.height, X.ZPixmap, 0xFFFFFFFF)
    pixel = parse_pixels(image.data)
    if pixel is None:
        return None
    count = 0
    for y in range(y0, min(y1, geo.height)):
        row_at = y * geo.width * 4
        for x in range(x0, min(x1, geo.width)):
            p = pixel(row_at + x * 4)
            if p is None or p[3] < 200:
                continue
            if all(abs(p[i] - target[i]) <= tolerance for i in range(3)):
                count += 1
    return count


def count_handle(window, y0, y1, band_w=16):
    """Count translucent scrollbar-handle pixels in the right-edge band."""
    geo = window.get_geometry()
    image = window.get_image(0, 0, geo.width, geo.height, X.ZPixmap, 0xFFFFFFFF)
    pixel = parse_pixels(image.data)
    if pixel is None:
        return None
    count = 0
    for y in range(max(0, y0), min(y1, geo.height)):
        row_at = y * geo.width * 4
        for x in range(max(0, geo.width - band_w), geo.width):
            p = pixel(row_at + x * 4)
            if p is None:
                continue
            if 170 <= p[3] <= 190 and p[0] > 100:
                count += 1
    return count


def request_selection(dpy, selection, target, timeout=3.0):
    root = dpy.screen().root
    requestor = root.create_window(0, 0, 1, 1, 0, dpy.screen().root_depth,
                                   X.InputOutput, X.CopyFromParent)
    prop = dpy.intern_atom("BITTY_SELECTION_CHECK")
    requestor.convert_selection(selection, target, prop, X.CurrentTime)
    dpy.sync()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        while dpy.pending_events():
            ev = dpy.next_event()
            if ev.type != X.SelectionNotify:
                continue
            if ev.property == X.NONE:
                return None
            reply = requestor.get_full_property(prop, X.AnyPropertyType)
            if reply is None:
                return None
            value = reply.value
            if isinstance(value, str):
                value = value.encode("utf-8")
            else:
                value = bytes(value)
            requestor.delete_property(prop)
            return value
        time.sleep(0.01)
    return None


def input_bytes(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return b""


def stop_case(bitty, seen):
    if bitty is not None and bitty.poll() is None:
        bitty.terminate()
        try:
            bitty.wait(timeout=3)
        except subprocess.TimeoutExpired:
            bitty.kill()
            bitty.wait(timeout=3)
    for child in seen:
        stat = proc_stat(child)
        if stat is not None and bitty is not None and stat[1] == bitty.pid:
            try:
                os.kill(child, signal.SIGKILL)
            except ProcessLookupError:
                pass


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check Bitty's scrollback, selection and clipboard on a private Xvfb display.",
        epilog="example: xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/history_check.py",
    )
    parser.add_argument("--binary", default=str(ROOT / "target" / "bitty"),
                        help="Bitty executable (default: target/bitty)")
    parser.add_argument("--hold-ms", type=int, default=25000, help="demo lifetime (default: 25000)")
    parser.add_argument("--json", action="store_true", help="print one JSON result object")
    parser.add_argument("--plain", action="store_true", help="ASCII output without glyphs")
    parser.add_argument("--keep", action="store_true", help="keep the log directory")
    args = parser.parse_args(argv)

    binary = Path(args.binary)
    shell_script = ROOT / "tests" / "history_shell.py"
    if not binary.is_file():
        print(f"[usage] missing Bitty executable: {binary}", file=sys.stderr)
        return EXIT_USAGE
    if not os.access(shell_script, os.X_OK):
        print(f"[usage] history shell is not executable: {shell_script}", file=sys.stderr)
        return EXIT_USAGE

    ok_display, message = check_private_display()
    if not ok_display:
        print(message, file=sys.stderr)
        return EXIT_REFUSED
    if not args.plain and not args.json:
        print(f"🔒 {message}", file=sys.stderr)

    tmp = Path(tempfile.mkdtemp(prefix="bitty-history-"))
    input_path = tmp / "input.log"
    ready_path = tmp / "ready"
    env = dict(os.environ)
    env.update({
        "BITTY_SESSION_DEMO_MS": str(args.hold_ms),
        "BITTY_SHELL": str(shell_script),
        "BITTY_HISTORY_INPUT": str(input_path),
        "BITTY_HISTORY_READY": str(ready_path),
        "BITTY_HISTORY_TIMEOUT": "20",
    })
    dpy = display.Display()
    result = {"ok": False, "steps": {}, "error": None}
    seen = []
    bitty = None
    xclip = None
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
        child = wait_for(lambda: pty_child(bitty.pid), 5.0)
        if child is None:
            return fail("history shell child on a PTY never appeared", args.plain)
        seen.append(child)
        if wait_for(lambda: ready_path.exists() or None, 8.0) is None:
            return fail("history shell never finished printing its 100 lines", args.plain)
        time.sleep(0.35)
        # The window's pixels must be the premultiplied ARGB surface, not a blank window.
        if count_color(window, BG_RGB, tolerance=2) is None:
            return fail("window is not a premultiplied ARGB surface", args.plain)

        # 1. Scrollback: the oldest red marker must be offscreen, then visible.
        top_band = dict(y0=0, y1=2 * CELL_H, x0=0, x1=(len("HISTORY-TOP") + 2) * CELL_W)
        before = count_color(window, TOP_MARKER_RGB, y0=top_band["y0"], y1=top_band["y1"],
                             x0=top_band["x0"], x1=top_band["x1"])
        if before is None:
            return fail("cannot read the window image", args.plain)
        if before > 4:
            return fail(f"live view already shows {before} scrollback marker pixels", args.plain)
        for _ in range(8):
            send_key(dpy, window, XK.string_to_keysym("Page_Up"), state=X.ShiftMask)
        time.sleep(0.3)
        scrolled = count_color(window, TOP_MARKER_RGB, y0=top_band["y0"], y1=top_band["y1"],
                               x0=top_band["x0"], x1=top_band["x1"])
        if scrolled is None or scrolled < 200:
            return fail(f"scrollback top shows {scrolled} marker pixels, want >= 200", args.plain)
        result["steps"]["scrollback"] = {"before": before, "scrolled": scrolled}

        # 2. The scrollbar handle follows the viewport to the top.
        handle_top = count_handle(window, 0, 3 * CELL_H)
        handle_bottom = count_handle(window, 600 - 3 * CELL_H, 600)
        if handle_top is None or handle_bottom is None:
            return fail("cannot read the scrollbar band", args.plain)
        if handle_top < 200 or handle_bottom > 4:
            return fail(f"scrollbar handle at top {handle_top} / bottom {handle_bottom}", args.plain)
        result["steps"]["scrollbar_top"] = {"top": handle_top, "bottom": handle_bottom}

        send_key(dpy, window, XK.string_to_keysym("End"), state=X.ControlMask | X.ShiftMask)
        time.sleep(0.3)
        back = count_color(window, TOP_MARKER_RGB, y0=top_band["y0"], y1=top_band["y1"],
                           x0=top_band["x0"], x1=top_band["x1"])
        if back is None or back > 4:
            return fail(f"Ctrl+Shift+End left {back} marker pixels in the live view", args.plain)
        result["steps"]["scroll_end"] = back
        handle_top = count_handle(window, 0, 3 * CELL_H)
        handle_bottom = count_handle(window, 600 - 3 * CELL_H, 600)
        if handle_bottom < 200 or handle_top > 4:
            return fail(f"scrollbar handle after End top {handle_top} / bottom {handle_bottom}",
                        args.plain)
        result["steps"]["scrollbar_bottom"] = {"top": handle_top, "bottom": handle_bottom}

        # 3. Drag the scrollbar thumb: to the top, then back to the bottom.
        bar_x = 960 - 8
        send_button(dpy, window, 1, bar_x, 592)
        time.sleep(0.05)
        send_motion(dpy, window, bar_x, 40, state=X.Button1Mask)
        time.sleep(0.2)
        send_release(dpy, window, 1, bar_x, 40, state=X.Button1Mask)
        time.sleep(0.3)
        dragged_top = count_color(window, TOP_MARKER_RGB, y0=0, y1=2 * CELL_H,
                                  x0=0, x1=(len("HISTORY-TOP") + 2) * CELL_W)
        if dragged_top is None or dragged_top < 200:
            return fail(f"dragging the scrollbar up showed {dragged_top} marker pixels", args.plain)
        send_button(dpy, window, 1, bar_x, 40)
        time.sleep(0.05)
        send_motion(dpy, window, bar_x, 560, state=X.Button1Mask)
        time.sleep(0.2)
        send_release(dpy, window, 1, bar_x, 560, state=X.Button1Mask)
        time.sleep(0.3)
        dragged_bottom = count_color(window, TOP_MARKER_RGB, y0=0, y1=2 * CELL_H,
                                     x0=0, x1=(len("HISTORY-TOP") + 2) * CELL_W)
        if dragged_bottom is None or dragged_bottom > 4:
            return fail(f"dragging the scrollbar down left {dragged_bottom} marker pixels",
                        args.plain)
        result["steps"]["scrollbar_drag"] = {"top": dragged_top, "bottom": dragged_bottom}

        # 4. Selection: drag over HISTORY-BOTTOM, expect the white selection fill.
        row_y = MIDDLE_ROW * CELL_H + CELL_H // 2
        start_x = MIDDLE_COL * CELL_W + CELL_W // 2
        end_x = (MIDDLE_COL + len(SELECTED_TEXT) - 1) * CELL_W + CELL_W // 2
        band = dict(y0=MIDDLE_ROW * CELL_H, y1=(MIDDLE_ROW + 1) * CELL_H)
        white_before = count_color(window, SELECTION_RGB, tolerance=8, **band)
        if white_before is None:
            return fail("cannot read the window image", args.plain)
        send_button(dpy, window, 1, start_x, row_y)
        time.sleep(0.05)
        send_motion(dpy, window, (start_x + end_x) // 2, row_y, state=X.Button1Mask)
        time.sleep(0.05)
        send_motion(dpy, window, end_x, row_y, state=X.Button1Mask)
        time.sleep(0.05)
        send_release(dpy, window, 1, end_x, row_y, state=X.Button1Mask)
        time.sleep(0.3)
        white_after = count_color(window, SELECTION_RGB, tolerance=8, **band)
        if white_after is None or white_after < 1000:
            return fail(f"selection painted {white_after} white pixels, want >= 1000", args.plain)
        if white_before > 4:
            return fail(f"row {MIDDLE_ROW} already had {white_before} white pixels", args.plain)

        primary = request_selection(dpy, dpy.intern_atom("PRIMARY"), dpy.intern_atom("UTF8_STRING"))
        if primary != SELECTED_TEXT:
            return fail(f"PRIMARY selection {primary!r}, want {SELECTED_TEXT!r}", args.plain)
        result["steps"]["selection"] = {"white_pixels": white_after, "primary": primary.decode()}

        # 3. Copy: Ctrl+Shift+C publishes both selections.
        send_key(dpy, window, 0x63, state=X.ControlMask | X.ShiftMask)  # 'c'
        time.sleep(0.2)
        for name in ("PRIMARY", "CLIPBOARD"):
            got = request_selection(dpy, dpy.intern_atom(name), dpy.intern_atom("UTF8_STRING"))
            if got != SELECTED_TEXT:
                return fail(f"{name} after copy {got!r}, want {SELECTED_TEXT!r}", args.plain)
        result["steps"]["copy"] = True

        # 4. Paste: middle click reads PRIMARY, Ctrl+Shift+V reads CLIPBOARD.
        marker = b"\x1b[200~" + SELECTED_TEXT + b"\x1b[201~"
        send_button(dpy, window, 2, start_x, row_y)
        time.sleep(0.03)
        send_release(dpy, window, 2, start_x, row_y)
        if wait_for(lambda: marker in input_bytes(input_path) or None, 5.0) is None:
            return fail("middle click never pasted PRIMARY into the shell", args.plain)
        result["steps"]["paste_primary"] = marker.decode()

        marker = b"\x1b[200~" + FOREIGN_CLIP + b"\x1b[201~"
        xclip = subprocess.Popen(
            ["xclip", "-selection", "clipboard", "-loops", "1"],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
        )
        xclip.communicate(FOREIGN_CLIP, timeout=3)
        time.sleep(0.15)
        send_key(dpy, window, 0x76, state=X.ControlMask | X.ShiftMask)  # 'v'
        if wait_for(lambda: marker in input_bytes(input_path) or None, 5.0) is None:
            return fail("Ctrl+Shift+V never pasted the foreign CLIPBOARD text", args.plain)
        result["steps"]["paste_clipboard"] = marker.decode()

        # 5. Clean shutdown: WM_DELETE_WINDOW reaches the session, child reaped.
        send_delete(dpy, window)
        status = bitty.wait(timeout=10)
        if status != 0:
            return fail(f"history run exit status {status}, want 0", args.plain)
        if proc_stat(child) is not None:
            return fail(f"history shell child {child} still alive after exit", args.plain)
        if find_bitty(dpy.screen().root) is not None:
            return fail("Bitty window still mapped after exit", args.plain)
        result["steps"]["exit"] = True

        result["ok"] = True
        return ok("scrollback, selection, primary clipboard, copy and paste work",
                  args.plain, result, args.json)
    except RuntimeError as exc:
        result["error"] = str(exc)
        return fail(str(exc), args.plain)
    finally:
        if xclip is not None and xclip.poll() is None:
            xclip.kill()
        stop_case(bitty, seen)
        try:
            dpy.close()
        except Exception:
            pass
        if not args.keep:
            for leftover in tmp.rglob("*"):
                if leftover.is_file():
                    leftover.unlink(missing_ok=True)
            for leftover in sorted(tmp.rglob("*"), reverse=True):
                if leftover.is_dir():
                    leftover.rmdir()
            tmp.rmdir()


if __name__ == "__main__":
    raise SystemExit(main())
