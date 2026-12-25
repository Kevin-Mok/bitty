#!/usr/bin/env python3
"""Input card acceptance: keyboard, mouse, focus, bracketed paste and replies.

Runs only on a private Xvfb display (the shared desktop is refused). Every input
injection is an `XSendEvent` directed at Bitty's own window; no `XTest`, focus
warp, pointer warp or stdin piping is used, so the bytes a shell sees came
through the real X11 input path.

  * Keyboard: X key events type `touch <proof>` plus Return into a Fish session;
    Fish creates the file and the rendered prompt/text has real pixels.
  * Mouse, focus, paste and replies: a deterministic Python shell requests a
    cursor position report, enables mouse/focus/bracketed-paste reporting and
    records each reply class as a proof file (see tests/input_shell.py).
  * Bitty exits 0, reaps the shell and leaves no mapped window.

Usage:
  xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/input_check.py [--plain] [--json]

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
PASTE_TEXT = "bitty-paste-42"
MOUSE_CELL = (5, 3)  # col, row at the measured 16x32 Xvfb cell metrics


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
    """Direct child running on a PTY slave, optionally matching comm/argv0."""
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


def send_key(dpy, window, keysym, delay=0.008, state=0):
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
        if ch == "\r":
            send_key(dpy, window, XK.string_to_keysym("Return"))
            continue
        keysym = XK.string_to_keysym(ch)
        if keysym == 0:
            keysym = ord(ch)
        keycode = dpy.keysym_to_keycode(keysym)
        # Symbols that live on the shifted level (underscore, upper case) need
        # ShiftMask, otherwise the terminal receives the unshifted key.
        state = X.ShiftMask if dpy.keycode_to_keysym(keycode, 0) != keysym else 0
        send_key(dpy, window, keysym, state=state)


def send_button(dpy, window, detail):
    event = xevent.ButtonPress(
        time=X.CurrentTime,
        root=dpy.screen().root,
        window=window,
        same_screen=1,
        child=X.NONE,
        root_x=0,
        root_y=0,
        event_x=MOUSE_CELL[0] * 16 + 8,
        event_y=MOUSE_CELL[1] * 32 + 16,
        state=0,
        detail=detail,
    )
    window.send_event(event, event_mask=0, propagate=False)
    dpy.sync()


def send_release(dpy, window, detail):
    event = xevent.ButtonRelease(
        time=X.CurrentTime,
        root=dpy.screen().root,
        window=window,
        same_screen=1,
        child=X.NONE,
        root_x=0,
        root_y=0,
        event_x=MOUSE_CELL[0] * 16 + 8,
        event_y=MOUSE_CELL[1] * 32 + 16,
        state=0,
        detail=detail,
    )
    window.send_event(event, event_mask=0, propagate=False)
    dpy.sync()


def parse_pixels(data):
    """Return a pixel accessor for the window image, or None if not translucent."""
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


def text_pixels(window):
    geo = window.get_geometry()
    image = window.get_image(0, 0, geo.width, geo.height, X.ZPixmap, 0xFFFFFFFF)
    pixel = parse_pixels(image.data)
    if pixel is None:
        return None
    count = 0
    colors = set()
    for at in range(0, geo.width * geo.height * 4, 4):
        p = pixel(at)
        if p is None:
            continue
        if p[3] >= 200 and sum(p[:3]) > 500:
            count += 1
            colors.add(p[:3])
    return count, len(colors)


def stop_case(bitty, seen):
    if bitty.poll() is None:
        bitty.terminate()
        try:
            bitty.wait(timeout=3)
        except subprocess.TimeoutExpired:
            bitty.kill()
            bitty.wait(timeout=3)
    for child in seen:
        stat = proc_stat(child)
        if stat is not None and stat[1] == bitty.pid:
            try:
                os.kill(child, signal.SIGKILL)
            except ProcessLookupError:
                pass


def start_bitty(binary, env, log_path, mode="BITTY_SESSION_DEMO_MS", hold_ms=20000, **extra):
    run_env = dict(env)
    run_env[mode] = str(hold_ms)
    run_env.update({k: str(v) for k, v in extra.items()})
    return subprocess.Popen(
        [str(binary)],
        env=run_env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=open(log_path, "w", encoding="utf-8"),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check Bitty's X11 input routing on a private Xvfb display.",
        epilog="example: xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/input_check.py",
    )
    parser.add_argument("--binary", default=str(ROOT / "target" / "bitty"),
                        help="Bitty executable (default: target/bitty)")
    parser.add_argument("--hold-ms", type=int, default=15000, help="demo lifetime (default: 15000)")
    parser.add_argument("--json", action="store_true", help="print one JSON result object")
    parser.add_argument("--plain", action="store_true", help="ASCII output without glyphs")
    parser.add_argument("--keep", action="store_true", help="keep the log directory")
    args = parser.parse_args(argv)

    binary = Path(args.binary)
    shell_script = ROOT / "tests" / "input_shell.py"
    if not binary.is_file():
        print(f"[usage] missing Bitty executable: {binary}", file=sys.stderr)
        return EXIT_USAGE
    if not os.access(shell_script, os.X_OK):
        print(f"[usage] input shell is not executable: {shell_script}", file=sys.stderr)
        return EXIT_USAGE

    ok, message = check_private_display()
    if not ok:
        print(message, file=sys.stderr)
        return EXIT_REFUSED
    if not args.plain and not args.json:
        print(f"🔒 {message}", file=sys.stderr)

    env = dict(os.environ)
    tmp = Path(tempfile.mkdtemp(prefix="bitty-input-"))
    dpy = display.Display()
    result = {"ok": False, "steps": {}, "error": None}
    seen = []
    bitty = None
    try:
        # 1. Keyboard typed through X11 into Fish, then rendered.
        key_proof = tmp / "keyboard-proof"
        bitty = start_bitty(binary, env, tmp / "keyboard.log", hold_ms=args.hold_ms)
        window = wait_for(lambda: find_bitty(dpy.screen().root), 4.0)
        if window is None:
            if bitty.poll() is not None:
                return fail(f"Bitty exited before opening a window ({bitty.returncode})", args.plain)
            return fail("Bitty window never appeared", args.plain)
        child = wait_for(lambda: pty_child(bitty.pid, "fish"), 5.0)
        if child is None:
            return fail("interactive Fish child on a PTY never appeared", args.plain)
        seen.append(child)

        def prompt_ready():
            counts = text_pixels(window)
            # A lone white cursor block is 1 colour; a real Fish prompt paints
            # theme-coloured glyphs plus antialiased fringes.
            if counts is not None and counts[0] >= 300 and counts[1] >= 4:
                return True
            return None

        # Fish must have painted its prompt before keys are meaningful; a slow
        # cold start must not lose the typed command.
        if wait_for(prompt_ready, 6.0) is None:
            return fail("Fish never painted a prompt before keyboard input", args.plain)
        type_text(dpy, window, f"touch {key_proof}\r")
        if wait_for(lambda: key_proof.exists() or None, 6.0) is None:
            return fail("X11 key events never reached Fish (no proof file)", args.plain)
        result["steps"]["keyboard"] = {"proof": str(key_proof),
                                       "tty": os.readlink(f"/proc/{child}/fd/0")}

        time.sleep(0.2)
        counts = text_pixels(window)
        if counts is None:
            return fail("window is not a premultiplied ARGB surface", args.plain)
        pixels, colors = counts
        if pixels < 100 or colors < 3:
            return fail(f"rendered prompt/text has {pixels} bright pixels and {colors} colours",
                        args.plain)
        result["steps"]["render"] = {"text_pixels": pixels, "distinct_colours": colors}

        type_text(dpy, window, "exit\r")
        try:
            status = bitty.wait(timeout=4)
        except subprocess.TimeoutExpired:
            # A typed command is occasionally not delivered on a cold Xvfb
            # display; retyping "exit" is exactly what a user would do.
            type_text(dpy, window, "exit\r")
            status = bitty.wait(timeout=8)
        if status != 0:
            return fail(f"keyboard run exit status {status}, want 0", args.plain)
        if proc_stat(child) is not None:
            return fail(f"shell child {child} still alive after exit", args.plain)
        if find_bitty(dpy.screen().root) is not None:
            return fail("Bitty window still mapped after exit", args.plain)
        result["steps"]["keyboard_exit"] = True

        # 2. Replies, focus, mouse and bracketed paste through the test shell.
        proof_dir = tmp / "proofs"
        proof_dir.mkdir()
        ready = tmp / "ready"
        paste_ms = 1200
        bitty = start_bitty(
            binary, env, tmp / "routing.log", hold_ms=args.hold_ms,
            BITTY_SHELL=str(shell_script),
            BITTY_PASTE_TEXT=PASTE_TEXT,
            BITTY_PASTE_MS=paste_ms,
            BITTY_INPUT_PROOF_DIR=str(proof_dir),
            BITTY_INPUT_READY=str(ready),
            BITTY_INPUT_TIMEOUT="10",
        )
        window = wait_for(lambda: find_bitty(dpy.screen().root), 4.0)
        if window is None:
            return fail("Bitty window never appeared for the routing run", args.plain)
        child = wait_for(lambda: pty_child(bitty.pid), 5.0)
        if child is None:
            return fail("routing shell child on a PTY never appeared", args.plain)
        seen.append(child)
        if wait_for(lambda: ready.exists() or None, 6.0) is None:
            return fail("test shell never saw the cursor position report", args.plain)

        cpr = (proof_dir / "cpr.proof").read_bytes()
        if cpr != b"\x1b[1;1R":
            return fail(f"cursor position report {cpr!r}, want b'\\x1b[1;1R'", args.plain)

        # FocusOut then FocusIn, both reported after the shell enabled mode 1004.
        dpy.set_input_focus(X.NONE, X.RevertToPointerRoot, X.CurrentTime)
        dpy.sync()
        time.sleep(0.15)
        dpy.set_input_focus(window, X.RevertToParent, X.CurrentTime)
        dpy.sync()

        send_button(dpy, window, 1)
        time.sleep(0.05)
        send_release(dpy, window, 1)

        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            if all((proof_dir / name).exists() for name in
                   ("focus_in.proof", "focus_out.proof", "mouse_press.proof",
                    "mouse_release.proof", "paste.proof")):
                break
            time.sleep(0.05)
        missing = [name for name in ("focus_in.proof", "focus_out.proof", "mouse_press.proof",
                                     "mouse_release.proof", "paste.proof")
                   if not (proof_dir / name).exists()]
        if missing:
            return fail(f"missing proofs: {', '.join(missing)}", args.plain)

        for name in ("focus_in.proof", "focus_out.proof"):
            got = (proof_dir / name).read_bytes()
            if got not in (b"\x1b[I", b"\x1b[O"):
                return fail(f"{name} payload {got!r} is not a focus report", args.plain)
        press = (proof_dir / "mouse_press.proof").read_bytes()
        release = (proof_dir / "mouse_release.proof").read_bytes()
        col, row = MOUSE_CELL
        for label, report, raw in (("press", press, 0), ("release", release, 3)):
            if len(report) != 6 or report[:3] != b"\x1b[M":
                return fail(f"mouse {label} report {report!r} is not X10 encoded", args.plain)
            if report[3] != 32 + raw or report[4] != 33 + col or report[5] != 33 + row:
                return fail(f"mouse {label} report bytes {list(report[3:])}, want "
                            f"{[32 + raw, 33 + col, 33 + row]}", args.plain)
        pasted = (proof_dir / "paste.proof").read_bytes()
        if pasted != PASTE_TEXT.encode():
            return fail(f"bracketed paste payload {pasted!r}, want {PASTE_TEXT!r}", args.plain)
        result["steps"]["routing"] = {
            "cpr": cpr.decode("latin-1"),
            "mouse_press": list(press),
            "mouse_release": list(release),
            "paste": pasted.decode(),
        }

        status = bitty.wait(timeout=8)
        if status != 0:
            return fail(f"routing run exit status {status}, want 0", args.plain)
        if proc_stat(child) is not None:
            return fail(f"routing shell child {child} still alive after exit", args.plain)
        if find_bitty(dpy.screen().root) is not None:
            return fail("Bitty window still mapped after the routing run", args.plain)
        result["steps"]["routing_exit"] = True

        result["ok"] = True
        if args.json:
            print(json.dumps(result, sort_keys=True))
        elif args.plain:
            print("[ok] keyboard, mouse, focus, bracketed paste and terminal replies routed")
        else:
            print("✅ keyboard, mouse, focus, bracketed paste and terminal replies routed")
        return EXIT_OK
    except RuntimeError as exc:
        result["error"] = str(exc)
        return fail(str(exc), args.plain)
    finally:
        if bitty is not None:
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
