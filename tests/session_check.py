#!/usr/bin/env python3
"""Shell card acceptance: interactive Fish starts, accepts input, exits and reaps.

Runs only on a private Xvfb display (the shared desktop is refused). It starts
Bitty's session demo and checks:

  * the ARGB window opens on the private display;
  * Bitty spawns an interactive shell child whose stdin is a PTY slave;
  * bytes typed into Bitty's stdin reach the PTY and Fish runs them (a nonce
    file appears), so input is real, not a synthetic self-test;
  * Bitty exits 0, the shell child is reaped (no orphan) and the window closes;
  * the same holds when the demo hold expires without typed input;
  * the spawned shell inherits `BITTY_GRAPHICS=1` outside tmux, and a Bitty
    launched with `TMUX` set exports `BITTY_GRAPHICS=0` even when `1` was
    inherited, so Banger never advertises image support inside tmux;
  * non-vacuity: `/bin/true` never opens a window, and `BITTY_SHELL=/bin/true`
    never yields an interactive child.

Usage:
  xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/session_check.py [--plain] [--json]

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

from Xlib import X, display  # noqa: E402

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_FAIL = 3
EXIT_REFUSED = 4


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
    """Return (comm, ppid) or None when the process is gone."""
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


def interactive_child(pid):
    """Direct child running an interactive shell on a PTY slave, or None."""
    for child in children(pid):
        stat = proc_stat(child)
        if stat is None or stat[1] != pid:
            continue
        comm, _ = stat
        try:
            tty = os.readlink(f"/proc/{child}/fd/0")
            raw_argv0 = Path(f"/proc/{child}/cmdline").read_bytes().split(b"\0")[0]
            argv0 = Path(raw_argv0.decode("utf-8", "replace")).name
        except (FileNotFoundError, PermissionError, IndexError):
            continue
        if "/dev/pts/" in tty and (argv0 == "fish" or comm.startswith("fish")):
            return child
    return None


def child_env(pid):
    """The child's environment as a dict, or None when it cannot be read."""
    try:
        raw = Path(f"/proc/{pid}/environ").read_bytes()
    except (FileNotFoundError, PermissionError):
        return None
    env = {}
    for entry in raw.split(b"\0"):
        if not entry or b"=" not in entry:
            continue
        key, value = entry.split(b"=", 1)
        env[key.decode("utf-8", "replace")] = value.decode("utf-8", "replace")
    return env


def fail(message, plain):
    prefix = "[fail]" if plain else "❌"
    print(f"{prefix} {message}", file=sys.stderr)
    return EXIT_FAIL


def start_bitty(binary, env, log_path, hold_ms, shell=None):
    run_env = dict(env)
    run_env["BITTY_SESSION_DEMO_MS"] = str(hold_ms)
    if shell is not None:
        run_env["BITTY_SHELL"] = shell
    return subprocess.Popen(
        [str(binary)],
        env=run_env,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=open(log_path, "w", encoding="utf-8"),
    )


def wait_for(test, deadline_s, step_s=0.02):
    deadline = time.monotonic() + deadline_s
    while time.monotonic() < deadline:
        value = test()
        if value is not None:
            return value
        time.sleep(step_s)
    return None


def stop_case(bitty, seen_children):
    if bitty.poll() is None:
        bitty.terminate()
        try:
            bitty.wait(timeout=3)
        except subprocess.TimeoutExpired:
            bitty.kill()
            bitty.wait(timeout=3)
    for child in seen_children:
        stat = proc_stat(child)
        if stat is not None and stat[1] == bitty.pid:
            try:
                os.kill(child, signal.SIGKILL)
            except ProcessLookupError:
                pass
    try:
        bitty.stdin.close()
    except Exception:
        pass


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check Bitty's interactive PTY session on a private Xvfb display.",
        epilog="example: xvfb-run -a env BITTY_BENCH_PRIVATE_X=1 python3 tests/session_check.py",
    )
    parser.add_argument("--binary", default=str(ROOT / "target" / "bitty"),
                        help="Bitty executable (default: target/bitty)")
    parser.add_argument("--hold-ms", type=int, default=20000,
                        help="typed-exit demo lifetime (default: 20000)")
    parser.add_argument("--expiry-ms", type=int, default=1200,
                        help="hold-expiry demo lifetime (default: 1200)")
    parser.add_argument("--skip-nonvacuity", action="store_true",
                        help="skip the /bin/true negative cases")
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
    tmp = Path(tempfile.mkdtemp(prefix="bitty-session-"))
    dpy = display.Display()
    result = {"ok": False, "steps": {}, "error": None}
    seen = []
    bitty = None
    try:
        # 1. Typed input: stdin bytes must reach Fish and run a command.
        proof = tmp / "typed-proof"
        bitty = start_bitty(binary, env, tmp / "typed.log", args.hold_ms)
        window = wait_for(lambda: find_bitty(dpy.screen().root), 4.0)
        if window is None:
            if bitty.poll() is not None:
                return fail(f"Bitty exited before opening a window ({bitty.returncode})", args.plain)
            return fail("Bitty window never appeared", args.plain)
        result["steps"]["window"] = True

        child = wait_for(lambda: interactive_child(bitty.pid), 5.0)
        if child is None:
            if bitty.poll() is not None:
                return fail(f"Bitty exited before spawning a shell ({bitty.returncode})", args.plain)
            return fail("interactive Fish child on a PTY never appeared", args.plain)
        seen.append(child)
        result["steps"]["interactive_shell"] = {"pid": child,
                                                "tty": os.readlink(f"/proc/{child}/fd/0")}

        # Read the environment now, while the shell is definitely alive: a fast
        # Fish exit removes /proc/<pid>/environ, so `exit` must stay untyped
        # until every environment assertion has run.
        env_of_child = wait_for(lambda: child_env(child), 1.0)
        if env_of_child is None:
            return fail(f"could not read the shell {child} environment", args.plain)
        if env_of_child.get("BITTY_GRAPHICS") != "1":
            return fail(
                f"shell BITTY_GRAPHICS={env_of_child.get('BITTY_GRAPHICS')!r}, want '1'",
                args.plain,
            )
        if "TMUX" in env_of_child:
            return fail("shell inherited TMUX outside tmux", args.plain)
        result["steps"]["graphics_export"] = env_of_child["BITTY_GRAPHICS"]

        assert bitty.stdin is not None
        bitty.stdin.write(f"touch {proof}\n".encode())
        bitty.stdin.flush()
        if wait_for(lambda: proof.exists() or None, 5.0) is None:
            return fail("typed input never ran in the shell (no proof file)", args.plain)
        result["steps"]["typed_input"] = str(proof)

        bitty.stdin.write(b"exit\n")
        bitty.stdin.flush()
        status = bitty.wait(timeout=10)
        if status != 0:
            return fail(f"Bitty exit status {status}, want 0", args.plain)
        if proc_stat(child) is not None:
            return fail(f"shell child {child} still alive after exit (orphan)", args.plain)
        if find_bitty(dpy.screen().root) is not None:
            return fail("Bitty window still mapped after exit", args.plain)
        result["steps"]["typed_exit"] = True

        # 2. Hold expiry: teardown must reap the shell without typed input.
        bitty = start_bitty(binary, env, tmp / "expiry.log", args.expiry_ms)
        window = wait_for(lambda: find_bitty(dpy.screen().root), 4.0)
        if window is None:
            return fail("Bitty window never appeared for the expiry run", args.plain)
        child = wait_for(lambda: interactive_child(bitty.pid), 4.0)
        if child is None:
            return fail("interactive Fish child never appeared for the expiry run", args.plain)
        seen.append(child)
        status = bitty.wait(timeout=10)
        if status != 0:
            return fail(f"expiry run exit status {status}, want 0", args.plain)
        if proc_stat(child) is not None:
            return fail(f"expiry run left shell child {child} alive (orphan)", args.plain)
        if find_bitty(dpy.screen().root) is not None:
            return fail("expiry run left the window mapped", args.plain)
        result["steps"]["hold_expiry"] = True

        # 3. Nested tmux: an inherited BITTY_GRAPHICS=1 must not leak.
        nested = dict(env)
        nested["TMUX"] = "/tmp/bitty-session-tmux,1,0"
        nested["BITTY_GRAPHICS"] = "1"
        bitty = start_bitty(binary, nested, tmp / "nested.log", args.hold_ms)
        window = wait_for(lambda: find_bitty(dpy.screen().root), 4.0)
        if window is None:
            return fail("Bitty window never appeared for the tmux run", args.plain)
        child = wait_for(lambda: interactive_child(bitty.pid), 4.0)
        if child is None:
            return fail("interactive Fish child never appeared for the tmux run", args.plain)
        seen.append(child)
        env_of_child = wait_for(lambda: child_env(child), 1.0)
        if env_of_child is None:
            return fail(f"could not read the shell {child} environment", args.plain)
        if env_of_child.get("BITTY_GRAPHICS") == "1":
            return fail("shell inside tmux inherited BITTY_GRAPHICS=1", args.plain)
        result["steps"]["tmux_graphics"] = env_of_child.get("BITTY_GRAPHICS")
        assert bitty.stdin is not None
        bitty.stdin.write(b"exit\n")
        bitty.stdin.flush()
        status = bitty.wait(timeout=10)
        if status != 0:
            return fail(f"tmux run exit status {status}, want 0", args.plain)
        if proc_stat(child) is not None:
            return fail(f"tmux run left shell child {child} alive (orphan)", args.plain)

        if not args.skip_nonvacuity:
            # 4. A binary that never opens a window must fail the check.
            bitty = start_bitty(Path("/bin/true"), env, tmp / "true.log", 2000)
            status = bitty.wait(timeout=5)
            if status != 0:
                return fail(f"/bin/true exit status {status}, want 0", args.plain)
            if find_bitty(dpy.screen().root) is not None:
                return fail("/bin/true somehow produced a Bitty window", args.plain)
            result["steps"]["true_binary_rejected"] = True

            # 5. A shell that is not interactive must not produce a PTY child.
            bitty = start_bitty(binary, env, tmp / "noninteractive.log", 2000, shell="/bin/true")
            child = wait_for(lambda: interactive_child(bitty.pid), 2.0)
            if child is not None:
                return fail(f"BITTY_SHELL=/bin/true produced interactive child {child}", args.plain)
            status = bitty.wait(timeout=6)
            if status != 0:
                return fail(f"non-interactive shell run exit status {status}, want 0", args.plain)
            result["steps"]["noninteractive_shell_rejected"] = True

        result["ok"] = True
        if args.json:
            print(json.dumps(result, sort_keys=True))
        elif args.plain:
            print("[ok] Fish session starts, accepts typed input, exits and reaps cleanly")
        else:
            print("✅ Fish session starts, accepts typed input, exits and reaps cleanly")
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
            for name in ("typed.log", "expiry.log", "nested.log", "true.log", "noninteractive.log"):
                (tmp / name).unlink(missing_ok=True)
            for leftover in tmp.glob("*"):
                leftover.unlink(missing_ok=True)
            tmp.rmdir()


if __name__ == "__main__":
    raise SystemExit(main())
