#!/usr/bin/env python3
"""Offline E2E audit driver.

Reads the local git diff, maps changed files to routes/tests, runs pytest with
a deterministic offline flag set, parses JUnit XML, and writes one JSON report.
Pure Python stdlib. No network. No shell utilities.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(cmd: list[str], cwd: Path, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, check=check)


def changed_files(repo: Path, base: str) -> list[str]:
    out = run(["git", "-C", str(repo), "diff", "--name-only", f"{base}..HEAD"], repo).stdout
    return [line for line in out.splitlines() if line]


def parse_junit(path: Path) -> dict:
    if not path.exists():
        return {"available": False}
    root = ET.parse(path).getroot()
    suites = []
    for suite in root.iter("testsuite"):
        suites.append({
            "name": suite.attrib.get("name"),
            "tests": int(suite.attrib.get("tests", 0)),
            "failures": int(suite.attrib.get("failures", 0)),
            "errors": int(suite.attrib.get("errors", 0)),
            "skipped": int(suite.attrib.get("skipped", 0)),
            "time": float(suite.attrib.get("time", 0)),
        })
    cases = []
    for case in root.iter("testcase"):
        failures = list(case.iter("failure")) + list(case.iter("error"))
        cases.append({
            "classname": case.attrib.get("classname"),
            "name": case.attrib.get("name"),
            "time": float(case.attrib.get("time", 0)),
            "status": "fail" if failures else "pass",
            "message": (failures[0].attrib.get("message", "") if failures else "")[:400],
        })
    return {
        "available": True,
        "suites": suites,
        "totals": {
            "tests": sum(s["tests"] for s in suites),
            "failures": sum(s["failures"] for s in suites),
            "errors": sum(s["errors"] for s in suites),
            "skipped": sum(s["skipped"] for s in suites),
        },
        "slowest": sorted(cases, key=lambda c: c["time"], reverse=True)[:12],
        "failures": [c for c in cases if c["status"] == "fail"][:25],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=str(ROOT))
    ap.add_argument("--base", default=os.environ.get("E2E_BASE_REF", "HEAD~1"))
    ap.add_argument("--base-url", default="http://127.0.0.1:4173")
    ap.add_argument("--allow-hosts", default="localhost,127.0.0.1,::1")
    ap.add_argument("--chrome-path", default=None)
    ap.add_argument("--artifacts", default=str(ROOT / "artifacts"))
    ap.add_argument("--marker", default=None, help="Optional pytest -k expression")
    ap.add_argument("--maxfail", type=int, default=0)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--no-cov", action="store_true")
    args = ap.parse_args()

    repo = Path(args.repo)
    artifacts = Path(args.artifacts)
    artifacts.mkdir(parents=True, exist_ok=True)
    changed = changed_files(repo, args.base)

    env = os.environ.copy()
    env.update({
        "TZ": "UTC", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
        "PYTHONHASHSEED": "0", "PIP_NO_INDEX": "1",
        "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD": "1",
        "PLAYWRIGHT_BROWSERS_PATH": env.get("PLAYWRIGHT_BROWSERS_PATH", "/opt/pw-browsers"),
        "E2E_BASE_REF": args.base,
    })

    cmd = [
        sys.executable, "-m", "pytest",
        "-ra", "--strict-markers", "--strict-config", "--tb=short",
        "--durations=15", f"--maxfail={args.maxfail}",
        f"--base-url={args.base_url}",
        f"--allow-hosts={args.allow_hosts}",
        f"--repo-root={str(repo)}",
        f"--artifacts-dir={str(artifacts)}",
        f"--junitxml={str(artifacts / 'junit.xml')}",
        f"--html={str(artifacts / 'report.html')}", "--self-contained-html",
        "--video=on", "--screenshot=only-on-failure", "--trace=retain-on-failure",
        f"--output={str(artifacts)}",
    ]
    if args.chrome_path:
        cmd.append(f"--chrome-path={args.chrome_path}")
    if args.headed:
        cmd.append("--headed")
    if args.no_cov:
        cmd.append("--no-cov")
    if args.marker:
        cmd.extend(["-k", args.marker])

    started = time.monotonic()
    proc = subprocess.run(cmd, cwd=str(repo), env=env, capture_output=True, text=True)
    elapsed = round(time.monotonic() - started, 2)

    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "repo": str(repo),
        "base_ref": args.base,
        "changed_files": changed,
        "command": cmd,
        "returncode": proc.returncode,
        "elapsed_seconds": elapsed,
        "junit": parse_junit(artifacts / "junit.xml"),
        "stdout_tail": proc.stdout[-6000:],
        "stderr_tail": proc.stderr[-3000:],
    }
    out = artifacts / "e2e-audit.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({
        "report": str(out),
        "returncode": proc.returncode,
        "tests": report["junit"].get("totals", {}).get("tests"),
        "failures": report["junit"].get("totals", {}).get("failures"),
        "changed": len(changed),
        "elapsed": elapsed,
    }, indent=2))
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
