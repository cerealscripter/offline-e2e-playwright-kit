# VERIFY-REPORT.md — Independent Verification (persistent VERIFY workstream)

**Snapshot:** 2026-12-01 ~20:20 local time. **Repo:** `C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e`.
**Interpreter used:** `C:\Users\zacha\AppData\Local\Programs\Python\Python310\python.exe` (3.10). Bare `python` on PATH is the WindowsApps stub and fails; all commands below invoke the full path.
**Mode:** READ-ONLY except this file. No pushes, no git config edits, no browser/WSL access.

**IMPORTANT — moving target:** other agents were actively writing during verification. File mtimes advanced across rounds (e.g. `tools/debugkit.py` 20:15:24 -> 20:17:09, `cola-tools.gitconfig` 20:12:17 -> 20:16:42) and the builder committed mid-run. All results below are from the **final snapshot** (HEAD `b74576c`, clean tree). A P0 that existed in an earlier round is recorded in "Round history" and is now resolved.

## Check table

| # | Check | Result | Evidence (exact command + output excerpt) | Severity | Owner-to-fix |
|---|-------|--------|--------------------------------------------|----------|--------------|
| 1a | `git config --file` parse: `cola-e2e.gitconfig` | PASS | `git config --file cola-e2e.gitconfig --list` -> `rc=0`, `stderr=''`, 23 key/value pairs, 9 `cmd`, 0 `shortcut` | — | — |
| 1b | `git config --file` parse: `cola-tools.gitconfig` | PASS | same command on `cola-tools.gitconfig` -> `rc=0`, `stderr=''`, 159 key/value pairs, 46 `cmd`, 46 `shortcut` | — | — |
| 1c | No forbidden shell tokens in `guitool.*.cmd` | PASS | Python scan of both configs for `sh -c, awk, sed, grep, bash, curl, wget`: `badcmds= 0` for both files | — | — |
| 1d | Every `cmd` starts with `python ` | PASS | same scan: all 9 + 46 cmd values start with `python "` then unescape to `python "C:/.../tools/*.py" <subcmd>` | — | — |
| 1e | No duplicate tool names | PASS | parsed `guitool.*` subsection names: `DUP_TOOL_NAMES: []` (both configs); generator also enforces (`validate_manifest`) | — | — |
| 1f | No duplicate shortcuts | PASS | parsed shortcuts: `dupshorts= 0` (both configs); normalized-check test passes | — | — |
| 1g | No bare `#` truncation (written vs parsed) | PASS | inline comment-marker scan of value lines: `INLINE_COMMENT_MARKERS: []`. Round-trip prove: `python tools/gen_cola_config.py --verify-only` -> `[gen-cola-config] verified: 46 tools, 159 keys`, `RC=0`. Builder test `test_generate_and_roundtrip_special_chars` covers `#$ARGS`, `"%h %s"`, `C:\tmp\x` and passes | — | — |
| 2 | Python compile of every `.py` | PASS | `$env:PYTHONPYCACHEPREFIX=...; python -m py_compile <each of 27 files>` -> `PY_COMPILE_TOTAL=27 FAILS=0` | — | — |
| 3a | Test collection: repo root via pytest | **BLOCKED** | `python -m pytest --collect-only -q` -> `No module named pytest`, `RC=1`. pytest is only declared in `requirements.txt`, not installed on this host (offline). Per instructions, no install attempted. | P2 (env) | environment owner |
| 3b | Test collection: `mega-guide/tests` via pytest | **BLOCKED** | `python -m pytest --collect-only -q mega-guide\tests` -> `No module named pytest`, `RC=1` | P2 (env) | environment owner |
| 3c | AST fallback collection | PASS | stdlib `ast.parse` over `test_*.py`: `AST_TEST_FILES= 18 AST_TEST_FUNCTIONS= 62`; no duplicate test function names in any file; `conftest.py` present | — | — |
| 3d | Standalone test execution (pytest-free runners) | PASS | `python tests/test_gen_cola_config.py` -> `ALL 8 TESTS PASSED`, `RC=0`; `python tests/test_debugkit.py` -> `Summary: 10/10 passed, 0 failed`, `RC=0` | — | — |
| 4 | XLSX integrity (`zipfile.testzip` + sheet count) | PASS | `mega-guide\SETUP.xlsx testzip= None sheet_tags= 8`; `mega-guide\dist\SETUP.xlsx testzip= None sheet_tags= 8` | — | — |
| 5 | Offline invariants (forbidden browser/WSL tokens in config + test files) | PASS w/ review flag | ripgrep on `*.{py,gitconfig,toml,txt,json,sh,cfg,ini,yml,yaml}` found 4 hits, all policy/documentation text: `tools/cola_bridge.py:9 Chrome only. No Firefox / Edge / IE.`; `mega-guide/tools/build_xlsx.py:52 ["Safety","No Firefox/Edge/IE, no WSL, no DA-Ubuntu","Chrome only"]` (same in `dist/build_xlsx.py`); `.github/ISSUE_TEMPLATE/{bug_report.yml:58,feature_request.yml:42}` checklist labels. Earlier `*.md` scan: 11 hits, all "never use X / scope" statements (README:199, MASTER.md:6, CONTRIBUTING.md:8, docs/GIT-COLA-AUTO.md:5, DEBUGGING-PLAYBOOK.md:293, PR template, templates) plus one false positive `docs/AWESOME-SOURCES.md:131 "...edge cases"` (case-insensitive "Edge"). No actual browser/WSL invocation found. | P2 (review) | docs owner (optional) |
| 6a | Manifest checksum consistency | PASS | stdlib sha256 over `mega-guide/dist/manifest.json` entries: `entries= 9 file_count= 9 MISMATCHES= []` | — | — |
| 6b | `SHA256SUMS.txt` vs manifest | PASS | `SHA256SUMS_MATCH_MANIFEST= True`, `sums_files= 9 manifest_files= 9` | — | — |
| 6c | `bundle.zip` integrity | PASS | `zipfile.testzip()= None`, 13 entries incl. `manifest.json`, `SHA256SUMS.txt`, `SETUP.xlsx` | — | — |
| 7a | Git working tree | PASS | `git status --short` -> empty (clean) | — | — |
| 7b | Recent commits | PASS | `git log --oneline -5`: `b74576c docs: link landed debugkit/gen_cola_config tools...`, `fc07f62 feat: pure-stdlib debugkit...`, `612e35a feat: auto-generated Git Cola debug action pack...`, `18ece5c docs: add .gitignore...`, `885559e docs: add 5-recipe debugging cookbook...` | — | — |
| 7c | Remote identity | PASS | `git remote -v` -> `origin https://github.com/cerealscripter/offline-e2e-playwright-kit.git (fetch/push)` | — | — |
| 7d | Unpushed commits | PASS | `git rev-parse HEAD` = `git rev-parse origin/main` = `b74576cd42b6ffb99a26e0994cda8fd896e3f5f9`; `git rev-list --left-right --count origin/main...HEAD` -> `0 0` | — | — |
| 8 | Configured subcommands actually exist in target modules (attack test) | PASS (final) | Introspect `debugkit.build_parser()` -> 12 choices; `CONFIGURED_DEBUGKIT_COUNT= 37`, `CONFIGURED_NOT_IN_PARSER= []`. All 9 `cola_bridge` subcommands found literally in `cola_bridge.py`. | — | — |

## Attack tests / falsification attempts

1. **Round-trip corruption (`#` / quotes / backslashes).** Builder's `test_generate_and_roundtrip_special_chars` round-trips `#$ARGS`, `Pattern #tag (no comment cut)`, `--format="%h %s"`, and `C:\tmp\x`: PASS. My independent raw-file vs `git config --list` comparison found no truncation. No finding.
2. **Shortcut collision.** 46 shortcuts, zero duplicates; normalized collision and built-in-override rejection tests pass. No finding.
3. **Test that cannot collect.** pytest absent on host (blocked, see 3a/3b). AST fallback: 62 test functions across 18 files, no duplicate names, all parse. No repo-side collection defect found.
4. **Stale checksum.** All 9 manifest entries and SHA256SUMS lines match current bytes. No finding.
5. **Python file that fails compile.** 27/27 compile. No finding.
6. **Configured subcommand that does not exist — FOUND EARLIER, NOW FIXED.** In the 20:15 round, `cola-tools.gitconfig` had 46 tools, of which 37 targeted `debugkit.py` and **36 were invalid** (`ast-parse`, `ast-symbols`, `ast-callgraph`, `ast-imports`, `ast-complexity`, `ast-deadcode`, `ast-find`, `ast-diff`, `ast-decorators`, `git-changed`, `git-hotspots`, `git-risk`, `git-conflicts`, `git-divergence`, `git-history`, `git-blobs`, `git-worktrees`, `git-diffstat`, `e2e-offline-check`, `e2e-junit`, `e2e-markers`, `trace-run`, `trace-pytest-log`, `trace-artifacts`, `trace-imports`, `trace-frames`, `trace-env`, `trace-timeline`, `impact-file`, `impact-branch`, `impact-rev`, `impact-rdeps`, `impact-gaps`, `impact-routes`, `impact-config`, `impact-cola-check`). Empirically: `python tools/debugkit.py ast-parse conftest.py` -> `debugkit: error: argument command: invalid choice: 'ast-parse' (choose from 'ast-summary', 'complexity', ... )`, `RC=2`; control `python tools/debugkit.py ast-summary conftest.py` -> `AST Summary: conftest.py`, `RC=0`. Builder's tests at that time all passed (6/6) because they did not check subcommand existence — a real coverage gap. **Severity then P0, owner: builder of `debugkit.py` + `gen_cola_config.py`.** By the final snapshot the builder remapped all tools onto real subcommands (`ast-summary` x5, `git-forensics` x5, `diff-impact` x5, `trace-parse` x5, `complexity` x4, `imports` x3, `bisect-plan` x3, `error-triage` x3, `deadcode` x2, `selftest` x2 + 9 bridge) and added `test_subcommands_match_debugkit_and_cola_bridge`; final result PASS. Historical P0 closed.
7. **Transient red test during edits.** Mid-round `python tests/test_debugkit.py` once returned `9/10 passed, 1 failed` (`test_imports_graph_cycles_and_classification: expected cycle between mypkg.a and mypkg.b`, then `test_offline_audit_and_env_diag_and_selftest: AssertionError:`) while files were being rewritten. Direct repro against the current module produced `cycles= [['mypkg.a','mypkg.b','mypkg.a']]` and the final standalone run is 10/10. Classified as mid-edit transient, not a residual defect; residual risk low but worth one re-run in the next round if edits continue.
8. **Untracked bytecode.** `tools/__pycache__/` appeared mid-round; builder subsequently added `.gitignore` (`__pycache__/`, `*.pyc`, ...). Final `git status --short` is clean. No finding.

## Residual risks

- **P2 / environment:** pytest not installed, so the exact `--collect-only -q` counts required by the brief are NOT VERIFIED on this host. Counts are AST-derived and standalone runners pass; real pytest collection may still surface plugin/option errors (pyproject `addopts` reference `--browser=chrome`, `--cov`, etc., requiring pytest-playwright/pytest-cov).
- **P2 / semantics:** 37 debug GUI actions now map onto only 10 distinct debugkit subcommands via extra args (e.g. `Debug/Impact/Mega-Guide AST Summary` -> `ast-summary mega-guide`). They execute, but tool titles imply distinct behavior not verified by this read-only gate.
- **P2 / docs:** policy statements naming Firefox/Edge/IE/WSL/DA-Ubuntu are acceptable but flagged for periodic review; one benign "edge cases" false positive exists in `docs/AWESOME-SOURCES.md`.

## NEXT

Continue persistent rounds: re-run checks 1-8, re-run both standalone test files, and watch for regressions in subcommand mapping, manifest checksums, and git push state. Report only; do not fix. Stop on explicit STOP from parent.
