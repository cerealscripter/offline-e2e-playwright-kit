# Git Cola Auto-Generated Debug & E2E Toolkit (`cola-tools.gitconfig`)

`tools/gen_cola_config.py` generates `cola-tools.gitconfig` with 46 `[guitool "Debug/..."]` actions across five menu trees (`Debug/AST/`, `Debug/Git/`, `Debug/E2E/`, `Debug/Trace/`, `Debug/Impact/`), routing into `tools/debugkit.py` and `tools/cola_bridge.py`.

Every generated `cmd` is double-quoted, escapes inner quotes (`\"`) and backslashes (`\\`), starts with `python `, and contains zero shell wrappers (`sh -c`, `awk`, `sed`, `grep`, `bash`). After every generation, `tools/gen_cola_config.py` runs `git config --file <out> --list` and asserts exact round-trip equality for every key and value.

---

## 1. Copy-Paste-Safe One-Liners (PowerShell)

If your terminal is stuck at a `>>` continuation prompt, press `Ctrl+C` once before pasting.

### Regenerate and verify `cola-tools.gitconfig`

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --json
```

### Install globally into Git Cola (`include.path`)

```powershell
git config --global --add include.path "C:/Users/zacha/OneDrive/Documents/Default Project/playwright-offline-e2e/cola-tools.gitconfig"
```

### Verify installed `Debug/*` actions in global config

```powershell
git config --global --get-regexp "^guitool\.Debug/"
```

### Remove from global config (uninstall)

```powershell
git config --global --unset-all include.path "C:/Users/zacha/OneDrive/Documents/Default Project/playwright-offline-e2e/cola-tools.gitconfig"
```

---

## 2. Menu Trees & Action Summary

| Menu Tree | Count | Primary Target | Highlights |
| --- | --- | --- | --- |
| `Debug/AST/` | 10 | `tools/debugkit.py` | `ast-summary`, `complexity`, `imports`, `deadcode` across repo, dirs, and `$FILENAME` |
| `Debug/Git/` | 10 | `debugkit.py` + `cola_bridge.py` | `status`, `git-forensics` (repo/ref/revision), `bisect-plan`, `diff-impact` |
| `Debug/E2E/` | 10 | `cola_bridge.py` + `debugkit.py` | `e2e-run/smoke/file/changed`, `cdp-probe`, `cdp-playwright`, `open-report`, `error-triage`, `selftest` |
| `Debug/Trace/` | 8 | `cola_bridge.py` + `debugkit.py` | `trace`, `trace-parse` (auto/junit/playwright-zip/git-trace), `error-triage`, `selftest` |
| `Debug/Impact/` | 8 | `tools/debugkit.py` | `diff-impact` (HEAD~1/ARGS/REVISION/JSON), `complexity`, `imports`, `ast-summary` |

All 46 shortcuts live in the `Ctrl+Shift+Alt+<key>` namespace (`A-Z`, `0-9`, `F1-F10`) to avoid collisions with Git Cola built-ins (`Ctrl+S/E/D/J/K/L/Enter/I/U/R`).

---

## 3. Environment Variable Reference

### Injected by Git Cola on every `guitool` invocation

| Variable | Source / Condition | Notes |
| --- | --- | --- |
| `GIT_GUITOOL` | Always set | Full tool name (e.g. `Debug/AST/Parse File`) |
| `FILENAME` | Set when a file/diff is selected | Guaranteed when `needsfile = true` |
| `CUR_BRANCH` | Current branch name | Empty string on detached `HEAD` |
| `ARGS` | Prompt input when `argprompt` is set | Read from `os.environ`, never interpolated into `cmd` |
| `REVISION` | Revision picker when `revprompt` is set | Used by `ast-diff`, `git-risk`, `impact-rev` |

### Repo & Offline E2E Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `E2E_BASE_REF` | `HEAD~1` | Fallback base ref for branch diff/audit commands |
| `E2E_CDP_URL` | `http://127.0.0.1:9222` | Loopback Chrome DevTools Protocol endpoint |
| `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` | `/opt/chrome-for-testing/chrome-linux64/chrome` | Chrome for Testing binary path |
| `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD` | `1` | Keeps Playwright offline |
| `PIP_NO_INDEX` | `1` | Prevents network package lookups |

---

## 4. Quoting & Verification Guarantees

- Bare `#` in an unquoted `.gitconfig` value starts a comment and truncates the rest of the line.
- `tools/gen_cola_config.py` always emits `cmd = "..."` with `\` escaped as `\\` and `"` escaped as `\"`, and quotes any other field containing `#`, `;`, `"`, `\`, or leading/trailing whitespace.
- Verification uses `git config --file <path> --list` (not an internal parser) to guarantee Git itself reads back every key and value verbatim.

---

## 5. Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `"Python was not found"` when clicking a Git Cola action | Windows Store `python.exe` App Execution Alias intercepts `python` before real Python | Disable `python.exe` / `python3.exe` in Windows Settings -> App execution aliases, or add `C:\Users\zacha\AppData\Local\Programs\Python\Python310` to `PATH` before `WindowsApps` |
| New `Debug/*` menu does not appear in Git Cola | Git Cola caches config at startup | Restart Git Cola after running `git config --global --add include.path ...` |
| `Debug/*` menu item is greyed out | Tool has `needsfile = true` | Select a modified/staged/tracked file in Git Cola's status or file pane |
| `git config --file ... --list` fails after manual edit | Unescaped `"` or bare `#` in `.gitconfig` | Never hand-edit `cola-tools.gitconfig`; rerun `gen_cola_config.py` |
| `debugkit.py` subcommand returns `No such file` | `tools/debugkit.py` is not present or still syncing | Verify `tools/debugkit.py` exists in the repo root |
