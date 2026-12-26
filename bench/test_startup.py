"""Tests for the Bitty startup benchmark harness.

Safety contract under test:

- automated measurement only runs on a private Xvfb display;
- input injection is refused unless the display is private;
- real-desktop measurement is never an automated path.

Run with ``scripts/bench --xvfb --self-check`` (or any
``xvfb-run -a env BITTY_BENCH_PRIVATE_X=1`` invocation).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from Xlib import X, Xatom, display

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "bench"
STARTUP = BENCH / "startup.py"
BENCH_SCRIPT = ROOT / "scripts" / "bench"
PROBE = ROOT / "target" / "bench" / "probe"


def load_startup():
    """Import bench/startup.py without installing it as a package."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("bitty_bench_startup", STARTUP)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def private_env(**overrides: str) -> dict[str, str]:
    env = dict(os.environ)
    env.setdefault("BITTY_BENCH_PRIVATE_X", "1")
    env.update(overrides)
    return env


def run(cmd: list[str], env: dict[str, str], timeout: float = 120.0):
    return subprocess.run(
        cmd,
        env=env,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


@pytest.fixture(scope="session", autouse=True)
def require_private_xvfb():
    """The self-check path refuses before it can create windows or inject input."""
    startup_mod = load_startup()
    ok, reason = startup_mod.check_private_display()
    if not ok:
        pytest.exit(reason, returncode=4)
    return reason


@pytest.fixture(scope="session")
def startup():
    return load_startup()


@pytest.fixture(scope="session")
def probe():
    startup_mod = load_startup()
    path = startup_mod.build_probe()
    assert path.exists(), f"probe missing at {path}"
    return path


@pytest.fixture
def xdisplay():
    disp = display.Display()
    yield disp
    disp.close()


def make_window(
    disp: display.Display, title: str, content: bool, cursor: bool = False
) -> int:
    """Create a mapped top-level window owned by this process with a title."""
    win = disp.screen().root.create_window(
        0, 0, 200, 120, 0,
        disp.screen().root_depth,
        X.InputOutput,
        X.CopyFromParent,
        background_pixel=0x000000,
        event_mask=X.ExposureMask | X.KeyPressMask | X.StructureNotifyMask,
    )
    win.change_property(disp.intern_atom("_NET_WM_PID"), Xatom.CARDINAL, 32, [os.getpid()])
    win.change_property(Xatom.WM_NAME, Xatom.STRING, 8, title.encode())
    win.change_property(
        disp.intern_atom("_NET_WM_NAME"),
        disp.intern_atom("UTF8_STRING"),
        8,
        title.encode(),
    )
    win.map()
    disp.sync()
    if content:
        # Anti-aliased-looking rows: enough distinct shades to be text, not a cursor.
        shades = [0xFFFFFF, 0xEEEEEE, 0xDDDDDD, 0xCCCCCC, 0xBBBBBB, 0xAAAAAA, 0x999999, 0x888888]
        for i, row in enumerate(range(5, 85, 10)):
            gc = win.create_gc(foreground=shades[i % len(shades)])
            for col in range(8, 180, 12):
                win.fill_rectangle(gc, col, row, 7, 8)
        disp.sync()
    if cursor:
        # One solid 19pt-style block cursor: a blank terminal's only content.
        gc = win.create_gc(foreground=0xFFFFFF)
        win.fill_rectangle(gc, 6, 8, 12, 20)
        disp.sync()
    return win.id


def write_nonce(path: Path, nonce: str) -> None:
    path.write_text(nonce)


def wait_probe_target(env: dict[str, str]) -> None:
    """Give the X server a moment before probing a freshly mapped window."""
    time.sleep(0.1)


# --- guards ---------------------------------------------------------------


def test_guard_accepts_current_private_display(startup):
    ok, reason = startup.check_private_display()
    assert ok, reason


def test_guard_refuses_without_marker_or_xvfb_vendor(startup):
    env = dict(os.environ)
    env.pop("BITTY_BENCH_PRIVATE_X", None)
    proc = run([sys.executable, str(STARTUP), "--check-private"], env)
    assert proc.returncode == 4, proc.stderr
    assert "refusing" in proc.stderr.lower()
    assert "xvfb" in proc.stderr.lower()


def test_guard_refuses_marker_on_non_xvfb_display(startup):
    env = private_env(DISPLAY=":7997")
    proc = run([sys.executable, str(STARTUP), "--check-private"], env)
    assert proc.returncode == 4, proc.stderr
    assert "refusing" in proc.stderr.lower()


def test_scripts_bench_refuses_automated_run_outside_private_display():
    env = dict(os.environ)
    env.pop("BITTY_BENCH_PRIVATE_X", None)
    proc = run([str(BENCH_SCRIPT), "--smoke"], env, timeout=30)
    assert proc.returncode == 4, proc.stdout + proc.stderr
    assert "refusing" in proc.stderr.lower()
    # Refusal must happen before any terminal launch or probe execution.
    assert "probe" not in proc.stdout.lower()


def test_self_check_path_refuses_without_private_marker():
    """pytest itself must refuse before any test creates a window."""
    env = dict(os.environ)
    env.pop("BITTY_BENCH_PRIVATE_X", None)
    proc = run(
        [
            sys.executable, "-m", "pytest", "-q",
            f"{BENCH / 'test_startup.py'}::test_sample_environment_is_private",
        ],
        env,
        timeout=60,
    )
    assert proc.returncode == 4, proc.stdout + proc.stderr
    assert "refusing" in proc.stdout.lower()


def test_probe_refuses_without_private_marker(probe):
    env = dict(os.environ)
    env.pop("BITTY_BENCH_PRIVATE_X", None)
    proc = run(
        [str(probe), "--title", "never-used", "--pid", str(os.getpid()), "--start-ns", "0"],
        env,
        timeout=10,
    )
    assert proc.returncode == 4, proc.stdout + proc.stderr
    assert "refusing" in proc.stderr.lower()


def test_real_desktop_mode_is_never_automated(startup):
    env = private_env()
    proc = run([sys.executable, str(STARTUP), "measure", "--real-desktop"], env, timeout=30)
    assert proc.returncode == 4, proc.stdout + proc.stderr
    assert "manual" in proc.stderr.lower()


# --- blank-window rejection ----------------------------------------------


def test_probe_rejects_blank_window(probe, xdisplay, tmp_path):
    title = f"bitty-bench-blank-{os.getpid()}"
    win = make_window(xdisplay, title, content=False)
    try:
        wait_probe_target(os.environ)
        env = private_env()
        proc = run(
            [
                str(probe),
                "--title", title,
                "--pid", str(os.getpid()),
                "--start-ns", str(time.monotonic_ns() - 1_000_000),
                "--timeout-ms", "400",
                "--nonce-file", str(tmp_path / "absent-nonce"),
            ],
            env,
            timeout=15,
        )
        assert proc.returncode == 5, proc.stdout + proc.stderr
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        assert payload["blank"] is True
        assert payload["content_pixels"] == 0
    finally:
        xdisplay.create_resource_object("window", win).destroy()
        xdisplay.sync()


def test_probe_rejects_cursor_only_window(probe, xdisplay, tmp_path):
    """A blank terminal with one block cursor is not a prompt."""
    title = f"bitty-bench-cursor-{os.getpid()}"
    nonce_path = tmp_path / "prompt-nonce"
    write_nonce(nonce_path, "NONCE-cursor")
    win = make_window(xdisplay, title, content=False, cursor=True)
    try:
        wait_probe_target(os.environ)
        env = private_env()
        proc = run(
            [
                str(probe),
                "--title", title,
                "--pid", str(os.getpid()),
                "--start-ns", str(time.monotonic_ns() - 1_000_000),
                "--timeout-ms", "400",
                "--nonce-file", str(nonce_path),
            ],
            env,
            timeout=15,
        )
        assert proc.returncode == 5, proc.stdout + proc.stderr
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        assert payload["blank"] is True
        assert payload["content_pixels"] < 500
        assert payload["content_rows"] >= 3  # rows alone must not imply prompt
    finally:
        xdisplay.create_resource_object("window", win).destroy()
        xdisplay.sync()


def test_probe_detects_visible_prompt(probe, xdisplay, tmp_path):
    title = f"bitty-bench-text-{os.getpid()}"
    nonce_path = tmp_path / "prompt-nonce"
    write_nonce(nonce_path, "NONCE-visible")
    win = make_window(xdisplay, title, content=True)
    try:
        wait_probe_target(os.environ)
        env = private_env()
        proc = run(
            [
                str(probe),
                "--title", title,
                "--pid", str(os.getpid()),
                "--start-ns", str(time.monotonic_ns() - 2_000_000),
                "--timeout-ms", "2000",
                "--nonce-file", str(nonce_path),
            ],
            env,
            timeout=15,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        assert payload["blank"] is False
        assert payload["prompt_ns"] > payload["start_ns"]
        assert payload["content_pixels"] >= 500
        assert payload["content_rows"] >= 3
        assert payload["distinct_colors"] >= 8
        assert payload["nonce_seen"] is True
    finally:
        xdisplay.create_resource_object("window", win).destroy()
        xdisplay.sync()


def test_probe_rejects_text_without_fish_execution(probe, xdisplay, tmp_path):
    """Startup banners / text without an executed Fish prompt are rejected."""
    title = f"bitty-bench-nononce-{os.getpid()}"
    nonce_path = tmp_path / "prompt-nonce"
    win = make_window(xdisplay, title, content=True)
    try:
        wait_probe_target(os.environ)
        env = private_env()
        proc = run(
            [
                str(probe),
                "--title", title,
                "--pid", str(os.getpid()),
                "--start-ns", str(time.monotonic_ns() - 1_000_000),
                "--timeout-ms", "500",
                "--nonce-file", str(nonce_path),
            ],
            env,
            timeout=15,
        )
        assert proc.returncode == 8, proc.stdout + proc.stderr
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        assert payload["nonce_seen"] is False
        assert "nonce" in payload["reason"]
    finally:
        xdisplay.create_resource_object("window", win).destroy()
        xdisplay.sync()


# --- isolation and measurement -------------------------------------------


def test_sample_environment_is_private(startup, tmp_path):
    env = startup.sample_env(tmp_path / "home", "bitty-bench-test")
    assert Path(env["HOME"]).resolve() == (tmp_path / "home").resolve()
    assert env["HOME"] != os.environ.get("HOME")
    assert "TMUX" not in env
    assert env["BITTY_BENCH_TMUX_SERVER"].startswith("bitty-bench-")
    assert env["TMPDIR"].startswith(str(tmp_path))


def test_bitty_shell_wrapper_takes_the_bench_title(startup, tmp_path):
    """The wrapper basename is Bitty's tab title, so the probe title matches."""
    title = "bitty-bench-bitty-wrapper"
    wrapper = tmp_path / "bin" / title
    startup.bitty_shell_wrapper(wrapper, title, "BITTY-wrapper")
    assert wrapper.name == title
    text = wrapper.read_text()
    assert text.startswith("#!/bin/sh\nexec fish -i -C ")
    assert "function fish_prompt" in text
    assert "function fish_title" in text
    assert wrapper.stat().st_mode & 0o777 == 0o755


def test_bitty_terminal_env_is_private_and_matched(startup, tmp_path):
    env = startup.sample_env(tmp_path / "home", "bitty-bench-test")
    startup.terminal_env(
        "bitty", env, tmp_path / "work", "bitty-bench-bitty-env", "BITTY-env"
    )
    assert env["BITTY_SHELL"] == str(tmp_path / "work" / "bin" / "bitty-bench-bitty-env")
    assert os.access(env["BITTY_SHELL"], os.X_OK)
    assert env["BITTY_WINDOW_WIDTH"] == str(startup.WINDOW_WIDTH)
    assert env["BITTY_WINDOW_HEIGHT"] == str(startup.WINDOW_HEIGHT)
    assert int(env["BITTY_SESSION_DEMO_MS"]) > 0
    assert env["HOME"] == str(tmp_path / "home")


def test_bitty_uses_the_release_binary_and_matched_appearance(startup):
    assert startup.terminal_command(
        "bitty", "bitty-bench-bitty-cmd", "BITTY-cmd"
    ) == [str(startup.BITTY_BIN)]
    assert startup.terminal_available("bitty") is startup.BITTY_BIN.is_file()
    kitty = " ".join(startup.terminal_command("kitty", "bitty-bench-bitty-cmd", "BITTY-cmd"))
    assert startup.FONT_FAMILY in kitty
    assert f"initial_window_width={startup.WINDOW_WIDTH}" in kitty


def test_smoke_measures_kitty_and_st(startup, tmp_path):
    json_path = tmp_path / "smoke.json"
    env = private_env()
    proc = run(
        [
            sys.executable, str(STARTUP),
            "--smoke",
            "--samples", "1",
            "--terminals", "kitty,st",
            "--json", str(json_path),
            "--plain",
        ],
        env,
        timeout=180,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json_path.exists()
    payload = json.loads(json_path.read_text())
    assert set(payload["summary"]) == {"kitty", "st"}
    for name in ("kitty", "st"):
        samples = [s for s in payload["samples"] if s["terminal"] == name]
        assert len(samples) == 1
        sample = samples[0]
        assert sample["blank"] is False
        assert sample["prompt_ms"] > 0
        assert sample["responsive"] is True
        assert sample["prompt_nonce"] is True
        assert sample["typed_proof"] is True
        assert sample["home"] != os.environ.get("HOME")


def test_smoke_measures_bitty(startup, tmp_path):
    """Bitty's own startup is measured with the shared blank-window rules."""
    json_path = tmp_path / "smoke-bitty.json"
    proc = run(
        [
            sys.executable, str(STARTUP),
            "--smoke",
            "--samples", "1",
            "--terminals", "bitty",
            "--json", str(json_path),
            "--plain",
        ],
        private_env(),
        timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    payload = json.loads(json_path.read_text())
    assert set(payload["summary"]) == {"bitty"}
    sample = payload["samples"][0]
    assert sample["blank"] is False
    assert sample["responsive"] is True
    assert sample["prompt_nonce"] is True
    assert sample["typed_proof"] is True
    assert sample["prompt_ms"] > 0
    assert sample["home"] != os.environ.get("HOME")
