"""Repo-understanding E2E scans.

These tests answer: what routes exist, what does each page actually render,
what breaks, what loads slowly, and what external hosts does the app try to
contact (which must be zero in an airgapped VM).
"""
from __future__ import annotations

import json
import re
import subprocess
import time
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

pytestmark = [pytest.mark.e2e, pytest.mark.repo, pytest.mark.offline]


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True, capture_output=True, text=True, encoding="utf-8",
    ).stdout.strip()


def _write_json(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def _discover_routes(request, page, base_url: str) -> list[str]:
    routes: set[str] = set()
    for seed in ("/", "/robots.txt", "/sitemap.xml"):
        resp = page.request.get(base_url + seed, timeout=5000)
        if resp.status != 200:
            continue
        body = resp.text()
        if seed.endswith(".xml"):
            try:
                root = ET.fromstring(body)
                for node in root.iter():
                    tag = node.tag.rsplit("}", 1)[-1]
                    if tag == "loc" and node.text:
                        parsed = urllib.parse.urlparse(node.text)
                        if parsed.netloc in ("", urllib.parse.urlparse(base_url).netloc):
                            routes.add(parsed.path or "/")
            except ET.ParseError:
                pass
        else:
            for match in re.findall(r'href=["\']([^"\']+)["\']', body):
                parsed = urllib.parse.urlparse(match)
                if parsed.scheme or parsed.netloc:
                    continue
                path = parsed.path
                if path and not path.endswith((".css", ".js", ".png", ".svg", ".ico", ".woff2", ".map")):
                    routes.add(path)
    page.goto(base_url + "/", wait_until="domcontentloaded", timeout=15000)
    for href in page.locator("a").evaluate_all("(els) => els.map(e => e.getAttribute('href') || '')"):
        parsed = urllib.parse.urlparse(href)
        if parsed.scheme or parsed.netloc:
            continue
        if parsed.path and not parsed.path.endswith((".css", ".js", ".png", ".svg", ".ico")):
            routes.add(parsed.path)
    routes.add("/")
    return sorted(routes)[:60]


def test_repository_structure(pytestconfig, artifacts_dir):
    repo = Path(pytestconfig.getoption("--repo-root"))
    files = _git(repo, "ls-files").splitlines()
    tracked = set(files)
    required = {"README.md", "pyproject.toml", "requirements.txt", "conftest.py"}
    missing = sorted(required - tracked)
    report = {
        "repo": str(repo),
        "tracked_files": len(files),
        "top_level": sorted({f.split("/")[0] for f in files}),
        "extensions": sorted({Path(f).suffix for f in files if Path(f).suffix}),
        "missing_required": missing,
    }
    _write_json(artifacts_dir / "repo-structure.json", report)
    assert not missing, f"missing core files: {missing}"


def test_route_inventory(page, base_url, artifacts_dir, browser_health, pytestconfig):
    routes = _discover_routes(pytestconfig, page, base_url)
    results = []
    for route in routes:
        started = time.monotonic()
        resp = page.goto(base_url + route, wait_until="domcontentloaded", timeout=15000)
        page.wait_for_timeout(150)
        timings = page.evaluate(
            """() => {
                const n = performance.getEntriesByType('navigation')[0] || {};
                return {
                    domContentLoaded: Math.round(n.domContentLoadedEventEnd || 0),
                    load: Math.round(n.loadEventEnd || 0),
                    responseStart: Math.round(n.responseStart || 0)
                };
            }"""
        )
        results.append({
            "route": route,
            "status": resp.status if resp else None,
            "title": page.title(),
            "h1": page.locator("h1").all_text_contents()[:3],
            "links": len(page.locator("a").all()),
            "images": len(page.locator("img").all()),
            "text_chars": len(page.locator("body").inner_text()),
            "timings_ms": timings,
            "wall_ms": round((time.monotonic() - started) * 1000),
            "dom_snapshot_bytes": len(page.content().encode("utf-8")),
        })
        page.screenshot(path=str(artifacts_dir / ("route-" + re.sub(r"\W+", "_", route) + ".png")), full_page=True)
    _write_json(artifacts_dir / "route-inventory.json", {"count": len(results), "routes": results})
    assert results, "no routes discovered"


def test_accessibility_snapshot(page, base_url, artifacts_dir, browser_health):
    page.goto(base_url + "/", wait_until="domcontentloaded", timeout=15000)
    try:
        snapshot = page.locator("body").aria_snapshot()
    except Exception:
        snapshot = page.evaluate("() => document.body.innerText.slice(0, 20000)")
    (artifacts_dir / "accessibility.txt").write_text(str(snapshot), encoding="utf-8")
    assert page.locator("body").count() == 1


def test_zero_external_requests(page, base_url, allow_hosts, browser_health):
    seen = []
    def on_request(req):
        host = urllib.parse.urlparse(req.url).hostname or ""
        if host and host.lower() not in allow_hosts:
            seen.append(req.url)
    page.on("request", on_request)
    page.goto(base_url + "/", wait_until="domcontentloaded", timeout=15000)
    page.wait_for_timeout(500)
    assert not seen, f"external URLs attempted: {seen[:10]}"


def test_offline_behavior(context, base_url, artifacts_dir):
    context.set_offline(True)
    page = context.new_page()
    try:
        page.goto(base_url + "/", wait_until="commit", timeout=5000)
        outcome = "loaded"
    except Exception as exc:
        outcome = type(exc).__name__
    finally:
        page.close()
        context.set_offline(False)
    _write_json(artifacts_dir / "offline-behavior.json", {"outcome": outcome})
    assert outcome in ("loaded", "Error", "TimeoutError")
