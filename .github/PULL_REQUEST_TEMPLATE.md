## Summary

<!-- Describe what this PR changes and why. Reference any issue number (`Closes #...`). -->

## Type of change

- [ ] Bug fix (`fix:`)
- [ ] Feature (`feat:`)
- [ ] Documentation / Playbook (`docs:`)
- [ ] Test coverage (`test:`)
- [ ] Refactor / Chore (`refactor:` / `chore:`)

## Offline & Determinism Checklist

- [ ] **Zero WAN at runtime:** All tests pass with `PIP_NO_INDEX=1`, `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1`, `--hard-offline`, and `test_zero_external_requests` green.
- [ ] **Python-only in VM:** No `curl`, `wget`, `jq`, `awk`, `sed`, `grep`, or `sh` dependencies added to VM runtime paths.
- [ ] **Chrome only:** Uses Chrome / Chrome for Testing exclusively; zero references to or automation of Firefox, Microsoft Edge, or Internet Explorer.
- [ ] **Scope safe:** Zero references to WSL (`wsl.exe`), DA-Ubuntu, Ubuntu-24.04, or external secrets/credentials.
- [ ] **Determinism preserved:** Respects `TZ=UTC`, `LANG=C.UTF-8`, `PYTHONHASHSEED=0`, fixed `1440x900` viewport, and `service_workers="block"`.
- [ ] **No weakened security flags:** Does NOT introduce `--disable-web-security` or `--allow-running-insecure-content`.
- [ ] **Git Cola config quoting (if touched):** Every `cmd` in `.gitconfig` is single-line, double-quoted, with escaped inner quotes (`\"`).
- [ ] **Docs & config sync:** Updated `README.md`, `pyproject.toml`, `CHANGELOG.md`, and `mega-guide/SETUP.xlsx` (`build_xlsx.py` + `pipeline.py`) if env vars/options changed.
- [ ] **Single-line commands:** All shell commands in docs are one physical line at column 0.

## Verification Evidence

Paste the command(s) run and artifact summary (`artifacts/e2e-audit.json` / `junit.xml`):

```text
Command:
Result:
Artifacts checked:
```
