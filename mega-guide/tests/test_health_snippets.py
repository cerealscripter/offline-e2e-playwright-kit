"""Copy-paste snippet library: browser health collectors."""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e


def snippet_collect_errors(page) -> dict:
    state = {"console": [], "pageerror": [], "failed": [], "responses": []}
    page.on("console", lambda m: state["console"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: state["pageerror"].append(str(e)))
    def on_failed(req):
        if "blockedbyclient" not in (req.failure or ""):
            state["failed"].append(f"{req.method} {req.url}")
    page.on("requestfailed", on_failed)
    page.on("response", lambda r: state["responses"].append(f"{r.status} {r.url}") if r.status >= 400 else None)
    return state


def snippet_assert_healthy(state):
    problems = {k: v[:5] for k, v in state.items() if v}
    assert not problems, f"browser health: {problems}"


def test_collector_shape(page, base_url):
    page.goto(base_url + "/", wait_until="domcontentloaded", timeout=15000)
    state = snippet_collect_errors(page)
    assert set(state) == {"console", "pageerror", "failed", "responses"}
    snippet_assert_healthy(state)
