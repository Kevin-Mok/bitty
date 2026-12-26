#!/usr/bin/env python3
"""Idle-loop acceptance: the session sleeps until a real event, not a poll slice.

Runs only on a private Xvfb display (the shared desktop is refused). It starts
Bitty's session demo with three panes and measures the process while every shell
is quiet:

  * voluntary context switches and CPU ticks over a 3 s idle window must stay
    near zero, so the loop blocks in `poll`/`ppoll` instead of waking every 10 ms;
  * the hold deadline still expires: Bitty exits 0, reaps the shells and leaves
    no mapped window;
  * a key press delivered by `XSendEvent` to Bitty's own window still reaches
    Fish and runs a command within a bounded time, so a blocking wait does not
    swallow input.

Usage:
  xvfb-run -a python3 tests/idle_check.py [--plain] [--json]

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

IDLE_SECONDS = 3.0
IDLE_WAKE_LIMIT = 40        # 10 ms polling would switch about 300 times in 3 s
IDLE_CPU_TICK_LIMIT = 4     # 100 Hz ticks; 1% of one core over 3 s is 3 ticks
INPUT_TIMEOUT_S = 3.0
BG_ALPHA = 179
BG_RGB = (0, 0, 19)


def walk(window):
    yield window
    for child in window.query_tree().children:
        yield from walk(child)


PID_ATOM = None


def find_bitty(dpy, pid):
    """Match Bitty's window by `_NET_WM_PID`, not its title.

    The session renames the window to the focused shell as soon as the first
    pane exists, so a title lookup races startup and can miss the window.
    """
    global PID_ATOM
    if PID_ATOM is None:
        PID_ATOM = dpy.intern_atom("_NET_WM_PID")
    for window in walk(dpy.screen().root):
        try:
            prop = window.get_full_property(PID_ATOM, X.AnyPropertyType)
        except Exception:
            continue
        if prop is not None and len(prop.value) > 0 and int(prop.value[0]) == pid:
            return window
    return None


def proc_stat(pid):
    """Return (comm, ppid) or None when the process is gone."""
    try:
        text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
    except (FileNotFoundError, ProcessLookupError):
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


def process_usage(pid):
    """(voluntary context switches, utime+stime ticks) for one process."""
    try:
        status = Path(f"/proc/{pid}/status").read_text(encoding="utf-8", errors="replace")
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return None
    voluntary = None
    for line in status.splitlines():
        if line.startswith("voluntary_ctxt_switches:"):
            voluntary = int(line.split(":", 1)[1])
            break
    if voluntary is None:
        return None
    rest = stat[stat.rfind(")") + 1:].split()
    return voluntary, int(rest[11]) + int(rest[12])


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
        state = X.ShiftMask if dpy.keycode_to_keysym(keycode, 0) != keysym else 0
        send_key(dpy, window, keysym, state=state)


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


def private_env(tmp):
    """A private HOME so Fish never loads the owner's real configuration."""
    home = tmp / "home"
    (home / ".config").mkdir(parents=True, exist_ok=True)
    (home / ".local" / "state").mkdir(parents=True, exist_ok=True)
    (home / ".cache").mkdir(exist_ok=True)
    sandbox = home / "tmp"
    sandbox.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    env.update(
        {
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_DATA_HOME": str(home / ".local" / "share"),
            "XDG_STATE_HOME": str(home / ".local" / "state"),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "TMPDIR": str(sandbox),
            "TERM": "xterm-256color",
        }
    )
    return env


def start_bitty(binary, env, log_path, hold_ms, **extra):
    run_env = dict(env)
    run_env["BITTY_SESSION_DEMO_MS"] = str(hold_ms)
    run_env.update({k: str(v) for k, v in extra.items()})
    return subprocess.Popen(
        [str(binary)],
        env=run_env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=open(log_path, "w", encoding="utf-8"),
    )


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


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check Bitty's idle session blocks on real events under a private Xvfb display.",
        epilog="example: xvfb-run -a python3 tests/idle_check.py --plain",
    )
    parser.add_argument("--binary", default=str(ROOT / "target" / "bitty"),
                        help="Bitty executable (default: target/bitty)")
    parser.add_argument("--json", action="store_true", help="print one JSON result object")
    parser.add_argument("--plain", action="store_true", help="ASCII output without glyphs")
    parser.add_argument("--keep", action="store_true", help="keep the log directory")
    args = parser.parse_args(argv)

    binary = Path(args.binary)
    quiet_shell = ROOT / "tests" / "fibonacci_shell.py"
    if not binary.is_file():
        print(f"[usage] missing Bitty executable: {binary}", file=sys.stderr)
        return EXIT_USAGE
    if not os.access(quiet_shell, os.X_OK):
        print(f"[usage] quiet test shell is not executable: {quiet_shell}", file=sys.stderr)
        return EXIT_USAGE

    ok, message = check_private_display()
    if not ok:
        print(message, file=sys.stderr)
        return EXIT_REFUSED
    if not args.plain and not args.json:
        print(f"🔒 {message}", file=sys.stderr)

    tmp = Path(tempfile.mkdtemp(prefix="bitty-idle-"))
    env = private_env(tmp)
    dpy = display.Display()
    result = {"ok": False, "steps": {}, "error": None}
    seen = []
    bitty = None
    try:
        # 1. Blocking idle: three quiet panes, measure switches and CPU.
        hold_ms = 12000
        bitty = start_bitty(binary, env, tmp / "idle.log", hold_ms,
                            BITTY_SHELL=str(quiet_shell),
                            BITTY_TILES=3,
                            BITTY_FIB_DIR=str(tmp))
        window = wait_for(lambda: find_bitty(dpy, bitty.pid), 4.0)
        if window is None:
            if bitty.poll() is not None:
                return fail(f"Bitty exited before opening a window ({bitty.returncode})",
                            args.plain)
            return fail("Bitty window never appeared", args.plain)
        if wait_for(lambda: children(bitty.pid) if len(children(bitty.pid)) >= 3 else None,
                    5.0) is None:
            return fail("three quiet panes never appeared", args.plain)
        seen.extend(children(bitty.pid))
        if wait_for(lambda: all((tmp / f"ready-{i}").exists() for i in (1, 2, 3)) or None,
                    4.0) is None:
            return fail("quiet panes never reported ready", args.plain)
        time.sleep(0.2)  # let startup output settle

        start = process_usage(bitty.pid)
        if start is None:
            return fail("could not read Bitty's idle counters", args.plain)
        time.sleep(IDLE_SECONDS)
        end = process_usage(bitty.pid)
        if end is None:
            return fail("could not read Bitty's idle counters after the sample", args.plain)
        switches = end[0] - start[0]
        ticks = end[1] - start[1]
        result["steps"]["idle"] = {
            "seconds": IDLE_SECONDS,
            "voluntary_ctxt_switches": switches,
            "cpu_ticks": ticks,
            "switch_limit": IDLE_WAKE_LIMIT,
            "tick_limit": IDLE_CPU_TICK_LIMIT,
        }
        if switches > IDLE_WAKE_LIMIT:
            return fail(
                f"idle loop woke {switches} times ({ticks} CPU ticks) in "
                f"{IDLE_SECONDS:.0f} s, want <= {IDLE_WAKE_LIMIT} switches "
                "(a 10 ms poll wakes about 300)",
                args.plain,
            )
        if ticks > IDLE_CPU_TICK_LIMIT:
            return fail(
                f"idle loop used {ticks} CPU ticks in {IDLE_SECONDS:.0f} s, "
                f"want <= {IDLE_CPU_TICK_LIMIT}",
                args.plain,
            )
        if bitty.poll() is not None:
            return fail(f"Bitty exited during the idle sample ({bitty.returncode})",
                        args.plain)

        # Tear the measured run down; its children must hang up with the PTY.
        idle_children = list(seen)
        if bitty.poll() is None:
            bitty.terminate()
        try:
            bitty.wait(timeout=5)
        except subprocess.TimeoutExpired:
            bitty.kill()
            bitty.wait(timeout=5)
        if wait_for(lambda: all(proc_stat(c) is None for c in idle_children) or None,
                    3.0) is None:
            return fail("terminated idle run left a PTY child alive", args.plain)
        if find_bitty(dpy, bitty.pid) is not None:
            return fail("terminated idle run left the window mapped", args.plain)
        seen.clear()
        bitty = None

        # The hold deadline must still fire while the loop blocks, with no input.
        bitty = start_bitty(binary, env, tmp / "expiry.log", 1500,
                            BITTY_SHELL=str(quiet_shell), BITTY_TILES=1,
                            BITTY_FIB_DIR=str(tmp / "expiry"))
        window = wait_for(lambda: find_bitty(dpy, bitty.pid), 4.0)
        if window is None:
            return fail("Bitty window never appeared for the expiry run", args.plain)
        expiry_child = wait_for(lambda: pty_child(bitty.pid), 5.0)
        if expiry_child is None:
            return fail("interactive child never appeared for the expiry run", args.plain)
        seen.append(expiry_child)
        status = bitty.wait(timeout=8)
        if status != 0:
            return fail(f"hold-expiry exit status {status}, want 0", args.plain)
        if proc_stat(expiry_child) is not None:
            return fail(f"hold expiry left PTY child {expiry_child} alive", args.plain)
        if find_bitty(dpy, bitty.pid) is not None:
            return fail("hold expiry left the window mapped", args.plain)
        seen.remove(expiry_child)
        result["steps"]["hold_expiry"] = True
        bitty = None

        # 2. A real X11 key press must still wake the loop and run a command.
        proof = tmp / "key-proof"
        bitty = start_bitty(binary, env, tmp / "input.log", 10000)
        window = wait_for(lambda: find_bitty(dpy, bitty.pid), 4.0)
        if window is None:
            return fail("Bitty window never appeared for the input run", args.plain)
        child = wait_for(lambda: pty_child(bitty.pid, "fish"), 5.0)
        if child is None:
            return fail("interactive Fish child on a PTY never appeared", args.plain)
        seen.append(child)

        def prompt_ready():
            counts = text_pixels(window)
            if counts is not None and counts[0] >= 300 and counts[1] >= 4:
                return True
            return None

        if wait_for(prompt_ready, 6.0) is None:
            return fail("Fish never painted a prompt before keyboard input", args.plain)

        started = time.monotonic()
        type_text(dpy, window, f"touch {proof}\r")
        if wait_for(lambda: proof.exists() or None, INPUT_TIMEOUT_S) is None:
            return fail(
                f"X11 key press did not run in Fish within {INPUT_TIMEOUT_S:.0f} s "
                "(a blocking wait swallowed input)",
                args.plain,
            )
        latency_ms = int((time.monotonic() - started) * 1000)
        result["steps"]["key_press"] = {"proof": str(proof), "latency_ms": latency_ms}

        type_text(dpy, window, "exit\r")
        status = bitty.wait(timeout=8)
        if status != 0:
            return fail(f"typed-exit status {status}, want 0", args.plain)
        if proc_stat(child) is not None:
            return fail(f"shell child {child} still alive after exit", args.plain)
        if find_bitty(dpy, bitty.pid) is not None:
            return fail("Bitty window still mapped after exit", args.plain)
        seen.remove(child)
        bitty = None

        result["ok"] = True
        if args.json:
            print(json.dumps(result, sort_keys=True))
        elif args.plain:
            print(
                f"[ok] idle loop blocks: {switches} switches / {ticks} ticks in "
                f"{IDLE_SECONDS:.0f} s; key press ran in {latency_ms} ms"
            )
        else:
            print(
                f"✅ idle loop blocks: {switches} switches / {ticks} ticks in "
                f"{IDLE_SECONDS:.0f} s; key press ran in {latency_ms} ms"
            )
        return EXIT_OK
    except subprocess.TimeoutExpired:
        return fail("Bitty did not exit in time", args.plain)
    finally:
        if bitty is not None:
            stop_case(bitty, seen)
        try:
            dpy.close()
        except Exception:
            pass
        if not args.keep:
            for name in ("idle.log", "expiry.log", "input.log"):
                (tmp / name).unlink(missing_ok=True)
            for leftover in tmp.rglob("*"):
                if leftover.is_file():
                    leftover.unlink(missing_ok=True)
            for leftover in sorted(tmp.rglob("*"), reverse=True):
                if leftover.is_dir():
                    leftover.rmdir()
            tmp.rmdir()


if __name__ == "__main__":
    raise SystemExit(main())
