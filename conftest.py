"""Offline-first Playwright/pytest configuration.

Targets an airgapped x86-64 Linux VM with a locally installed Google Chrome.
No network downloads are attempted at test time. Only localhost/loopback and
explicitly allowlisted hosts are reachable.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import time
from pathlib import Path
from urllib.parse import urlparse

import pytest

ROOT = Path(__file__).resolve().parent
ARTIFACTS = ROOT / "artifacts"

# ---------------------------------------------------------------------------
# Chrome launch flags: offline, deterministic, container-safe
# ---------------------------------------------------------------------------
CHROME_ARGS = [
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-background-networking",
    "--disable-background-timer-throttling",
    "--disable-backgrounding-occluded-windows",
    "--disable-renderer-backgrounding",
    "--disable-component-update",
    "--disable-component-extensions-with-background-pages",
    "--disable-client-side-phishing-detection",
    "--disable-default-apps",
    "--disable-extensions",
    "--disable-sync",
    "--disable-popup-blocking",
    "--disable-prompt-on-repost",
    "--disable-breakpad",
    "--disable-hang-monitor",
    "--disable-ipc-flooding-protection",
    "--disable-dev-shm-usage",
    "--metrics-recording-only",
    "--force-color-profile=srgb",
    "--password-store=basic",
    "--use-mock-keychain",
    "--mute-audio",
    "--hide-scrollbars",
    "--window-size=1440,900",
]

ROOT_ARGS = ["--no-sandbox", "--disable-setuid-sandbox"]

RESOLVER_OFFLINE = "--host-resolver-rules=MAP * 0.0.0.0, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE ::1"


# ---------------------------------------------------------------------------
# CLI options
# ---------------------------------------------------------------------------
def pytest_addoption(parser):
    group = parser.getgroup("offline-e2e")
    group.addoption("--base-url", default="http://127.0.0.1:4173", help="Local app under test.")
    group.addoption("--chrome-path", default=None, help="Absolute path to chrome binary; overrides channel.")
    group.addoption("--allow-hosts", default="localhost,127.0.0.1,::1", help="Comma-separated reachable hosts.")
    group.addoption("--allow-cdp", action="store_true", default=False, help="Attach to existing Chrome over CDP.")
    group.addoption("--cdp-url", default="http://127.0.0.1:9222", help="CDP endpoint when --allow-cdp is used.")
    group.addoption("--no-sandbox", action="store_true", default=False, help="Add Chrome sandbox-disable flags.")
    group.addoption("--offline-mode", action="store_true", default=False, help="Force Playwright context offline.")
    group.addoption("--hard-offline", action="store_true", default=True, help="Block all non-allowlisted hosts via routes + resolver rules.")
    group.addoption("--repo-root", default=str(ROOT), help="Repository root to analyze.")
    group.addoption("--slowmo", type=int, default=0, help="Playwright slowmo in ms.")
    group.addoption("--artifacts-dir", default=str(ARTIFACTS), help="Artifact output directory.")


# ---------------------------------------------------------------------------
# Environment + artifact bootstrap
# ---------------------------------------------------------------------------
def pytest_configure(config):
    os.environ.setdefault("TZ", "UTC")
    os.environ.setdefault("LANG", "C.UTF-8")
    os.environ.setdefault("LC_ALL", "C.UTF-8")
    os.environ.setdefault("PYTHONHASHSEED", "0")
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/opt/pw-browsers")
    os.environ.setdefault("PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD", "1")
    os.environ.setdefault("PW_TEST_HTML_REPORT_OPEN", "never")
    os.environ.setdefault("NO_COLOR", "1")
    os.environ.setdefault("PIP_NO_INDEX", "1")
    out = Path(config.getoption("--artifacts-dir"))
    out.mkdir(parents=True, exist_ok=True)
    config._e2e_artifacts = out
    config._e2e_allow = {h.strip().lower() for h in config.getoption("--allow-hosts").split(",") if h.strip()}


def pytest_report_header(config):
    return "offline-e2e: chrome=system, network=allowlist, artifacts=" + str(config._e2e_artifacts)


@pytest.fixture(scope="session")
def artifacts_dir(pytestconfig) -> Path:
    return pytestconfig._e2e_artifacts


@pytest.fixture(scope="session")
def allow_hosts(pytestconfig) -> set[str]:
    return pytestconfig._e2e_allow


@pytest.fixture(scope="session")
def base_url(pytestconfig) -> str:
    return pytestconfig.getoption("--base-url").rstrip("/")


# ---------------------------------------------------------------------------
# Browser launch configuration
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def browser_type_launch_args(pytestconfig) -> dict:
    args = list(CHROME_ARGS)
    if pytestconfig.getoption("--hard-offline"):
        args.append(RESOLVER_OFFLINE)
    if pytestconfig.getoption("--no-sandbox") or os.geteuid() == 0:
        args.extend(ROOT_ARGS)
    kwargs = {
        "headless": True,
        "args": args,
        "slow_mo": pytestconfig.getoption("--slowmo"),
        "env": {
            **os.environ,
            "LANG": "C.UTF-8",
            "TZ": "UTC",
        },
    }
    chrome_path = pytestconfig.getoption("--chrome-path")
    if chrome_path:
        kwargs["executable_path"] = chrome_path
    else:
        kwargs["channel"] = "chrome"
    return kwargs


@pytest.fixture(scope="session")
def browser_context_args(pytestconfig, base_url) -> dict:
    return {
        "base_url": base_url,
        "viewport": {"width": 1440, "height": 900},
        "device_scale_factor": 1,
        "locale": "en-US",
        "timezone_id": "UTC",
        "color_scheme": "light",
        "reduced_motion": "reduce",
        "service_workers": "block",
        "ignore_https_errors": False,
        "java_script_enabled": True,
        "offline": pytestconfig.getoption("--offline-mode"),
        "extra_http_headers": {
            "Accept-Language": "en-US,en;q=0.9",
            "Cache-Control": "no-cache",
        },
    }


@pytest.fixture(scope="session")
def browser(pytestconfig, playwright, browser_type_launch_args):
    if pytestconfig.getoption("--allow-cdp"):
        return playwright.chromium.connect_over_cdp(
            pytestconfig.getoption("--cdp-url")
        )
    browser_type = playwright.chromium
    return browser_type.launch(**browser_type_launch_args)


# ---------------------------------------------------------------------------
# Offline network guard: abort anything not explicitly allowlisted
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def offline_guard(context, allow_hosts):
    def handler(route):
        url = route.request.url
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme in ("data", "blob", "about", "file"):
            return route.continue_()
        if host in allow_hosts:
            return route.continue_()
        route.abort("blockedbyclient")

    context.route("**/*", handler)
    yield
    context.unroute("**/*", handler)


# ---------------------------------------------------------------------------
# Error collectors: every console error / page error / failed request fails a test
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def browser_health(page, request):
    state = {"console": [], "pageerror": [], "failed": [], "responses": []}

    def on_console(msg):
        if msg.type == "error":
            state["console"].append(msg.text)

    def on_pageerror(exc):
        state["pageerror"].append(str(exc))

    def on_failed(req):
        failure = req.failure or ""
        if "blockedbyclient" not in failure:
            state["failed"].append(f"{req.method} {req.url} :: {failure}")

    def on_response(resp):
        if resp.status >= 400:
            state["responses"].append(f"{resp.status} {resp.url}")

    page.on("console", on_console)
    page.on("pageerror", on_pageerror)
    page.on("requestfailed", on_failed)
    page.on("response", on_response)
    request.node._e2e_health = state
    yield state
    page.remove_listener("console", on_console)
    page.remove_listener("pageerror", on_pageerror)
    page.remove_listener("requestfailed", on_failed)
    page.remove_listener("response", on_response)
    problems = []
    if state["console"]:
        problems.append("console errors: " + json.dumps(state["console"][:5]))
    if state["pageerror"]:
        problems.append("page errors: " + json.dumps(state["pageerror"][:5]))
    if state["failed"]:
        problems.append("failed requests: " + json.dumps(state["failed"][:5]))
    if state["responses"]:
        problems.append("http >=400: " + json.dumps(state["responses"][:5]))
    call_report = getattr(request.node, "_e2e_call_report", None)
    if problems and call_report is not None and not call_report.failed:
        pytest.fail(" | ".join(problems), pytrace=False)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when == "call":
        item._e2e_call_report = report


@pytest.fixture
def trace_on(context, request):
    name = request.node.name.replace("/", "_").replace(" ", "_")
    context.tracing.start(screenshots=True, snapshots=True, sources=True)
    yield
    path = request.config._e2e_artifacts / f"trace-{name}.zip"
    context.tracing.stop(path=str(path))


@pytest.fixture
def storage_state(context, artifacts_dir):
    def save(name="state.json"):
        path = artifacts_dir / name
        context.storage_state(path=str(path))
        return path
    return save


def pytest_collection_modifyitems(config, items):
    for item in items:
        if "offline" not in item.keywords:
            item.add_marker(pytest.mark.offline)
