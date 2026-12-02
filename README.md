# Offline Playwright + pytest E2E kit (Chrome for Testing)

> **Git Cola integration:** see [docs/GIT-COLA-AUTOMATION.md](docs/GIT-COLA-AUTOMATION.md) — launch any Playwright/Puppeteer/pytest flow from Git Cola's Actions menu via `tools/cola_bridge.py` and the included `cola-e2e.gitconfig`.


This kit is designed for a **network-isolated x86-64 Linux VM/container** with a locally installed Google Chrome. It uses **no public internet at runtime**, downloads nothing during tests, and uses only Python + `git` + Chrome. No `curl`, `wget`, `jq`, `awk`, `sed`, `grep`, `sh`, `make`, or Node tooling is required inside the VM.

> The commands below are meant to be pasted into a Linux shell. Each command is **one physical line at column 0**. Do not run the "staging" commands inside the airgapped VM.

---

## 1. What this kit does

| Capability | Where | Output |
| --- | --- | --- |
| Local-Only browser launch | `conftest.py` -> `browser_type_launch_args` | Chrome with offline flags |
| Zero external network | `conftest.py` -> `offline_guard`, `--host-resolver-rules` | Aborted non-allowlisted requests |
| Repo inventory | `tests/test_repo_scan.py::test_repository_structure` | `artifacts/repo-structure.json` |
| Route discovery (sitemap + links + DOM) | `test_route_inventory` | `artifacts/route-inventory.json`, per-route PNGs |
| Accessibility snapshot | `test_accessibility_snapshot` | `artifacts/accessibility.txt` |
| Zero-external-request assertion | `test_zero_external_requests` | pass/fail |
| Offline-mode behavior | `test_offline_behavior` | `artifacts/offline-behavior.json` |
| Changed-code impact | `tests/test_code_changes.py` | `artifacts/changed-files.json`, `changed-routes.json` |
| Full audit driver | `tools/e2e_audit.py` | `artifacts/e2e-audit.json`, `junit.xml`, `report.html` |
| Trace / video / screenshot | pytest-playwright flags | `artifacts/trace-*.zip`, video, PNG |
| Coverage | pytest-cov | `artifacts/coverage.xml`, terminal report |

---

## 2. Staging wheels on a CONNECTED machine (do NOT run in the VM)

```bash
python3 -m pip download --dest /opt/wheels -r /opt/e2e/requirements.txt
```

Optional only if you do NOT use system Chrome and need Playwright's bundled Chromium:

```bash
PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers python3 -m playwright install --with-deps chromium
```

Copy `/opt/wheels` and the kit directory into the VM by approved media. No other network activity is needed.

---

## 3. Install inside the airgapped VM

```bash
bash /opt/e2e/scripts/setup_offline.sh
```

Manual equivalent, one line each:

```bash
python3 -m venv /opt/e2e-venv
```

```bash
export PIP_NO_INDEX=1 PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers TZ=UTC LANG=C.UTF-8 LC_ALL=C.UTF-8
```

```bash
/opt/e2e-venv/bin/python -m pip install --no-index --find-links=/opt/wheels -r /opt/e2e/requirements.txt
```

```bash
/opt/e2e-venv/bin/python -m pytest --collect-only -q
```

---

## 4. Environment variables (all local-only)

| Variable | Recommended value | Why |
| --- | --- | --- |
| `PIP_NO_INDEX` | `1` | Forbid any PyPI lookup; force `--find-links` wheels only |
| `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD` | `1` | Prevent `playwright install` network calls |
| `PLAYWRIGHT_BROWSERS_PATH` | `/opt/pw-browsers` | Fixed local browser cache (unused with system Chrome) |
| `PW_TEST_HTML_REPORT_OPEN` | `never` | Stop Playwright trying to open a browser after tests |
| `TZ` | `UTC` | Deterministic dates/timezones |
| `LANG` / `LC_ALL` | `C.UTF-8` | Deterministic locale and Unicode handling |
| `PYTHONHASHSEED` | `0` | Deterministic dict/set ordering |
| `NO_COLOR` | `1` | Clean CI logs |
| `E2E_BASE_REF` | `HEAD~1` or a commit SHA | Baseline for changed-code tests |
| `HTTP_PROXY` / `HTTPS_PROXY` | unset or `http://127.0.0.1:3128` if an approved local mirror exists | Never point to public proxies |
| `NO_PROXY` | `localhost,127.0.0.1,::1` | Keep loopback direct |
| `CHROME_BIN` | `/usr/bin/google-chrome` | Optional path override used by `--chrome-path` |

---

## 5. Chrome flags explained (`conftest.py::CHROME_ARGS`)

| Flag | Effect |
| --- | --- |
| `--no-first-run`, `--no-default-browser-check` | No first-run dialogs that block automation |
| `--disable-background-networking` | Kills update/ping/telemetry background requests |
| `--disable-component-update`, `--disable-component-extensions-with-background-pages` | No component download attempts |
| `--disable-client-side-phishing-detection` | No remote reputation lookups |
| `--disable-default-apps`, `--disable-extensions` | No surprise apps/extensions |
| `--disable-sync` | No Google account sync traffic |
| `--disable-popup-blocking`, `--disable-prompt-on-repost` | Predictable modal behavior |
| `--disable-breakpad`, `--disable-hang-monitor`, `--disable-ipc-flooding-protection` | Deterministic crash/lifecycle behavior |
| `--disable-dev-shm-usage` | Avoid `/dev/shm` exhaustion in containers |
| `--metrics-recording-only` | No metrics upload |
| `--force-color-profile=srgb` | Stable screenshot colors |
| `--password-store=basic`, `--use-mock-keychain` | No keyring/network credential calls |
| `--mute-audio`, `--hide-scrollbars` | Stable screenshots |
| `--window-size=1440,900` | Fixed viewport baseline |
| `--host-resolver-rules=MAP * 0.0.0.0, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE ::1` | Hard DNS-level offlining; only loopback resolves |
| `--no-sandbox`, `--disable-setuid-sandbox` | Added automatically when running as root in a container |

Never use `--disable-web-security` or `--allow-running-insecure-content` in these tests; they hide real application bugs.

---

## 6. pytest flags in `pyproject.toml`

| Flag | Purpose |
| --- | --- |
| `-ra` | Summary of all test outcomes |
| `--strict-markers`, `--strict-config` | Typos in markers/config become errors |
| `--tb=short` | Short tracebacks, readable logs |
| `--durations=15` | Surface the 15 slowest tests |
| `--browser=chrome --browser-channel=chrome` | Use installed system Chrome, no Playwright browser download |
| `--video=on` | Record video for every test |
| `--screenshot=only-on-failure` | Screenshot only when needed |
| `--trace=retain-on-failure` | Playwright trace ZIP on failure |
| `--output=artifacts` | All artifacts in one local folder |
| `--junitxml=artifacts/junit.xml` | Machine-readable results |
| `--html=artifacts/report.html --self-contained-html` | Single-file HTML report, no CDN |
| `--cov=. --cov-report=term-missing:skip-covered --cov-report=xml:artifacts/coverage.xml` | Coverage with actionable gaps |
| `--timeout=60` | Prevent a hung page from stalling the whole run |

Common overrides:

```bash
/opt/e2e-venv/bin/python -m pytest -q --no-cov -k smoke
```

```bash
/opt/e2e-venv/bin/python -m pytest -vv -s --maxfail=1 --tb=long -k route_inventory
```

```bash
/opt/e2e-venv/bin/python -m pytest --headed --slowmo=250 -k accessibility
```

```bash
/opt/e2e-venv/bin/python -m pytest -n 4 --dist=loadscope
```

---

## 7. python CLI options (pytest-playwright)

| Option | Use |
| --- | --- |
| `--browser=chromium\|firefox\|webkit` | Use `chrome` channel here to avoid downloads |
| `--browser-channel=chrome` | Bind to the locally installed Chrome |
| `--headed` | Visual debugging (still no WAN) |
| `--slowmo=N` | Delay each action by `N` ms |
| `--video=on\|off\|retain-on-failure` | Video policy |
| `--screenshot=on\|off\|only-on-failure` | Screenshot policy |
| `--trace=on\|off\|retain-on-failure` | Trace policy |
| `--output=DIR` | Artifact root |
| `--device="iPhone 13"` | Device emulation (offline-safe) |
| `--connect` | Requires `PW_TEST_CONNECT_WS_ENDPOINT`; prefer CDP path below |

---

## 8. Custom CLI options added by `conftest.py`

| Option | Meaning |
| --- | --- |
| `--base-url=http://127.0.0.1:4173` | App under test; keep on loopback |
| `--chrome-path=/usr/bin/google-chrome` | Exact binary; overrides channel |
| `--allow-hosts=localhost,127.0.0.1,::1` | Traffic allowlist |
| `--allow-cdp` | Attach to an already-running Chrome instead of launching one |
| `--cdp-url=http://127.0.0.1:9222` | CDP endpoint |
| `--no-sandbox` | Add container-safe sandbox flags |
| `--offline-mode` | Set Playwright context `offline=True` |
| `--hard-offline` | Add resolver rules + route aborts (default on) |
| `--repo-root=/opt/e2e` | Repository to analyze |
| `--slowmo=0` | Action delay |
| `--artifacts-dir=/opt/e2e/artifacts` | Artifact output |

---

## 9. Fixture reference

| Fixture | Scope | Purpose |
| --- | --- | --- |
| `browser` | session | Chrome instance or CDP connection |
| `context` | function | Fresh isolated browser context |
| `page` | function | Fresh page |
| `browser_type_launch_args` | session | Launch flags/env/channel |
| `browser_context_args` | session | viewport, locale, timezone, reduced motion, service workers blocked |
| `offline_guard` | function (autouse) | Aborts every non-allowlisted request |
| `browser_health` | function (autouse) | Fails tests on console errors, page errors, failed requests, HTTP >= 400 |
| `artifacts_dir` | session | Artifact folder |
| `allow_hosts` | session | Parsed allowlist |
| `base_url` | session | App URL |
| `trace_on` | function | Explicit trace start/stop |
| `storage_state` | function | Save `state.json` for later reuse |

Reusing a logged-in state:

```python
async def test_with_state(context, storage_state):
    context.set_default_timeout(10000)
    state = storage_state("auth.json")
    assert state.exists()
```

---

## 10. Repo-understanding flow

Run the scan:

```bash
/opt/e2e-venv/bin/python -m pytest -q -m repo -k "repo_scan or route_inventory or accessibility" --no-cov
```

What to read:

1. `artifacts/repo-structure.json` — tracked file count, top-level layout, extensions, missing core files.
2. `artifacts/route-inventory.json` — for each route: HTTP status, title, `h1`, link/image counts, text size, navigation timing, DOM size, wall time.
3. `artifacts/route-*.png` — full-page screenshots; compare visually for layout regressions.
4. `artifacts/accessibility.txt` — ARIA snapshot; check missing landmarks/labels.
5. `artifacts/offline-behavior.json` — how the app behaves when the context is forced offline.
6. `artifacts/junit.xml` + `artifacts/report.html` — pass/fail summary.

Tips:

- Routes come from `sitemap.xml`, `robots.txt`, raw `href` attributes, and live DOM anchors. Anything not in those sources must be added to the test manually.
- `service_workers="block"` prevents cached offline SW responses from masking server regressions.
- `--durations=15` plus `route-inventory.json` wall times tell you which pages are slow without any APM.
- Console/page errors are considered test failures — do not suppress them; fix the app.

---

## 11. Changed-code flow

Default baseline is `HEAD~1`; override it:

```bash
E2E_BASE_REF=origin/main /opt/e2e-venv/bin/python /opt/e2e/tools/e2e_audit.py --base origin/main --base-url http://127.0.0.1:4173
```

Focus on a marker or keyword:

```bash
E2E_BASE_REF=HEAD~3 /opt/e2e-venv/bin/python /opt/e2e/tools/e2e_audit.py --base HEAD~3 -k changed
```

Then read:

1. `artifacts/changed-files.json` — changed files, guessed routes, whether each file is referenced in tests.
2. `artifacts/changed-routes.json` — HTTP status of every guessed route.
3. `artifacts/e2e-audit.json` — combined report: changed files, command, return code, JUnit totals, slowest tests, failures, log tails.
4. `artifacts/coverage.xml` — what the changed code did not exercise.

Mapping rules in `_route_candidates()`: `src/app/pages/about.py` -> `/about`, `/src/app/pages/about`; `index.py`/`main.py`/`app.py` -> `/`. Edit this function to match your repo's routing convention — this is the highest-leverage customization in the kit.

---

## 12. CDP attach trick (already-running Chrome, still offline)

Start Chrome once in the VM with remote debugging and the same offline flags:

```bash
/usr/bin/google-chrome --headless=new --remote-debugging-port=9222 --user-data-dir=/tmp/cdp-profile --no-first-run --no-default-browser-check --disable-background-networking --disable-component-update --disable-extensions --disable-sync --disable-dev-shm-usage --no-sandbox --host-resolver-rules=MAP * 0.0.0.0, EXCLUDE localhost, EXCLUDE 127.0.0.1 about:blank &
```

Then run tests against that browser:

```bash
/opt/e2e-venv/bin/python -m pytest -q --allow-cdp --cdp-url=http://127.0.0.1:9222 --no-cov -k smoke
```

This reuses one browser process, avoids repeated startup cost, and keeps every request inside the VM.

---

## 13. Determinism checklist

- Fixed viewport `1440x900`, `device_scale_factor=1`, `color_scheme=light`, `reduced_motion=reduce`.
- `TZ=UTC`, `LANG=C.UTF-8`, `PYTHONHASHSEED=0`, `force-color-profile=srgb`.
- `service_workers=block`, `Cache-Control: no-cache`.
- `--host-resolver-rules` + route aborts + context offline mode = three independent offlining layers.
- `--strict-markers`, `--strict-config`, `-W error::pytest.PytestUnknownMarkWarning`.
- Video/trace/screenshot retained only when useful to keep artifacts small.

---

## 14. Troubleshooting

| Symptom | Fix |
| --- | --- |
| `Executable doesn't exist at .../chromium-*` | You forgot system Chrome; pass `--chrome-path=/usr/bin/google-chrome` or install channel chrome |
| `playwright install` tries network | `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1`, `--no-index`, pre-staged wheels |
| Chrome fails as root | `--no-sandbox` is auto-added when `os.geteuid() == 0` |
| `/dev/shm` errors | `--disable-dev-shm-usage` is already set |
| Tests hang on `networkidle` | Use `domcontentloaded` + `wait_for_timeout(150)` as in the scans |
| External request assertions fail | Inspect `artifacts/junit.xml` failure message; add host to `--allow-hosts` only if truly local |
| HTML report tries to open a browser | `PW_TEST_HTML_REPORT_OPEN=never` |
| Empty route inventory | Add a `sitemap.xml` or seed links into `_discover_routes()` |
| Traces missing | Use `--trace=on` or wrap a test with the `trace_on` fixture |
| Video missing | `--video=on` requires the Playwright video recorder; check artifact permissions |

---

## 15. Security and scope notes

- All requests are restricted to loopback by DNS resolver rules **and** route interception. No data leaves the VM.
- No standard Firefox, Microsoft Edge, or Internet Explorer is opened, inspected, or automated. Only system Chrome via Playwright.
- No WSL, no `wsl.exe`, no DA-Ubuntu, no Ubuntu-24.04 tooling is used by this kit.
- Reports contain local paths, route names, console errors, and DOM text only. Do not paste secrets into test fixtures.
- Artifacts may contain full page screenshots; store them in a restricted local directory.
