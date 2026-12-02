# Offline E2E Playwright Kit

[![Offline First](https://img.shields.io/badge/offline--first-zero%20WAN%20at%20runtime-0f766e.svg)](#3-layer-offline-isolation)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776ab.svg)](requirements.txt)
[![Browser](https://img.shields.io/badge/browser-Chrome%20for%20Testing-4285f4.svg)](docs/AWESOME-SOURCES.md#chrome-for-testing--chrome-devtools-protocol)
[![Framework](https://img.shields.io/badge/E2E-Playwright%20%2B%20pytest-2ead33.svg)](pyproject.toml)
[![Git Cola](https://img.shields.io/badge/Git%20Cola-guitool%20actions-f05032.svg)](docs/GIT-COLA-AUTOMATION.md)
[![CI](https://img.shields.io/badge/CI-offline%20template-64748b.svg)](.github/workflows/offline-e2e.yml)
[![Awesome Sources](https://img.shields.io/badge/awesome-sources%20(120)-8b5cf6.svg)](docs/AWESOME-SOURCES.md)

**Airgapped, Python-only Playwright + pytest E2E testing, codebase forensics, and Git Cola automation kit for Chrome for Testing — zero outbound network at runtime.**

> **Target environment:** Network-isolated x86-64 Linux VM or container with locally installed Chrome / Chrome for Testing, Python 3, and `git`. No `curl`, `wget`, `jq`, `awk`, `sed`, `grep`, `sh`, or Node tooling is required at test runtime. All shell examples below use **one physical line at column 0**.

---

## Contents

- [Quick Start (3 One-Liners)](#quick-start-3-one-liners)
- [Feature Matrix](#feature-matrix)
- [Repository Map](#repository-map)
- [Debugging & Analysis](#debugging--analysis)
- [Git Cola Integration](#git-cola-integration)
- [3-Layer Offline Isolation](#3-layer-offline-isolation)
- [Environment Variables & CLI Reference](#environment-variables--cli-reference)
- [Awesome Sources](#awesome-sources) *(120 curated, categorized, licensed references)*
- [CI Status Note](#ci-status-note)
- [Verification Status](#verification-status)
- [Repo Maturity Roadmap](#repo-maturity-roadmap)
- [Contributor Onboarding](#contributor-onboarding)
- [FAQ](#faq)
- [Contributing & License](#contributing--license)

---

## Quick Start (3 One-Liners)

**1. Stage Python wheels on a connected host (never run inside the airgapped VM):**

```bash
python3 -m pip download --dest /opt/wheels -r requirements.txt
```

**2. Install inside the airgapped VM using staged wheels only:**

```bash
PIP_NO_INDEX=1 PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 python3 -m pip install --no-index --find-links=/opt/wheels -r requirements.txt
```

**3. Run the full offline E2E & changed-code audit against your local app:**

```bash
python3 tools/e2e_audit.py --base HEAD~1 --base-url http://127.0.0.1:4173
```

> Prefer the full VM bootstrap script? Run `bash scripts/setup_offline.sh` inside the target VM after copying `/opt/wheels` and the repo, or use optional host shortcuts in [Makefile](Makefile) (`make help`).

---

## Feature Matrix

| Capability | Implementation | Output / Guarantee | Runtime Network |
| --- | --- | --- | --- |
| **3-Layer Offline Guard** | `conftest.py` (`--host-resolver-rules`, `offline_guard`, `--offline-mode`) | Blocks all non-allowlisted hosts at DNS + Playwright + context layers | Zero |
| **Browser Health Assertions** | `conftest.py::browser_health` (autouse) | Fails tests on console errors, page errors, failed requests, HTTP `>= 400` | Zero |
| **Repo Structure Inventory** | `tests/test_repo_scan.py::test_repository_structure` | `artifacts/repo-structure.json` (tracked files, layout, missing core files) | Zero |
| **Route Discovery & Timings** | `tests/test_repo_scan.py::test_route_inventory` | `artifacts/route-inventory.json` + full-page `artifacts/route-*.png` | Loopback only |
| **Accessibility Tree Audit** | `tests/test_repo_scan.py::test_accessibility_snapshot` | `artifacts/accessibility.txt` (ARIA tree / text fallback) | Loopback only |
| **Zero-External-Request Gate** | `tests/test_repo_scan.py::test_zero_external_requests` | Asserts `0` outbound requests outside `--allow-hosts` | Loopback only |
| **Offline-Mode Resilience** | `tests/test_repo_scan.py::test_offline_behavior` | `artifacts/offline-behavior.json` | Zero |
| **Changed-Code Impact Map** | `tests/test_code_changes.py` + `tools/e2e_audit.py` | `changed-files.json`, `changed-routes.json`, `e2e-audit.json` | Loopback only |
| **Self-Contained Reports** | `pyproject.toml` (`pytest-html`, `junitxml`, `pytest-cov`) | `artifacts/report.html` (no CDN), `junit.xml`, `coverage.xml`, `trace-*.zip` | Zero |
| **CDP Browser Reuse** | `conftest.py` (`--allow-cdp`, `--cdp-url`) | Attaches Playwright to an already-running offline Chrome for Testing | Loopback only |
| **Git Cola Launch Pad** | `tools/cola_bridge.py` + `cola-e2e.gitconfig` | 9 `Actions > E2E` menu commands (run, smoke, changed, CDP, report, trace) | Loopback only |
| **Portable Migration Pipeline** | `mega-guide/tools/pipeline.py` + `build_xlsx.py` | Pure-stdlib `SETUP.xlsx` + `dist/bundle.zip` + `SHA256SUMS.txt` | Zero |

---

## Repository Map

```text
playwright-offline-e2e/
├── .gitignore                       # Ignores caches, venvs, artifacts/, wheels/, chrome-linux64/, new dist/ outputs
├── conftest.py                      # Offline Chrome args, resolver rules, health & allowlist fixtures
├── pyproject.toml                   # Pytest defaults, markers, coverage, self-contained HTML/JUnit
├── requirements.txt                 # Pinned Python dependencies for offline wheel staging
├── Dockerfile                       # Low-footprint offline image (staged wheels + Chrome for Testing)
├── Makefile                         # Optional host convenience targets (VM runtime remains Python-only)
├── cola-e2e.gitconfig               # Git Cola custom actions (Actions > E2E > ...)
├── cola-tools.gitconfig             # Auto-generated 48 Git Cola actions (Actions > Debug > ...)
├── scripts/
│   └── setup_offline.sh             # Airgapped VM venv + wheel install + audit bootstrap
├── tools/
│   ├── e2e_audit.py                 # Git diff -> pytest -> JUnit/JSON combined audit driver
│   ├── cola_bridge.py               # Python-only Git Cola -> Playwright/pytest/CDP dispatcher
│   ├── debugkit.py                  # Pure-stdlib AST, complexity, imports, forensics & triage CLI
│   └── gen_cola_config.py           # Manifest -> cola-tools.gitconfig generator + round-trip verifier
├── tests/
│   ├── test_repo_scan.py            # Repo structure, route inventory, a11y, zero-WAN, offline tests
│   ├── test_code_changes.py         # Git diff impact mapping, changed route smoke, worktree hygiene
│   ├── test_debugkit.py             # Self-contained unit & CLI verification for tools/debugkit.py
│   └── test_gen_cola_config.py      # Quoting, shortcut-collision & git-config verification tests
├── docs/
│   ├── DEBUGGING-PLAYBOOK.md        # 12-phase runbook + 5-recipe Debugging Cookbook
│   ├── AWESOME-SOURCES.md           # 120 curated, categorized, licensed references & specs
│   ├── GIT-COLA-AUTOMATION.md       # Canonical Git Cola guitool setup, quoting rules & Playwright/Puppeteer guide
│   ├── GIT-COLA-AUTO.md             # Auto-generated 48-action Debug/* Git Cola guide
│   ├── SCOUT-FINDINGS.md            # Repo audit, 30 citable tools, Git Cola sh -c/DIRNAME findings & P0/P1/P2 plan
│   └── VERIFY-REPORT.md             # Independent verification: 27 files compile, 48 actions valid, 2 env-blocked
├── mega-guide/
│   ├── MASTER.md                    # Offline E2E, analysis & migration reference (TOC 50 chapters; 1-9 written, rest outlined)
│   ├── SETUP.xlsx                   # Pure-stdlib generated multi-sheet configuration workbook
│   ├── tools/
│   │   ├── build_xlsx.py            # Zero-dependency OOXML XLSX writer
│   │   └── pipeline.py              # Three-input (MASTER.md + SETUP.xlsx + tests/) -> dist/ bundler
│   ├── tests/                       # Copy-paste snippet verification suites
│   └── dist/                        # Reproducible bundle.zip, manifest.json, SHA256SUMS.txt
└── .github/
    ├── workflows/offline-e2e.yml    # Static CI template using pre-staged container image
    ├── ISSUE_TEMPLATE/              # Structured YAML bug report & feature request forms
    └── PULL_REQUEST_TEMPLATE.md     # PR template with offline/determinism checklist
```

---

## Debugging & Analysis

Just inherited an unfamiliar or broken repository in an airgapped environment? Start with the **[12-Phase Offline Debugging Playbook](docs/DEBUGGING-PLAYBOOK.md)**.

It walks end-to-end from initial clone verification through wheel staging, baseline browser health, repo/route/ARIA scanning, pure-stdlib Python AST/import/complexity analysis, git forensics (`bisect` / `blame` / churn), diff impact mapping (`tools/e2e_audit.py`), Playwright trace triage, deterministic fixes, regression gating, HTML/JSON reporting, and portable `dist/` migration.

Key analysis commands (one physical line each):

```bash
python3 -m pytest -q -m repo -k "repo_scan or route_inventory or accessibility" --no-cov
```

```bash
E2E_BASE_REF=origin/main python3 tools/e2e_audit.py --base origin/main --base-url http://127.0.0.1:4173
```

```bash
python3 mega-guide/tools/pipeline.py
```

For deep architecture internals, JSON schemas, and the 100-item operational checklist, see [mega-guide/MASTER.md](mega-guide/MASTER.md).

### Pure-Stdlib Codebase Forensics ([tools/debugkit.py](tools/debugkit.py))

Run zero-dependency AST, complexity, import-cycle, dead-code, git-forensics, and diff-impact scans directly with Python 3.10+ (verified by [tests/test_debugkit.py](tests/test_debugkit.py); one physical line each):

```bash
python3 tools/debugkit.py ast-summary . --format json --json-out artifacts/ast-summary.json
```

```bash
python3 tools/debugkit.py complexity . --top 15
```

```bash
python3 tools/debugkit.py imports . --cycles-only
```

```bash
python3 tools/debugkit.py error-triage artifacts/junit.xml
```

```bash
python3 tools/debugkit.py diff-impact --base HEAD~1
```

> **Scout & Verification Reports:** See [docs/SCOUT-FINDINGS.md](docs/SCOUT-FINDINGS.md) for the repo gap audit (30 citable tools, Git Cola `sh -c`/`DIRNAME` findings, P0–P2 plan) and [docs/VERIFY-REPORT.md](docs/VERIFY-REPORT.md) for the independent verification gate (`27/27` files compile, `48/48` actions valid, `9/9` SHA-256 clean, XLSX `testzip` clean, `2` host env-blocked `pytest` checks).

---

## Git Cola Integration

Launch any offline Playwright, Puppeteer, CDP, or `pytest` audit directly from Git Cola's `Actions > E2E` menu without shell wrappers:

- **Canonical Setup & Bridge Guide:** [docs/GIT-COLA-AUTOMATION.md](docs/GIT-COLA-AUTOMATION.md) — covers `guitool.*` keys, injected env vars (`GIT_GUITOOL`, `FILENAME`, `CUR_BRANCH`, `ARGS`, `REVISION`), gitconfig quoting traps, `tools/cola_bridge.py`, and Playwright vs Puppeteer over CDP.
- **Included Config Pack:** [cola-e2e.gitconfig](cola-e2e.gitconfig) — 9 ready-to-include actions (`E2E/Run/Full Suite`, `E2E/Run/Smoke`, `E2E/Run/Selected File`, `E2E/Changed/Audit Branch`, `E2E/Chrome/Probe CDP`, `E2E/Chrome/Playwright via CDP`, `E2E/Report/Open in Chrome`, `E2E/Debug/Show Env`, `E2E/Debug/Git Trace`).
- **Auto-Generated Debug Pack:** [docs/GIT-COLA-AUTO.md](docs/GIT-COLA-AUTO.md), [cola-tools.gitconfig](cola-tools.gitconfig), [tools/gen_cola_config.py](tools/gen_cola_config.py), and [tests/test_gen_cola_config.py](tests/test_gen_cola_config.py) auto-generate and round-trip verify 48 `[guitool "Debug/..."]` actions across `Debug/AST/`, `Debug/Git/`, `Debug/E2E/`, `Debug/Trace/`, and `Debug/Impact/`.

> **Known correction:** Git Cola's `RunConfigAction.do` (`cola/cmds.py`) always launches `guitool.*.cmd` via `['sh', '-c', cmd]` (so Git Cola itself requires a POSIX `sh` such as Git-for-Windows `sh`, even though our Python scripts are shell-free) and injects `DIRNAME` alongside `FILENAME` when `needsfile = true` — see [docs/SCOUT-FINDINGS.md (Section 4.3)](docs/SCOUT-FINDINGS.md#43-verified-env-injection--new-findings).

Copy-paste install/regenerate (PowerShell, single physical line each):

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --json
```

```powershell
git config --global --add include.path "C:/Users/zacha/OneDrive/Documents/Default Project/playwright-offline-e2e/cola-tools.gitconfig"
```

Quick install on Windows (single physical line):

```powershell
git config --global --add include.path "C:/Users/zacha/OneDrive/Documents/Default Project/playwright-offline-e2e/cola-e2e.gitconfig"
```

---

## 3-Layer Offline Isolation

This kit enforces strict local-only execution across three independent layers so tests fail fast rather than silently leaking or flaking on missing WAN:

1. **DNS / Resolver Layer (`conftest.py::RESOLVER_OFFLINE`):** Passes `--host-resolver-rules=MAP * 0.0.0.0, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE ::1` plus telemetry-disabling flags (`--disable-background-networking`, `--disable-component-update`, `--disable-sync`, `--metrics-recording-only`).
2. **Playwright Route Interception (`conftest.py::offline_guard`):** Autouse fixture aborts any request whose hostname is not in `--allow-hosts` (`localhost,127.0.0.1,::1` by default) and blocks service workers (`service_workers="block"`) so cached SW responses cannot mask server regressions.
3. **Context Offline Emulation (`--offline-mode`):** Toggles `context.set_offline(True)` to validate graceful offline handling in `test_offline_behavior`.

> **Security & Scope:** Only Google Chrome / Chrome for Testing is automated. Standard Firefox, Microsoft Edge, Internet Explorer, WSL (`wsl.exe`), DA-Ubuntu, and Ubuntu-24.04 are never touched. Never add `--disable-web-security` or `--allow-running-insecure-content`.

---

## Environment Variables & CLI Reference

| Variable / Flag | Default / Recommended | Purpose |
| --- | --- | --- |
| `PIP_NO_INDEX` | `1` | Forbids PyPI lookups; requires `--find-links` local wheels |
| `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD` | `1` | Prevents `playwright install` from downloading browsers |
| `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` | `/opt/chrome-for-testing/chrome-linux64/chrome` | Pins Chrome for Testing binary (`--chrome-path` overrides) |
| `PW_TEST_HTML_REPORT_OPEN` | `never` | Prevents `pytest-html` / Playwright from launching a viewer |
| `TZ` / `LANG` / `LC_ALL` / `PYTHONHASHSEED` | `UTC` / `C.UTF-8` / `0` | Deterministic timestamps, sorting, and Unicode output |
| `E2E_BASE_REF` | `HEAD~1` | Baseline git ref for `tests/test_code_changes.py` & `e2e_audit.py` |
| `--allow-hosts` | `localhost,127.0.0.1,::1` | Comma-separated host allowlist for `offline_guard` |
| `--allow-cdp` / `--cdp-url` | `false` / `http://127.0.0.1:9222` | Attach to a pre-launched offline Chrome instance |

---

## Awesome Sources

Looking for the underlying specs, static-analysis tools, git forensics utilities, OOXML references, or Awesome lists behind this kit?

See **[docs/AWESOME-SOURCES.md](docs/AWESOME-SOURCES.md)** — a curated, categorized catalog of **120 citable resources** covering Playwright/pytest/Puppeteer, Chrome for Testing & CDP, Python AST/static analysis/call graphs, Git forensics, Git Cola actions, OOXML/XLSX specs, offline/airgap testing, SBOM/audit tools, and Awesome standards.

---

## CI Status Note

- **Workflow file:** [.github/workflows/offline-e2e.yml](.github/workflows/offline-e2e.yml)
- **Status:** Static offline CI template triggered on `push` to `main` or `workflow_dispatch`.
- **Important:** The workflow expects the pre-built offline container image (`ghcr.io/cerealscripter/offline-e2e-playwright-kit:latest`, defined in [Dockerfile](Dockerfile)) containing pre-staged `/opt/wheels` and `chrome-linux64/`. All tests themselves remain 100% offline (`PIP_NO_INDEX=1`, `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1`, zero outbound network at test time). Build the image locally once on a connected staging host before enabling runners in an airgapped registry.

---

## Verification Status

Independent verification ([docs/VERIFY-REPORT.md](docs/VERIFY-REPORT.md)) and build-time stdlib checks (zero network, zero browser downloads):

| Check | Command / Target | Observed Result | Source |
| --- | --- | --- | --- |
| **Python Compile Gate** | `python -m py_compile` (all `.py`) | `27/27` files compile (`FAILS=0`) | [docs/VERIFY-REPORT.md](docs/VERIFY-REPORT.md), [pyproject.toml](pyproject.toml) |
| **DebugKit CLI & Tests** | `tools/debugkit.py selftest` + `tests/test_debugkit.py` | selftest + unit tests PASS (live count: `py -3 tools/debugkit.py selftest`) | [tools/debugkit.py](tools/debugkit.py), [tests/test_debugkit.py](tests/test_debugkit.py) |
| **Git Cola E2E Config** | `git config --file cola-e2e.gitconfig --list` | `23` keys, `9` `cmd` valid, `0` forbidden shell tokens | [cola-e2e.gitconfig](cola-e2e.gitconfig), [tools/cola_bridge.py](tools/cola_bridge.py) |
| **Git Cola Debug Config** | `gen_cola_config.py --verify-only` + `test_gen_cola_config.py` | `48/48` actions valid, `165` keys, `0` dup shortcuts, all tests PASS (live count: `py -3 tests/test_gen_cola_config.py`) | [cola-tools.gitconfig](cola-tools.gitconfig), [tools/gen_cola_config.py](tools/gen_cola_config.py), [tests/test_gen_cola_config.py](tests/test_gen_cola_config.py) |
| **Subcommand Cross-Check** | `debugkit.build_parser()` vs `cola-tools.gitconfig` | `39/39` debugkit + `9/9` bridge subcommands verified | [docs/VERIFY-REPORT.md](docs/VERIFY-REPORT.md#check-table) |
| **XLSX & Bundle Integrity** | `zipfile.testzip()` + `SHA256SUMS.txt` | `SETUP.xlsx` (`8` sheets) & `bundle.zip` (`13` entries) clean; `9/9` SHA-256 match | [mega-guide/SETUP.xlsx](mega-guide/SETUP.xlsx), [mega-guide/dist/SHA256SUMS.txt](mega-guide/dist/SHA256SUMS.txt), [mega-guide/dist/manifest.json](mega-guide/dist/manifest.json), [mega-guide/dist/bundle.zip](mega-guide/dist/bundle.zip) |
| **AST Test Inventory** | `ast.parse` fallback across `test_*.py` | `18` test files, 100+ test functions (live: AST fallback in VERIFY-REPORT), `0` duplicate names | [mega-guide/tests/test_offline_guard_snippets.py](mega-guide/tests/test_offline_guard_snippets.py), [mega-guide/tests/test_cdp_snippets.py](mega-guide/tests/test_cdp_snippets.py), [mega-guide/tests/test_gitcola_snippets.py](mega-guide/tests/test_gitcola_snippets.py) |
| **Pytest Collection (`3a`, `3b`)** | `pytest --collect-only -q` (root & `mega-guide/tests`) | `2` env-blocked (`No module named pytest` on host) — run inside VM after wheel install | [docs/VERIFY-REPORT.md](docs/VERIFY-REPORT.md#residual-risks), [scripts/setup_offline.sh](scripts/setup_offline.sh) |

> **Regenerating verification evidence:** Install staged wheels in the target VM (`bash scripts/setup_offline.sh`), run `python3 tools/debugkit.py selftest`, `python3 -m pytest --collect-only -q`, and `python3 tools/e2e_audit.py --base HEAD~1 --base-url http://127.0.0.1:4173` to refresh `artifacts/e2e-audit.json` and update [docs/VERIFY-REPORT.md](docs/VERIFY-REPORT.md).

---

## Repo Maturity Roadmap

| Priority | Status | Capability / Deliverable | Location |
| --- | --- | --- | --- |
| **P0** | Done | 3-layer offline Chrome isolation & `browser_health` fixtures | [conftest.py](conftest.py), [pyproject.toml](pyproject.toml), [requirements.txt](requirements.txt) |
| **P0** | Done | Airgapped VM wheel bootstrap script & ignore hygiene | [scripts/setup_offline.sh](scripts/setup_offline.sh), [.gitignore](.gitignore) |
| **P0** | Done | Repo structure, route inventory, ARIA, zero-WAN & offline scans | [tests/test_repo_scan.py](tests/test_repo_scan.py) |
| **P0** | Done | Changed-code diff impact tests & combined JSON/JUnit audit driver | [tests/test_code_changes.py](tests/test_code_changes.py), [tools/e2e_audit.py](tools/e2e_audit.py) |
| **P0** | Done | Git Cola `Actions > E2E` bridge & 9-action config pack | [tools/cola_bridge.py](tools/cola_bridge.py), [cola-e2e.gitconfig](cola-e2e.gitconfig), [docs/GIT-COLA-AUTOMATION.md](docs/GIT-COLA-AUTOMATION.md) |
| **P0** | In progress | Mega Guide (9/50 chapters written, 41 outlined), pure-stdlib OOXML `SETUP.xlsx` & `dist/` pipeline | [mega-guide/MASTER.md](mega-guide/MASTER.md), [mega-guide/dist/MASTER.md](mega-guide/dist/MASTER.md), [mega-guide/tools/build_xlsx.py](mega-guide/tools/build_xlsx.py), [mega-guide/tools/pipeline.py](mega-guide/tools/pipeline.py) |
| **P0** | Done | Awesome README hub, 120 sources, 12-phase playbook, templates, `Makefile` | [docs/AWESOME-SOURCES.md](docs/AWESOME-SOURCES.md), [docs/DEBUGGING-PLAYBOOK.md](docs/DEBUGGING-PLAYBOOK.md), [Makefile](Makefile) |
| **P0** | Done | Pure-stdlib AST/complexity/imports/deadcode/forensics CLI + tests | [tools/debugkit.py](tools/debugkit.py), [tests/test_debugkit.py](tests/test_debugkit.py) |
| **P0** | Done | 48-action `Debug/*` Git Cola generator, config, guide & tests | [tools/gen_cola_config.py](tools/gen_cola_config.py), [cola-tools.gitconfig](cola-tools.gitconfig), [docs/GIT-COLA-AUTO.md](docs/GIT-COLA-AUTO.md), [tests/test_gen_cola_config.py](tests/test_gen_cola_config.py) |
| **P0** | Done | Repo scout findings & independent verification report (`PASS`, 27/27 compile, 48/48 actions, 2 env-blocked) | [docs/SCOUT-FINDINGS.md](docs/SCOUT-FINDINGS.md), [docs/VERIFY-REPORT.md](docs/VERIFY-REPORT.md) |
| **P1** | In Progress | VM `pytest` collection unblock, GUI semantic verification, call graphs, `--allow-dirty`, unified diff | [tests/test_code_changes.py](tests/test_code_changes.py), [tools/e2e_audit.py](tools/e2e_audit.py) |
| **P2** | Planned | `tree-sitter` multi-language AST, SARIF output, [mega-guide/MASTER.md](mega-guide/MASTER.md) Ch. 10–50, GHCR image & `v1.1.0` | [Dockerfile](Dockerfile), [.github/workflows/offline-e2e.yml](.github/workflows/offline-e2e.yml), [CHANGELOG.md](CHANGELOG.md), [CONTRIBUTING.md](CONTRIBUTING.md) |

---

## Contributor Onboarding

First 10 copy-paste commands for a new contributor (one physical line each; use `py -3` on Windows or `python3` on Linux):

1. Verify clean git status & object integrity: `git status --short && git fsck --full`
2. Check Python 3.10+ availability: `python3 --version`
3. Compile-check every Python file offline: `python3 -m compileall -q .`
4. Run pure-stdlib `debugkit.py` self-test suite: `python3 tools/debugkit.py selftest`
5. Parse-check Git Cola E2E & Debug configs: `git config --file cola-e2e.gitconfig --list && git config --file cola-tools.gitconfig --list`
6. Verify XLSX/bundle integrity in [mega-guide/SETUP.xlsx](mega-guide/SETUP.xlsx): `sha256sum -c mega-guide/dist/SHA256SUMS.txt`
7. Confirm pytest test discovery offline: `python3 -m pytest --collect-only -q`
8. Run fast offline smoke checks: `python3 -m pytest -q --no-cov -k smoke --base-url=http://127.0.0.1:4173`
9. Run changed-code audit against `main`: `E2E_BASE_REF=origin/main python3 tools/e2e_audit.py --base origin/main --base-url http://127.0.0.1:4173`
10. Create a feature branch before editing: `git checkout -b feat/my-offline-improvement`

See [CONTRIBUTING.md](CONTRIBUTING.md), [config.yml](.github/ISSUE_TEMPLATE/config.yml), [bug_report.yml](.github/ISSUE_TEMPLATE/bug_report.yml), [feature_request.yml](.github/ISSUE_TEMPLATE/feature_request.yml), [PULL_REQUEST_TEMPLATE.md](.github/PULL_REQUEST_TEMPLATE.md), and snippet tests ([test_xlsx_snippets.py](mega-guide/tests/test_xlsx_snippets.py), [test_pipeline_snippets.py](mega-guide/tests/test_pipeline_snippets.py), [test_health_snippets.py](mega-guide/tests/test_health_snippets.py), [test_migration_snippets.py](mega-guide/tests/test_migration_snippets.py)) before opening a PR.

---

## FAQ

1. **What is the offline guarantee, and how is zero outbound WAN enforced?**
   `conftest.py` enforces three independent offline layers: Chrome resolver rules (`--host-resolver-rules=MAP * 0.0.0.0, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE ::1`) plus telemetry-disabling flags, the autouse `offline_guard` fixture aborting any request outside `--allow-hosts`, and optional `--offline-mode` context emulation (`service_workers="block"` prevents stale SW caches from hiding server regressions).

2. **Should I use Chrome for Testing or system Chrome, and how do I pin the binary?**
   Both work. Inside the VM, `pyproject.toml` defaults to `--browser=chrome --browser-channel=chrome` (system `/usr/bin/google-chrome`). For pinned, auto-update-free CI or portable images, supply Chrome for Testing and set `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/opt/chrome-for-testing/chrome-linux64/chrome` or pass `--chrome-path=/path/to/chrome`.

3. **Why does the runtime avoid `curl`, `wget`, `jq`, `awk`, `sed`, `grep`, and `sh`?**
   Minimal airgapped Linux VMs and slim containers often lack GNU userland extras or consistent shell flags. Keeping every runtime tool (`tools/e2e_audit.py`, `tools/cola_bridge.py`, `mega-guide/tools/*.py`) in pure Python 3 stdlib + `git` + Chrome guarantees identical behavior across hosts and containers.

4. **How do I stage Python dependencies on a connected machine and install them offline?**
   On a connected host run `python3 -m pip download --dest /opt/wheels -r requirements.txt`, transfer `/opt/wheels` and the repo into the VM, and run `bash scripts/setup_offline.sh` (which sets `PIP_NO_INDEX=1` and `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1` and installs via `--find-links=/opt/wheels`).

5. **How do I install and verify the Git Cola `Actions > E2E` menu?**
   Add the included gitconfig with `git config --global --add include.path "<repo>/cola-e2e.gitconfig"`, verify with `git config --global --get-regexp "^guitool\.E2E"`, and restart Git Cola. Full quoting rules and bridge subcommands are in [docs/GIT-COLA-AUTOMATION.md](docs/GIT-COLA-AUTOMATION.md).

6. **How do I run a changed-code impact audit against a branch or commit?**
   Run `E2E_BASE_REF=origin/main python3 tools/e2e_audit.py --base origin/main --base-url http://127.0.0.1:4173`. It runs `git diff --name-only`, maps changed files to likely routes via `_route_candidates()` in [tests/test_code_changes.py](tests/test_code_changes.py), executes `pytest`, and aggregates results into `artifacts/e2e-audit.json`.

7. **How are `artifacts/` outputs structured?**
   Every run writes machine-readable and human-readable outputs to `artifacts/`: `repo-structure.json`, `route-inventory.json`, `route-*.png`, `accessibility.txt`, `offline-behavior.json`, `changed-files.json`, `changed-routes.json`, `e2e-audit.json`, `junit.xml`, `report.html` (self-contained, zero CDN), `coverage.xml`, `pytest.log`, and failure `trace-*.zip` / videos.

8. **Why is `mega-guide/dist/` committed to git even though `.gitignore` ignores `mega-guide/dist/` and `dist/`?**
   The baseline portable bundle (`mega-guide/dist/MASTER.md`, `SETUP.xlsx`, `manifest.json`, `SHA256SUMS.txt`, `bundle.zip`, and `tests/`) is committed intentionally so airgapped teams can verify checksums and copy a ready-to-use package immediately without building first. `.gitignore` ignores any *new* untracked build/runtime artifacts (while keeping `!mega-guide/dist/manifest.json` and `!mega-guide/dist/SHA256SUMS.txt` explicitly unignored); already-tracked baseline files remain tracked until rebuilt via `python3 mega-guide/tools/pipeline.py`.

9. **How do I migrate the guide, config workbook, and snippet tests to another environment?**
   Run `python3 mega-guide/tools/build_xlsx.py` (if env vars changed) followed by `python3 mega-guide/tools/pipeline.py`, verify `sha256sum -c SHA256SUMS.txt` inside `mega-guide/dist/`, and transfer `bundle.zip` alongside `/opt/wheels` (or build the offline [Dockerfile](Dockerfile)).

10. **What if CI runners or Windows hosts hit rate limits, offline blocks, or `"Python was not found"`?**
    Test suites make zero outbound network or external provider API calls, so provider rate limits never affect test execution. `.github/workflows/offline-e2e.yml` is a static template requiring a pre-staged image (`ghcr.io/cerealscripter/offline-e2e-playwright-kit:latest`). On Windows hosts where the Microsoft Store `python.exe` App Execution Alias intercepts `python`, invoke `py -3` directly or disable the alias in Windows App execution aliases.

11. **Which browsers and environments are strictly forbidden?**
    This kit automates **Chrome / Chrome for Testing only**. It never touches, inspects, or automates standard Firefox, Microsoft Edge, or Internet Explorer, and never targets WSL (`wsl.exe`), DA-Ubuntu-26.04, Ubuntu-24.04, or external DataAnnotation resources.

12. **How can I reuse one running Chrome instance across many fast test runs?**
    Launch Chrome once with `--remote-debugging-port=9222` and offline flags, then pass `--allow-cdp --cdp-url=http://127.0.0.1:9222` to `pytest` (or click `Actions > E2E > Chrome > Playwright via CDP` in Git Cola).

---

## Troubleshooting Quick Table

Grounded in `docs/SCOUT-FINDINGS.md` and `docs/VERIFY-REPORT.md`.

| Symptom | Fix |
| --- | --- |
| `python` opens Microsoft Store on Windows | Use `py -3`, or add real Python 3 to PATH; Git Cola actions need real `python` |
| `Cannot exec gitk ... configure a browser` | Set `gui.historybrowser` to quoted absolute CfT path; see `mega-guide` Git Cola chapter |
| `No module named pytest` on host | Expected — E2E runs in the VM via `scripts/setup_offline.sh` |
| `Executable doesn't exist .../chromium-*` | Pass `--chrome-path=/opt/chrome-for-testing/chrome-linux64/chrome` |
| `playwright install` hits network | `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1` + staged wheels |
| Chrome fails as root in container | `--no-sandbox` auto-added when `os.geteuid() == 0` |
| `/dev/shm` errors | `--disable-dev-shm-usage` already set |
| Tests hang on `networkidle` | Use `domcontentloaded` + short wait, as in repo scans |
| External-request assertion fails | Check JUnit message; add only truly local hosts to `--allow-hosts` |
| Empty route inventory | Add `sitemap.xml` or seed links into `_discover_routes()` |
| HTML report tries to open a browser | `PW_TEST_HTML_REPORT_OPEN=never` |
| Git Cola action does nothing | Check shortcut vs built-in conflict; run `E2E/Debug/Show Env` |
| Git Cola cmd truncated at `#` | Double-quote cmd; escape inner `"` as `\"` (see GIT-COLA-AUTOMATION) |
| Manifest SHA mismatch | Re-run `tools/pipeline.py` after editing inputs |
| Dirty-tree test fails | Commit or stash; `test_git_worktree_clean` asserts clean tree |

## Contributing & License

- **Contributing:** Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a PR. All submissions must preserve zero-WAN execution, Chrome-only scope, deterministic settings, and single-line command documentation.
- **Templates:** Use the structured forms in [.github/ISSUE_TEMPLATE/](.github/ISSUE_TEMPLATE/) and the offline verification checklist in [.github/PULL_REQUEST_TEMPLATE.md](.github/PULL_REQUEST_TEMPLATE.md).
- **Changelog:** Tracked in [CHANGELOG.md](CHANGELOG.md) following [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [SemVer](https://semver.org/).
- **License:** No standalone `LICENSE` file is currently committed in the repository root; check with the repository maintainer (`cerealscripter`) before external redistribution.
