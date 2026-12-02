"""Copy-paste snippet library: offline network guard."""
from __future__ import annotations

from urllib.parse import urlparse

import pytest

pytestmark = pytest.mark.offline


def snippet_allowlist_route(context, allow_hosts):
    """Abort anything not explicitly allowlisted; keep data/blob/about/file."""
    def handler(route):
        parsed = urlparse(route.request.url)
        if parsed.scheme in ("data", "blob", "about", "file"):
            return route.continue_()
        if (parsed.hostname or "").lower() in allow_hosts:
            return route.continue_()
        return route.abort("blockedbyclient")
    context.route("**/*", handler)
    return handler


def snippet_resolver_rules() -> list[str]:
    return ["--host-resolver-rules=MAP * 0.0.0.0, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE ::1"]


def test_allowlist_handler(context, allow_hosts):
    handler = snippet_allowlist_route(context, allow_hosts)
    assert callable(handler)
    context.unroute("**/*", handler)


def test_resolver_rules():
    assert "MAP * 0.0.0.0" in snippet_resolver_rules()[0]


def test_blocked_schemes():
    from urllib.parse import urlparse
    for url in ["data:text/html,hi", "about:blank", "blob:http://127.0.0.1/x"]:
        assert urlparse(url).scheme in ("data", "blob", "about")
