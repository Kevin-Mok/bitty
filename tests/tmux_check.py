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

Delivery determinism: each synthetic key is sent once and its asserted end state
is polled for a short grace period before at most one retry. A retry is issued
only when it cannot change the asserted end state:

  * Idempotent keys are plain rescans: entering copy mode again, Escape while
    already out of it and every test-side proof binding (`M-h`/`M-l`/`M-j`/`M-k`,
    the Alt+Right translation, `User0`, the prefix `z`) leave the same end state.
  * State-changing keys (window/pane counts, window indexes) are resent only
    after the per-press `M-z` heartbeat proves the input stream already passed
    the key. Then a resend can only replace a key whose binding never ran.
  * Keys that must not be resent at all (rename typing and the detach `d`) wait
    for a real readiness signal first: `#{client_key_table}` = `prefix` before
    the prefix `z`/`d`, and the prompt-swallowed heartbeat before rename text.
    Readiness that never appears fails the step with diagnostics.

Per-phase attempts and the keys retried are reported in the `--json` result.

Self-test (`--self-check`, private Xvfb only) proves the retry path is not
vacuous: `--drop-send PHASE=N` skips the first N key sends of PHASE, and the
self-check requires exit 0 with exactly one retry when a key is dropped once,
then exit 3 with the observed value when it is dropped through its one retry.

Usage:
  xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 tests/tmux.sh [--plain] [--json]
  xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 tests/tmux_check.py --self-check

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
    # A single retry is enough: a lost synthetic key is rare, and a second miss
    # must surface as a failure instead of being masked by more retries.
    RETRY_GRACE_S = 1.5
    DEADLINE_S = 5.0
    # A fired heartbeat is one tmux round trip; the command prompt swallows it,
    # so a shorter bound is enough to decide "prompt open".
    PROMPT_GRACE_S = 0.6

    def __init__(self, tmp, socket, env, plain):
        self.tmp = tmp
        self.socket = socket
        self.env = env
        self.plain = plain
        self.steps = {}
        self.phase = "start"
        self.delivery = {}
        self.drops = {}
        self.hb_log = tmp / "heartbeat.log"
        self.hb_target = 0
        self.dpy = None
        self.window = None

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

    def wait_binding(self, key, needle, deadline_s=3.0):
        """Wait until the server really holds this test-side root binding."""

        def check():
            out = self.tmux("list-keys", "-T", "root")
            if out.returncode != 0:
                return None
            for line in out.stdout.splitlines():
                if key in line and needle in line:
                    return True
            return None

        if wait_for(check, deadline_s) is None:
            raise CheckFailure(
                f"[{self.phase}] test binding {key} -> {needle} never appeared")

    # ------------------------------------------------------------------
    # delivery evidence
    # ------------------------------------------------------------------

    def evidence(self):
        return self.delivery.setdefault(
            self.phase, {"attempts": 0, "retries": 0, "dropped": 0, "retried": []})

    def note_send(self):
        self.evidence()["attempts"] += 1

    def note_retry(self, label):
        ev = self.evidence()
        ev["retries"] += 1
        ev["retried"].append(label)

    def take_drop(self):
        """Self-test only: skip this key send to prove the retry path is live."""
        left = self.drops.get(self.phase, 0)
        if left <= 0:
            return False
        self.drops[self.phase] = left - 1
        self.evidence()["dropped"] += 1
        return True

    def send(self, inject):
        self.note_send()
        if not self.take_drop():
            inject()

    def record(self, label, **values):
        self.steps[label] = values

    # ------------------------------------------------------------------
    # acknowledgement: the root-bound M-z heartbeat
    # ------------------------------------------------------------------
    #
    # Two sends per probe, so one dropped heartbeat still reports. The command
    # prompt swallows M-z without buffering it, which makes the same probe the
    # prompt-readiness signal.

    def heartbeat(self):
        targets = []
        for _ in range(2):
            self.hb_target += 1
            targets.append(self.hb_target)
            send_alt(self.dpy, self.window, "z")
        return targets

    def heartbeat_count(self):
        try:
            return self.hb_log.read_bytes().count(b"x")
        except FileNotFoundError:
            return 0

    def wait_heartbeat(self, targets, deadline_s):
        first = targets[0]

        def fired():
            return True if self.heartbeat_count() >= first else None

        return wait_for(fired, deadline_s) is not None

    # ------------------------------------------------------------------
    # assertions
    # ------------------------------------------------------------------

    def observe_show(self, fmt, value):
        seen = self.show(fmt)
        return seen == value, seen, seen

    def observe_show_in(self, fmt, values):
        seen = self.show(fmt)
        return seen in values, seen, seen

    def observe_count(self, fn, count):
        seen = fn()
        matched = seen is not None and len(seen) == count
        return matched, (None if seen is None else len(seen)), seen

    def observe_proof(self, path):
        present = path.exists()
        return present, present, present

    def poll_expect(self, observe, deadline_s):
        """observe() returns (matched, displayed value, returned value)."""
        shown = [None]
        value = [None]

        def match():
            ok, shown[0], value[0] = observe()
            return value[0] if ok else None

        return wait_for(match, deadline_s), shown[0]

    def expect(self, observe, what, want_text, deadline_s=DEADLINE_S):
        got, seen = self.poll_expect(observe, deadline_s)
        if got is None:
            raise CheckFailure(
                f"[{self.phase}] {what} is {seen!r}, want {want_text}")
        return got

    def wait_show(self, fmt, value, deadline_s=DEADLINE_S):
        return self.expect(
            lambda: self.observe_show(fmt, value), f"tmux {fmt}", repr(value),
            deadline_s)

    def wait_show_in(self, fmt, values, deadline_s=DEADLINE_S):
        return self.expect(
            lambda: self.observe_show_in(fmt, values), f"tmux {fmt}",
            f"one of {values!r}", deadline_s)

    def wait_count(self, fn, count, deadline_s=DEADLINE_S, label="items"):
        return self.expect(
            lambda: self.observe_count(fn, count), f"{label} count", count,
            deadline_s)

    # ------------------------------------------------------------------
    # key presses with confirmation and at most one retry
    # ------------------------------------------------------------------

    def press(self, label, inject, observe, what=None, want_text=None,
              ack=False, retry=True, failure=None):
        """Send one key, confirm its effect, and retry once after a grace period.

        The effect must already be absent for `RETRY_GRACE_S`; a resend then
        cannot turn a fired binding into a second one, because `ack` proves the
        stream passed the key (`M-z`) and the other retried keys are idempotent
        for the asserted end state.
        """
        attempts = 1
        hb = None
        self.send(inject)
        if ack:
            hb = self.heartbeat()
        got, seen = self.poll_expect(observe, self.RETRY_GRACE_S)
        if got is None and retry:
            if ack and not self.wait_heartbeat(hb, self.RETRY_GRACE_S):
                # The whole input stream is stalled: a resend would be unverifiable.
                got, seen = self.poll_expect(
                    observe, max(0.0, self.DEADLINE_S - 2 * self.RETRY_GRACE_S))
                if got is not None:
                    return got
                raise CheckFailure(
                    f"[{self.phase}] {failure or what} (observed {seen!r}, "
                    f"no input acknowledgement, attempts={attempts})")
            self.note_retry(label)
            attempts = 2
            self.send(inject)
            got, seen = self.poll_expect(
                observe, max(0.5, self.DEADLINE_S - self.RETRY_GRACE_S))
        if got is None:
            if failure is not None:
                raise CheckFailure(
                    f"[{self.phase}] {failure} (observed {seen!r}, "
                    f"attempts={attempts})")
            raise CheckFailure(
                f"[{self.phase}] {what} is {seen!r}, want {want_text}")
        return got

    def arm_prefix(self, label, grace_s=RETRY_GRACE_S):
        """Press Ctrl+Space and wait for tmux's own armed-prefix key table.

        The next key belongs to the prefix table only while `client_key_table`
        is `prefix`; typing earlier would send it to the shell instead.
        """
        attempts = 1
        self.send(lambda: letter(self.dpy, self.window, "space", state=CTRL))
        got, seen = self.poll_expect(
            lambda: self.observe_show("#{client_key_table}", "prefix"), grace_s)
        if got is None:
            self.note_retry(label)
            attempts = 2
            self.send(lambda: letter(self.dpy, self.window, "space", state=CTRL))
            got, seen = self.poll_expect(
                lambda: self.observe_show("#{client_key_table}", "prefix"),
                self.DEADLINE_S - grace_s)
        if got is None:
            raise CheckFailure(
                f"[{self.phase}] {label} prefix never armed "
                f"(client_key_table is {seen!r}, want 'prefix'; "
                f"attempts={attempts})")

    def rename(self, label, inject_open, value):
        """Rename a window through tmux's real prompt without typing blindly.

        The prompt swallows keys, so the root-bound `M-z` heartbeat fires only
        when no prompt is open. A fired heartbeat proves the open key was lost
        (safe to press again once); a swallowed one proves the prompt is ready
        for text. Typing is never resent; a wrong name fails with diagnostics.
        """
        attempts = 1
        self.send(inject_open)
        if self.wait_heartbeat(self.heartbeat(), self.PROMPT_GRACE_S):
            # Prompt closed: the open key was dropped, so one more press is safe.
            self.note_retry(label)
            attempts = 2
            self.send(inject_open)
            if self.wait_heartbeat(self.heartbeat(), self.PROMPT_GRACE_S):
                raise CheckFailure(
                    f"[{self.phase}] {label} rename prompt never opened "
                    f"(heartbeat fired with no prompt; attempts={attempts})")
        self.note_send()
        type_text(self.dpy, self.window, value + "\r")
        self.wait_show("#{window_name}", value)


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
    # Alt+W creates a tmux window, not another Bitty tab. Counts cannot be
    # blindly resent; `ack` proves the stream passed the key before the retry.
    windows = sess.press(
        "Alt+W",
        lambda: send_alt(dpy, window, "w"),
        lambda: sess.observe_count(sess.windows, 2),
        "tmux windows after Alt+W count", "2", ack=True)
    sess.wait_show("#{window_index}", windows[1])
    sess.record("alt_w", windows=windows)

    sess.phase = "alt_n"
    # Alt+N / Alt+P move between windows and wrap.
    sess.press(
        "Alt+N", lambda: send_alt(dpy, window, "n"),
        lambda: sess.observe_show("#{window_index}", windows[0]),
        "tmux #{window_index}", repr(windows[0]), ack=True)
    sess.press(
        "Alt+P", lambda: send_alt(dpy, window, "p"),
        lambda: sess.observe_show("#{window_index}", windows[1]),
        "tmux #{window_index}", repr(windows[1]), ack=True)
    sess.record("alt_n_p", active=windows[1])

    sess.phase = "ctrl_left"
    # Ctrl+Left / Ctrl+Right keep the existing swap-window binding.
    sess.press(
        "Ctrl+Left",
        lambda: send_key(dpy, window, XK.string_to_keysym("Left"), state=CTRL),
        lambda: sess.observe_show("#{window_index}", windows[0]),
        "tmux #{window_index}", repr(windows[0]), ack=True)
    sess.press(
        "Ctrl+Right",
        lambda: send_key(dpy, window, XK.string_to_keysym("Right"), state=CTRL),
        lambda: sess.observe_show("#{window_index}", windows[1]),
        "tmux #{window_index}", repr(windows[1]), ack=True)
    sess.record("ctrl_left_right", active=windows[1])

    sess.phase = "alt_a"
    # Alt+A renames a tmux window through its real binding.
    sess.rename("Alt+A", lambda: send_alt(dpy, window, "a"), "renamed")
    sess.record("alt_a", name="renamed")

    sess.phase = "ctrl_shift_r"
    # Ctrl+Shift+R is Bitty's alternative and must translate to tmux Alt+A.
    sess.rename(
        "Ctrl+Shift+R",
        lambda: send_key(dpy, window, XK.string_to_keysym("r"),
                         state=CTRL | SHIFT),
        "renamed-alt")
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
    # A proof binding is idempotent: each retry can only add the same touch.
    for key in ("M-h", "M-l", "M-j", "M-k"):
        sess.wait_binding(key, str(nav[key]))
    for key, ch in (("M-h", "h"), ("M-l", "l"), ("M-j", "j"), ("M-k", "k")):
        sess.press(
            key, lambda ch=ch: send_alt(dpy, window, ch),
            lambda key=key: sess.observe_proof(nav[key]),
            failure=f"{key} never reached tmux's root table")
    # Alt+Right is Bitty's alternative and must arrive as tmux's M-l.
    nav["M-l"].unlink(missing_ok=True)
    sess.press(
        "Alt+Right",
        lambda: send_key(dpy, window, XK.string_to_keysym("Right"), state=ALT),
        lambda: sess.observe_proof(nav["M-l"]),
        failure="Alt+Right never translated to tmux M-l")
    sess.record("pane_keys", alt_h_l_j_k=True, alt_right="M-l")

    sess.phase = "alt_enter"
    # Alt+Enter keeps the existing split-window binding.
    sess.press(
        "Alt+Enter",
        lambda: send_key(dpy, window, XK.string_to_keysym("Return"), state=ALT),
        lambda: sess.observe_count(sess.panes, 3),
        "tmux panes after Alt+Enter count", "3", ack=True)
    sess.tmux("select-layout", "even-vertical")
    for key, ch in (("M-j", "j"), ("M-k", "k")):
        nav[key].unlink(missing_ok=True)
        sess.press(
            key, lambda ch=ch: send_alt(dpy, window, ch),
            lambda key=key: sess.observe_proof(nav[key]),
            failure=f"{key} never reached tmux's root table")
    sess.record("alt_enter_j_k", panes=3)

    sess.phase = "ctrl_a"
    # Ctrl+A keeps the no-prefix copy-mode/history binding.
    sess.press(
        "Ctrl+A", lambda: letter(dpy, window, "a", state=CTRL),
        lambda: sess.observe_show("#{pane_in_mode}", "1"),
        "tmux #{pane_in_mode}", "'1'")
    sess.press(
        "Escape", lambda: send_key(dpy, window, XK.string_to_keysym("Escape")),
        lambda: sess.observe_show("#{pane_in_mode}", "0"),
        "tmux #{pane_in_mode}", "'0'")
    sess.record("ctrl_a_copy_mode", copy_mode=True)

    sess.phase = "ctrl_shift_c"
    # Ctrl+Shift+C sends the custom ESC[99~ (tmux User0) sequence.
    copy_proof = sess.tmp / "copy.proof"
    sess.tmux("bind-key", "-n", "User0", "run-shell", "-b", f"touch {copy_proof}")
    sess.wait_binding("User0", str(copy_proof))
    sess.press(
        "Ctrl+Shift+C",
        lambda: send_key(dpy, window, XK.string_to_keysym("c"),
                         state=CTRL | SHIFT),
        lambda: sess.observe_proof(copy_proof),
        failure="Ctrl+Shift+C never delivered ESC[99~ to tmux User0")
    sess.record("ctrl_shift_c", proof=str(copy_proof))

    sess.phase = "ctrl_space"
    # Ctrl+Space keeps the private prefix and reaches the prefix key table.
    prefix_proof = sess.tmp / "prefix.proof"
    sess.arm_prefix("Ctrl+Space")
    sess.press(
        "Ctrl+Space z", lambda: letter(dpy, window, "z"),
        lambda: sess.observe_proof(prefix_proof),
        failure="Ctrl+Space prefix never reached the tmux prefix table")
    sess.record("ctrl_space_prefix", proof=str(prefix_proof))

    sess.phase = "modified"
    # Modified wheel scrolls tmux history through the existing pane bindings.
    for label, state in (("alt", ALT), ("shift", SHIFT)):
        sess.press(
            f"{label} wheel",
            lambda state=state: send_wheel(dpy, window, 4, state=state),
            lambda: sess.observe_show("#{pane_in_mode}", "1"),
            "tmux #{pane_in_mode}", "'1'")
        sess.press(
            "Escape", lambda: send_key(dpy, window, XK.string_to_keysym("Escape")),
            lambda: sess.observe_show("#{pane_in_mode}", "0"),
            "tmux #{pane_in_mode}", "'0'")
        sess.record(f"{label}_wheel", copy_mode=True)

    sess.phase = "ordinary"
    # Ordinary wheel still reaches the mouse-aware tmux client.
    sess.press(
        "wheel", lambda: send_wheel(dpy, window, 4, state=0),
        lambda: sess.observe_show("#{pane_in_mode}", "1"),
        "tmux #{pane_in_mode}", "'1'")
    sess.press(
        "Escape", lambda: send_key(dpy, window, XK.string_to_keysym("Escape")),
        lambda: sess.observe_show("#{pane_in_mode}", "0"),
        "tmux #{pane_in_mode}", "'0'")
    sess.record("plain_wheel", copy_mode=True)

    sess.phase = "alt_q"
    # Alt+Q keeps the existing kill-pane binding.
    before = sess.panes() or []
    sess.press(
        "Alt+Q", lambda: send_alt(dpy, window, "q"),
        lambda: sess.observe_count(sess.panes, len(before) - 1),
        "tmux panes after Alt+Q count", str(len(before) - 1), ack=True)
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
    parser.add_argument("--self-check", action="store_true",
                        help="prove the retry path with a synthetic dropper (private Xvfb only)")
    parser.add_argument("--drop-send", action="append", default=[], metavar="PHASE=N",
                        help="self-test only: skip the first N key sends of PHASE")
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
    if args.self_check:
        return run_self_check(args)

    drops = {}
    for spec in args.drop_send:
        phase, sep, count = spec.partition("=")
        if not sep or not phase or not count.isdigit():
            print(f"[usage] --drop-send needs PHASE=N, got {spec!r}", file=sys.stderr)
            return EXIT_USAGE
        drops[phase] = int(count)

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
    sess.drops = drops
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
        sess.dpy = dpy
        sess.window = window
        child = pty_child(bitty.pid)
        if child is None:
            raise CheckFailure("tmux client child on a PTY never appeared")
        if wait_for(_attached_client(sess), 6.0) is None:
            raise CheckFailure("private tmux client never attached")

        # Test-only bindings prove the exact forwarded keys; every binding under
        # test otherwise comes from the owner's real configuration.
        sess.tmux("bind-key", "-n", "User0", "run-shell", "-b", f"touch {tmp / 'copy.proof'}")
        sess.tmux("bind-key", "z", "run-shell", "-b", f"touch {tmp / 'prefix.proof'}")
        # The M-z heartbeat is the delivery acknowledgement: a later key in the
        # same FIFO input stream proves tmux already processed the key before it.
        # A swallowed heartbeat also proves the command prompt is open.
        sess.tmux("bind-key", "-n", "M-z", "run-shell", "-b",
                  f"printf x >> {sess.hb_log}")
        sess.wait_binding("M-z", str(sess.hb_log))
        # tmux treats a focus report followed by another key within
        # assume-paste-time (500 ms default) as a paste and forwards the key to
        # the pane instead of its bindings. Bitty sends real focus reports, and
        # Xvfb delivers a focus transition with the first synthetic key, so the
        # heuristic would swallow the first shortcut. It is orthogonal to the
        # bindings under test; disable it for this private server only.
        sess.tmux("set-option", "-g", "assume-paste-time", "0")

        check_tmux(dpy, window, sess, child)

        # Ctrl+Space then d detaches; the client exit closes Bitty's last shell.
        # `d` is resent never: the prefix must be armed first, then one send.
        sess.phase = "detach"
        sess.arm_prefix("detach")
        sess.send(lambda: letter(dpy, window, "d"))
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

        result["delivery"] = sess.delivery
        result["clean_first_try"] = all(
            entry["retries"] == 0 for entry in sess.delivery.values())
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
        result["delivery"] = sess.delivery
        result["clean_first_try"] = all(
            entry["retries"] == 0 for entry in sess.delivery.values())
        prefix = "[fail]" if args.plain else "❌"
        print(f"{prefix} {exc}", file=sys.stderr)
        if args.json:
            print(json.dumps(result, sort_keys=True))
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


def run_self_check(args):
    """Prove the retry path with a synthetic dropper (self-test only).

    Run the whole acceptance twice on this private display. The first run drops
    only the Alt+W key, so the heartbeat acknowledgement must authorize exactly
    one retry and the run must pass with attempts=2. The second drops both
    sends, so that step must fail with the observed window count instead of
    being silently retried forever.
    """
    scenarios = (
        ("alt_w=1", EXIT_OK, "one dropped send"),
        ("alt_w=2", EXIT_FAIL, "send and retry both dropped"),
    )
    report = {"ok": True, "scenarios": []}
    for drop, want_rc, note in scenarios:
        cmd = [
            sys.executable, str(Path(__file__).resolve()),
            "--json", "--drop-send", drop,
            "--binary", args.binary, "--tmux-conf", args.tmux_conf,
            "--hold-ms", str(args.hold_ms),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        payload = None
        for line in proc.stdout.splitlines():
            line = line.strip()
            if line.startswith("{"):
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    payload = None
        delivery = (payload or {}).get("delivery", {}).get("alt_w", {})
        dropped = int(drop.split("=")[1])
        passed = (
            proc.returncode == want_rc
            and delivery.get("attempts") == 2
            and delivery.get("retries") == 1
            and delivery.get("dropped") == dropped
        )
        scenario = {
            "drop": drop,
            "note": note,
            "returncode": proc.returncode,
            "want_returncode": want_rc,
            "alt_w": delivery,
            "ok": passed,
        }
        if payload and payload.get("error"):
            scenario["error"] = payload["error"]
        if not passed:
            scenario["stderr"] = proc.stderr.strip()[-300:]
            report["ok"] = False
        report["scenarios"].append(scenario)

    if args.json:
        print(json.dumps(report, sort_keys=True))
    else:
        prefix = "[self-check]" if args.plain else "🧪"
        for scenario in report["scenarios"]:
            state = "ok" if scenario["ok"] else "FAIL"
            print(f"{prefix} {scenario['drop']}: rc {scenario['returncode']} "
                  f"(want {scenario['want_returncode']}), "
                  f"attempts {scenario['alt_w'].get('attempts')}, "
                  f"retries {scenario['alt_w'].get('retries')} -> {state}")
            if scenario.get("error"):
                print(f"{prefix}   error: {scenario['error']}")
        print(f"{prefix} retry path {'proven' if report['ok'] else 'BROKEN'}")
    return EXIT_OK if report["ok"] else EXIT_FAIL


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
