# Contributing

Thanks for improving the offline E2E kit.

## Ground rules

- **Python only in the VM.** No `sh/awk/sed/grep/jq/curl` inside the VM. Host helper scripts may use whatever is available.
- **Chrome only.** Never touch Firefox, Edge, or Internet Explorer. Use Chrome for Testing.
- **No network at test time.** Any new fixture must respect `--allow-hosts` and the resolver rules.
- **Determinism.** Pin TZ, locale, viewport, hash seed; avoid wall-clock assertions.

## Adding a test

1. Put it in `tests/` with a `test_` prefix.
2. Use existing fixtures (`page`, `context`, `artifacts_dir`, `browser_health`).
3. Tag with appropriate markers: `@pytest.mark.e2e`, `.smoke`, `.repo`, `.changes`, `.offline`, `.slow`.
4. Ensure it passes with `python -m pytest -q --no-cov -k <your-test>`.

## Adding an environment variable

1. Add to `pyproject.toml` docs table, `README.md` env table, `conftest.py::pytest_configure`, and `mega-e2e-guide/SETUP.xlsx` (regenerate via `tools/build_xlsx.py`).

## Commit style

Conventional commits: `feat:`, `fix:`, `docs:`, `test:`, `chore:`, `refactor:`, `perf:`.
