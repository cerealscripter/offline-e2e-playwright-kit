# HANDOFF — offline-e2e-playwright-kit

> Final handoff document. All persistent workstreams are being closed.
> Repo: https://github.com/cerealscripter/offline-e2e-playwright-kit
> Host: Windows 11 (authoring) · Target: airgapped Linux x86-64 VM + system Chrome / Chrome for Testing
> Last updated: 2026-12-02

---

## 1. Fast take

This repository is a **complete, verified, offline-first codebase-debugging and E2E-testing kit**. It was built and hardened over 20+ verification rounds by five parallel workstreams. Final gate: **PASS, zero open defects**. Everything is committed and pushed to `origin/main`.

| Metric | Final value |
| --- | --- |
| Git Cola actions | 48 actions / 165 gitconfig keys, 0 duplicate names/shortcuts |
| Commands | 57/57 Python-only, 0 shell tokens (`sh -c`, `awk`, `sed`, `grep`, `bash`) |
| Python compile | 27/27 files, 0 failures |
| Tests | gen_cola_config 87/87, debugkit 69/69, selftest 30/30 |
| Audits | verify 48/165, prompts 0 violations, drift 0, checksum clean |
| Gates | report-summary / summary-strict / require-all / verify-all / dry-run — all RC 0 |
| Artifacts | bootstrap 6 artifacts, manifest 9/9 SHA-256 clean, XLSX 8 sheets ×2, bundle.zip 13 entries |
| Docs | 120 curated sources, 139+ verified links (0 broken), 12-phase playbook |

---

## 2. Repository map

```
offline-e2e-playwright-kit/
├── README.md                      # Awesome-style hub (feature matrix, quick start, FAQ, roadmap)
├── HANDOFF.md                     # this file
├── CHANGELOG.md                   # Keep-a-Changelog format
├── CONTRIBUTING.md                # contribution rules (Python-only, Chrome-only, offline)
├── LICENSE
├── pyproject.toml                 # pytest addopts, markers, coverage
├── requirements.txt               # pinned test deps (stage as wheels for airgap)
├── conftest.py                    # offline guard, browser health, fixtures
├── Makefile                       # optional host convenience (VM stays Python-only)
├── Dockerfile                     # static template — NOT built/run here
├── .github/
│   ├── workflows/offline-e2e.yml  # CI template (documentation only)
│   └── ISSUE_TEMPLATE/*           # bug/feature templates + PR template
├── scripts/setup_offline.sh       # one-command VM bootstrap (Python-only target)
├── cola-e2e.gitconfig             # 9 E2E Git Cola actions
├── cola-tools.gitconfig           # 48 auto-generated Debug/* Git Cola actions
├── tools/
│   ├── cola_bridge.py             # Git Cola -> E2E bridge (captures DIRNAME, ARGS, REVISION)
│   ├── gen_cola_config.py         # action generator + audit engine (verify-all gates)
│   ├── debugkit.py                # pure-stdlib AST/forensics/triage/diff/trace analysis
│   └── e2e_audit.py               # git diff -> pytest -> JUnit/JSON pipeline
├── tests/                         # E2E scans + repo/code-change tests
├── docs/
│   ├── GIT-COLA-AUTOMATION.md     # Git Cola launch-pad guide
│   ├── GIT-COLA-AUTO.md           # generator/audit CLI reference + CI chains
│   ├── AWESOME-SOURCES.md         # 120 curated, citable, licensed entries
│   ├── DEBUGGING-PLAYBOOK.md      # 12-phase broken-repo runbook + cookbook
│   ├── SCOUT-FINDINGS.md          # tooling landscape + closure matrices (rounds 1-4)
│   └── VERIFY-REPORT.md           # 20+ dated verification snapshots + milestone summary
└── mega-guide/
    ├── MASTER.md                  # 50-chapter TOC (chapters 1-9 written, rest outlined)
    ├── SETUP.xlsx                 # generated config spreadsheet (8 sheets)
    ├── tools/{build_xlsx,pipeline}.py
    ├── tests/                     # snippet test library
    └── dist/                      # portable bundle + manifest.json + SHA256SUMS.txt + bundle.zip
```

---

## 3. What each tool does

### 3.1 Git Cola → E2E bridge (`tools/cola_bridge.py`)
Turns Git Cola's injected env vars into local actions: `e2e-run`, `e2e-changed`, `e2e-smoke`, `e2e-file`, `cdp-probe`, `cdp-playwright`, `open-report`, `status`, `trace`. Captures `GIT_GUITOOL`, `FILENAME`, `DIRNAME`, `CUR_BRANCH`, `ARGS`, `REVISION`.

### 3.2 Generator + audit engine (`tools/gen_cola_config.py`)
Generates `[guitool "Debug/..."]` actions from a manifest and provides the full audit/gate CLI:
- Generation: `--portable`, `--python-path`, `--output`, `--emit-manifest`
- Audits: `--verify-only --strict`, `--check-prompts`, `--diff-manifest`
- Artifacts: `--json-out`, `--checksum-manifest`, `--bootstrap-reports`, `--clean-audit-dir`
- Gates: `--report-summary`, `--summary-strict`, `--require-all`, `--allow-missing-*`
- One-command: `--verify-all` (with `--dry-run`, `--json-out`, flexible flags)
- Discovery: `--list-actions`, `--list-modules`

### 3.3 DebugKit (`tools/debugkit.py`)
Pure-stdlib analysis subcommands (all stable names): `ast-summary` (mutation hints, decorator/comprehension audits, side effects, dangerous calls), `complexity` (McCabe, churn weighting, coverage join, bool-op hints), `imports` (graph, cycles, layers, license hints, cost ranking), `deadcode` (heuristic + dynamic/re-export/fixture attribution), `git-forensics` (churn, bus factor, author overlap/pairing, exit-risk, decay, blob-risk, conventional compliance), `bisect-plan` (dry-run runbook, test templates, skip guidance), `trace-parse` (GIT_TRACE, GIT_TRACE2, JUnit, Playwright trace ZIP — failures, network verdicts, screenshots, integrity), `error-triage` (failure clustering, coverage correlation, flaky hints, burst timeline, environment fingerprints), `diff-impact` (changed symbols → tests, confidence labels, priority, churn weighting), `offline-audit` (external URLs/imports, telemetry/DNS patterns), `env-diag` (offline posture + recommended env block), `selftest`.

### 3.4 E2E audit driver (`tools/e2e_audit.py`)
Runs `git diff --name-only base..HEAD`, launches pytest under offline Chrome, parses JUnit, writes `artifacts/e2e-audit.json`.

---

## 4. Install / verify / migrate

### 4.1 Install Git Cola actions (Windows host, one line each)
```powershell
git config --global --add include.path "C:/Users/zacha/OneDrive/Documents/Default Project/playwright-offline-e2e/cola-tools.gitconfig"
```
```powershell
git config --global --get-regexp "^guitool\.Debug"
```
Restart Git Cola. Requires real Python 3 on PATH (not the Windows Store alias).

### 4.2 Install in the airgapped VM
Stage wheels on a connected host, copy wheels + Chrome for Testing + this repo via approved media, then:
```bash
bash /opt/e2e/scripts/setup_offline.sh
```
Or manually (one line each):
```bash
export PIP_NO_INDEX=1 PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/opt/chrome-for-testing/chrome-linux64/chrome TZ=UTC LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONHASHSEED=0 NO_COLOR=1 NO_PROXY=localhost,127.0.0.1,::1
```
```bash
/opt/e2e-venv/bin/python -m pip install --no-index --find-links=/opt/wheels -r /opt/e2e/requirements.txt
```
```bash
/opt/e2e-venv/bin/python tools/gen_cola_config.py --verify-all --python-path /opt/e2e-venv/bin/python
```

### 4.3 Regenerate / validate Git Cola config
```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --verify-all
```

### 4.4 Portable bundle migration
`mega-guide/dist/bundle.zip` + `manifest.json` + `SHA256SUMS.txt` are self-contained. Re-run `tools/pipeline.py` after editing inputs, then copy `dist/` to the target machine and verify:
```bash
python3 mega-guide/tools/pipeline.py --dist mega-guide/dist
```

---

## 5. Verification history & defects fixed

20+ verification rounds; 7 real defects found and fixed:
1. `trace-parse` `_action_profile` NameError — defined before use + regression test
2. `error-triage` flaky-hints truthiness bug — fixed + test
3. `gen_cola_config` `function`/`subcommand` alias constructor wiring — fixed
4. DIRNAME not captured in bridge — fixed (VERIFY round 3)
5. license-key alias in imports hints — fixed
6. cycle-depth off-by-one — fixed
7. ElementTree leaf-element truthiness in failure detection — fixed
Plus: formatter placement, test fixture no-op commit, screenshot-outlier fixture.

Final gate (VERIFY round 21): 57/57 Python-only commands, 48/165 keys, 27/27 compile, 87/69 tests, 30/30 selftest, 4 audits RC=0, bootstrap 6 artifacts, all summary modes + verify-all RC=0, manifest 9/9 clean, XLSX/bundle clean, sync 0 0.

---

## 6. Known limitations / residual risks (all P2)

| Risk | Notes / remediation |
| --- | --- |
| pytest/Playwright not installed on Windows host | E2E browser runs are VM-only; standalone test runners were used here. Run `setup_offline.sh` in the target VM. |
| UTF-8 BOM in `tests/test_gen_cola_config.py` | Compile-safe; breaks naive `ast.parse` without `utf-8-sig`. Cosmetic. |
| `report-summary` needs pre-generated audit JSONs | Use `--bootstrap-reports` first; `--verify-all` handles it in one call. |
| `MASTER.md` chapters 10-50 outlined, not written | TOC is complete; 1-9 are full chapters. Documented in README roadmap. |
| Shared `.git/index` races during parallel commits | Content was always correct; use single-call commit+push with explicit paths. |
| Python Store alias on Windows | Use `py -3` locally; Git Cola GUI needs real `python` on PATH. |
| Heuristic analysis scores | mutation/cost/decay/confidence/license are advisory, not authoritative. |

---

## 7. Safety / forbidden assets (invariant)

No agent touched: WSL / `wsl.exe`, DA-Ubuntu-26.04, Ubuntu-24.04, standard Firefox / Microsoft Edge / Internet Explorer windows or data, DataAnnotation. Chrome / Chrome for Testing only. All writes are local to the repo and the git ops dir (`$(git rev-parse --git-path cola-ops)`). No cloud VMs, containers, or browser processes were started during authoring.

---

## 8. Quick command reference

| Goal | Command |
| --- | --- |
| Full one-command gate (Windows) | `py -3 tools/gen_cola_config.py --verify-all` |
| Full gate, portable VM | `... --verify-all --python-path /opt/e2e-venv/bin/python --portable-token {{E2E_ROOT}} --repo-root /opt/e2e` |
| Dry-run gate plan | `... --verify-all --dry-run --json-out artifacts/plan.json` |
| DebugKit selftest | `py -3 tools/debugkit.py selftest` |
| DebugKit analysis | `py -3 tools/debugkit.py ast-summary . --write-ops` |
| Generate 48-action config | `py -3 tools/gen_cola_config.py` |
| Verify checked-in config | `py -3 tools/gen_cola_config.py --verify-only --strict --json` |
| Repo scan (VM) | `/opt/e2e-venv/bin/python -m pytest -q -m repo --no-cov` |
| Changed-code audit (VM) | `E2E_BASE_REF=HEAD~1 /opt/e2e-venv/bin/python tools/e2e_audit.py --base HEAD~1` |

---

## 9. Final state

- **Branch:** `main`, pushed to `origin` (`cerealscripter/offline-e2e-playwright-kit`)
- **Gate:** PASS, zero open defects
- **Workstreams:** all 5 (BUILD A/B/C, SCOUT, VERIFY) closed on human instruction
- **Owner of record:** coordinator (Zachary / cerealscripter)

This handoff is the single source of truth for continuing work. Start with §4 (install/verify) and §8 (commands). All detail lives in `docs/` and `mega-guide/`.
