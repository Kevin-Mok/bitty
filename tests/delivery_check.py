#!/usr/bin/env python3
"""Delivery card acceptance: docs, side-by-side install and rollback.

Runs without an X display and without touching the owner's prefix. It checks:

  * `README.md` documents build, install, benchmark, profiles and rollback and
    no longer describes an earlier card as the current status;
  * `docs/performance.md` records the release gate, the private-Xvfb
    methodology and the open real-desktop requirement;
  * `docs/smoke-tests.md` uses grouped Action/Expected checks;
  * `tests/fixtures/NOTICE` records the Banger MIT fixture provenance;
  * `scripts/install` help/usage contract, dry-run, install, idempotent
    reinstall, manifest hash, foreign-file refusal, force overwrite and
    uninstall in a throwaway prefix;
  * the installed executable starts and exits silently.

Usage:
  python3 tests/delivery_check.py [--plain] [--json]

Exit codes: 0 pass, 2 usage, 3 failed check.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_FAIL = 3

README_MARKERS = (
    "scripts/build",
    "scripts/install",
    "--uninstall",
    "scripts/bench",
    "--profile minimal",
    "docs/performance.md",
)
README_STALE = "Bitty is at the bootstrap card"

PERFORMANCE_MARKERS = (
    "Release gate",
    "80%",
    "100 samples",
    "real desktop",
    "normal Fish",
    "private Xvfb",
    "rollback",
    "scripts/bench --xvfb",
)

SMOKE_MARKERS = (
    "## ",
    "Action",
    "Expected",
    "scripts/install",
    "scripts/bench --xvfb",
)

NOTICE_MARKERS = (
    "Banger",
    "MIT",
    "Anomaly",
    "tests/fixtures/banger-code-preview.png",
    "tests/fixtures/banger-window-grid.png",
)


class Failure(Exception):
    pass


def run(cmd: list[str], *, env: dict[str, str] | None = None, timeout: int = 60):
    return subprocess.run(
        cmd,
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        timeout=timeout,
    )


def require(cond: bool, label: str, detail: str = "") -> None:
    if not cond:
        raise Failure(f"{label}: {detail}" if detail else label)


def read(rel: str) -> str:
    path = ROOT / rel
    if not path.is_file():
        raise Failure(f"{rel} is missing")
    return path.read_text(encoding="utf-8")


def has(text: str, marker: str) -> bool:
    return marker.lower() in text.lower()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def check_docs() -> dict[str, bool]:
    readme = read("README.md")
    require(not has(readme, README_STALE), "README still shows the stale bootstrap status")
    for marker in README_MARKERS:
        require(has(readme, marker), f"README is missing '{marker}'")

    performance = read("docs/performance.md")
    for marker in PERFORMANCE_MARKERS:
        require(has(performance, marker), f"docs/performance.md is missing '{marker}'")

    smoke = read("docs/smoke-tests.md")
    for marker in SMOKE_MARKERS:
        require(has(smoke, marker), f"docs/smoke-tests.md is missing '{marker}'")

    notice = read("tests/fixtures/NOTICE")
    for marker in NOTICE_MARKERS:
        require(has(notice, marker), f"tests/fixtures/NOTICE is missing '{marker}'")

    return {"readme": True, "performance": True, "smoke_tests": True, "fixture_notice": True}


def check_install_contract(env: dict[str, str]) -> dict[str, bool]:
    install = ROOT / "scripts" / "install"
    require(install.is_file(), "scripts/install is missing")
    require(os.access(install, os.X_OK), "scripts/install is not executable")

    helped = run([str(install), "--help"], env=env)
    require(helped.returncode == 0, "scripts/install --help", f"exit {helped.returncode}")
    require("--uninstall" in helped.stdout, "scripts/install --help omits --uninstall")
    require("--prefix" in helped.stdout, "scripts/install --help omits --prefix")

    unknown = run([str(install), "--bogus"], env=env)
    require(unknown.returncode == 2, "scripts/install unknown flag", f"exit {unknown.returncode}")

    missing = run(
        [str(install), "--check", "--binary", str(ROOT / "target" / "definitely-missing")],
        env=env,
    )
    require(missing.returncode == 3, "scripts/install --check missing binary", f"exit {missing.returncode}")

    return {"help": True, "unknown_flag": True, "missing_binary": True}


def check_install_lifecycle(env: dict[str, str], prefix: Path) -> dict[str, object]:
    install = ROOT / "scripts" / "install"
    source = ROOT / "target" / "bitty"
    require(source.is_file(), "target/bitty is missing; run scripts/build first")

    # A dry run must not create anything.
    dry = run([str(install), "--prefix", str(prefix), "--dry-run", "--plain"], env=env)
    require(dry.returncode == 0, "install dry-run", f"exit {dry.returncode}: {dry.stderr.strip()}")
    require(not (prefix / "bin").exists(), "dry-run created files")

    checked = run([str(install), "--prefix", str(prefix), "--check", "--plain"], env=env)
    require(checked.returncode == 0, "install --check", f"exit {checked.returncode}: {checked.stderr.strip()}")

    result = run([str(install), "--prefix", str(prefix), "--plain"], env=env)
    require(result.returncode == 0, "install", f"exit {result.returncode}: {result.stderr.strip()}")

    bin_path = prefix / "bin" / "bitty"
    manifest_path = prefix / "share" / "bitty" / "manifest"
    require(bin_path.is_file(), "install did not write bin/bitty")
    require(os.access(bin_path, os.X_OK), "installed bin/bitty is not executable")
    require(manifest_path.is_file(), "install did not write the manifest")
    require(sha256(bin_path) == sha256(source), "installed binary differs from target/bitty")
    require(sha256(source) in manifest_path.read_text(encoding="utf-8"), "manifest omits the binary hash")
    require(
        sorted(p.name for p in (prefix / "bin").iterdir()) == ["bitty"],
        "install wrote unexpected files into bin/",
    )
    require(
        sorted(p.name for p in (prefix / "share" / "bitty").iterdir()) == ["manifest"],
        "install wrote unexpected files into share/bitty/",
    )

    clean_env = {k: v for k, v in env.items() if k != "DISPLAY"}
    smoke = subprocess.run(
        [str(bin_path)],
        cwd=str(prefix),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=clean_env,
        timeout=10,
    )
    require(smoke.returncode == 0, "installed binary exit", f"exit {smoke.returncode}")
    require(smoke.stdout == b"" and smoke.stderr == b"", "installed binary printed output")

    again = run([str(install), "--prefix", str(prefix), "--plain"], env=env)
    require(again.returncode == 0, "idempotent reinstall", f"exit {again.returncode}")

    foreign = prefix / "bin" / "bitty"
    foreign.write_text("not a bitty binary\n", encoding="utf-8")
    refused = run([str(install), "--prefix", str(prefix), "--plain"], env=env)
    require(refused.returncode == 3, "foreign-file install refusal", f"exit {refused.returncode}")
    require("--force" in refused.stderr, "foreign-file refusal does not name --force")
    require(foreign.read_text(encoding="utf-8") == "not a bitty binary\n", "refusal overwrote the foreign file")

    unowned_uninstall = run([str(install), "--prefix", str(prefix), "--uninstall", "--plain"], env=env)
    require(unowned_uninstall.returncode == 3, "foreign-file uninstall refusal", f"exit {unowned_uninstall.returncode}")
    require(bin_path.exists(), "refused uninstall removed the foreign file")
    require(manifest_path.exists(), "refused uninstall removed the manifest")

    forced = run([str(install), "--prefix", str(prefix), "--force", "--plain"], env=env)
    require(forced.returncode == 0, "forced overwrite", f"exit {forced.returncode}")
    require(sha256(bin_path) == sha256(source), "forced install did not restore the Bitty binary")

    removed = run([str(install), "--prefix", str(prefix), "--uninstall", "--plain"], env=env)
    require(removed.returncode == 0, "uninstall", f"exit {removed.returncode}: {removed.stderr.strip()}")
    require(not bin_path.exists(), "uninstall left bin/bitty")
    require(not manifest_path.exists(), "uninstall left the manifest")
    require(not (prefix / "bin").exists(), "uninstall left bin/")
    require(not (prefix / "share" / "bitty").exists(), "uninstall left share/bitty/")

    empty = run([str(install), "--prefix", str(prefix), "--uninstall", "--plain"], env=env)
    require(empty.returncode == 0, "second uninstall", f"exit {empty.returncode}")

    payload = run([str(install), "--prefix", str(prefix), "--json"], env=env)
    require(payload.returncode == 0, "install --json", f"exit {payload.returncode}")
    parsed = json.loads(payload.stdout)
    require(parsed.get("ok") is True, "install JSON ok", payload.stdout.strip())
    require(parsed.get("prefix") == str(prefix), "install JSON prefix", payload.stdout.strip())
    require(parsed.get("binary_sha256") == sha256(source), "install JSON hash", payload.stdout.strip())

    cleanup = run([str(install), "--prefix", str(prefix), "--uninstall", "--json"], env=env)
    require(cleanup.returncode == 0, "JSON-uninstall cleanup", f"exit {cleanup.returncode}")
    leftovers = [p for p in prefix.rglob("*")] if prefix.exists() else []
    require(not leftovers, "prefix not empty after rollback", str(leftovers))

    return {
        "dry_run": True,
        "check": True,
        "install": True,
        "smoke_exit": smoke.returncode,
        "reinstall": True,
        "foreign_refusal": True,
        "uninstall_refusal": True,
        "force": True,
        "uninstall": True,
        "rollback_clean": True,
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="tests/delivery_check.py",
        description="Verify delivery docs, side-by-side install and rollback.",
    )
    parser.add_argument("--plain", action="store_true", help="ASCII-only output")
    parser.add_argument("--json", action="store_true", help="print a JSON summary")
    args = parser.parse_args(argv)

    tag_ok = "[ok]" if args.plain else "✅"
    tag_fail = "[fail]" if args.plain else "❌"
    steps: dict[str, object] = {}
    env = dict(os.environ)
    env.pop("DISPLAY", None)
    env["BITTY_DELIVERY_TMP"] = "1"

    tmp = Path(tempfile.mkdtemp(prefix="bitty-delivery-"))
    try:
        steps.update(check_docs())
        steps.update(check_install_contract(env))
        steps.update(check_install_lifecycle(env, tmp / "prefix"))
    except Failure as exc:
        print(f"{tag_fail} {exc}", file=sys.stderr)
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc), "steps": steps}))
        return EXIT_FAIL
    except (subprocess.SubprocessError, OSError, json.JSONDecodeError) as exc:
        print(f"{tag_fail} unexpected failure: {exc}", file=sys.stderr)
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc), "steps": steps}))
        return EXIT_FAIL
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if args.json:
        print(json.dumps({"ok": True, "steps": steps}))
    else:
        print(f"{tag_ok} delivery docs, side-by-side install and rollback verified")
    return EXIT_OK


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
