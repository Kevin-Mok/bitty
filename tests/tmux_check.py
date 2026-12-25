#!/usr/bin/env python3
"""Tmux card acceptance: existing tmux bindings and copy behaviour survive.

Runs only on a private Xvfb display (the shared desktop is refused). Every
input injection is an `XSendEvent` directed at Bitty's own window; no `XTest`,
focus warp, pointer warp or stdin piping is used. The Bitty pane runs a private
tmux client on a private socket with the owner's real `~/.tmux.conf`, so the
bindings under test are the existing desktop ones, not copies:

  * Alt+W/P/N, Alt+H/J/K/L, Alt+A/Q, Ctrl+Left/Right forward to tmux instead of
    acting on Bitty's tiling.
  * Ctrl+Shift+R translates to tmux's Alt+A rename and Alt+Right to Alt+L.
  * Ctrl+Shift+C sends the custom `ESC[99~` sequence (tmux User0) while
    Ctrl+A, Ctrl+Space, Alt+Enter, Alt+wheel and Shift+wheel stay intact.
  * Bitty exits 0 after tmux detaches, reaps the client and leaves no window;
    the private tmux server is killed and verified gone.

Usage:
  xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 tests/tmux.sh [--plain] [--json]

Exit codes: 0 pass, 2 usage, 3 failed check, 4 non-private display refused.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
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

ALT = X.Mod1Mask
CTRL = X.ControlMask
SHIFT = X.ShiftMask


class CheckFailure(Exception):
    pass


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
        if isinstance(name, bytes):
            name = name.decode("utf-8", "replace")
        if name in ("Bitty", "tmux_attach.sh"):
            return window
    return None


def wait_for(test, deadline_s, step_s=0.05):
    deadline = time.monotonic() + deadline_s
    while time.monotonic() < deadline:
        value = test()
        if value is not None:
            return value
        time.sleep(step_s)
    return None


def proc_stat(pid):
    try:
        text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return None
    rest = text[text.rfind(")") + 1:].split()
    return text[text.find("(") + 1:text.rfind(")")], int(rest[1])


def pty_child(pid, comm="tmux"):
    """Direct child of Bitty on a PTY slave running the tmux client."""
    try:
        text = Path(f"/proc/{pid}/task/{pid}/children").read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    for part in text.split():
        if not part.isdigit():
            continue
        child = int(part)
        stat = proc_stat(child)
        if stat is None or stat[1] != pid or comm not in stat[0]:
            continue
        try:
            tty = os.readlink(f"/proc/{child}/fd/0")
        except (FileNotFoundError, PermissionError, OSError):
            continue
        if "/dev/pts/" in tty:
            return child
    return None


def stop_bitty(bitty, child):
    if bitty is not None and bitty.poll() is None:
        bitty.terminate()
        try:
            bitty.wait(timeout=3)
        except subprocess.TimeoutExpired:
            bitty.kill()
            bitty.wait(timeout=3)
    if child is not None:
        stat = proc_stat(child)
        if stat is not None and stat[1] == bitty.pid:
            try:
                os.kill(child, signal.SIGKILL)
            except ProcessLookupError:
                pass


class Session:
    def __init__(self, tmp, socket, env, plain):
        self.tmp = tmp
        self.socket = socket
        self.env = env
        self.plain = plain
        self.steps = {}
        self.phase = "start"

    def tmux(self, *args, timeout=10):
        return subprocess.run(
            ["tmux", "-L", self.socket, *args],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )

    def show(self, fmt):
        out = self.tmux("display-message", "-p", fmt)
        if out.returncode != 0:
            return None
        return out.stdout.strip()

    def wait_show(self, fmt, value, deadline_s=5.0):
        seen = [None]

        def matches():
            seen[0] = self.show(fmt)
            return seen[0] if seen[0] == value else None

        got = wait_for(matches, deadline_s)
        if got is None:
            raise CheckFailure(
                f"[{self.phase}] tmux {fmt} is {seen[0]!r}, want {value!r}")
        return got

    def wait_show_in(self, fmt, values, deadline_s=5.0):
        seen = [None]

        def matches():
            seen[0] = self.show(fmt)
            return seen[0] if seen[0] in values else None

        got = wait_for(matches, deadline_s)
        if got is None:
            raise CheckFailure(
                f"[{self.phase}] tmux {fmt} is {seen[0]!r}, want one of {values!r}")
        return got

    def windows(self):
        out = self.tmux("list-windows", "-F", "#{window_index}")
        if out.returncode != 0:
            return None
        return [line for line in out.stdout.splitlines() if line]

    def panes(self):
        out = self.tmux("list-panes", "-F", "#{pane_index}")
        if out.returncode != 0:
            return None
        return [line for line in out.stdout.splitlines() if line]

    def wait_count(self, fn, count, deadline_s=5.0, label="items"):
        seen = [None]

        def matches():
            seen[0] = fn()
            return seen[0] if seen[0] is not None and len(seen[0]) == count else None

        got = wait_for(matches, deadline_s)
        if got is None:
            observed = None if seen[0] is None else len(seen[0])
            raise CheckFailure(
                f"[{self.phase}] {label} count is {observed}, want {count}")
        return got

    def record(self, label, **values):
        self.steps[label] = values


def send_key(dpy, window, keysym, state=0, delay=0.012):
    keycode = dpy.keysym_to_keycode(keysym)
    if keycode == 0:
        raise CheckFailure(f"no keycode for keysym 0x{keysym:x}")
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


def letter(dpy, window, ch, state=0, delay=0.012):
    send_key(dpy, window, XK.string_to_keysym(ch), state=state, delay=delay)


def send_alt(dpy, window, ch, delay=0.012):
    letter(dpy, window, ch, state=ALT, delay=delay)


def type_text(dpy, window, text):
    for ch in text:
        if ch == "\r":
            send_key(dpy, window, XK.string_to_keysym("Return"))
            continue
        keysym = XK.string_to_keysym(ch) or ord(ch)
        keycode = dpy.keysym_to_keycode(keysym)
        state = SHIFT if dpy.keycode_to_keysym(keycode, 0) != keysym else 0
        send_key(dpy, window, keysym, state=state)


def send_wheel(dpy, window, detail, state=0):
    for kind in (xevent.ButtonPress, xevent.ButtonRelease):
        event = kind(
            time=X.CurrentTime,
            root=dpy.screen().root,
            window=window,
            same_screen=1,
            child=X.NONE,
            root_x=0,
            root_y=0,
            event_x=8,
            event_y=48,
            state=state,
            detail=detail,
        )
        window.send_event(event, event_mask=0, propagate=False)
        dpy.sync()
        time.sleep(0.05)


def check_tmux(dpy, window, sess, child):
    # Baseline: one window with one pane inside the private tmux session.
    sess.wait_show("#{session_name}", "bitty-tmux-check")
    sess.wait_count(sess.windows, 1, label="tmux windows")
    sess.tmux("split-window", "-h", "/bin/sh")
    sess.wait_count(sess.panes, 2, label="tmux panes")
    sess.tmux("select-pane", "-t", ":.1")
    sess.wait_show("#{pane_index}", "1")

    sess.phase = "alt_w"
    # Alt+W creates a tmux window, not another Bitty tab.
    send_alt(dpy, window, "w")
    sess.wait_count(sess.windows, 2, label="tmux windows after Alt+W")
    windows = sess.windows()
    sess.wait_show("#{window_index}", windows[1])
    sess.record("alt_w", windows=windows)

    sess.phase = "alt_n"
    # Alt+N / Alt+P move between windows and wrap.
    send_alt(dpy, window, "n")
    sess.wait_show("#{window_index}", windows[0])
    send_alt(dpy, window, "p")
    sess.wait_show("#{window_index}", windows[1])
    sess.record("alt_n_p", active=windows[1])

    sess.phase = "ctrl_left"
    # Ctrl+Left / Ctrl+Right keep the existing swap-window binding.
    send_key(dpy, window, XK.string_to_keysym("Left"), state=CTRL)
    sess.wait_show("#{window_index}", windows[0])
    send_key(dpy, window, XK.string_to_keysym("Right"), state=CTRL)
    sess.wait_show("#{window_index}", windows[1])
    sess.record("ctrl_left_right", active=windows[1])

    sess.phase = "alt_a"
    # Alt+A renames a tmux window through its real binding.
    send_alt(dpy, window, "a")
    time.sleep(0.8)
    type_text(dpy, window, "renamed\r")
    sess.wait_show("#{window_name}", "renamed")
    sess.record("alt_a", name="renamed")

    sess.phase = "ctrl_shift_r"
    # Ctrl+Shift+R is Bitty's alternative and must translate to tmux Alt+A.
    send_key(dpy, window, XK.string_to_keysym("r"), state=CTRL | SHIFT)
    time.sleep(0.8)
    type_text(dpy, window, "renamed-alt\r")
    sess.wait_show("#{window_name}", "renamed-alt")
    sess.record("ctrl_shift_r", name="renamed-alt")

    sess.phase = "pane_keys"
    # Pane navigation is proven at the tmux input layer with test-side root
    # bindings: the owner config's M-h/M-l/M-j/M-k entries run an external
    # `ps | grep` navigator, which is not part of Bitty's routing.
    sess.tmux("split-window", "-h", "/bin/sh")
    sess.wait_count(sess.panes, 2, label="current window panes")
    nav = {}
    for key in ("M-h", "M-l", "M-j", "M-k"):
        nav[key] = sess.tmp / f"nav-{key}.proof"
        sess.tmux("bind-key", "-n", key, "run-shell", "-b", f"touch {nav[key]}")
    time.sleep(0.5)
    for key, ch in (("M-h", "h"), ("M-l", "l"), ("M-j", "j"), ("M-k", "k")):
        send_alt(dpy, window, ch)
        time.sleep(0.3)
        if wait_for(lambda key=key: nav[key].exists() or None, 5.0) is None:
            raise CheckFailure(f"[{sess.phase}] {key} never reached tmux's root table")
    # Alt+Right is Bitty's alternative and must arrive as tmux's M-l.
    nav["M-l"].unlink(missing_ok=True)
    send_key(dpy, window, XK.string_to_keysym("Right"), state=ALT)
    if wait_for(lambda: nav["M-l"].exists() or None, 5.0) is None:
        raise CheckFailure("[pane_keys] Alt+Right never translated to tmux M-l")
    sess.record("pane_keys", alt_h_l_j_k=True, alt_right="M-l")

    sess.phase = "alt_enter"
    # Alt+Enter keeps the existing split-window binding.
    send_key(dpy, window, XK.string_to_keysym("Return"), state=ALT)
    sess.wait_count(sess.panes, 3, label="tmux panes after Alt+Enter")
    sess.tmux("select-layout", "even-vertical")
    for key, ch in (("M-j", "j"), ("M-k", "k")):
        nav[key].unlink(missing_ok=True)
        send_alt(dpy, window, ch)
        if wait_for(lambda key=key: nav[key].exists() or None, 5.0) is None:
            raise CheckFailure(f"[{sess.phase}] {key} never reached tmux's root table")
    sess.record("alt_enter_j_k", panes=3)

    sess.phase = "ctrl_a"
    # Ctrl+A keeps the no-prefix copy-mode/history binding.
    letter(dpy, window, "a", state=CTRL)
    sess.wait_show("#{pane_in_mode}", "1")
    send_key(dpy, window, XK.string_to_keysym("Escape"))
    sess.wait_show("#{pane_in_mode}", "0")
    sess.record("ctrl_a_copy_mode", copy_mode=True)

    sess.phase = "ctrl_shift_c"
    # Ctrl+Shift+C sends the custom ESC[99~ (tmux User0) sequence.
    copy_proof = sess.tmp / "copy.proof"
    sess.tmux("bind-key", "-n", "User0", "run-shell", "-b", f"touch {copy_proof}")
    time.sleep(0.3)
    send_key(dpy, window, XK.string_to_keysym("c"), state=CTRL | SHIFT)
    if wait_for(lambda: copy_proof.exists() or None, 5.0) is None:
        raise CheckFailure(f"Ctrl+Shift+C never delivered ESC[99~ to tmux User0 ")
    sess.record("ctrl_shift_c", proof=str(copy_proof))

    sess.phase = "ctrl_space"
    # Ctrl+Space keeps the private prefix and reaches the prefix key table.
    prefix_proof = sess.tmp / "prefix.proof"
    letter(dpy, window, "space", state=CTRL)
    time.sleep(0.15)
    letter(dpy, window, "z")
    if wait_for(lambda: prefix_proof.exists() or None, 5.0) is None:
        raise CheckFailure("Ctrl+Space prefix never reached the tmux prefix table")
    sess.record("ctrl_space_prefix", proof=str(prefix_proof))

    sess.phase = "modified"
    # Modified wheel scrolls tmux history through the existing pane bindings.
    for label, state in (("alt", ALT), ("shift", SHIFT)):
        send_wheel(dpy, window, 4, state=state)
        sess.wait_show("#{pane_in_mode}", "1")
        send_key(dpy, window, XK.string_to_keysym("Escape"))
        sess.wait_show("#{pane_in_mode}", "0")
        sess.record(f"{label}_wheel", copy_mode=True)

    sess.phase = "ordinary"
    # Ordinary wheel still reaches the mouse-aware tmux client.
    send_wheel(dpy, window, 4, state=0)
    sess.wait_show("#{pane_in_mode}", "1")
    send_key(dpy, window, XK.string_to_keysym("Escape"))
    sess.wait_show("#{pane_in_mode}", "0")
    sess.record("plain_wheel", copy_mode=True)

    sess.phase = "alt_q"
    # Alt+Q keeps the existing kill-pane binding.
    before = sess.panes() or []
    send_alt(dpy, window, "q")
    sess.wait_count(sess.panes, len(before) - 1, label="tmux panes after Alt+Q")
    sess.record("alt_q", panes=len(before) - 1)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check that existing tmux bindings and copy behaviour survive in Bitty.",
        epilog="example: xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 tests/tmux.sh",
    )
    parser.add_argument("--binary", default=str(ROOT / "target" / "bitty"),
                        help="Bitty executable (default: target/bitty)")
    parser.add_argument("--hold-ms", type=int, default=90000, help="demo lifetime (default: 90000)")
    parser.add_argument("--tmux-conf", default=str(Path.home() / ".tmux.conf"),
                        help="owner tmux configuration used by the private server")
    parser.add_argument("--json", action="store_true", help="print one JSON result object")
    parser.add_argument("--plain", action="store_true", help="ASCII output without glyphs")
    parser.add_argument("--keep", action="store_true", help="keep the log directory")
    args = parser.parse_args(argv)

    binary = Path(args.binary)
    conf = Path(args.tmux_conf)
    attach = ROOT / "tests" / "tmux_attach.sh"
    if not binary.is_file():
        print(f"[usage] missing Bitty executable: {binary}", file=sys.stderr)
        return EXIT_USAGE
    if not attach.is_file() or not os.access(attach, os.X_OK):
        print(f"[usage] tmux launcher is not executable: {attach}", file=sys.stderr)
        return EXIT_USAGE
    if not conf.is_file():
        print(f"[usage] missing owner tmux configuration: {conf}", file=sys.stderr)
        return EXIT_USAGE
    if shutil.which("tmux") is None:
        print("[usage] tmux is not installed", file=sys.stderr)
        return EXIT_USAGE

    ok, message = check_private_display()
    if not ok:
        print(message, file=sys.stderr)
        return EXIT_REFUSED
    if not args.plain and not args.json:
        print(f"🔒 {message}", file=sys.stderr)

    tmp = Path(tempfile.mkdtemp(prefix="bitty-tmux-"))
    socket = f"bitty-tmux-{secrets.token_hex(4)}"
    env = dict(os.environ)
    for name in ("TMUX", "TMUX_PANE"):
        env.pop(name, None)
    env.update({
        "HOME": str(tmp),
        "SHELL": "/bin/sh",
        "TERM": "xterm-256color",
        "TMUX_TMPDIR": str(tmp / "tmux-tmp"),
        "BITTY_SHELL": str(attach),
        "BITTY_TMUX_SOCKET": socket,
        "BITTY_TMUX_CONF": str(conf),
        "BITTY_TMUX_PANE": "/bin/sh",
    })
    (tmp / "tmux-tmp").mkdir()
    # The owner config starts TPM through `run -b '~/.tmux/plugins/tpm/tpm'`.
    # Under the private HOME that path must exist, otherwise tmux 3.4 leaves the
    # pane in view-mode and the root bindings never fire. The stub keeps test
    # bindings coming from ~/.tmux.conf without loading third-party plugins.
    tpm_dir = tmp / ".tmux" / "plugins" / "tpm"
    tpm_dir.mkdir(parents=True)
    tpm = tpm_dir / "tpm"
    tpm.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    tpm.chmod(0o755)
    sess = Session(tmp, socket, env, args.plain)
    result = {"ok": False, "steps": {}, "error": None}
    bitty = None
    child = None
    dpy = display.Display()
    try:
        env["BITTY_SESSION_DEMO_MS"] = str(args.hold_ms)
        env["BITTY_WINDOW_WIDTH"] = "1200"
        env["BITTY_WINDOW_HEIGHT"] = "900"
        bitty = subprocess.Popen(
            [str(binary)],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=open(tmp / "bitty.log", "w", encoding="utf-8"),
        )
        window = wait_for(lambda: find_bitty(dpy.screen().root), 5.0)
        if window is None:
            if bitty.poll() is not None:
                raise CheckFailure(f"Bitty exited before opening a window ({bitty.returncode})")
            raise CheckFailure("Bitty window never appeared")
        child = pty_child(bitty.pid)
        if child is None:
            raise CheckFailure("tmux client child on a PTY never appeared")
        if wait_for(_attached_client(sess), 6.0) is None:
            raise CheckFailure("private tmux client never attached")

        # Test-only bindings prove the exact forwarded keys; every binding under
        # test otherwise comes from the owner's real configuration.
        sess.tmux("bind-key", "-n", "User0", "run-shell", "-b", f"touch {tmp / 'copy.proof'}")
        sess.tmux("bind-key", "z", "run-shell", "-b", f"touch {tmp / 'prefix.proof'}")
        # tmux treats a focus report followed by another key within
        # assume-paste-time (500 ms default) as a paste and forwards the key to
        # the pane instead of its bindings. Bitty sends real focus reports, and
        # Xvfb delivers a focus transition with the first synthetic key, so the
        # heuristic would swallow the first shortcut. It is orthogonal to the
        # bindings under test; disable it for this private server only.
        sess.tmux("set-option", "-g", "assume-paste-time", "0")

        check_tmux(dpy, window, sess, child)

        # Ctrl+Space then d detaches; the client exit closes Bitty's last shell.
        letter(dpy, window, "space", state=CTRL)
        time.sleep(0.15)
        letter(dpy, window, "d")
        try:
            status = bitty.wait(timeout=15)
        except subprocess.TimeoutExpired:
            raise CheckFailure("Bitty did not exit after tmux detached")
        if status != 0:
            raise CheckFailure(f"Bitty exit status {status}, want 0")
        if proc_stat(child) is not None:
            raise CheckFailure(f"tmux client child {child} still alive after exit")
        if find_bitty(dpy.screen().root) is not None:
            raise CheckFailure("Bitty window still mapped after exit")
        result["steps"] = sess.steps
        result["steps"]["detach_exit"] = True

        # The private server outlives its last client by design; kill it and
        # verify no process from this test's socket remains.
        sess.tmux("kill-server")
        if wait_for(lambda: _socket_processes(socket) == [], 3.0) is None:
            raise CheckFailure(f"private tmux server processes remain: {_socket_processes(socket)}")
        result["steps"]["server_cleanup"] = True

        result["ok"] = True
        if args.json:
            print(json.dumps(result, sort_keys=True))
        elif args.plain:
            print("[ok] tmux bindings, custom copy, modified wheels and clean exit preserved")
        else:
            print("✅ tmux bindings, custom copy, modified wheels and clean exit preserved")
        return EXIT_OK
    except CheckFailure as exc:
        result["error"] = str(exc)
        result["steps"] = sess.steps
        prefix = "[fail]" if args.plain else "❌"
        print(f"{prefix} {exc}", file=sys.stderr)
        return EXIT_FAIL
    finally:
        if bitty is not None:
            stop_bitty(bitty, child)
        sess.tmux("kill-server")
        try:
            dpy.close()
        except Exception:
            pass
        if not args.keep:
            shutil.rmtree(tmp, ignore_errors=True)


def _attached_client(sess):
    def check():
        out = sess.tmux("list-clients", "-F", "#{client_name}")
        if out.returncode != 0:
            return None
        return out.stdout.strip() or None
    return check


def _socket_processes(socket):
    """tmux processes whose command line names this private socket."""
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            argv = (entry / "cmdline").read_bytes().split(b"\0")
        except (FileNotFoundError, PermissionError, OSError):
            continue
        for arg in argv:
            if arg.decode("utf-8", "replace") == socket:
                found.append(int(entry.name))
                break
    return found


if __name__ == "__main__":
    raise SystemExit(main())
