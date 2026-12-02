"""Copy-paste snippet library: CDP attach to offline Chrome for Testing."""
from __future__ import annotations

import json
import urllib.request

import pytest

pytestmark = pytest.mark.e2e


CDP_LAUNCH = (
    "/opt/chrome-for-testing/chrome-linux64/chrome "
    "--headless=new --remote-debugging-port=9222 "
    "--user-data-dir=/tmp/cdp-profile "
    "--no-first-run --no-default-browser-check "
    "--disable-background-networking --disable-component-update "
    "--disable-extensions --disable-sync --disable-dev-shm-usage "
    "--no-sandbox "
    "--host-resolver-rules=MAP * 0.0.0.0, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE ::1 "
    "about:blank"
)


def snippet_cdp_version(url="http://127.0.0.1:9222/json/version"):
    with urllib.request.urlopen(url, timeout=3) as resp:
        return json.load(resp)


def test_cdp_launch_string():
    assert "--remote-debugging-port=9222" in CDP_LAUNCH
    assert "host-resolver-rules" in CDP_LAUNCH


def test_cdp_optional(cypress_marker=None):
    pytest.skip("requires a running CDP instance; launch CDP_LAUNCH first")
