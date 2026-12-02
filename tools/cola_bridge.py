#!/usr/bin/env python3
"""Git Cola -> E2E automation bridge.

Git Cola injects GIT_GUITOOL, FILENAME, DIRNAME, CUR_BRANCH, ARGS, REVISION into every
`guitool.*.cmd`. This script turns those into safe, offline, local-only actions:
Playwright E2E runs, CDP-connected browser checks, report viewing in Chrome,
and changed-code audits. Pure Python stdlib + local git + Chrome for Testing.

Chrome only. No Firefox / Edge / IE. No network outside loopback.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
E2E = ROOT / "e2e" if (ROOT / "e2e").exists() else ROOT
ARTIFACTS = ROOT / "artifacts"
CFT = os.environ.get(
    "PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH",
    "/opt/chrome-for-testing/chrome-linux64/chrome",
)
CDP = os.environ.get("E2E_CDP_URL", "http://127.0.0.1:9222")


def env() -> dict:
    return {
        "GIT_GUITOOL": os.environ.get("GIT_GUITOOL", ""),
        "FILENAME": os.environ.get("FILENAME", ""),
        # Git Cola also injects DIRNAME (directory of the selected file)
        # when needsfile = true — see docs/SCOUT-FINDINGS.md section 4.3.
        "DIRNAME": os.environ.get("DIRNAME", ""),
        "CUR_BRANCH": os.environ.get("CUR_BRANCH", ""),
        "ARGS": os.environ.get("ARGS", ""),
        "REVISION": os.environ.get("REVISION", ""),
    }


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def run(cmd: list[str]) -> int:
    print("[cola-bridge] " + " ".join(cmd), flush=True)
    proc = subprocess.run(cmd, cwd=ROOT)
    return proc.returncode


def py() -> str:
    return sys.executable


def cmd_e2e_run(args: argparse.Namespace) -> int:
    """Run the whole offline E2E suite (Playwright + pytest)."""
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    return run([
        py(), "-m", "pytest", "-q", "--no-cov",
        f"--base-url={args.base_url}",
        f"--artifacts-dir={ARTIFACTS}",
        f"--junitxml={ARTIFACTS / 'junit.xml'}",
        f"--html={ARTIFACTS / 'report.html'}", "--self-contained-html",
    ])


def cmd_e2e_changed(args: argparse.Namespace) -> int:
    """Audit changed code (uses E2E_BASE_REF or ARGS as base ref)."""
    base = args.base or os.environ.get("ARGS") or "HEAD~1"
    audit = E2E / "tools" / "e2e_audit.py"
    if not audit.exists():
        print("[cola-bridge] e2e_audit.py not found at", audit)
        return 2
    return run([py(), str(audit), "--base", base, "--base-url", args.base_url])


def cmd_e2e_smoke(args: argparse.Namespace) -> int:
    return run([py(), "-m", "pytest", "-q", "--no-cov", "-k", "smoke", f"--base-url={args.base_url}"])


def cmd_e2e_file(args: argparse.Namespace) -> int:
    """Focus tests on the file selected in Git Cola."""
    e = env()
    if not e["FILENAME"]:
        print("[cola-bridge] No FILENAME selected in Git Cola. Select a file first.")
        return 2
    print("[cola-bridge] selected file:", e["FILENAME"])
    return run([py(), "-m", "pytest", "-q", "--no-cov", "-k", Path(e["FILENAME"]).stem])


def cmd_cdp_probe(args: argparse.Namespace) -> int:
    """Ping a running offline Chrome for Testing over CDP (loopback only)."""
    import urllib.request
    try:
        with urllib.request.urlopen(CDP + "/json/version", timeout=3) as r:
            data = json.load(r)
        print("[cola-bridge] CDP Browser:", data.get("Browser"))
        print("[cola-bridge] CDP WebSocket:", data.get("webSocketDebuggerUrl"))
        return 0
    except Exception as exc:
        print("[cola-bridge] CDP unreachable:", exc)
        print("[cola-bridge] launch Chrome for Testing with --remote-debugging-port=9222 first")
        return 1


def cmd_cdp_connect_playwright(args: argparse.Namespace) -> int:
    """Attach Playwright to the pre-launched offline Chrome via CDP."""
    return run([py(), "-m", "pytest", "-q", "--no-cov", "--allow-cdp", f"--cdp-url={CDP}", "-k", "smoke"])


def cmd_open_report(args: argparse.Namespace) -> int:
    """Open the local HTML report in Chrome for Testing (never default browser)."""
    report = ARTIFACTS / "report.html"
    if not report.exists():
        print("[cola-bridge] no report yet:", report)
        return 2
    return run([
        CFT, "--new-window", "--no-first-run", "--no-default-browser-check",
        "--disable-background-networking", "--disable-extensions",
        f"file:///{str(report).replace(chr(92), '/')}",
    ])


def cmd_status(args: argparse.Namespace) -> int:
    e = env()
    print(json.dumps({
        "tool": e["GIT_GUITOOL"], "file": e["FILENAME"], "dirname": e["DIRNAME"], "branch": e["CUR_BRANCH"],
        "args": e["ARGS"], "revision": e["REVISION"], "repo": str(ROOT),
        "artifacts": str(ARTIFACTS), "chrome_for_testing": CFT, "cdp": CDP,
    }, indent=2))
    return 0


def cmd_trace(args: argparse.Namespace) -> int:
    """Record a GIT_TRACE snapshot into artifacts (offline, local)."""
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    out = ARTIFACTS / f"git-trace-{int(time.time())}.log"
    proc = subprocess.run(["git", "status", "--short"], cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, "GIT_TRACE": "1"})
    out.write_text(proc.stderr, encoding="utf-8")
    print("[cola-bridge] trace ->", out)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Git Cola E2E automation bridge")
    sub = ap.add_subparsers(dest="action", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--base-url", default="http://127.0.0.1:4173")
    for name, fn, help_text in [
        ("e2e-run", cmd_e2e_run, "Run full offline Playwright suite"),
        ("e2e-changed", cmd_e2e_changed, "Audit changed code (ARGS = base ref)"),
        ("e2e-smoke", cmd_e2e_smoke, "Run smoke tests"),
        ("e2e-file", cmd_e2e_file, "Test selected file (FILENAME)"),
        ("cdp-probe", cmd_cdp_probe, "Ping offline Chrome CDP"),
        ("cdp-playwright", cmd_cdp_connect_playwright, "Playwright via CDP"),
        ("open-report", cmd_open_report, "Open HTML report in Chrome"),
        ("status", cmd_status, "Print injected Git Cola env"),
        ("trace", cmd_trace, "Capture git trace"),
    ]:
        p = sub.add_parser(name, parents=[common], help=help_text)
        if name == "e2e-changed":
            p.add_argument("--base", default=None)
        p.set_defaults(fn=fn)
    ns = ap.parse_args()
    return ns.fn(ns)


if __name__ == "__main__":
    raise SystemExit(main())
