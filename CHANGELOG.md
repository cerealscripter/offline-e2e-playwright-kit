# Changelog

All notable changes to this project are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
