# Git Cola Auto-Generated Debug & E2E Toolkit (`cola-tools.gitconfig`)

`tools/gen_cola_config.py` generates `cola-tools.gitconfig` with 48 `[guitool "Debug/..."]` actions across five menu trees (`Debug/AST/`, `Debug/Git/`, `Debug/E2E/`, `Debug/Trace/`, `Debug/Impact/`), routing into `tools/debugkit.py` and `tools/cola_bridge.py`.

Every generated `cmd` is double-quoted, escapes inner quotes (`\"`) and backslashes (`\\`), starts with `python `, and contains no shell wrappers written by the generator (`sh -c`, `awk`, `sed`, `grep`, `bash`, `cmd /c`, `powershell`, `pwsh`). After every generation, `tools/gen_cola_config.py` runs `git config --file <out> --list` and asserts exact round-trip equality for every key and value. Use `--strict` to also verify every `cmd` subcommand exists in the target tool's parser.

---

## 1. Copy-Paste-Safe One-Liners (PowerShell)

If your terminal is stuck at a `>>` continuation prompt, press `Ctrl+C` once before pasting.

### Regenerate and strictly verify `cola-tools.gitconfig`

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --strict --json
```

### Install globally into Git Cola (`include.path`, idempotent)

Preview first (`--dry-run` is the default):

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --install --json
```

Apply globally (forward-slash path, no duplicates):

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --install --apply --json
```

### Compare manifest against sibling parsers (`--diff-manifest`)

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --diff-manifest --json
```

Read-only introspection of `tools/debugkit.py` / `tools/cola_bridge.py`; reports `configured_but_missing` and `parser_but_unconfigured` and exits nonzero on drift.

### Write audit results to a file (`--json-out`)

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --verify-only --strict --json-out "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-audit.json"
```

`--json-out` is supported by `--verify-only`, `--check-prompts`, and `--diff-manifest`; parent directories are created automatically.

### List registered modules (`--list-modules`)

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --list-modules --json
```

Prints each module name, resolved script path, and whether that script exists on disk (useful for pre-flight checks on a fresh checkout).

### Emit a deterministic tool snapshot (`--emit-manifest`)

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --emit-manifest "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-manifest-snapshot.json"
```

Sorted by tool name with keys `name`, `subcommand`, `module`, `shortcut`, `flags` (booleans `needsfile`/`background`/`confirm`/`noconsole`/`norescan`/`revunmerged`). Two runs are byte-identical, suitable for CI diffing. CI chains emit a separate `cola-emitted-snapshot.json` whose digest is gated by `--require-all` (or `--summary-strict`); `--bootstrap-reports` writes the canonical `cola-manifest-snapshot.json` used by the core summary check.

Chain snapshot emission, stale-file cleanup, and checksum generation in one audit dir (single PowerShell line, local-only):

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --emit-manifest "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-manifest-snapshot.json" --checksum-manifest --clean-audit-dir
```

Stale-snapshot detection: `SHA256SUMS.txt` pins the exact bytes of `cola-manifest-snapshot.json`. If a manifest/tool change is not re-emitted, the digest recorded in `SHA256SUMS.txt` will no longer match the on-disk snapshot â€” re-emit and regenerate the checksum after every generator/manifest change; do not treat an old `SHA256SUMS.txt` as valid just because it exists.

### Fresh-checkout prelude (`--bootstrap-reports`)

On a fresh checkout (or after deleting `artifacts/`), `--report-summary` has no inputs until the audit reports are generated. Run this first â€” it executes verify+strict, check-prompts, diff-manifest, module registry inspection, and checksum generation in one local-only call into six artifacts (`cola-verify.json`, `cola-prompts.json`, `cola-drift.json`, `cola-manifest-snapshot.json`, `cola-modules.json`, `SHA256SUMS.txt`):

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --bootstrap-reports "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts" --json
```

`--report-summary` requires the four audit/snapshot artifacts. By default the optional `cola-modules.json` check is displayed but never fails the command; the CI chains use `--require-all` (maximum rigor, all 6 checks gated), while `--summary-strict` remains the flexible alternative that supports the `--allow-missing-*` opt-outs. `--require-all` ignores those opt-outs. Re-run `--bootstrap-reports` after changing the manifest, generator, module registry, or sibling tools.

`--bootstrap-reports` honors `--output` (custom config path), `--python-path` (interpreter token), and `--portable-token` (external portable config token; rematerialized to `--repo-root` in memory), so the same prelude works for VM/container artifacts. Example:

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --bootstrap-reports "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts" --output "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\custom.gitconfig" --python-path python3 --json
```

### Linux VM fresh-checkout chain (custom config + python3)

Single physical Bash line â€” local files only, no network:

```bash
python3 /workspace/playwright-offline-e2e/tools/gen_cola_config.py --emit-manifest /workspace/playwright-offline-e2e/artifacts/cola-emitted-snapshot.json --json && python3 /workspace/playwright-offline-e2e/tools/gen_cola_config.py --bootstrap-reports /workspace/playwright-offline-e2e/artifacts --output /workspace/playwright-offline-e2e/cola-tools.gitconfig --python-path python3 --repo-root /workspace/playwright-offline-e2e --json && python3 /workspace/playwright-offline-e2e/tools/gen_cola_config.py --report-summary --report-dir /workspace/playwright-offline-e2e/artifacts --require-all
```

`--repo-root` must match the actual checkout on the VM so the generated `cmd` paths resolve. For an externally generated portable config, also pass `--portable-token <TOKEN>`; the token is rematerialized to `--repo-root` in memory for round-trip verification (the config file itself is unchanged).

Both chains are documented: the PowerShell chain above targets the Windows host, and the Bash chain targets the offline Linux VM. Use the one that matches the host; both are local-only and make no network calls.

### One-command gate (`--verify-all`)

Runs the whole bootstrap audit set (strict verify, prompts, drift, module registry, snapshots, checksum) into `--report-dir` and then a `--require-all` summary; exit code is the final gate result:

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --verify-all --report-dir "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts" --json
```

Add `--json-out <path>` to persist the combined gate result (`checks`, `rc`, `mode`, `artifacts`, bootstrap/summary details) for CI:

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --verify-all --require-all --report-dir "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts" --json-out "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-gate.json" --json
```

Use `--manifest`, `--output`, `--python-path`, or `--portable-token` with it to gate a custom config. By default `--verify-all` uses maximum rigor (`--require-all` semantics). Passing `--summary-strict` or any `--allow-missing-*` flag switches it to flexible mode: those flags override the default require-all behavior, while an explicit `--require-all` wins over them. In flexible mode `--allow-missing-snapshot` also skips emitting the optional snapshot.

Add `--dry-run` to see the planned steps and artifact names without writing any files or touching the repo:

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --verify-all --report-dir "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts" --dry-run --json
```

### Combined human-readable audit view (`--report-summary`)

Reads the core reports (`cola-verify.json`, `cola-prompts.json`, `cola-drift.json`, `cola-manifest-snapshot.json`) plus optional `cola-modules.json` and the CI `cola-emitted-snapshot.json`, with `SHA256SUMS.txt` pinning both optional artifacts. Core checks always gate; optional artifacts are displayed but only gate under `--summary-strict` (default `false` for backward compatibility):

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --report-summary --report-dir "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts" --summary-strict
```

Strict-mode opt-outs for missing optional artifacts (both are informational only; stale artifacts still fail):

| Flag | Artifact tolerated when absent | Default (no flag) |
| --- | --- | --- |
| `--allow-missing-snapshot` | `cola-emitted-snapshot.json` | strict fails if missing |
| `--allow-missing-modules` | `cola-modules.json` | strict fails if missing |
| `--require-all` | none — maximum rigor; enables strict gating for all 6 checks and overrides both opt-outs | off |

Maximum-rigor CI one-liner:

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --report-summary --report-dir "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts" --require-all
```

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --report-summary --report-dir "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts" --summary-strict --allow-missing-snapshot --allow-missing-modules
```

Add `--json-out <path>` to also persist the combined summary as JSON (with `--checksum-manifest` if desired):

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --report-summary --report-dir "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts" --json-out "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-summary.json" --summary-strict
```

Add `--checksum-manifest` to the final summary step to pin all JSON reports present in `--report-dir` at that moment, including `cola-summary.json` itself:

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --report-summary --report-dir "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts" --json-out "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-summary.json" --summary-strict --checksum-manifest
```

Caveat: `SHA256SUMS.txt` reflects the `*.json` files present when that step runs. Reports written **after** it are not covered â€” re-run the checksum step (or the whole chain) after adding reports. Tampering with any pinned report, including the summary, produces a digest mismatch.

Full local-only CI chain â€” clean stale reports, emit all four artifacts, then summarize (one physical PowerShell line, no network):

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --emit-manifest "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-emitted-snapshot.json" --checksum-manifest --clean-audit-dir; if ($LASTEXITCODE -ne 0) { exit 1 }; py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --verify-only --strict --json-out "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-verify.json"; if ($LASTEXITCODE -ne 0) { exit 1 }; py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --check-prompts --json-out "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-prompts.json"; if ($LASTEXITCODE -ne 0) { exit 1 }; py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --diff-manifest --json-out "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-drift.json"; if ($LASTEXITCODE -ne 0) { exit 1 }; py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --report-summary --report-dir "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts" --json-out "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-summary.json" --require-all
```

### Audit prompt/token consistency (`--check-prompts`)

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --check-prompts --json
```

Returns JSON with `total_violations` and per-action details; exit code is `1` if any action with `argprompt`/`revprompt` lacks its `"$ARGS"`/`"$REVISION"` token, or if a prompt-free action references one. `cola_bridge` actions are exempt from the token-presence rule because the bridge reads those env vars directly.

Compliant `cola_bridge` action â€” prompt without an `"$ARGS"` token (the bridge reads `os.environ["ARGS"]`):

```json
[
  {
    "name": "Debug/E2E/Audit Changed Branch",
    "module": "cola_bridge",
    "function": "e2e-changed",
    "argprompt": "Base ref (e.g. HEAD~1 or origin/main)",
    "shortcut": "Ctrl+Shift+Alt+X",
    "title": "Audit changed code"
  }
]
```

The exemption is defined by `PROMPT_TOKEN_EXEMPT_MODULES = frozenset({"cola_bridge"})` in `tools/gen_cola_config.py`; unknown/custom modules must pass tokens unless added to that allowlist.

### List all generated actions (name + target)

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --list-actions
```

### Verify installed `Debug/*` actions in global config

```powershell
git config --global --get-regexp "^guitool\.Debug/"
```

### Remove from global config (uninstall, `--dry-run` default, `--apply` to remove)

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --uninstall --apply --json
```

### CI Audit Integration (local-only, no network)

Single PowerShell line â€” each audit must exit 0 or the chain stops and the shell exits 1:

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --emit-manifest "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-emitted-snapshot.json"; if ($LASTEXITCODE -ne 0) { exit 1 }; py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --verify-only --strict --json-out "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-verify.json"; if ($LASTEXITCODE -ne 0) { exit 1 }; py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --check-prompts --json-out "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-prompts.json"; if ($LASTEXITCODE -ne 0) { exit 1 }; py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --diff-manifest --json-out "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-drift.json"; if ($LASTEXITCODE -ne 0) { exit 1 }
```

Equivalent Bash (single physical line, offline Linux container):

```bash
python3 /workspace/playwright-offline-e2e/tools/gen_cola_config.py --verify-only --strict --json-out /workspace/playwright-offline-e2e/artifacts/cola-verify.json && python3 /workspace/playwright-offline-e2e/tools/gen_cola_config.py --check-prompts --json-out /workspace/playwright-offline-e2e/artifacts/cola-prompts.json && python3 /workspace/playwright-offline-e2e/tools/gen_cola_config.py --diff-manifest --json-out /workspace/playwright-offline-e2e/artifacts/cola-drift.json
```

All three artifacts share a common `tools` count (48) and `ok` boolean; verify adds `status`/`keys`, prompts adds `violations`/`counts`, drift adds `configured`/`parser`/`total_drift`. No network calls are made â€” only local `git config --file --list` and parser introspection.

Add `--checksum-manifest` to any `--json-out` run to write `<dir>/SHA256SUMS.txt` with `sha256  filename` lines for every JSON report in that directory (verifiable with `Get-FileHash` / `sha256sum -c`):

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --verify-only --strict --json-out "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-verify.json" --checksum-manifest
```

Caveat: `SHA256SUMS.txt` covers **all** `*.json` files already present in the `--json-out` directory, so stale reports from earlier runs are included. Use explicit opt-in `--clean-audit-dir` (with `--json-out`) to delete only stale `*.json` and `SHA256SUMS.txt` in that directory before writing reports; no other files are touched.

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --verify-only --strict --json-out "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-verify.json" --checksum-manifest --clean-audit-dir
```

To audit an externally generated portable config, pass the token used inside it with `--verify-only`; it is rematerialized to `--repo-root` in memory for the round-trip check (the file on disk is not modified):

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --verify-only --portable-token "{{TOKEN}}" --output "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\external.gitconfig" --json
```

---

## 2. Portable Config & Windows-to-Linux Container Re-Run

Use `--portable` to emit a machine-independent config using `{{E2E_ROOT}}` placeholders (customizable via `--portable-token`) when staging or reviewing diffs across machines:

```powershell
py -3 "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\tools\gen_cola_config.py" --portable --strict --output "C:\Users\zacha\OneDrive\Documents\Default Project\playwright-offline-e2e\artifacts\cola-tools.portable.gitconfig" --json
```

On the offline Linux x86-64 container/VM, re-materialize `cola-tools.gitconfig` with the container's checkout path, verify `--strict`, and install idempotently (Bash single physical lines):

```bash
python3 /workspace/playwright-offline-e2e/tools/gen_cola_config.py --repo-root /workspace/playwright-offline-e2e --output /workspace/playwright-offline-e2e/cola-tools.gitconfig --strict --json
```

```bash
python3 /workspace/playwright-offline-e2e/tools/gen_cola_config.py --output /workspace/playwright-offline-e2e/cola-tools.gitconfig --install --apply --json
```

### Interpreter selection (`--python-path`)

The default interpreter token is `python` (matches the checked-in config). On a Linux host where only `python3` exists, or when using a venv, pass `--python-path`. It is inserted verbatim as the first token of every `cmd`; paths containing spaces are automatically double-quoted.

```bash
python3 /workspace/playwright-offline-e2e/tools/gen_cola_config.py --repo-root /workspace/playwright-offline-e2e --python-path python3 --strict --json
```

```bash
python3 /workspace/playwright-offline-e2e/tools/gen_cola_config.py --repo-root /workspace/playwright-offline-e2e --python-path /opt/e2e-venv/bin/python --strict --json
```

---

## 3. Menu Trees & Action Summary

| Menu Tree | Count | Primary Target | Highlights |
| --- | --- | --- | --- |
| `Debug/AST/` | 10 | `tools/debugkit.py` | `ast-summary`, `complexity`, `imports`, `deadcode` across repo, dirs, and `$FILENAME` |
| `Debug/Git/` | 10 | `debugkit.py` + `cola_bridge.py` | `status`, `git-forensics` (repo/ref/revision), `bisect-plan`, `diff-impact` |
| `Debug/E2E/` | 11 | `cola_bridge.py` + `debugkit.py` | `e2e-run/smoke/file/changed`, `cdp-probe`, `cdp-playwright`, `open-report`, `error-triage`, `offline-audit`, `selftest` |
| `Debug/Trace/` | 9 | `cola_bridge.py` + `debugkit.py` | `trace`, `trace-parse` (auto/junit/playwright-zip/git-trace), `error-triage`, `env-diag`, `selftest` |
| `Debug/Impact/` | 8 | `tools/debugkit.py` | `diff-impact` (HEAD~1/ARGS/REVISION/JSON), `complexity`, `imports`, `ast-summary` |

All 48 shortcuts live in the `Ctrl+Shift+Alt+<key>` namespace (`A-Z`, `0-9`, `F1-F12`) to avoid collisions with Git Cola built-ins (`Ctrl+S/E/D/J/K/L/Enter/I/U/R`).

---

## 4. JSON Manifest Schema

`--manifest <file.json>` accepts a JSON array of tool objects (or `{"tools": [...]}`). Unknown keys are ignored.

| Key | Type | Required | Example / Notes |
| --- | --- | --- | --- |
| `name` | string | yes | `Debug/AST/Repo AST Summary`; `/` nests Git Cola menus |
| `module` | string | yes | `debugkit` or `cola_bridge` (maps to `tools/<module>.py`); unknown modules fail with a clear error listing valid modules, and the script must exist under `tools/` |
| `function` / `subcommand` | string | yes | `ast-summary`, `status`; either key works, both normalize to one canonical name â€” conflicting values fail generation and are also reported by `--diff-manifest` as `alias_mismatches` |
| `needsfile` | bool | no | `true` â†’ only enabled when a file is selected (also sets `FILENAME`) |
| `background` | bool | no | `true` â†’ async (`core.fork`), implies `noconsole`/`norescan` |
| `confirm` | bool | no | `true` â†’ ask before running (ignored when a prompt is set) |
| `argprompt` | string | no | Label â†’ `ARGS`; debugkit actions must include `"$ARGS"` in `extra_args` |
| `revprompt` | string | no | Label â†’ `REVISION`; debugkit actions must include `"$REVISION"` in `extra_args` |
| `shortcut` | string | no | `Ctrl+Shift+Alt+A`; unique, no built-in collisions |
| `title` | string | no | Dialog/menu label |
| `noconsole` | bool | no | Run without an output console |
| `norescan` | bool | no | Skip working-tree rescan afterwards |
| `revunmerged` | bool | no | Restrict revision picker to unmerged branches |
| `prompt` | string | no | Intro text shown with the prompt |
| `extra_args` | string or array | no | CLI args appended to cmd, e.g. `["--format", "json", "$FILENAME"]` |

Minimal example:

```json
[
  {
    "name": "Debug/Git/Status",
    "module": "cola_bridge",
    "function": "status",
    "shortcut": "Ctrl+Shift+Alt+K",
    "title": "Show Git Cola injected env"
  }
]
```

---

## 5. Environment Variable Reference

### Injected by Git Cola on every `guitool` invocation

| Variable | Source / Condition | Notes |
| --- | --- | --- |
| `GIT_GUITOOL` | Always set | Full tool name (e.g. `Debug/AST/Parse File`) |
| `FILENAME` | Set when a file/diff is selected | Guaranteed when `needsfile = true` |
| `DIRNAME` | Set when `needsfile = true` | Directory of `FILENAME`; **not** currently captured by the bridge (see recommendation below) |
| `CUR_BRANCH` | Current branch name | Empty string on detached `HEAD`; also empty when the env is absent (e.g. standalone run) |
| `ARGS` | Prompt input when `argprompt` is set | Read from `os.environ`, never interpolated into `cmd` |
| `REVISION` | Revision picker when `revprompt` is set | Used by `ast-summary`/`diff-impact` tools prompted for a revision |

### Git Cola launch mechanics (source-verified correction)

Git Cola's `cola/cmds.py` `RunConfigAction.do` **unsets stale `ARGS`/`DIRNAME`/`FILENAME`/`REVISION` first**, then (with `needsfile`) sets `DIRNAME`, and finally launches the tool as `['sh', '-c', cmd]`. Two consequences:

1. **Git Cola itself requires a POSIX shell** â€” our generated `cmd` values are shell-free Python one-liners, but the launcher wraps them in `sh -c`. On Windows this is Git-for-Windows `sh`; on the offline Linux VM/container a POSIX `sh` must be available. `$FILENAME`, `$ARGS`, and `$REVISION` tokens in a `cmd` are expanded by **that shell**, so they must be quoted (`"$FILENAME"`) â€” as the generator does.
2. **`background = true` maps to `core.fork`**, not a plain async call; Git Cola's console behavior follows that.

> **Recommendation (sibling-owned file, not changed here):** `tools/cola_bridge.py::env()` currently captures `GIT_GUITOOL`, `FILENAME`, `CUR_BRANCH`, `ARGS`, `REVISION` but not `DIRNAME`. Adding `"DIRNAME": os.environ.get("DIRNAME", "")` there would make `cola-bridge` env dumps complete and let directory-scoped actions resolve the selected file's folder reliably. Track this with the `cola_bridge.py` owner.

### Repo & Offline E2E Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `E2E_BASE_REF` | `HEAD~1` | Fallback base ref for branch diff/audit commands |
| `E2E_CDP_URL` | `http://127.0.0.1:9222` | Loopback Chrome DevTools Protocol endpoint |
| `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` | `/opt/chrome-for-testing/chrome-linux64/chrome` | Chrome for Testing binary path |
| `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD` | `1` | Keeps Playwright offline |
| `PIP_NO_INDEX` | `1` | Prevents network package lookups |

---

## 6. Quoting & Verification Guarantees

- Bare `#` in an unquoted `.gitconfig` value starts a comment and truncates the rest of the line.
- `tools/gen_cola_config.py` always emits `cmd = "..."` with `\` escaped as `\\` and `"` escaped as `\"`, and quotes any other field containing `#`, `;`, `"`, `\`, or leading/trailing whitespace.
- Verification uses `git config --file <path> --list` (not an internal parser) to guarantee Git itself reads back every key and value verbatim.
- `--strict` additionally imports/introspects `tools/debugkit.py` and `tools/cola_bridge.py` and fails with an explicit list of any `cmd` subcommand missing from either parser.
- Manifest validation rejects `debugkit` actions that declare `argprompt`/`revprompt` without a `"$ARGS"`/`"$REVISION"` token in `extra_args` (the bridge reads those env vars itself, so `cola_bridge` actions are exempt).
- Manifest validation also rejects a tool whose `function` and `subcommand` keys disagree, so alias conflicts fail generation early rather than silently picking one.

---

## 7. Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `"Python was not found"` when clicking a Git Cola action | Windows Store `python.exe` App Execution Alias intercepts `python` before real Python | Disable `python.exe` / `python3.exe` in Windows Settings -> App execution aliases, or add `C:\Users\zacha\AppData\Local\Programs\Python\Python310` to `PATH` before `WindowsApps` |
| New `Debug/*` menu does not appear in Git Cola | Git Cola caches config at startup | Restart Git Cola after running `git config --global --add include.path ...` |
| `Debug/*` menu item is greyed out | Tool has `needsfile = true` | Select a modified/staged/tracked file in Git Cola's status or file pane |
| `git config --file ... --list` fails after manual edit | Unescaped `"` or bare `#` in `.gitconfig` | Never hand-edit `cola-tools.gitconfig`; rerun `gen_cola_config.py` |
| `debugkit.py` subcommand returns `No such file` | `tools/debugkit.py` is not present or still syncing | Verify `tools/debugkit.py` exists in the repo root |


