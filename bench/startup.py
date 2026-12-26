#!/usr/bin/env python3
"""Bitty startup benchmark: private-Xvfb-only measurement harness.

Measures time from terminal spawn to a *visible, responsive* shell prompt for
Kitty, st and Bitty. A window that maps but never renders text is a blank-window
false positive and is rejected.

Safety:
  * measurement and input injection run only on a local Xvfb display;
  * the X11 socket must be owned by an Xvfb process, and
    ``BITTY_BENCH_PRIVATE_X=1`` (set by ``scripts/bench --xvfb``) or an Xvfb
    vendor string is also required;
  * input is sent with a window-directed event to one window verified by exact
    PID plus exact title; never a global event;
  * each sample gets a private HOME and a private tmux server name;
  * no automated path measures the real desktop. ``--real-desktop`` is a
    documented manual mode only and this tool refuses to run it.
"""

from __future__ import annotations

import argparse
import atexit
import json
import math
import os
import random
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = ROOT / "bench"
PROBE_SRC = BENCH_DIR / "probe.c"
PROBE_BIN = ROOT / "target" / "bench" / "probe"

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_REFUSED = 4
EXIT_BLANK = 5
EXIT_MISSING = 6
EXIT_UNRESPONSIVE = 7
EXIT_NO_FISH = 8

TERMINALS = ("kitty", "st", "bitty")

# Matched appearance: every terminal gets the desktop window size and font
# baseline, so the release gate compares rendering work, not configuration.
WINDOW_WIDTH = 960
WINDOW_HEIGHT = 600
FONT_FAMILY = "Hack Nerd Font Mono"
FONT_SIZE_PT = 19
BITTY_BIN = ROOT / "target" / "bitty"

_active: list[tuple[int, str]] = []


# --------------------------------------------------------------------------
# private-display guard
# --------------------------------------------------------------------------


def display_number(display: str | None = None) -> int | None:
    value = os.environ.get("DISPLAY", "") if display is None else display
    if not value:
        return None
    if ":" not in value:
        return None
    tail = value.rsplit(":", 1)[1]
    tail = tail.split(".", 1)[0]
    if not tail.isdigit():
        return None
    return int(tail)


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text(errors="replace")
    except OSError:
        return None


def xvfb_pid_for_display(num: int) -> int | None:
    """Return the PID of the local Xvfb holding /tmp/.X11-unix/X<num>."""
    if num is None:
        return None
    suffix = f"/X{num}"
    inodes: set[str] = set()
    for line in (_read("/proc/net/unix") or "").splitlines():
        if suffix not in line:
            continue
        path = line[line.index(suffix):]
        if path != suffix and path[0:1] not in ("\n", " "):
            # /X9 must not match /X99.
            continue
        fields = line.split()
        if len(fields) >= 8 and fields[6].isdigit():
            inodes.add(fields[6])
    if not inodes:
        return None
    wanted = {f"socket:[{inode}]" for inode in inodes}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        comm = (_read(f"/proc/{entry}/comm") or "").strip()
        if comm != "Xvfb":
            continue
        fd_dir = f"/proc/{entry}/fd"
        try:
            fds = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in fds:
            try:
                target = os.readlink(f"{fd_dir}/{fd}")
            except OSError:
                continue
            if target in wanted:
                return int(entry)
    return None


def _vendor(display: str) -> str:
    try:
        out = subprocess.run(
            ["xdpyinfo", "-display", display],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    for line in out.splitlines():
        if line.startswith("vendor string:"):
            return line.split(":", 1)[1].strip()
    return ""


def check_private_display(display: str | None = None) -> tuple[bool, str]:
    """Return (ok, reason). Never opens a display owned by a non-Xvfb server."""
    value = os.environ.get("DISPLAY", "") if display is None else display
    if not value:
        return False, "refusing: DISPLAY is unset; automated bench runs only on a private Xvfb display"
    num = display_number(value)
    if num is None:
        return False, f"refusing: cannot parse a local display from DISPLAY={value}; private Xvfb required"
    server_pid = xvfb_pid_for_display(num)
    if server_pid is None:
        return (
            False,
            f"refusing: DISPLAY={value} is not served by a local Xvfb process; "
            "refusing to observe or inject input (run: scripts/bench --xvfb ...)",
        )
    if os.environ.get("BITTY_BENCH_PRIVATE_X") == "1":
        return True, f"private Xvfb display {value} (pid {server_pid})"
    vendor = _vendor(value)
    if "Xvfb" in vendor:
        return True, f"private Xvfb display {value} (pid {server_pid}, vendor {vendor})"
    return (
        False,
        f"refusing: DISPLAY={value} vendor is not Xvfb ({vendor or 'unknown'}) and "
        "BITTY_BENCH_PRIVATE_X=1 is not set; refusing to observe or inject input "
        "(run: scripts/bench --xvfb ...)",
    )


# --------------------------------------------------------------------------
# probe build
# --------------------------------------------------------------------------


def find_cc() -> str:
    for env_name in ("BITTY_BENCH_CC", "BLOOD_CC"):
        value = os.environ.get(env_name)
        if value and Path(value).is_file():
            return value
    clang = shutil.which("clang")
    if clang:
        return clang
    candidates = sorted(
        (str(p) for p in Path("/usr/lib").glob("llvm-*/bin/clang")),
        key=lambda p: [int(x) for x in p.split("llvm-")[-1].split("/")[0].split("-") if x.isdigit()] or [0],
    )
    if candidates:
        return candidates[-1]
    raise RuntimeError("error: clang 16+ not found; install clang or set BITTY_BENCH_CC")


def build_probe(force: bool = False) -> Path:
    if not PROBE_SRC.is_file():
        raise RuntimeError(f"error: missing {PROBE_SRC}")
    PROBE_BIN.parent.mkdir(parents=True, exist_ok=True)
    if (
        not force
        and PROBE_BIN.is_file()
        and PROBE_BIN.stat().st_mtime >= PROBE_SRC.stat().st_mtime
    ):
        return PROBE_BIN
    cc = find_cc()
    cmd = [
        cc,
        "-O2",
        "-Wall",
        "-Wextra",
        "-o",
        str(PROBE_BIN),
        str(PROBE_SRC),
        "-lX11",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not PROBE_BIN.is_file():
        raise RuntimeError(
            "error: probe compile failed "
            f"(exit {proc.returncode}):\n{proc.stderr.strip()}"
        )
    if proc.stderr.strip():
        sys.stderr.write(proc.stderr)
    return PROBE_BIN


# --------------------------------------------------------------------------
# process isolation and cleanup
# --------------------------------------------------------------------------


def _pid_cmdline(pid: int) -> str:
    raw = _read(f"/proc/{pid}/cmdline") or ""
    return raw.replace("\0", " ").strip()


def _terminate(pid: int, needle: str) -> None:
    """Kill only a PID we started, re-checked by its command line."""
    cmdline = _pid_cmdline(pid)
    if needle not in cmdline:
        return
    own_group = False
    try:
        own_group = os.getpgid(pid) == pid
    except OSError:
        pass
    try:
        if own_group:
            os.killpg(pid, signal.SIGTERM)
        else:
            os.kill(pid, signal.SIGTERM)
    except OSError:
        return
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if not Path(f"/proc/{pid}").exists():
            return
        time.sleep(0.02)
    try:
        if own_group:
            os.killpg(pid, signal.SIGKILL)
        else:
            os.kill(pid, signal.SIGKILL)
    except OSError:
        pass


def _cleanup(signum: int | None = None) -> None:
    if os.environ.get("BITTY_BENCH_DEBUG"):
        sys.stderr.write(f"cleanup(signal={signum}) active={_active}\n")
    for pid, needle in list(_active):
        _terminate(pid, needle)
        _active.remove((pid, needle))
    if signum is not None:
        sys.exit(128 + signum)


def _install_cleanup() -> None:
    atexit.register(_cleanup)
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT):
        try:
            signal.signal(sig, lambda s, _frame: _cleanup(s))
        except (OSError, ValueError):
            pass


def sample_env(home: Path, socket_name: str) -> dict[str, str]:
    """Environment for one measured terminal: private HOME and tmux only."""
    private = Path(home).resolve()
    private.mkdir(parents=True, exist_ok=True)
    (private / ".config").mkdir(exist_ok=True)
    (private / ".local" / "state").mkdir(parents=True, exist_ok=True)
    (private / ".cache").mkdir(exist_ok=True)
    tmp = private / "tmp"
    tmp.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    env.update(
        {
            "HOME": str(private),
            "XDG_CONFIG_HOME": str(private / ".config"),
            "XDG_DATA_HOME": str(private / ".local" / "share"),
            "XDG_STATE_HOME": str(private / ".local" / "state"),
            "XDG_CACHE_HOME": str(private / ".cache"),
            "TMPDIR": str(tmp),
            "TERM": "xterm-256color",
            "BITTY_BENCH_TMUX_SERVER": socket_name,
            "TMUX_TMPDIR": str(tmp),
        }
    )
    if not socket_name.startswith("bitty-bench-"):
        raise ValueError("tmux server name must be private to this bench run")
    return env


# --------------------------------------------------------------------------
# terminal commands
# --------------------------------------------------------------------------


def fish_title_function(title: str) -> str:
    if not _safe_token(title):
        raise ValueError("unsafe title")
    return f"function fish_title; echo {title}; end"


def fish_prompt_function(nonce: str) -> str:
    """Write the per-run nonce from fish_prompt, so it proves a rendered prompt."""
    if not _safe_token(nonce):
        raise ValueError("unsafe nonce")
    return (
        "function fish_prompt; "
        f"printf '%s' '{nonce}' > prompt-nonce; "
        f"echo '{nonce}' '> '; "
        "end"
    )


def _safe_token(value: str) -> bool:
    return bool(value) and all(c.isalnum() or c in "-_" for c in value)


def bitty_shell_wrapper(path: Path, title: str, nonce: str) -> None:
    """Write a shell-named Fish launcher so Bitty's tab title is the bench title.

    Bitty publishes its focused tab name as the window title, so the wrapper's
    basename must equal the exact title the probe matches. The wrapper `exec`s
    Fish with the same `-C` functions Kitty and st receive, replacing the
    process instead of adding a second shell layer.
    """
    argv = [
        "fish", "-i",
        "-C", fish_prompt_function(nonce),
        "-C", fish_title_function(title),
    ]
    body = "#!/bin/sh\nexec " + " ".join(shlex.quote(arg) for arg in argv) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    path.chmod(0o755)


def terminal_command(terminal: str, title: str, nonce: str) -> list[str]:
    shell = [
        "fish", "-i",
        "-C", fish_prompt_function(nonce),
        "-C", fish_title_function(title),
    ]
    if terminal == "kitty":
        return [
            shutil.which("kitty") or "kitty",
            "--title", title,
            "-o", f"initial_window_width={WINDOW_WIDTH}",
            "-o", f"initial_window_height={WINDOW_HEIGHT}",
            "-o", f"font_family={FONT_FAMILY}",
            "-o", f"font_size={FONT_SIZE_PT}",
            "-o", "confirm_os_window_close=0",
            *shell,
        ]
    if terminal == "st":
        return [
            shutil.which("st") or "st",
            "-t", title,
            "-f", f"{FONT_FAMILY}:pixelsize={FONT_SIZE_PT}",
            "-g", "60x18",
            "-e", *shell,
        ]
    if terminal == "bitty":
        return [str(BITTY_BIN)]
    raise ValueError(f"unknown terminal: {terminal}")


def terminal_env(terminal: str, env: dict[str, str], work: Path, title: str,
                 nonce: str) -> None:
    """Apply the per-terminal environment a measured launch needs."""
    if terminal != "bitty":
        return
    bin_dir = work / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    wrapper = bin_dir / title
    bitty_shell_wrapper(wrapper, title, nonce)
    env.update(
        {
            "BITTY_SESSION_DEMO_MS": "30000",
            "BITTY_SHELL": str(wrapper),
            "BITTY_WINDOW_WIDTH": str(WINDOW_WIDTH),
            "BITTY_WINDOW_HEIGHT": str(WINDOW_HEIGHT),
        }
    )


def terminal_available(terminal: str) -> bool:
    if terminal == "bitty":
        return BITTY_BIN.is_file() and os.access(BITTY_BIN, os.X_OK)
    return shutil.which(terminal) is not None


# --------------------------------------------------------------------------
# measurement
# --------------------------------------------------------------------------


def run_probe(probe: Path, title: str, pid: int, start_ns: int, timeout_ms: int,
              nonce_path: Path) -> tuple[int, dict | None, str]:
    cmd = [
        str(probe),
        "--title", title,
        "--pid", str(pid),
        "--start-ns", str(start_ns),
        "--timeout-ms", str(timeout_ms),
        "--poll-us", "5000",
        "--nonce-file", str(nonce_path),
        "--type-text", "touch typed-proof",
    ]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    _active.append((proc.pid, "probe"))
    try:
        stdout, stderr = proc.communicate(
            timeout=max(10, timeout_ms / 1000 + 10)
        )
    except subprocess.TimeoutExpired:
        _terminate(proc.pid, "probe")
        stdout, stderr = proc.communicate()
    finally:
        try:
            _active.remove((proc.pid, "probe"))
        except ValueError:
            pass
    payload = None
    for line in reversed(stdout.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                payload = None
            if payload is not None:
                break
    code = proc.returncode if proc.returncode is not None else EXIT_MISSING
    return code, payload, stderr.strip()


def wait_for_text(path: Path, want: str, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if path.is_file() and path.read_text(errors="replace").strip() == want:
                return True
        except OSError:
            pass
        time.sleep(0.02)
    return False


def wait_for_file(path: Path, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file():
            return True
        time.sleep(0.02)
    return False


def run_sample(probe: Path, terminal: str, index: int, run_id: str,
               timeout_ms: int, keep_logs: bool) -> dict:
    title = f"bitty-bench-{terminal}-{run_id}-{index}"
    nonce = f"BITTY-{run_id}-{terminal}-{index}"
    socket_name = f"bitty-bench-{run_id}-{index}"
    work = Path(tempfile.mkdtemp(prefix=f"bitty-bench-{terminal}-{index}-"))
    home = work / "home"
    env = sample_env(home, socket_name)
    if terminal == "kitty":
        env["LIBGL_ALWAYS_SOFTWARE"] = "1"
    terminal_env(terminal, env, work, title, nonce)
    logs = work / "terminal.log"
    prompt_nonce_path = home / "prompt-nonce"
    typed_proof_path = home / "typed-proof"
    cmd = terminal_command(terminal, title, nonce)
    start_ns = time.monotonic_ns()
    with open(logs, "wb") as log:
        proc = subprocess.Popen(
            cmd,
            env=env,
            cwd=str(home),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    _active.append((proc.pid, terminal))
    probe_exit = None
    payload = None
    probe_err = ""
    prompt_file = False
    typed_proof = False
    typed_retry = False
    window_retry = False
    try:
        probe_exit, payload, probe_err = run_probe(
            probe, title, proc.pid, start_ns, timeout_ms, prompt_nonce_path
        )
        # A transient X query must not be reported as a missing window; a real
        # missing window still fails the immediate retry. Prompt timing stays
        # measured from the original terminal spawn.
        if probe_exit == EXIT_MISSING:
            probe_exit, payload, probe_err = run_probe(
                probe, title, proc.pid, start_ns, timeout_ms, prompt_nonce_path
            )
            window_retry = True
        # Keep the shell alive while it executes the typed command.
        if probe_exit == EXIT_OK:
            typed_proof = wait_for_file(typed_proof_path, 2.5)
        # A cold display can drop the first synthetic key after a fresh map;
        # re-typing is a validation retry only and never changes the timing
        # sample, which stays the first probe's prompt measurement.
        if probe_exit == EXIT_OK and not typed_proof:
            retry_exit, _retry_payload, _retry_err = run_probe(
                probe, title, proc.pid, start_ns, timeout_ms, prompt_nonce_path
            )
            if retry_exit == EXIT_OK:
                typed_retry = True
                typed_proof = wait_for_file(typed_proof_path, 2.5)
        prompt_file = wait_for_text(prompt_nonce_path, nonce, 0.5)
    finally:
        _terminate(proc.pid, terminal)
        try:
            _active.remove((proc.pid, terminal))
        except ValueError:
            pass

    responsive = bool(payload and payload.get("responsive")) and typed_proof
    row = {
        "terminal": terminal,
        "sample": index,
        "title": title,
        "nonce": nonce,
        "pid": proc.pid,
        "probe_exit": probe_exit,
        "blank": True,
        "responsive": responsive,
        "prompt_nonce": prompt_file,
        "typed_proof": typed_proof,
        "typed_retry": typed_retry,
        "window_retry": window_retry,
        "map_ms": None,
        "prompt_ms": None,
        "content_pixels": None,
        "content_rows": None,
        "distinct_colors": None,
        "home": str(home),
        "log": str(logs) if keep_logs else None,
    }
    if payload is not None:
        if payload.get("map_ns") is not None:
            row["map_ms"] = round((payload["map_ns"] - start_ns) / 1e6, 2)
        if payload.get("prompt_ns") is not None:
            row["prompt_ms"] = round((payload["prompt_ns"] - start_ns) / 1e6, 2)
        row["blank"] = payload.get("blank")
        row["content_pixels"] = payload.get("content_pixels")
        row["content_rows"] = payload.get("content_rows")
        row["distinct_colors"] = payload.get("distinct_colors")
    if probe_exit != EXIT_OK or not prompt_file or not responsive:
        detail = probe_err or (payload or {}).get("reason", "")
        if probe_exit == EXIT_OK and not prompt_file:
            detail = "prompt nonce file missing or mismatched"
        elif probe_exit == EXIT_OK and not responsive:
            detail = "typed proof file was not created (shell not responsive)"
        row["error"] = detail
        if keep_logs and logs.is_file():
            tail = logs.read_text(errors="replace").splitlines()[-10:]
            row["terminal_log_tail"] = tail
            row["log"] = str(logs)
    else:
        # Keep raw output local, but do not retain full home dirs on success.
        shutil.rmtree(work, ignore_errors=True)
        row["log"] = None
    return row


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("empty percentile")
    index = max(0, min(len(ordered) - 1, math.ceil(fraction * len(ordered)) - 1))
    return ordered[index]


def summarize(samples: list[dict]) -> dict:
    summary: dict = {}
    for terminal in sorted({row["terminal"] for row in samples}):
        rows = [r for r in samples if r["terminal"] == terminal]
        good = [
            r for r in rows
            if r["prompt_ms"] is not None and not r["blank"]
            and r["responsive"] and r["prompt_nonce"]
        ]
        entry = {
            "samples": len(rows),
            "valid": len(good),
            "rejected": len(rows) - len(good),
        }
        if good:
            prompts = [r["prompt_ms"] for r in good]
            maps = [r["map_ms"] for r in good if r["map_ms"] is not None]
            entry.update(
                {
                    "median_prompt_ms": round(percentile(prompts, 0.5), 2),
                    "p95_prompt_ms": round(percentile(prompts, 0.95), 2),
                    "min_prompt_ms": round(min(prompts), 2),
                    "max_prompt_ms": round(max(prompts), 2),
                    "median_map_ms": round(percentile(maps, 0.5), 2) if maps else None,
                }
            )
        summary[terminal] = entry
    return summary


def print_table(samples: list[dict], summary: dict, json_path: Path, plain: bool) -> None:
    tag = "[bench]" if plain else "⏱"
    print(f"{tag} display {os.environ.get('DISPLAY')} (private Xvfb)")
    print(f"{tag} term      n  map_ms  prompt_ms  content  responsive  blank")
    for row in samples:
        print(
            "  {term:8s} {n:2d} {mapv:>7} {prom:>10} {pix:>8} {resp:>11} {blank:>5}".format(
                term=row["terminal"],
                n=row["sample"],
                mapv="-" if row["map_ms"] is None else f"{row['map_ms']:.1f}",
                prom="-" if row["prompt_ms"] is None else f"{row['prompt_ms']:.1f}",
                pix="-" if row["content_pixels"] is None else row["content_pixels"],
                resp="-" if row["responsive"] is None else row["responsive"],
                blank="-" if row["blank"] is None else row["blank"],
            )
        )
    for terminal, entry in summary.items():
        if entry["valid"]:
            print(
                f"{tag} {terminal}: median {entry['median_prompt_ms']}ms "
                f"p95 {entry['p95_prompt_ms']}ms "
                f"({entry['valid']}/{entry['samples']} valid, "
                f"{entry['rejected']} rejected)"
            )
        else:
            print(f"{tag} {terminal}: no valid samples ({entry['rejected']} rejected)")
    print(f"{tag} raw results {json_path}")


def default_json_path() -> Path:
    stamp = time.strftime("%Y%m%dT%H%M%S")
    return ROOT / ".harness" / "bitty" / "bench" / f"bench-{stamp}.json"


def measure(args: argparse.Namespace) -> int:
    if args.real_desktop:
        sys.stderr.write(
            "refusing: automated benchmark tooling never measures the shared desktop.\n"
            "Real-desktop measurement is a separate manual, owner-approved mode; "
            "run only Xvfb measurements here.\n"
        )
        return EXIT_REFUSED

    ok, reason = check_private_display()
    if not ok:
        sys.stderr.write(reason + "\n")
        return EXIT_REFUSED

    terminals = [t.strip() for t in args.terminals.split(",") if t.strip()]
    unknown = [t for t in terminals if t not in TERMINALS]
    if unknown:
        sys.stderr.write(f"error: unknown terminal(s): {', '.join(unknown)} (try --help)\n")
        return EXIT_USAGE
    missing = [t for t in terminals if not terminal_available(t)]
    if missing:
        sys.stderr.write(f"error: not installed: {', '.join(missing)}\n")
        return EXIT_USAGE
    if args.samples <= 0:
        sys.stderr.write("error: --samples must be positive\n")
        return EXIT_USAGE

    try:
        probe = build_probe()
    except RuntimeError as exc:
        sys.stderr.write(str(exc) + "\n")
        return EXIT_USAGE

    _install_cleanup()
    run_id = f"{os.getpid()}-{int(time.time())}"
    rng = random.Random(args.seed)
    samples: list[dict] = []
    for index in range(args.samples):
        order = list(terminals)
        rng.shuffle(order)
        for terminal in order:
            sys.stderr.write(f"measuring {terminal} sample {index + 1}/{args.samples}\n")
            samples.append(
                run_sample(
                    probe, terminal, index, run_id, args.timeout_ms, args.keep_logs
                )
            )
    _cleanup()

    summary = summarize(samples)
    json_path = Path(args.json) if args.json else default_json_path()
    json_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "display": os.environ.get("DISPLAY"),
        "private_xvfb": True,
        "samples_per_terminal": args.samples,
        "seed": args.seed,
        "probe": str(probe),
        "samples": samples,
        "summary": summary,
    }
    json_path.write_text(json.dumps(payload, indent=2) + "\n")
    if args.json_out:
        print(json.dumps(payload))
    else:
        print_table(samples, summary, json_path, args.plain)

    failures = [
        row for row in samples
        if row["probe_exit"] != EXIT_OK or row.get("error")
    ]
    if not failures:
        return EXIT_OK
    exits = {
        row["probe_exit"] if row["probe_exit"] != EXIT_OK else EXIT_UNRESPONSIVE
        for row in failures
    }
    if EXIT_REFUSED in exits:
        return EXIT_REFUSED
    if EXIT_MISSING in exits:
        return EXIT_MISSING
    if EXIT_NO_FISH in exits:
        return EXIT_NO_FISH
    if EXIT_UNRESPONSIVE in exits:
        return EXIT_UNRESPONSIVE
    return EXIT_BLANK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="bench/startup.py",
        description="Measure private-Xvfb terminal startup latency; reject blank windows.",
    )
    parser.add_argument(
        "--check-private", action="store_true",
        help="verify the current DISPLAY is a private Xvfb and exit",
    )
    parser.add_argument(
        "--smoke", action="store_true",
        help="one sample per terminal (used by the self-check)",
    )
    parser.add_argument("--samples", type=int, default=5, help="samples per terminal (default 5)")
    parser.add_argument("--terminals", default="kitty,st,bitty", help="comma list (default kitty,st,bitty)")
    parser.add_argument("--seed", type=int, default=0, help="randomized launch-order seed")
    parser.add_argument("--timeout-ms", type=int, default=8000, help="per-sample prompt timeout")
    parser.add_argument("--json", default="", help="write raw results JSON to this path")
    parser.add_argument("--json-out", action="store_true", help="print the JSON payload on stdout")
    parser.add_argument("--plain", action="store_true", help="ASCII-only output")
    parser.add_argument("--keep-logs", action="store_true", help="keep failed sample dirs and logs")
    parser.add_argument(
        "--real-desktop", action="store_true",
        help="manual mode only; automated tooling always refuses this",
    )
    parser.add_argument(
        "command", nargs="?", default="measure",
        help="measure (default); the only automated command",
    )
    args = parser.parse_args(argv)

    if args.check_private:
        ok, reason = check_private_display()
        if ok:
            print(f"ok: {reason}")
            return EXIT_OK
        sys.stderr.write(reason + "\n")
        return EXIT_REFUSED

    if args.command not in ("measure", "benchmark"):
        parser.error(f"unknown command: {args.command}")
        return EXIT_USAGE

    if args.smoke:
        args.samples = 1
    return measure(args)


if __name__ == "__main__":
    sys.exit(main())
