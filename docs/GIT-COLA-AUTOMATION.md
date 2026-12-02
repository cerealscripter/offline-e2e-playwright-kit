# Git Cola as an Automation Launch Pad (Playwright / Puppeteer / pytest)

Git Cola's `guitool.*` actions are just **shell commands launched from the repo root with injected environment variables**. That means any CLI automation — Playwright pytest suites, Puppeteer scripts, coverage audits, report viewers — can be a menu item. This document is the canonical setup, with copy-paste-safe config and the bridge in `tools/cola_bridge.py`.

> Scope: Chrome / Chrome for Testing only. Git Cola never opens Firefox, Edge, or IE.

---

## 1. How Git Cola actions work (foundation)

Source: [Git Cola docs — Custom GUI Actions](https://git-cola.github.io/share/doc/git-cola/html/git-cola.html#custom-gui-actions) · [v1.9.4 reference](https://git-cola.readthedocs.io/en/v1.9.4/custom.html) · [git-cola/git-cola on GitHub](https://github.com/git-cola/git-cola)

| Key | Meaning |
| --- | --- |
| `cmd` | Required. Command line run from repo root. |
| `needsfile` | Only enabled when a file/diff is selected; guarantees `FILENAME`. |
| `noconsole` | Run without an output console. |
| `norescan` | Don't rescan the working tree after. |
| `background` | Async; implies `noconsole` + `norescan`. |
| `confirm` | Ask before running (ignored if a prompt is set). |
| `argprompt` | Prompt for text → `ARGS`. Implies confirmation. |
| `revprompt` | Prompt for a revision → `REVISION`. |
| `revunmerged` | Restrict revision picker to unmerged branches. |
| `title` / `prompt` | Dialog title / intro text. |
| `shortcut` | Hotkey (avoid built-ins). |

**Injected environment variables** (from the docs): `GIT_GUITOOL` (tool name), `FILENAME` (selected file), `CUR_BRANCH` (current branch, empty when detached), `ARGS` (argprompt text), `REVISION` (revprompt value).

**Menu nesting:** a `/` in the tool name creates submenus — `[guitool "E2E/Run/Full Suite"]` → `Actions > E2E > Run > Full Suite`.

---

## 2. Quoting rules that silently break actions

Verified locally with `git config --file … --list`:

| Problem | Bad (truncates) | Good |
| --- | --- | --- |
| Bare `#` in value | `cmd = python x.py -m "#$ARGS"` → value ends at `#` | `cmd = "python x.py -m \"#$ARGS\""` |
| Raw inner `"` | breaks parse | escape as `\"` inside a double-quoted value |
| Backslashes | eaten | escape as `\\` |
| Shell metacharacters | need `sh -c` (unavailable in VM) | avoid shell entirely — Python reads env vars |

**Rule:** always double-quote the whole `cmd` value and escape inner quotes/backslashes. Never rely on `$ARGS` interpolation in the config — the Python bridge reads `ARGS` from `os.environ`.

Snippet tests live in `mega-guide/tests/test_gitcola_snippets.py`.

---

## 3. The bridge (`tools/cola_bridge.py`)

A single Python entry point reads the Git Cola env and dispatches:

| Subcommand | What it does | Git Cola use |
| --- | --- | --- |
| `e2e-run` | Full offline Playwright pytest suite | One-click regression run |
| `e2e-changed` | `e2e_audit.py --base <ARGS or HEAD~1>` | Audit a branch/PR before merge |
| `e2e-smoke` | `-k smoke` fast checks | Pre-commit sanity |
| `e2e-file` | `-k <stem of FILENAME>` | Test the file you selected |
| `cdp-probe` | Ping `http://127.0.0.1:9222/json/version` | Verify offline Chrome is up |
| `cdp-playwright` | Playwright `--allow-cdp` smoke | Reuse the running Chrome |
| `open-report` | Open `artifacts/report.html` **in Chrome for Testing** | View results without WAN |
| `status` | Print injected env + paths | Debug an action |
| `trace` | Capture `GIT_TRACE` to artifacts | Diagnose git issues |

Invocation form (Windows host path shown; use the Linux path in the VM):

```powershell
python "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\cola_bridge.py" status
```

---

## 4. Recommended gitconfig block (Python-only)

Write to a separate file, e.g. `cola-e2e.gitconfig`, then include it. Every `cmd` is a single physical line, double-quoted, no shell.

```gitconfig
# Git Cola -> E2E automation (Chrome for Testing, offline)
[guitool "E2E/Run/Full Suite"]
    cmd = "python \"C:/Users/zacha/OneDrive/Documents/Default Project/playwright-offline-e2e/tools/cola_bridge.py\" e2e-run"
    background = true
    title = Run full offline E2E suite

[guitool "E2E/Run/Smoke"]
    cmd = "python \"C:/Users/zacha/OneDrive/Documents/Default Project/playwright-offline-e2e/tools/cola_bridge.py\" e2e-smoke"
    background = true
    title = Run smoke tests

[guitool "E2E/Changed/Audit Branch"]
    cmd = "python \"C:/Users/zacha/OneDrive/Documents/Default Project/playwright-offline-e2e/tools/cola_bridge.py\" e2e-changed"
    argprompt = Base ref (e.g. HEAD~1 or origin/main)
    title = Audit changed code

[guitool "E2E/File/Test Selected"]
    cmd = "python \"C:/Users/zacha/OneDrive/Documents/Default Project/playwright-offline-e2e/tools/cola_bridge.py\" e2e-file"
    needsfile = true
    title = E2E tests for selected file

[guitool "E2E/Chrome/Probe CDP"]
    cmd = "python \"C:/Users/zacha/OneDrive/Documents/Default Project/playwright-offline-e2e/tools/cola_bridge.py\" cdp-probe"
    title = Probe offline Chrome CDP

[guitool "E2E/Chrome/Playwright via CDP"]
    cmd = "python \"C:/Users/zacha/OneDrive/Documents/Default Project/playwright-offline-e2e/tools/cola_bridge.py\" cdp-playwright"
    background = true
    title = Playwright smoke via CDP

[guitool "E2E/Report/Open in Chrome"]
    cmd = "python \"C:/Users/zacha/OneDrive/Documents/Default Project/playwright-offline-e2e/tools/cola_bridge.py\" open-report"
    title = Open HTML report

[guitool "E2E/Debug/Show Env"]
    cmd = "python \"C:/Users/zacha/OneDrive/Documents/Default Project/playwright-offline-e2e/tools/cola_bridge.py\" status"
    title = Show Git Cola injected env

[guitool "E2E/Debug/Git Trace"]
    cmd = "python \"C:/Users/zacha/OneDrive/Documents/Default Project/playwright-offline-e2e/tools/cola_bridge.py\" trace"
    title = Capture git trace
```

Install / verify (PowerShell, one line each, no backticks):

```powershell
git config --global --add include.path "C:/Users/zacha/OneDrive/Documents/Default Project/playwright-offline-e2e/cola-e2e.gitconfig"
```

```powershell
git config --global --get-regexp "^guitool\.E2E"
```

```powershell
git config --file "C:/Users/zacha/OneDrive/Documents/Default Project/playwright-offline-e2e/cola-e2e.gitconfig" --list
```

Restart Git Cola to load the new `Actions > E2E` menu.

---

## 5. Playwright vs Puppeteer — what to use when

Source: [Playwright Python docs](https://playwright.dev/python/docs/intro) · [Puppeteer docs](https://pptr.dev/) · [Chrome DevTools Protocol](https://chromedevtools.github.io/devtools-protocol/) · [pytest-puppeteer plugin](https://pypi.org/project/pytest-puppeteer/) · [pytest-playwright plugin](https://pypi.org/project/pytest-playwright/)

| Dimension | Playwright (Python) | Puppeteer (Node) / pyppeteer (Python) |
| --- | --- | --- |
| Language | Python first | Node primary; pyppeteer is Python port |
| Fixtures for pytest | Official `pytest-playwright` | `pytest-puppeteer` (community) |
| Auto-waiting | Built-in, robust | Manual waits more common |
| Video/trace/screenshot | Built-in via CLI flags | Manual configuration |
| CDP attach | `connect_over_cdp()` | `puppeteer.connect({browserURL})` |
| Airgap fit | ✅ Excellent | ✅ if Node/wheels staged |
| Recommendation here | **Primary** | Optional for Node-centric repos |

Both drive Chrome for Testing over the same DevTools Protocol. Launch once with `--remote-debugging-port=9222` and either framework can attach — see `docs/CDP-CHROME-FOR-TESTING.md`.

---

## 6. Puppeteer + pytest patterns (optional path)

If your repo is Node-centric, stage Puppeteer and use the same offline Chrome. Example `conftest.py` for pytest with pyppeteer (Python):

```python
import asyncio, os, pytest

CFT = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH", "/opt/chrome-for-testing/chrome-linux64/chrome")

@pytest.fixture
def puppeteer_page():
    from pyppeteer import launch
    async def make():
        browser = await launch(
            executablePath=CFT,
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-background-networking",
                  "--host-resolver-rules=MAP * 0.0.0.0, EXCLUDE localhost, EXCLUDE 127.0.0.1"],
        )
        page = await browser.newPage()
        await page.goto("http://127.0.0.1:4173/")
        return browser, page
    browser, page = asyncio.get_event_loop().run_until_complete(make())
    yield page
    asyncio.get_event_loop().run_until_complete(browser.close())
```

Git Cola can launch it exactly the same way — add `guitool "E2E/Puppeteer/Run"` pointing to `python -m pytest -q -k puppeteer`. The bridge pattern is framework-agnostic.

---

## 7. Flow: from a Git Cola click to a report

```
Git Cola Actions > E2E > Changed/Audit Branch
   │  (argprompt → ARGS="origin/main")
   ▼
cola_bridge.py e2e-changed
   ▼
tools/e2e_audit.py --base origin/main
   ├─ git diff --name-only  → changed files
   ├─ _route_candidates()   → candidate routes
   ├─ pytest (conftest.py offline guard, health collectors)
   └─ junit.xml + report.html + e2e-audit.json
   ▼
Git Cola Actions > E2E > Report/Open in Chrome  → local HTML report
```

---

## 8. Tips & tricks

- Use `background = true` for long suites so Git Cola doesn't freeze.
- Use `needsfile = true` for file-scoped actions (guarantees `FILENAME`).
- Use `argprompt` for the base ref — it implies confirmation, so no accidental runs.
- Shortcut namespaces to avoid collisions: Analytics `Ctrl+Alt+*`, Observability `Ctrl+Alt+Shift+*`, E2E/Utility `Shift+Alt+*`.
- Never assign built-ins: `Ctrl+S/E/D/J/K/L`, `Ctrl+Enter`, `Ctrl+I`, `Ctrl+U`, `Ctrl+R`.
- Debug any action with `E2E/Debug/Show Env` first — it prints exactly what Git Cola injected.
- All actions are read-only or local-write; destructive git actions use `confirm = true`.

---

## 9. Further reading (Awesome-style sourcing)

- [Git Cola — Custom GUI Actions](https://git-cola.github.io/share/doc/git-cola/html/git-cola.html#custom-gui-actions)
- [git-cola/git-cola source](https://github.com/git-cola/git-cola)
- [Awesome Git GUI tools](https://github.com/search?q=guitool+gitconfig&type=code)
- [Playwright Python](https://playwright.dev/python/docs/intro) · [pytest-playwright](https://pypi.org/project/pytest-playwright/)
- [Puppeteer](https://pptr.dev/) · [pyppeteer](https://github.com/pyppeteer/pyppeteer) · [pytest-puppeteer](https://pypi.org/project/pytest-puppeteer/)
- [Chrome for Testing downloads](https://googlechromelabs.github.io/chrome-for-testing/) · [Chrome for Testing announcement](https://developer.chrome.com/blog/chrome-for-testing)
- [Chrome DevTools Protocol](https://chromedevtools.github.io/devtools-protocol/)
- [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) · [Semantic Versioning](https://semver.org/)
