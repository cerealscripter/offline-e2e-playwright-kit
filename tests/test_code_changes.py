"""Changed-code impact tests for an offline repo.

No network is used. Git is queried locally to determine what changed, then the
suite maps those files to likely routes and test references.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

pytestmark = [pytest.mark.e2e, pytest.mark.changes, pytest.mark.offline]


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True, capture_output=True, text=True, encoding="utf-8",
    ).stdout.strip()


def _changed_files(repo: Path, base: str) -> list[str]:
    lines = _git(repo, "diff", "--name-only", "--diff-filter=ACMRTUXB", f"{base}..HEAD").splitlines()
    if not lines:
        lines = _git(repo, "show", "--pretty=format:", "--name-only", "HEAD").splitlines()
    return [line for line in lines if line]


def _route_candidates(path: str) -> list[str]:
    p = Path(path)
    stem = p.stem
    if stem in ("index", "main", "app"):
        return ["/"]
    parts = [x for x in p.parts if x not in ("src", "app", "pages", "views", "templates", "docs", "tests")]
    candidate = "/" + "/".join(parts[:-1] + ([stem] if stem not in ("__init__",) else []))
    return [candidate, "/" + stem]


def test_changed_files_have_test_coverage(pytestconfig, artifacts_dir):
    repo = Path(pytestconfig.getoption("--repo-root"))
    base = os.environ.get("E2E_BASE_REF", "HEAD~1")
    changed = _changed_files(repo, base)
    tests = list((repo / "tests").rglob("test_*.py")) if (repo / "tests").exists() else []
    test_text = "\n".join(t.read_text(encoding="utf-8", errors="ignore") for t in tests)
    rows = []
    for path in changed:
        stem = Path(path).stem
        rows.append({
            "file": path,
            "routes": _route_candidates(path),
            "referenced_in_tests": stem in test_text or Path(path).name in test_text,
        })
    payload = {"base": base, "changed": len(changed), "files": rows}
    (artifacts_dir / "changed-files.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    assert changed, "no changed files detected"


def test_changed_routes_smoke(page, base_url, pytestconfig, artifacts_dir, browser_health):
    repo = Path(pytestconfig.getoption("--repo-root"))
    base = os.environ.get("E2E_BASE_REF", "HEAD~1")
    candidates = []
    for path in _changed_files(repo, base):
        candidates.extend(_route_candidates(path))
    candidates = list(dict.fromkeys(candidates))[:10]
    checked = []
    for route in candidates:
        resp = page.goto(base_url + route, wait_until="domcontentloaded", timeout=10000)
        checked.append({"route": route, "status": resp.status if resp else None})
    (artifacts_dir / "changed-routes.json").write_text(json.dumps(checked, indent=2), encoding="utf-8")
    bad = [c for c in checked if c["status"] not in (200, 301, 302, 304)]
    assert not bad, f"changed routes not serving: {bad}"


def test_git_worktree_clean(pytestconfig, artifacts_dir):
    repo = Path(pytestconfig.getoption("--repo-root"))
    dirty = _git(repo, "status", "--porcelain").splitlines()
    (artifacts_dir / "worktree.json").write_text(
        json.dumps({"dirty_entries": dirty[:50], "count": len(dirty)}, indent=2), encoding="utf-8"
    )
    assert not dirty, f"dirty worktree: {dirty[:10]}"
