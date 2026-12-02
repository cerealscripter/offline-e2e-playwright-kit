# Offline E2E Development, Analysis & Insight Mega Setup
### The definitive, airgapped, Python-only guide to developing, testing, understanding and migrating a repository — with Chrome for Testing, Playwright, pytest, Git Cola, and a portable three-input pipeline

**Version 1.0 · Generated locally · Target: airgapped x86-64 Linux VM + Windows host · Chrome for Testing**

> **Scope note.** Nothing in this guide contacts, inspects, or automates Firefox, Microsoft Edge, or Internet Explorer. No WSL / `wsl.exe`, no DA-Ubuntu-26.04, no Ubuntu-24.04 is used. Only **Chrome / Chrome for Testing** is used for browser testing. All generated data stays local.

---

## Table of Contents

1. [Executive Overview](#1-executive-overview)
2. [Threat Model & Offline Invariants](#2-threat-model--offline-invariants)
3. [Host vs VM Responsibility Split](#3-host-vs-vm-responsibility-split)
4. [Chrome for Testing: Acquisition & Pinning](#4-chrome-for-testing-acquisition--pinning)
5. [Wheel Staging & Transfer](#5-wheel-staging--transfer)
6. [Python Standard Library Toolbox](#6-python-standard-library-toolbox)
7. [Environment Variable Matrix](#7-environment-variable-matrix)
8. [Chrome Flag Matrix](#8-chrome-flag-matrix)
9. [Directory Layout & Conventions](#9-directory-layout--conventions)
10. [pytest Architecture](#10-pytest-architecture)
11. [pyproject.toml Annotated](#11-pyprojecttoml-annotated)
12. [conftest.py Fixture Map](#12-conftestpy-fixture-map)
13. [Offline Network Guard Internals](#13-offline-network-guard-internals)
14. [Browser Health Collectors](#14-browser-health-collectors)
15. [Artifact Configuration Matrix](#15-artifact-configuration-matrix)
16. [CDP Attach to Chrome for Testing](#16-cdp-attach-to-chrome-for-testing)
17. [Determinism & Flake Suppression](#17-determinism--flake-suppression)
18. [Repo-Understanding Strategy](#18-repo-understanding-strategy)
19. [Route Discovery](#19-route-discovery)
20. [Per-Route Inventory Schema](#20-per-route-inventory-schema)
21. [Accessibility Snapshots](#21-accessibility-snapshots)
22. [Performance Timing Extraction](#22-performance-timing-extraction)
23. [Changed-Code Impact Mapping](#23-changed-code-impact-mapping)
24. [Coverage-Guided Gap Analysis](#24-coverage-guided-gap-analysis)
25. [Artifact Taxonomy](#25-artifact-taxonomy)
26. [Git Cola Actions Model](#26-git-cola-actions-model)
27. [Quoting Rules That Bite](#27-quoting-rules-that-bite)
28. [Pure-Python Action Engine](#28-pure-python-action-engine)
29. [Generated Action Config](#29-generated-action-config)
30. [Fixing the gitk / History Browser Error](#30-fixing-the-gitk--history-browser-error)
31. [Installer / Verifier / Uninstaller](#31-installer--verifier--uninstaller)
32. [Ranking Hosted Config Packs](#32-ranking-hosted-config-packs)
33. [Git Cola ↔ E2E Integration](#33-git-cola--e2e-integration)
34. [Spreadsheet-as-Config](#34-spreadsheet-as-config)
35. [Pure-Stdlib XLSX Writer](#35-pure-stdlib-xlsx-writer)
36. [The Three-Input Pipeline](#36-the-three-input-pipeline)
37. [pipeline.py Design](#37-pipelinepy-design)
38. [Migration to Another Environment](#38-migration-to-another-environment)
39. [Offline CI Integration](#39-offline-ci-integration)
40. [Security, Privacy & Rollback](#40-security-privacy--rollback)
41. [Failure Modes](#41-failure-modes)
42. [Master Command Reference](#42-master-command-reference)
43. [CLI Flag Cheat Sheet](#43-cli-flag-cheat-sheet)
44. [Env Var Quick Card](#44-env-var-quick-card)
45. [Fixture Snippet Library](#45-fixture-snippet-library)
46. [Test Snippet Catalog](#46-test-snippet-catalog)
47. [JSON Schema Reference](#47-json-schema-reference)
48. [Operational Checklist (100 items)](#48-operational-checklist-100-items)
49. [Glossary & Templates](#49-glossary--templates)
50. [Index, Appendices & Sign-Off](#50-index-appendices--sign-off)

---

# Part I — Foundations

## 1. Executive Overview

This guide is a single, portable document that describes a complete development-and-analysis loop for a repository you cannot connect to the internet. It answers four questions:

| Question | Answer in this guide |
| --- | --- |
| How do I run a browser E2E suite with zero WAN? | Chrome for Testing + offline Chrome flags + Playwright route guard (Ch. 4, 8, 13) |
| How do I *understand* an unfamiliar repo quickly? | Route inventory, repo scan, accessibility snapshots, timing (Ch. 18–22) |
| How do I know what a code change broke? | Changed-code impact mapping + coverage gaps (Ch. 23–24) |
| How do I move all of this to another machine? | Three-input pipeline: MASTER.md + SETUP.xlsx + tests/ → dist/ (Ch. 34–38) |

### 1.1 Architecture at a glance

```
┌─────────────────────────── WINDOWS HOST ────────────────────────────┐
│  MASTER.md  (this guide)   SETUP.xlsx   tests/*.py   tools/*.py     │
│           └───────────────────┬─────────────────────────────────────┘
│                               │  tools/pipeline.py                  │
│                               ▼                                     │
│                          dist/ + bundle.zip                         │
│                 Git Cola (guitool actions → python cola_tools.py)   │
└───────────────────────────────┬─────────────────────────────────────┘
                                │ approved media transfer
┌───────────────────────────────▼─────────────────────────────────────┐
│                      AIRGAPPED LINUX x86-64 VM                      │
│  Python 3 venv  ·  git  ·  Chrome for Testing  ·  Playwright        │
│  pytest → artifacts/ (junit.xml, report.html, traces, JSON, PNG)    │
│  Network: loopback only (resolver rules + route abort + offline)    │
└─────────────────────────────────────────────────────────────────────┘
```

### 1.2 Design principles

| # | Principle | Consequence |
| --- | --- | --- |
| 1 | Python-only tooling in the VM | No `sh/awk/sed/grep/jq/curl/wget` dependency |
| 2 | Three independent offlining layers | DNS resolver + Playwright route abort + context offline |
| 3 | Deterministic everything | Fixed TZ, locale, viewport, hash seed, color profile |
| 4 | Artifacts are the interface | Tests emit JSON/HTML/XML/PNG; humans read those |
| 5 | One source of truth | `MASTER.md`; spreadsheet and tests are generated/derived |
| 6 | Portable by construction | `dist/` is self-contained with checksums and manifest |

## 2. Threat Model & Offline Invariants

### 2.1 What we assume

- The VM has **no outbound WAN**. We assume zero internet, not "probably none."
- Chrome for Testing is installed locally; Playwright browser downloads are forbidden.
- Python wheels are pre-staged; `PIP_NO_INDEX=1` makes accidental PyPI access impossible.
- The only reachable network is loopback (the app under test at `127.0.0.1`).

### 2.2 Invariants (must always hold)

| Invariant | Enforcement | Test |
| --- | --- | --- |
| No external host contacted | `--host-resolver-rules` + `offline_guard` | `test_zero_external_requests` |
| No browser download | `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1` | install script |
| No PyPI lookup | `PIP_NO_INDEX=1` + `--find-links` | install script |
| No non-Chrome browser | Only `playwright.chromium` used | code review |
| No artifact leaves VM | Local filesystem only, restricted dir | policy |
| No local edits clobbered | include.path, not in-place gitconfig | installer |

### 2.3 What is explicitly out of scope

- Testing against public websites (impossible by design).
- Signed-in flows requiring external identity providers.
- Anything needing a standard browser profile (we never touch those).

## 3. Host vs VM Responsibility Split

| Task | Host (Windows) | VM (Linux) |
| --- | --- | --- |
| Author guide / tests | ✅ | read-only |
| Stage Python wheels | ✅ (networked) | ❌ |
| Download Chrome for Testing | ✅ (networked) | ❌ |
| Build `dist/` bundle | ✅ (pipeline.py) | consume only |
| Run pytest + Chrome | ❌ | ✅ |
| Generate artifacts | ❌ | ✅ |
| Analyze artifacts | either | ✅ |
| Git Cola actions | ✅ | optional |

## 4. Chrome for Testing: Acquisition & Pinning

Chrome for Testing (CfT) is a purpose-built, versioned Chrome binary distributed as a zip. It is deterministic and does not auto-update — ideal for airgapped test rigs.

### 4.1 Acquire on the connected host (never in the VM)

```bash
curl -L -o /tmp/cft.zip https://storage.googleapis.com/chrome-for-testing-public/131.0.6778.85/linux64/chrome-linux64.zip
```

> Replace the version with your pinned release. Record the exact version in `SETUP.xlsx → Overview` and in the manifest.

```bash
unzip -q /tmp/cft.zip -d /opt/chrome-for-testing
```

```bash
/opt/chrome-for-testing/chrome-linux64/chrome --version
```

### 4.2 Pin in config

Prefer an env var so tests never depend on PATH:

```bash
export PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/opt/chrome-for-testing/chrome-linux64/chrome
```

Then launch with `executable_path` from that variable (see conftest pattern below).

### 4.3 CfT vs system Chrome

| Aspect | Chrome for Testing | System Chrome |
| --- | --- | --- |
| Version pinning | Exact, immutable | OS-managed, drifts |
| Auto-update | None | Yes |
| Recommended here | ✅ Primary | Fallback (`channel="chrome"`) |
| Requires download | One-time, on host | Pre-installed |

```python
import os
from playwright.sync_api import sync_playwright

CFT = os.environ.get(
    "PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH",
    "/opt/chrome-for-testing/chrome-linux64/chrome",
)

with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=CFT,
        headless=True,
        args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-background-networking"],
    )
    page = browser.new_page()
    page.goto("http://127.0.0.1:4173/")
    print(page.title())
    browser.close()
```

## 5. Wheel Staging & Transfer

### 5.1 Stage wheels on the host

```bash
python3 -m pip download --dest /opt/wheels -r /opt/e2e/requirements.txt
```

### 5.2 Verify the wheelhouse

```python
from pathlib import Path
wheels = sorted(Path("/opt/wheels").glob("*.whl"))
print(len(wheels), "wheels")
assert wheels, "empty wheelhouse"
```

### 5.3 Transfer

Copy `/opt/wheels`, the kit directory, and the CfT zip via approved media. Generate checksums on the host:

```bash
python3 -c "import hashlib,pathlib; [print(hashlib.sha256(p.read_bytes()).hexdigest(), p.name) for p in pathlib.Path('/opt/wheels').glob('*.whl')]" > SHA256SUMS.txt
```

Verify in the VM:

```bash
python3 -c "import hashlib,pathlib; print(all(hashlib.sha256(pathlib.Path(l.split()[1]).read_bytes()).hexdigest()==l.split()[0] for l in open('SHA256SUMS.txt') if l.strip()))"
```

## 6. Python Standard Library Toolbox

| Module | Use in this kit |
| --- | --- |
| `subprocess` | Call `git`, `pytest`, Chrome; always `capture_output=True, text=True` |
| `pathlib` | All path handling; `.resolve()`, `/` operator, `.rglob()` |
| `json` | Artifacts and manifest |
| `csv` | Spreadsheet-as-config export |
| `zipfile` | XLSX generation, bundle.zip |
| `xml.etree.ElementTree` | Parse sitemap.xml, JUnit XML, build XLSX parts |
| `argparse` | CLI for `pipeline.py`, `e2e_audit.py` |
| `dataclasses` | Typed config records |
| `hashlib` | Checksums and determinism |
| `os` | Env vars, `geteuid()` for root detection |
| `shutil` | Copy bundles, `which("git")` |
| `urllib.request` | CDP `/json/version` on loopback only |
| `time` | Timing, UTC timestamps |

### 6.1 Safe subprocess wrapper

```python
import subprocess
from pathlib import Path

def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True, capture_output=True, text=True, encoding="utf-8",
    ).stdout.strip()
```

```python
def sha256(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
```

## 7. Environment Variable Matrix

| Variable | Value | Scope | Required | Rationale |
| --- | --- | --- | --- | --- |
| `PIP_NO_INDEX` | `1` | install | yes | Forbid PyPI; wheels only |
| `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD` | `1` | install | yes | No browser fetch |
| `PLAYWRIGHT_BROWSERS_PATH` | `/opt/pw-browsers` | runtime | no | Fixed cache root |
| `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` | `/opt/chrome-for-testing/chrome-linux64/chrome` | runtime | yes | Pinned CfT binary |
| `PW_TEST_HTML_REPORT_OPEN` | `never` | runtime | yes | No browser auto-open |
| `TZ` | `UTC` | runtime | yes | Deterministic dates |
| `LANG` | `C.UTF-8` | runtime | yes | Deterministic locale |
| `LC_ALL` | `C.UTF-8` | runtime | yes | Deterministic collation |
| `PYTHONHASHSEED` | `0` | runtime | yes | Stable set/dict order |
| `NO_COLOR` | `1` | runtime | no | Clean logs |
| `E2E_BASE_REF` | `HEAD~1` | runtime | no | Changed-code baseline |
| `NO_PROXY` | `localhost,127.0.0.1,::1` | runtime | yes | Loopback direct |
| `HTTP_PROXY` / `HTTPS_PROXY` | unset | runtime | no | Never a public proxy |
| `CHROME_BIN` | CfT path | runtime | no | Binary override |

Set them all in one line:

```bash
export PIP_NO_INDEX=1 PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/opt/chrome-for-testing/chrome-linux64/chrome PW_TEST_HTML_REPORT_OPEN=never TZ=UTC LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONHASHSEED=0 NO_COLOR=1 NO_PROXY=localhost,127.0.0.1,::1
```

## 8. Chrome Flag Matrix

| Flag | Category | Effect |
| --- | --- | --- |
| `--no-first-run` | determinism | Skip first-run dialog |
| `--no-default-browser-check` | determinism | Skip default-browser prompt |
| `--disable-background-networking` | offline | Kill background requests |
| `--disable-background-timer-throttling` | determinism | Stable timers |
| `--disable-component-update` | offline | No component downloads |
| `--disable-extensions` | determinism | No surprise extensions |
| `--disable-sync` | offline | No account sync |
| `--disable-client-side-phishing-detection` | offline | No reputation lookups |
| `--disable-dev-shm-usage` | container | Avoid `/dev/shm` exhaustion |
| `--no-sandbox` | container | Root-safe (add only when uid 0) |
| `--force-color-profile=srgb` | determinism | Stable screenshot colors |
| `--mute-audio`, `--hide-scrollbars` | determinism | Stable screenshots |
| `--window-size=1440,900` | determinism | Fixed viewport |
| `--host-resolver-rules=MAP * 0.0.0.0, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE ::1` | offline | DNS-level offlining |
| `--remote-debugging-port=9222` | cdp | CDP attach mode |

**Never use:** `--disable-web-security`, `--allow-running-insecure-content` — they mask real application bugs.

## 9. Directory Layout & Conventions

```
mega-e2e-guide/
├── MASTER.md                 ← this guide (source of truth)
├── SETUP.xlsx                ← generated config spreadsheet
├── dist/                     ← generated portable bundle
│   ├── MASTER.md
│   ├── SETUP.xlsx
│   ├── tests/
│   ├── manifest.json
│   ├── SHA256SUMS.txt
│   └── bundle.zip
├── tests/
│   ├── test_offline_guard_snippets.py
│   ├── test_health_snippets.py
│   ├── test_cdp_snippets.py
│   ├── test_gitcola_snippets.py
│   ├── test_xlsx_snippets.py
│   ├── test_pipeline_snippets.py
│   └── test_migration_snippets.py
├── tools/
│   ├── build_xlsx.py
│   └── pipeline.py
└── playwright-offline-e2e/   ← full pytest/Playwright kit
    ├── conftest.py
    ├── pyproject.toml
    ├── requirements.txt
    ├── tests/
    └── tools/e2e_audit.py
```

Conventions: tests prefixed `test_`, snippets are copy-paste units, every generated file gets a SHA-256 in the manifest, artifacts always go to `artifacts/`.
