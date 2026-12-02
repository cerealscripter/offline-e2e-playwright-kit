# SCOUT-FINDINGS — making this repo the optimal codebase-debugging/analysis kit

> Scout round 1 · 2026-12-01 · read-only investigation
> Repo root: `C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e`
> Scope honored: no WSL/wsl.exe, no DA-Ubuntu-26.04, no Ubuntu-24.04, no Firefox/Edge/IE access or data, no DataAnnotation, no recursive user-home enumeration. Chrome/Chrome for Testing is allowed.

## 0. 15-second fast take

The kit is strong at **offline E2E/browser evidence** and weak at **source-code analysis**. It produces screenshots, route inventory, JUnit/coverage XML, and changed-file lists, but never parses a Python AST, builds a call/dependency graph, interprets coverage per changed line, clusters failures, parses logs, or drives `git bisect`. Highest-leverage fixes: (P0) AST inventory + AST-based "test references" + diff-coverage interpretation + failure triage + a manifest-driven Git Cola action generator; (P1) call graphs, dependency maps, git forensics, bisect driver; (P2) tree-sitter multi-language and optional compiled backends.

Two doc corrections found: Git Cola **always** wraps `cmd` in `sh -c`, and it also injects `DIRNAME`.

---

## 1. Verified current state (inventoried, absolute paths)

| Area | File | What exists |
| --- | --- | --- |
| Offline guard / fixtures | `conftest.py` | Chrome flags, resolver offlining, allowlist routes, console/pageerror collectors, trace/storage_state fixtures |
| Config | `pyproject.toml` | pytest addopts, markers, coverage settings; **no** ruff/mypy/pylint config |
| Deps | `requirements.txt` | 12 runtime/test packages: pytest, playwright, pytest-playwright, html, cov, xdist, timeout, randomly, allure, requests, bs4, lxml. **No** analysis libs |
| Repo scan | `tests/test_repo_scan.py` | `git ls-files` inventory; route discovery; screenshots; a11y snapshot; timings; offline behavior |
| Change impact | `tests/test_code_changes.py` | `git diff --name-only`, naive path→route map, `stem in test_text` substring "coverage" check, route smoke, dirty-worktree assertion |
| Audit driver | `tools/e2e_audit.py` | `git diff --name-only base..HEAD`, runs pytest, parses **JUnit only**, writes `e2e-audit.json`, captures raw stdout/stderr tails |
| Git Cola bridge | `tools/cola_bridge.py` | 9 subcommands: e2e-run/changed/smoke/file, cdp-probe, cdp-playwright, open-report, status, trace |
| Git Cola config | `cola-e2e.gitconfig` | 9 `[guitool "E2E/..."]` actions, Windows-host absolute paths, bare `python` interpreter |
| Git Cola doc | `docs/GIT-COLA-AUTOMATION.md` | Keys/env table, quoting rules, recommended block |
| Guide | `mega-guide/MASTER.md` | TOC advertises **50 chapters**, but only chapters **1–9** are written |
| Bundle | `mega-guide/dist/manifest.json` | 9-file SHA-256 manifest, env recommendations; no analysis-tool wheelhouse manifest |
| CI | `.github/` | Workflows now present (added by BUILD C) |

---

## 2. Audit: what the repo lacks for debugging/analysis of codebases

| Capability | Current state | Gap and impact | Evidence |
| --- | --- | --- | --- |
| **AST analysis** | None in original kit. | Cannot enumerate definitions/classes/imports, detect syntax errors before browser tests, or do semantic diffing. | `test_repo_scan.py:71-85` |
| **Static checks** | None wired in original kit. | Regressions found only at browser runtime; no fast pre-flight gate. | `requirements.txt`, `pyproject.toml` |
| **Call graphs** | None. `_route_candidates()` is a string/path heuristic. | Cannot answer "which tests/functions reach changed code"; substring match yields false positives. | `test_code_changes.py:32-39` |
| **Dependency maps** | None. | Cannot show blast radius of changed module or verify wheelhouse completeness. | `manifest.json` |
| **Git forensics** | Only `diff --name-only`, `status`, `GIT_TRACE=1 git status`. | No log/blame/shortlog/churn/pickaxe/reflog/file-history. | `e2e_audit.py:26-28` |
| **Coverage interpretation** | `coverage.xml` generated but never parsed originally. | No changed-line coverage or gap ranking. | `pyproject.toml:27-29` |
| **Bisect automation** | None. | Manual bisect; no deterministic `git bisect run` driver. | — |
| **Error triage** | Weak. Failure message truncated; raw tails. | No dedup/clustering/categorization/root-cause hints. | `e2e_audit.py:45-54` |
| **Log parsing** | None. `artifacts/pytest.log` written but never read. | No structured warnings/slow-test extraction. | `pyproject.toml:45-48` |

> **Update after rounds:** BUILD A (`fc07f62`) and BUILD B (`612e35a`) have since closed the AST, complexity, imports, deadcode, git-forensics, bisect-plan, trace-parse, error-triage, diff-impact, coverage.xml, and Git Cola generator gaps. The table documents the original audit baseline.

### Additional structural gaps discovered
1. **MASTER.md incomplete** — 50-chapter TOC, only 9 chapters written.
2. **Dirty-worktree friction** — `test_git_worktree_clean` asserts clean tree; no `--allow-dirty` opt-out.
3. **Inconsistent diff semantics** — audit uses two-dot `base..HEAD`; tests use `--diff-filter` with fallback.
4. **Git Cola portability** — config hardcodes host path/bare `python`; generator with `repo_root`/`python_path` fixes it.
5. **No SARIF/JSON-schema output** for analysis artifacts.
6. **No analysis-tool wheelhouse** — wheel staging documented for E2E stack only.

---

## 3. External tools/libraries (citable, airgap-aware)

Wheel legend: ✅ pure `py3-none-any`; ⚙️ platform wheel; ❌ sdist only; 🔌 needs native binary.

| # | Tool | URL | License | Wheel | Fills gap |
| --- | --- | --- | --- | --- | --- |
| 1 | radon | https://pypi.org/project/radon/ | MIT | ✅ | complexity/MI |
| 2 | lizard | https://pypi.org/project/lizard/ | MIT/freeware note | ✅ | multi-language complexity |
| 3 | networkx | https://pypi.org/project/networkx/ | BSD-3 | ✅ | call/dep graphs (py≥3.12 for 3.7) |
| 4 | pycg | https://github.com/vitsalis/PyCG | Apache-2.0 | ✅ | call graphs (py≥3.12) |
| 5 | pyan3 | https://pypi.org/project/pyan3/ | GPL-2.0+ | ✅ | call graphs (copyleft) |
| 6 | code2flow | https://github.com/scottrogowski/code2flow | MIT | ✅ | call graphs DOT/JSON |
| 7 | snakefood | https://pypi.org/project/snakefood/ | GPL | ❌ | avoid — unmaintained |
| 8 | GitPython | https://pypi.org/project/GitPython/ | BSD-3 | ✅ | git forensics |
| 9 | pygit2 | https://github.com/libgit2/pygit2 | GPLv2+exception | ⚙️ | git forensics |
| 10 | tree-sitter | https://pypi.org/project/tree-sitter/ | MIT | ⚙️ | multi-language AST |
| 11 | tree-sitter-python | https://pypi.org/project/tree-sitter-python/ | MIT | ⚙️ | Python AST |
| 12 | astroid | https://pypi.org/project/astroid/ | LGPL-2.1+ | ✅ | AST+inference |
| 13 | pylint | https://pypi.org/project/pylint/ | GPL-2.0+ | ✅ | static checks |
| 14 | ruff | https://docs.astral.sh/ruff | MIT | ⚙️ | lint+format |
| 15 | mypy | https://pypi.org/project/mypy/ | MIT | ✅ | types |
| 16 | pyflakes | https://pypi.org/project/pyflakes/ | MIT | ✅ | static checks |
| 17 | flake8 | https://pypi.org/project/flake8/ | MIT | ✅ | static checks |
| 18 | bandit | https://pypi.org/project/bandit/ | Apache-2.0 | ✅ | security lint |
| 19 | vulture | https://pypi.org/project/vulture/ | MIT | ✅ | dead code |
| 20 | coverage | https://pypi.org/project/coverage/ | Apache-2.0 | ✅ | coverage XML |
| 21 | diff-cover | https://pypi.org/project/diff-cover/ | Apache-2.0 | ✅ | diff coverage |
| 22 | hypothesis | https://pypi.org/project/hypothesis/ | MPL-2.0 | ⚙️ | property tests |
| 23–27 | pytest family | https://pypi.org/project/pytest/ etc. | MIT/MPL | ✅ | harness/reporting |
| 28 | graphviz | https://pypi.org/project/graphviz/ | MIT | ✅🔌 | rendering (needs `dot`) |
| 29 | pydot | https://pypi.org/project/pydot/ | MIT | ✅🔌 | rendering |
| 30 | libcst | https://pypi.org/project/libcst/ | MIT | ⚙️ | AST-safe refactoring |

**Zero/low-cost first wave (permissive, pure wheels):** radon, lizard, networkx, GitPython, pyflakes, bandit, vulture, mypy, diff-cover — plus stdlib-only wins: `ast`, `xml.etree.ElementTree` for `coverage.xml`, `importlib.util`, `subprocess` for git.

---

## 4. Git Cola auto-leverage research

### 4.1 Authoritative sources
- Official 4.20.1 manual: https://git-cola.github.io/share/doc/git-cola/html/git-cola.html#custom-gui-actions
- RST source: https://git-cola.github.io/share/doc/git-cola/html/sources/git-cola.rst.txt
- Versioned reference: https://git-cola.readthedocs.io/en/v1.9.4/custom.html
- Upstream `guitool.*`: https://git-scm.com/docs/git-gui
- Config includes: https://git-scm.com/docs/git-config
- Source: https://github.com/git-cola/git-cola

### 4.2 Verified keys
`cmd` (mandatory, repo root), `background` (implies `noconsole`+`norescan`), `needsfile`, `noconsole`, `norescan`, `confirm` (ignored with prompt), `argprompt`→`ARGS`, `revprompt`→`REVISION`, `revunmerged`, `title`, `prompt`, `shortcut` (Qt QKeySequence; built-in conflicts silently disable).

### 4.3 Verified env injection + new findings
Docs: `GIT_GUITOOL`, `FILENAME`, `CUR_BRANCH` (empty when detached), `ARGS`, `REVISION`.
From source `cola/cmds.py` `RunConfigAction.do`: it unsets stale ARGS/DIRNAME/FILENAME/REVISION first; with `needsfile` also sets **`DIRNAME`**; `cmd` runs as `['sh', '-c', cmd]`; `background`→`core.fork`.
**Corrections:** Git Cola itself requires a POSIX shell — the kit's Python scripts are shell-free but Git Cola's launcher is not. Add `DIRNAME` capture to `cola_bridge.py::env()`.

### 4.4 Include discovery
Git Cola reads config through Git, so system/global/local/worktree + `include.path`/`includeIf.*.path` all apply. Prefer a generated repo-local fragment + `include.path` for Windows→Linux portability.

### 4.5 Menu nesting
`/` in name nests menus — verified (`guitool.Commands/Util/echo.cmd` → `Actions > Commands > Util > echo`).

### 4.6 Recommended generator design
No native manifest import — generate with a script. Prefer writing values via `subprocess.run(["git","config","--file",fragment,"--replace-all",key,value])` so Git handles escaping, eliminating quoting bugs. Add `--verify` round-trip. Keep `cmd` Python-only; inputs from env vars.

### 4.7 Proposed new actions
`Analyze/AST Inventory`, `Analyze/Complexity Hotspots`, `Analyze/Imports & Deps`, `Analyze/Call Graph`, `Forensics/File Blame`, `Forensics/Churn`, `Forensics/Pickaxe`, `Coverage/Diff Gaps`, `Debug/Triage Failures`, `Debug/Parse pytest.log`, `Bisect/Start/Good/Bad/Run`. Bulk-generate; do not hand-maintain.

---

## 5. Prioritized recommendations

### P0 — highest leverage (~10-16 h)
| Item | Effort | Deliverable |
| --- | --- | --- |
| P0-1 ast_inventory.py | 2-3 h | AST gap closed (now done by debugkit) |
| P0-2 AST/import-based test references | 3-4 h | Removes false positives (now done by diff-impact) |
| P0-3 coverage_diff.py | 3-4 h | Diff coverage (now done by debugkit error-triage/coverage) |
| P0-4 triage.py | 3-4 h | Error triage (now done by debugkit) |
| P0-5 gen_cola_config.py + manifest | 3-4 h | Portable actions (now done by BUILD B) |
| P0-6 Doc corrections | 1 h | `sh -c` caveat, `DIRNAME`, `includeIf`, MASTER.md status |

### P1 — ~3-5 days
Call graph, dependency map, git forensics module, bisect driver, static-check gate, CI workflows, `--allow-dirty` + unified diff semantics.

### P2 — ~1-2 weeks
tree-sitter multi-language, SARIF + JSON schemas, compiled backends behind flags, finish MASTER.md 10-50, hypothesis + Mermaid/ASCII graphs.

---

## 6. RISKS / open questions
- VM Python version unverified — version-sensitive pins flagged.
- Copyleft review needed for GPL/LGPL/MPL tools listed above.
- `sh -c` correction: Windows host relies on Git-for-Windows `sh`; VM needs `sh` if Git Cola runs there.
- `open-report` builds `file:///` + Linux path → `file:////opt/...`; normalize in bridge.
- MASTER.md gap is a documentation-quality risk.

## 7. NEXT
Round 2: verify VM Python pins (from parent-provided text), draft `action-manifest.json` schema with proposed actions, git-config quoting round-trip on approved scratch path.

---

## ROUND 2 — 2026-12-01 (post-landing accuracy + closure audit)

**STATUS:** DONE (bounded). No files other than this one touched.

**Verified landed counts (read-only, exact):** `cola-tools.gitconfig` = **48** `[guitool]` actions / **165** keys (**39** debugkit.py + **9** cola_bridge.py); `cola-e2e.gitconfig` = **9** actions / **23** keys; `tests/test_debugkit.py` = **23** test functions; `tests/test_gen_cola_config.py` = **27** test functions; `tools/debugkit.py` selftest = **22** CLI checks (`debugkit.py:3175-3198`) + 1 `ops-json-artifacts` check (`:3234-3243`) = **23**; `debugkit.py` has **12** subparsers, `cola_bridge.py` **9**; repo has **27** `.py` files, **18** `test_*.py` files, **96** test functions; `AWESOME-SOURCES.md` has **120** catalog rows; `MASTER.md` still has **9** written chapters. `cola_bridge.py:35-37` now captures `DIRNAME`.

### R2.1 Remaining doc/code mismatches (file + line)

| # | Claim (stale) | Actual | File + line |
| --- | --- | --- | --- |
| 1 | "46 actions" / "159 keys" / "8/8 tests" | 48 actions / 165 keys / 27 tests | `README.md:90,107,182,256`; `docs/DEBUGGING-PLAYBOOK.md:472,479,488,491` |
| 2 | "14/14 selftest + 10/10 unit tests" | 22+1 selftest checks / 23 unit tests | `README.md:254`; `docs/DEBUGGING-PLAYBOOK.md:474`; `docs/VERIFY-REPORT.md:24` |
| 3 | "37/37 debugkit subcommands" | 39 debugkit tools; only 12 subparsers exist (all valid) | `README.md:257`; `docs/DEBUGGING-PLAYBOOK.md:473` |
| 4 | "18 test files, 62 test functions" | 18 files, **96** functions | `README.md:259`; `docs/DEBUGGING-PLAYBOOK.md:476`; `docs/VERIFY-REPORT.md:23` |
| 5 | "112 curated sources" | **120** catalog rows | `README.md:9,26,235`; `docs/DEBUGGING-PLAYBOOK.md:486` |
| 6 | "50-ch Mega Guide — Done" | 9 chapters written (Ch. 10–50 planned; README:281 contradicts itself) | `README.md:275` vs `:281`; `mega-guide/MASTER.md` |
| 7 | Upstream file `cola/guitools.py` | No such file; authoritative env injection is `cola/cmds.py::RunConfigAction.do` | `docs/AWESOME-SOURCES.md:140` |
| 8 | "no sh -c" in guitool advice (conflicts with same doc's `:460` and `README.md:184`) | Git Cola always runs `sh -c`; avoid *shell metacharacters*, not sh itself | `docs/DEBUGGING-PLAYBOOK.md:284` |
| 9 | "`DIRNAME` not captured in code" (verifier gap) | Now captured | `docs/VERIFY-REPORT.md:82` vs `tools/cola_bridge.py:35-37,130` |
| 10 | "46/46 actions valid" verify evidence | Re-run needed at 48/165 | `docs/VERIFY-REPORT.md:14,16,19,77` |

### R2.2 P0/P1 closure matrix (Round 1 recommendation → status → evidence)

| Rec | Status | Evidence |
| --- | --- | --- |
| P0-1 AST inventory | **CLOSED** | `tools/debugkit.py` (`ast-summary`); `tests/test_debugkit.py:47,360,391` |
| P0-2 AST-based test references | **PARTIAL** | `debugkit.py` `diff-impact` shipped (`tests/test_debugkit.py:323,561,743`), but legacy substring check remains at `tests/test_code_changes.py:54` |
| P0-3 diff-coverage interpretation | **PARTIAL** | `debugkit.py:1847,1919,2296-2319` parses `coverage.xml` (`tests/test_debugkit.py:495`); no per-changed-line coverage join |
| P0-4 failure triage + log parsing | **CLOSED** | `error-triage` + `trace-parse` (`tests/test_debugkit.py:293,627,495,770`) |
| P0-5 manifest generator + DIRNAME | **CLOSED** | `tools/gen_cola_config.py`, `cola-tools.gitconfig` (48/165), `tools/cola_bridge.py:35-37`, `tests/test_gen_cola_config.py` (27 tests) |
| P0-6 doc corrections | **PARTIAL** | `sh -c`/`DIRNAME` fixed (`README.md:184`, playbook:460), but R2.1 count drift remains |
| P1-1 call graphs | **OPEN** | No callgraph in debugkit; `pycg`/`code2flow`/`pyan3` only cited at `docs/AWESOME-SOURCES.md:83,102,106` |
| P1-2 dependency/import map | **CLOSED** | `debugkit.py` `imports` cycles/chains (`tests/test_debugkit.py:128,770`) |
| P1-3 git forensics | **CLOSED** | `debugkit.py` `git-forensics` (`tests/test_debugkit.py:186,456`) |
| P1-4 bisect automation | **PARTIAL** | `bisect-plan` emits runbook only; no `git bisect run` driver (`tests/test_debugkit.py:222`) |
| P1-5 staged ruff/mypy static gate | **OPEN** | `requirements.txt:1-12` unchanged; no `tool.ruff`/`tool.mypy` config |
| P1-6 CI workflow | **CLOSED** | `.github/workflows/offline-e2e.yml` exists |
| P1-7 `--allow-dirty` + unified diff | **OPEN** | No `allow_dirty` in any `.py`; `README.md:280` still "In Progress" |

### R2.3 New gaps / next actions
- P0: refresh stale counts in `README.md`, `DEBUGGING-PLAYBOOK.md`, `VERIFY-REPORT.md` (R2.1 #1–6, #10); re-run verifier at 48 actions.
- P1: close P0-2 in-place by switching `tests/test_code_changes.py:54` to `debugkit diff-impact`; add coverage-diff join and executable bisect driver.
- P2: MASTER.md Ch. 10–50, SARIF output, optional wheels.

**RISKS:** Counts are static snapshots; concurrent BUILD edits may drift again. No pytest run performed (host lacks pytest; VM-only). Commit scoped to this file only; no push.

**NEXT:** Awaiting explicit STOP or parent assignment; next scout round = doc count drift recheck after edits land.

---

## ROUND 3 — 2026-12-01 (README drift recheck)

**Verdict:** all 8 round-2 items remain open somewhere; README's own `sh -c`/`DIRNAME` note (`:184`) is correct. Current code counts: **48** actions / **165** keys, **120** source rows, **9** guide chapters, **103** test funcs across **18** files, **26** debugkit tests, **33** gen_cola_config tests.

### Still-open mismatches (current line + exact stale text)
1. **46 → 48 actions** — `README.md:90` `# Auto-generated 46 Git Cola actions`; `:107` `# Auto-generated 46-action Debug/* Git Cola guide`; `:109` `46 actions valid`; `:172` `` `46/46` actions valid ``; `:182` `verify 46 [guitool "Debug/..."] actions`; `:278` `46-action Debug/* Git Cola generator`; `:279` `46/46 actions`.
2. **159 → 165 keys** — `README.md:256` `` `159` keys `` (same row: `` `8/8` tests PASS `` → actually 33).
3. **112 → 120 sources** — `README.md:9` `awesome-sources%20(112)`; `:26` `*(112 curated, categorized, licensed references)*`; `:105` `# 112 curated...`; `:235` `**112 citable resources**`; `:276` `112 sources`.
4. **62 → 103 test funcs** — `README.md:259` `` `18` test files, `62` test functions `` (file count 18 still correct).
5. **50-chapter claim** — `README.md:111` `# 50-chapter offline E2E, analysis & migration reference`; `:275` `50-ch Mega Guide ... Done` (contradicts `:281` `Ch. 10–50` Planned; MASTER.md has 9 chapters).
6. **`cola/guitools.py`** — `docs/AWESOME-SOURCES.md:140` `(see \`cola/guitools.py\`)`; correct file is `cola/cmds.py` (README:184 already right).
7. **"no sh -c" contradiction** — `docs/DEBUGGING-PLAYBOOK.md:284` `(no \`sh -c\`)`; conflicts with `:460` and `README.md:184`.
8. **Stale DIRNAME gap** — `docs/VERIFY-REPORT.md:82,90,95` ("not captured") despite `:111,:133` PASS/FIXED and `tools/cola_bridge.py:35-37`; `docs/GIT-COLA-AUTO.md:219,231` also say "not currently captured".

### New round-3 drift
- `README.md:254` now `` `23/23` selftest + `23/23` unit tests `` (actual 26/33).
- `README.md:257` still `` `37/37` debugkit `` (actual 39 debugkit tools; 12 subparsers).

**RISKS:** counts are a snapshot amid concurrent BUILD edits; no pytest run (host lacks pytest). Only this file edited/committed; no push.

**NEXT:** coordinator fixes listed lines; next scout round rechecks after those edits land. Awaiting explicit STOP.

---

## ROUND 4 — 2026-12-01 (closure check, commits 9fae27b + c39f373)

**CLOSED (verified text + live count):**
- 48 actions / 165 keys — `README.md:90,107,109,172,256,278,279` (live `cola-tools.gitconfig` = 48/165).
- 120 sources — `README.md:9,26,105,235,276` (live `AWESOME-SOURCES.md` = 120 rows).
- 96 test funcs — `README.md:259` (matches coordinator snapshot).
- 26/26 debugkit tests — `README.md:254`.
- 50-chapter "Done" removed — `README.md:111` now "TOC 50 chapters; 1-9 written"; `:275` now "In progress ... 9/50 chapters written, 41 outlined".
- sh -c/DIRNAME note correct — `README.md:184` (`cola/cmds.py`, `['sh','-c',cmd]`, DIRNAME).
- `cola/guitools.py` → `cola/cmds.py::RunConfigAction.do` — `docs/AWESOME-SOURCES.md:140`.

**STILL OPEN (missed by coordinator):**
- `README.md:182` — `verify 46 [guitool "Debug/..."] actions` → should be 48.
- `README.md:257` — `37/37 debugkit + 9/9 bridge subcommands` → 39 debugkit tools / 12 subparsers.

**NEW DRIFT (concurrent BUILD edits after coordinator snapshot):**
- live test funcs **106** (README:259 says 96); debugkit tests **27** (`:254` says 26/26); gen_cola_config tests **35** (`:256` says 31/31).

**RISKS:** counts snapshot amid concurrent edits; no pytest run (host lacks pytest). Only this file committed; no push.

**NEXT:** coordinator fixes `README.md:182,257` and refreshes test counts; next scout round rechecks. Awaiting explicit STOP.
