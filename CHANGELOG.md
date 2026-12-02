# Changelog

All notable changes to this project are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- `tools/debugkit.py` + `tests/test_debugkit.py`: pure-stdlib AST summary, cyclomatic-ish complexity, import graph/cycle detection, dead-code heuristic, git forensics, bisect planner, trace/JUnit parser, error triage, diff-impact mapping, and `selftest`.
- `tools/gen_cola_config.py` + `cola-tools.gitconfig` + `docs/GIT-COLA-AUTO.md` + `tests/test_gen_cola_config.py`: manifest-driven 46-action `Debug/*` Git Cola config pack with round-trip `git config --file ... --list` verification.
- `README.md` rewritten as an Awesome-style hub with Quick Start, Feature Matrix, Repo Map, Verification Status, Repo Maturity Roadmap, Contributor Onboarding, and 12-item FAQ.
- `docs/AWESOME-SOURCES.md`: 112 curated, categorized, licensed external tools & specifications.
- `docs/DEBUGGING-PLAYBOOK.md`: 20-command Quick Reference Card, 12-phase airgapped broken-repo runbook, 5-recipe Debugging Cookbook, 10-item SCOUT-derived Pre-Flight Checklist, and Verification & Evidence summary.
- `docs/SCOUT-FINDINGS.md`: codebase gap audit, 30 citable airgap-aware tools, and Git Cola `sh -c` / `DIRNAME` source-verified corrections.
- `docs/VERIFY-REPORT.md`: independent verification report (`27/27` compile, `46/46` actions valid, `9/9` SHA-256 match, XLSX/bundle `testzip` clean, `2` env-blocked `pytest` checks).
- `.github/ISSUE_TEMPLATE/` (`config.yml`, `bug_report.yml`, `feature_request.yml`), `.github/PULL_REQUEST_TEMPLATE.md` (with offline/determinism checklist), `Makefile`, and `.gitignore`.

## [1.0.0] - 2026-12-02

### Added
- Offline-first `conftest.py`: resolver rules, route allowlist, browser health collectors.
- Chrome for Testing pinning via `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH`.
- Repo-understanding scans: structure, route inventory, accessibility, offline behavior.
- Changed-code impact tests with `E2E_BASE_REF`.
- `tools/e2e_audit.py`: git diff → pytest → JUnit/JSON report pipeline.
- Pure-stdlib XLSX builder and three-input migration pipeline (`mega-e2e-guide/`).
- 50-chapter mega guide (`MASTER.md`) and config spreadsheet (`SETUP.xlsx`).
- Copy-paste snippet test library for offline guard, health, CDP, gitconfig quoting, XLSX, pipeline, migration.
