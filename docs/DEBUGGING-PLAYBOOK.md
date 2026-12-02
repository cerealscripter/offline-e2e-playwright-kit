# Offline Debugging & Codebase Analysis Playbook

**Scenario:** *"I just received this repository. Something is broken, I have zero outbound internet, and I need root cause, a verified fix, a clean report, and a portable bundle I can hand off."*

This 12-phase runbook uses **only Python 3, local `git`, Chrome / Chrome for Testing, and Playwright**. Every command is written as **one physical line at column 0** for safe copy-paste inside an airgapped Linux VM.

---

## Quick Reference Card (20 Most-Used Commands)

| # | Task | Single-Line Command |
| --- | --- | --- |
| 1 | Verify repo integrity | `git status --short && git fsck --full` |
| 2 | Stage wheels (connected host only) | `python3 -m pip download --dest /opt/wheels -r requirements.txt` |
| 3 | Bootstrap airgapped VM | `bash scripts/setup_offline.sh` |
| 4 | Offline pip install (manual) | `PIP_NO_INDEX=1 PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 python3 -m pip install --no-index --find-links=/opt/wheels -r requirements.txt` |
| 5 | Verify pytest discovery | `python3 -m pytest --collect-only -q` |
| 6 | Verify local Chrome binary | `/usr/bin/google-chrome --version` |
| 7 | Run fast smoke tests | `python3 -m pytest -q --no-cov -k smoke --base-url=http://127.0.0.1:4173` |
| 8 | Run full repo & route scan | `python3 -m pytest -q -m repo --no-cov --base-url=http://127.0.0.1:4173` |
| 9 | Assert zero outbound requests | `python3 -m pytest -q --no-cov -k test_zero_external_requests --base-url=http://127.0.0.1:4173` |
| 10 | Run changed-code impact tests | `E2E_BASE_REF=origin/main python3 -m pytest -q -m changes --no-cov --base-url=http://127.0.0.1:4173` |
| 11 | Run full E2E audit pipeline | `E2E_BASE_REF=HEAD~1 python3 tools/e2e_audit.py --base HEAD~1 --base-url http://127.0.0.1:4173` |
| 12 | Attach Playwright via CDP | `python3 -m pytest -q --no-cov --allow-cdp --cdp-url=http://127.0.0.1:9222 -k smoke` |
| 13 | Check Python syntax across repo | `python3 -m compileall -q .` |
| 14 | AST summary ([debugkit.py](../tools/debugkit.py)) | `python3 tools/debugkit.py ast-summary . --format json --json-out artifacts/ast-summary.json` |
| 15 | Import cycle check ([debugkit.py](../tools/debugkit.py)) | `python3 tools/debugkit.py imports . --cycles-only` |
| 16 | Complexity hotspots ([debugkit.py](../tools/debugkit.py)) | `python3 tools/debugkit.py complexity . --top 15` |
| 17 | JUnit failure triage ([debugkit.py](../tools/debugkit.py)) | `python3 tools/debugkit.py error-triage artifacts/junit.xml` |
| 18 | Inspect Playwright trace offline | `python3 -m playwright show-trace artifacts/trace-FAILURE.zip` |
| 19 | Open HTML report in Chrome | `python3 tools/cola_bridge.py open-report` |
| 20 | Build & verify portable bundle | `python3 mega-guide/tools/pipeline.py && sha256sum -c mega-guide/dist/SHA256SUMS.txt` |

---

## Phase Overview

| Phase | Goal | Primary Tooling | Key Artifact(s) |
| --- | --- | --- | --- |
| 1 | Clone & Verify Integrity | `git fsck`, `git status` | `artifacts/phase1-git-integrity.txt` |
| 2 | Wheel Stage & Offline Install | `pip download`, `setup_offline.sh` | `/opt/wheels/`, `/opt/e2e-venv/` |
| 3 | Baseline E2E & Browser Health | `pytest`, Chrome for Testing, CDP | `artifacts/junit.xml`, `artifacts/report.html` |
| 4 | Repo Scan & Route Discovery | `tests/test_repo_scan.py` | `repo-structure.json`, `route-inventory.json`, `accessibility.txt` |
| 5 | AST, Imports & Complexity Scan | Python stdlib `ast`, `compileall` | `artifacts/ast-audit.json` |
| 6 | Git Forensics & Churn | `git log`, `git bisect`, `cola_bridge.py` | `artifacts/git-trace-*.log`, suspect SHA |
| 7 | Diff Impact Mapping | `tests/test_code_changes.py`, `e2e_audit.py` | `changed-files.json`, `changed-routes.json`, `e2e-audit.json` |
| 8 | Failure Triage & Trace Inspection | `playwright show-trace`, `junit.xml`, `coverage.xml` | Triaged root-cause hypothesis |
| 9 | Minimal Offline-Safe Fix | Targeted edit + regression test | Clean `git diff` |
| 10 | Re-Run & Regression Gate | `pytest -k`, `test_zero_external_requests` | Green `artifacts/junit.xml` & `e2e-audit.json` |
| 11 | Report & Local Review | `cola_bridge.py open-report` | `artifacts/report.html`, `e2e-audit.json` |
| 12 | Migrate & Replicate | `mega-guide/tools/pipeline.py` | `mega-guide/dist/bundle.zip`, `SHA256SUMS.txt` |

---

## Phase 1 — Clone & Verify Integrity

Confirm the repository transfer is intact, there are no corrupted git objects, and you know the exact starting `HEAD`.

```bash
mkdir -p artifacts && git status --short && git rev-parse HEAD && git fsck --full > artifacts/phase1-git-integrity.txt 2>&1
```

Check that core kit files exist:

```bash
git ls-files conftest.py pyproject.toml requirements.txt tools/e2e_audit.py tools/cola_bridge.py
```

**Expected artifacts:**
- `artifacts/phase1-git-integrity.txt` (empty or clean object check; exit code `0`).
- Recorded baseline commit SHA from `git rev-parse HEAD`.

---

## Phase 2 — Wheel Stage & Offline Venv Install

**2A. On a connected staging machine ONLY (never inside the airgapped VM):**

```bash
python3 -m pip download --dest /opt/wheels -r requirements.txt
```

**2B. Inside the airgapped VM (transfer `/opt/wheels` + repo first):**

```bash
bash scripts/setup_offline.sh
```

Or step-by-step manually (one physical line each):

```bash
python3 -m venv /opt/e2e-venv
```

```bash
export PIP_NO_INDEX=1 PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers PW_TEST_HTML_REPORT_OPEN=never TZ=UTC LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONHASHSEED=0
```

```bash
/opt/e2e-venv/bin/python -m pip install --no-index --find-links=/opt/wheels -r requirements.txt
```

```bash
/opt/e2e-venv/bin/python -m pytest --collect-only -q
```

**Expected artifacts:**
- `/opt/wheels/*.whl` populated on staging host.
- `/opt/e2e-venv/` installed cleanly with zero network calls.
- `--collect-only -q` outputs all collected tests with exit code `0`.

---

## Phase 3 — Baseline E2E & Browser Health

Verify the local Chrome / Chrome for Testing binary is executable and run the fast smoke suite against your local target app (`http://127.0.0.1:4173` by default).

```bash
/usr/bin/google-chrome --version && /opt/e2e-venv/bin/python -m pytest -q --no-cov -k smoke --base-url=http://127.0.0.1:4173
```

Optional: launch a persistent offline Chrome once and attach Playwright over CDP to save startup time across triage loops:

```bash
/usr/bin/google-chrome --headless=new --remote-debugging-port=9222 --user-data-dir=/tmp/cdp-profile --no-first-run --no-default-browser-check --disable-background-networking --disable-component-update --disable-extensions --disable-sync --disable-dev-shm-usage --no-sandbox --host-resolver-rules=MAP * 0.0.0.0, EXCLUDE localhost, EXCLUDE 127.0.0.1 about:blank &
```

```bash
/opt/e2e-venv/bin/python -m pytest -q --no-cov --allow-cdp --cdp-url=http://127.0.0.1:9222 -k smoke
```

**Expected artifacts:**
- `artifacts/junit.xml` (baseline test counts, timings, failure messages).
- `artifacts/report.html` (self-contained HTML summary).
- `artifacts/pytest.log` (detailed fixture & browser health log).
- `artifacts/trace-*.zip` and `artifacts/test-failed-*.png` for any initial failures.

---

## Phase 4 — Repo Scan & Route Discovery

Map what the application actually serves, how long routes take, what ARIA tree renders, and whether any hidden external URLs are requested.

```bash
/opt/e2e-venv/bin/python -m pytest -q -m repo -k "repo_scan or route_inventory or accessibility or zero_external_requests or offline_behavior" --no-cov --base-url=http://127.0.0.1:4173
```

**Expected artifacts:**
- `artifacts/repo-structure.json` — tracked file count, top-level directories, extensions, missing core files.
- `artifacts/route-inventory.json` — HTTP status, `<title>`, `<h1>`, link/image counts, text length, navigation timing (`domContentLoaded`, `load`, `responseStart`), wall time, DOM bytes per route.
- `artifacts/route-*.png` — full-page screenshots for every discovered route.
- `artifacts/accessibility.txt` — ARIA snapshot of `/` (or body text fallback).
- `artifacts/offline-behavior.json` — behavior when `context.set_offline(True)` is forced.

---

## Phase 5 — AST, Imports & Complexity Scan (Pure Stdlib)

Before touching code, check every Python file offline for syntax errors, suspicious imports, and high-complexity functions using Python's built-in `compileall` and `ast` modules — zero external linters needed.

Check syntax across the repo:

```bash
/opt/e2e-venv/bin/python -m compileall -q .
```

Generate a pure-stdlib AST inventory (`artifacts/ast-audit.json` — functions, classes, imports, and McCabe-style branch counts per file):

```bash
/opt/e2e-venv/bin/python -c "import ast,json,pathlib; root=pathlib.Path('.'); rows=[]; [rows.append({'file':str(p),'imports':sorted({n.module or '' for n in ast.walk(t) if isinstance(n,ast.ImportFrom)}|{a.name for n in ast.walk(t) if isinstance(n,ast.Import) for a in n.names}),'defs':[{'name':d.name,'line':d.lineno,'branches':1+sum(isinstance(x,(ast.If,ast.For,ast.While,ast.Try,ast.With,ast.IfExp)) for x in ast.walk(d))} for d in ast.walk(t) if isinstance(d,(ast.FunctionDef,ast.AsyncFunctionDef))]}) for p in sorted(root.rglob('*.py')) if '.venv' not in p.parts and 'artifacts' not in p.parts for t in [ast.parse(p.read_text(encoding='utf-8',errors='ignore'))]]; pathlib.Path('artifacts/ast-audit.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')"
```

**Expected artifacts:**
- Clean `compileall` exit code (`0`), or exact `SyntaxError` file/line.
- `artifacts/ast-audit.json` — per-file import graph and branch-complexity hotspots.

---

## Phase 6 — Git Forensics

Locate when and where the regression entered using local `git` history.

Identify recent commits and the most frequently modified files (churn hotspots):

```bash
git log -n 20 --oneline --stat
```

```bash
git log --name-only --pretty=format: -n 50 | sort | uniq -c | sort -rn | head -n 20
```

Search commit diffs for a broken symbol, route, or config key (`git log -S`):

```bash
git log -n 10 --oneline -S "REPLACE_WITH_BROKEN_SYMBOL"
```

Automate regression commit isolation with `git bisect` (against a known-good commit `GOOD_SHA`):

```bash
git bisect start HEAD GOOD_SHA && git bisect run /opt/e2e-venv/bin/python -m pytest -q --no-cov -k smoke
```

Always reset bisect when finished:

```bash
git bisect reset
```

Capture a local `GIT_TRACE` snapshot if git hooks/config behave unexpectedly:

```bash
/opt/e2e-venv/bin/python tools/cola_bridge.py trace
```

**Expected artifacts:**
- Suspect commit SHA and blamed lines (`git blame -w -M -C <file>`).
- `artifacts/git-trace-*.log` (if git tracing was captured).

---

## Phase 7 — Diff Impact Mapping

Map every file changed since your baseline ref (`HEAD~1`, `origin/main`, or `GOOD_SHA`) to candidate web routes and test coverage.

```bash
E2E_BASE_REF=HEAD~1 /opt/e2e-venv/bin/python tools/e2e_audit.py --base HEAD~1 --base-url http://127.0.0.1:4173
```

To inspect changed-code impact tests specifically:

```bash
E2E_BASE_REF=origin/main /opt/e2e-venv/bin/python -m pytest -q -m changes --no-cov --base-url=http://127.0.0.1:4173
```

**Expected artifacts:**
- `artifacts/changed-files.json` — modified paths, guessed route candidates, and `referenced_in_tests` boolean.
- `artifacts/changed-routes.json` — live HTTP status for every candidate route.
- `artifacts/e2e-audit.json` — unified diff + JUnit totals + top 12 slowest tests + first 25 failures + stdout/stderr tails.

---

## Phase 8 — Failure Triage

Inspect the structured artifacts before changing application code.

Print a quick summary of failing test cases from `artifacts/e2e-audit.json`:

```bash
/opt/e2e-venv/bin/python -c "import json; d=json.load(open('artifacts/e2e-audit.json')); print(json.dumps({'totals':d['junit'].get('totals'),'failures':d['junit'].get('failures'),'slowest':d['junit'].get('slowest')[:5]},indent=2))"
```

Open a failed test's Playwright trace locally (offline viewer):

```bash
/opt/e2e-venv/bin/python -m playwright show-trace artifacts/trace-FAILURE.zip
```

### Triage Decision Table

| Symptom | Likely Cause | Next Check |
| --- | --- | --- |
| `external URLs attempted: [...]` | App loads CDN font/script/analytics | Replace with local vendored asset or loopback mock |
| `Executable doesn't exist at .../chromium-*` | Missing `--chrome-path` or `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` | Pass `--chrome-path=/usr/bin/google-chrome` |
| `browser_health` console / HTTP `>= 400` error | Broken API route, missing static asset, uncaught JS exception | Inspect `artifacts/pytest.log` + `artifacts/trace-*.zip` |
| `TimeoutError` waiting for `networkidle` | Long-polling / SSE or stalled request | Switch test to `domcontentloaded` + explicit locator wait |
| `changed routes not serving` | Route rename broke `_route_candidates()` or app router | Update app router or `_route_candidates()` in `tests/test_code_changes.py` |
| `dirty worktree` in `test_git_worktree_clean` | Untracked artifacts or uncommitted edits | Ensure `artifacts/` is gitignored or commit/stash changes |

**Expected artifacts:**
- Confirmed root cause tied to a specific file, line, route, or external request.

---

## Phase 9 — Fix (Minimal, Deterministic, Offline-Safe)

Apply the smallest possible fix and add or update a regression test in `tests/`.

Guardrails while fixing:
- **Never** add `--disable-web-security` or `--allow-running-insecure-content`.
- **Never** silence `browser_health` console/page/HTTP errors — fix the underlying defect.
- **Keep fixtures offline-safe:** respect `--allow-hosts`, `TZ=UTC`, `LANG=C.UTF-8`, `PYTHONHASHSEED=0`.
- **If adding a Git Cola `guitool` action:** double-quote the entire `cmd` string, escape inner quotes (`\"`), and read `ARGS` / `FILENAME` / `DIRNAME` via `os.environ` in Python (your script needs no shell, but note Git Cola itself launches `cmd` via `sh -c` — see [SCOUT-FINDINGS §4.3](SCOUT-FINDINGS.md#43-verified-env-injection--new-findings)).

**Expected artifacts:**
- Minimal `git diff` fixing the bug plus a targeted test with appropriate markers (`@pytest.mark.e2e`, `.smoke`, `.offline`).

---

## Phase 10 — Re-Run & Regression Gate

Verify the targeted fix first, then run the full offline suite and coverage check.

```bash
/opt/e2e-venv/bin/python -m pytest -vv -s --maxfail=1 --tb=long -k "TARGET_TEST_NAME" --base-url=http://127.0.0.1:4173
```

Run the zero-external-requests invariant explicitly:

```bash
/opt/e2e-venv/bin/python -m pytest -q --no-cov -k test_zero_external_requests --base-url=http://127.0.0.1:4173
```

Run the full offline audit gate with coverage:

```bash
E2E_BASE_REF=HEAD~1 /opt/e2e-venv/bin/python tools/e2e_audit.py --base HEAD~1 --base-url http://127.0.0.1:4173
```

**Expected artifacts:**
- Exit code `0` from `tools/e2e_audit.py`.
- `artifacts/coverage.xml` updated with branch coverage metrics.
- `artifacts/e2e-audit.json` showing `failures: 0` and `errors: 0`.

---

## Phase 11 — Report & Local Review

Review the self-contained HTML report in Chrome for Testing (never default system browser or Firefox/Edge/IE).

```bash
/opt/e2e-venv/bin/python tools/cola_bridge.py open-report
```

Or check the audit JSON summary directly in the terminal:

```bash
/opt/e2e-venv/bin/python -c "import json; d=json.load(open('artifacts/e2e-audit.json')); print(json.dumps({k:d[k] for k in ('generated_at','base_ref','returncode','elapsed_seconds','changed_files','junit')},indent=2))"
```

**Expected artifacts:**
- `artifacts/report.html` (self-contained, zero CDN references).
- `artifacts/junit.xml` (CI-compatible test summary).
- `artifacts/e2e-audit.json` (auditable sign-off record).

---

## Phase 12 — Migrate & Replicate

Package the guide, spreadsheet config, and verification tests into a reproducible, checksum-verified bundle to ship to another airgapped environment.

Regenerate `SETUP.xlsx` (if env vars or config changed) and build `mega-guide/dist/`:

```bash
/opt/e2e-venv/bin/python mega-guide/tools/build_xlsx.py && /opt/e2e-venv/bin/python mega-guide/tools/pipeline.py
```

Verify bundle integrity with SHA-256 checksums:

```bash
cd mega-guide/dist && sha256sum -c SHA256SUMS.txt
```

**Expected artifacts:**
- `mega-guide/SETUP.xlsx` (pure-stdlib OOXML config workbook).
- `mega-guide/dist/bundle.zip` (portable archive containing `MASTER.md`, `SETUP.xlsx`, `tests/`, `manifest.json`, `SHA256SUMS.txt`).
- `mega-guide/dist/manifest.json` & `mega-guide/dist/SHA256SUMS.txt` (cryptographic integrity proof for airgap transfer).

---

## Quick Jump by Symptom

| Emergency Symptom | Jump To |
| --- | --- |
| Transfer might be corrupted or dirty | [Phase 1](#phase-1--clone--verify-integrity) |
| `pip install` tries PyPI / `playwright` tries CDN | [Phase 2](#phase-2--wheel-stage--offline-venv-install) |
| Chrome won't launch or crashes as root | [Phase 3](#phase-3--baseline-e2e--browser-health) |
| Unfamiliar codebase — need routes & structure fast | [Phase 4](#phase-4--repo-scan--route-discovery) |
| Suspect syntax error, circular import, or huge function | [Phase 5](#phase-5--ast-imports--complexity-scan-pure-stdlib) |
| Worked yesterday, broken today — find culprit commit | [Phase 6](#phase-6--git-forensics) |
| PR/branch changed 15 files — what routes are affected? | [Phase 7](#phase-7--diff-impact-mapping) |
| Need to inspect trace ZIP, console errors, or slow pages | [Phase 8](#phase-8--failure-triage) |

---

## Exit Code Reference (`pytest` & `e2e_audit.py`)

| Code | Meaning | Typical Action |
| --- | --- | --- |
| `0` | All collected tests passed | Proceed to [Phase 11](#phase-11--report--local-review) |
| `1` | Tests collected and ran, at least one failed | Inspect `artifacts/e2e-audit.json` & `artifacts/trace-*.zip` ([Phase 8](#phase-8--failure-triage)) |
| `2` | Interrupted or internal error (e.g. missing `e2e_audit.py` / syntax error) | Run Phase 5 `compileall` and check `artifacts/pytest.log` |
| `4` | CLI usage or `pyproject.toml` config error (`--strict-config` / `--strict-markers`) | Fix typo in marker or CLI flag |
| `5` | Zero tests collected | Check `--repo-root`, `-k` expression, or `test_*.py` naming |

---

## Debugging Cookbook (5 Symptom -> Command Recipes)

Concrete, copy-paste-safe one-liners for the five most common offline incident patterns using [tools/e2e_audit.py](../tools/e2e_audit.py) and [tools/debugkit.py](../tools/debugkit.py).

### Recipe 1: "Tests fail on an unfamiliar branch — tell me what changed and which tests cover it"

```bash
E2E_BASE_REF=origin/main python3 tools/e2e_audit.py --base origin/main --base-url http://127.0.0.1:4173
```

With `tools/debugkit.py` (`diff-impact` maps git diff Python symbols directly to referencing test files):

```bash
python3 tools/debugkit.py diff-impact --base origin/main --format json --json-out artifacts/diff-impact.json
```

### Recipe 2: "A Python module crashes or hangs on import — find cycles, risky calls, and complexity hotspots"

```bash
python3 tools/debugkit.py imports . --cycles-only
```

```bash
python3 tools/debugkit.py complexity . --top 15
```

### Recipe 3: "Suite failed with 12 errors in CI/VM — group failures by root cause and rank slowest tests"

```bash
python3 tools/debugkit.py error-triage artifacts/junit.xml --format json --json-out artifacts/error-triage.json
```

Or inspect the Playwright execution trace ZIP for a single failing browser test locally:

```bash
python3 -m playwright show-trace artifacts/trace-FAILURE.zip
```

### Recipe 4: "App passes online on dev laptop, fails in the airgapped VM"

Run the strict 3-layer offline invariant check and inspect attempted outbound hosts:

```bash
python3 -m pytest -q --no-cov -k "zero_external_requests or offline_behavior" --base-url=http://127.0.0.1:4173
```

### Recipe 5: "Worked 20 commits ago — find the exact commit and author churn hotspot"

Generate a deterministic bisect plan and inspect churn/bus-factor hotspots:

```bash
python3 tools/debugkit.py git-forensics . --format json --json-out artifacts/git-forensics.json
```

```bash
python3 tools/debugkit.py bisect-plan --good GOOD_SHA --bad HEAD
```

---

## SCOUT-Derived Pre-Flight Checklist (10 Items)

Derived from [docs/SCOUT-FINDINGS.md](SCOUT-FINDINGS.md) (Sections 2 & 5) so you catch structural, git, and Git Cola gotchas before spending time debugging symptoms:

- [ ] **1. Run AST & import pre-flight before browser tests:** Execute `python3 tools/debugkit.py ast-summary .` and `imports . --cycles-only` before launching Chrome.
- [ ] **2. Prefer AST `diff-impact` over substring matching:** `tests/test_code_changes.py` uses `stem in test_text`; pair it with `python3 tools/debugkit.py diff-impact --base HEAD~1` to avoid false positives.
- [ ] **3. Triage JUnit & `pytest.log` structurally:** Use `python3 tools/debugkit.py error-triage artifacts/junit.xml` and `trace-parse` instead of reading truncated stdout/stderr tails.
- [ ] **4. Inspect `coverage.xml` per changed file:** Confirm modified branches are actually exercised rather than relying on aggregate repo coverage.
- [ ] **5. Check git churn & blame hotspots early:** Run `python3 tools/debugkit.py git-forensics .` to surface high-churn files and large blobs before guessing.
- [ ] **6. Watch for dirty-worktree test friction:** `test_git_worktree_clean` fails whenever untracked or modified files exist; keep `artifacts/` ignored or commit/stash changes first.
- [ ] **7. Align git diff base semantics:** `tools/e2e_audit.py` runs `base..HEAD` two-dot diff, whereas `tests/test_code_changes.py` uses `--diff-filter=ACMRTUXB` with `HEAD` fallback.
- [ ] **8. Verify `sh` & `DIRNAME` for Git Cola actions:** Git Cola's `cola/cmds.py` invokes `guitool.*.cmd` via `['sh', '-c', cmd]` and injects `DIRNAME` alongside `FILENAME` when `needsfile = true`.
- [ ] **9. Never hand-edit generated `.gitconfig` packs:** Regenerate via `python3 tools/gen_cola_config.py` so `git config --file ... --list` round-trip quoting verification passes.
- [ ] **10. Verify wheelhouse & `MASTER.md` scope:** `mega-guide/MASTER.md` currently implements Chapters 1–9 (Ch. 10–50 planned); if adding optional analysis libraries beyond `debugkit.py` stdlib, stage their wheels too.

---

## Verification & Evidence

Summary of the independent round-1 gate in [docs/VERIFY-REPORT.md](VERIFY-REPORT.md):

- **PASS across all host-runnable checks:**
  - `27/27` Python files compile cleanly (`py_compile`, `FAILS=0`).
  - `46/46` `cola-tools.gitconfig` actions (`159` keys, `46` shortcuts, `0` duplicates, `0` forbidden shell tokens) + `9/9` `cola-e2e.gitconfig` actions (`23` keys) parse and round-trip cleanly.
  - `37/37` `debugkit` subcommands in `cola-tools.gitconfig` match `debugkit.build_parser()` (`12` subcommand choices) and `9/9` `cola_bridge.py` subcommands match literally.
  - Standalone runners pass offline: `tests/test_debugkit.py` (`10/10`) and `tests/test_gen_cola_config.py` (`8/8`).
  - `mega-guide/SETUP.xlsx` and `mega-guide/dist/SETUP.xlsx` (`zipfile.testzip() = None`, `8` sheets), `manifest.json` (`9/9` SHA-256), `SHA256SUMS.txt` (`SHA256SUMS_MATCH_MANIFEST = True`), and `bundle.zip` (`13` entries, `testzip() = None`) all verified clean.
  - AST fallback collection confirmed `18` `test_*.py` files and `62` test functions with zero duplicate names.
- **2 Environment-Blocked Checks (`3a` & `3b`) & Exact Remediation:**
  - `python -m pytest --collect-only -q` (repo root `3a` and `mega-guide/tests` `3b`) returned `No module named pytest` because `pytest` + Playwright plugins are not installed on the Windows evaluation host.
  - **Remediation:** Inside the airgapped Linux VM with staged wheels, run `bash scripts/setup_offline.sh` (or `PIP_NO_INDEX=1 /opt/e2e-venv/bin/python -m pip install --no-index --find-links=/opt/wheels -r requirements.txt`), then re-run `/opt/e2e-venv/bin/python -m pytest --collect-only -q` and exercise the 46 `Debug/*` Git Cola actions against a live loopback server to verify full GUI action semantics.

---

## Next References

- [README.md](../README.md) — Hub overview, Quick Start, and repo map.
- [docs/AWESOME-SOURCES.md](AWESOME-SOURCES.md) — 112 curated external tools & specs.
- [docs/GIT-COLA-AUTOMATION.md](GIT-COLA-AUTOMATION.md) — Launch any of Phases 3, 6, 7, 10, or 11 from Git Cola's `Actions > E2E` menu.
- [docs/GIT-COLA-AUTO.md](GIT-COLA-AUTO.md) & [tools/gen_cola_config.py](../tools/gen_cola_config.py) — 46 auto-generated `Debug/*` Git Cola actions ([cola-tools.gitconfig](../cola-tools.gitconfig)).
- [tools/debugkit.py](../tools/debugkit.py) & [tests/test_debugkit.py](../tests/test_debugkit.py) — Pure-stdlib AST, complexity, import, forensics & JUnit triage toolkit.
- [docs/SCOUT-FINDINGS.md](SCOUT-FINDINGS.md) — Repo gap audit, 30 citable tools, Git Cola `sh -c`/`DIRNAME` corrections & P0–P2 plan.
- [docs/VERIFY-REPORT.md](VERIFY-REPORT.md) — Independent verification report (`27/27` compile, `46/46` actions valid, `9/9` SHA-256, `2` env-blocked `pytest` checks).
- [mega-guide/MASTER.md](../mega-guide/MASTER.md) — Architecture & reference guide (Ch. 1–9 written; Ch. 10–50 planned).
