"""Tests for tools/gen_cola_config.py and generated cola-tools.gitconfig.

Works both under pytest (``tmp_path`` fixture) and standalone via
``python tests/test_gen_cola_config.py``.
"""
from __future__ import annotations

import hashlib
import inspect
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import gen_cola_config as gcg  # noqa: E402

FORBIDDEN_SHELL_RE = [
    re.compile(r"\bsh\s+-c\b", re.IGNORECASE),
    re.compile(r"\bawk\b", re.IGNORECASE),
    re.compile(r"\bsed\b", re.IGNORECASE),
    re.compile(r"\bgrep\b", re.IGNORECASE),
    re.compile(r"\bbash\b", re.IGNORECASE),
]

FORBIDDEN_BUILTINS = {
    "ctrl+s",
    "ctrl+e",
    "ctrl+d",
    "ctrl+j",
    "ctrl+k",
    "ctrl+l",
    "ctrl+enter",
    "ctrl+return",
    "ctrl+i",
    "ctrl+u",
    "ctrl+r",
}


def _git_config_list(cfg: Path) -> dict[str, str]:
    proc = subprocess.run(
        ["git", "config", "--file", str(cfg), "--list"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    out: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if not line:
            continue
        key, val = line.split("=", 1)
        out[key] = val
    return out


def test_generate_and_roundtrip_special_chars(tmp_path: Path) -> None:
    manifest = [
        {
            "name": "Debug/Test/Hash Arg",
            "module": "debugkit",
            "function": "ast-find",
            "needsfile": True,
            "argprompt": "Pattern #tag (no comment cut)",
            "shortcut": "Ctrl+Shift+Alt+A",
            "title": "Search #1 hash",
            "extra_args": ["-m", "#$ARGS"],
        },
        {
            "name": "Debug/Test/Quoted Arg",
            "module": "cola_bridge",
            "function": "status",
            "background": True,
            "confirm": False,
            "shortcut": "Ctrl+Shift+Alt+B",
            "title": 'Format "%h %s"',
            "extra_args": ['--format="%h %s"', r"C:\tmp\x"],
        },
    ]
    manifest_file = tmp_path / "manifest.json"
    manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
    specs = gcg.load_manifest(manifest_file)
    out_cfg = tmp_path / "custom.gitconfig"
    written, verified = gcg.generate_config(out_cfg, specs, ROOT)

    assert written == out_cfg
    parsed = _git_config_list(out_cfg)
    assert parsed == verified

    hash_cmd = parsed["guitool.Debug/Test/Hash Arg.cmd"]
    assert "#$ARGS" in hash_cmd
    assert hash_cmd.startswith("python ")
    assert parsed["guitool.Debug/Test/Hash Arg.argprompt"] == "Pattern #tag (no comment cut)"
    assert parsed["guitool.Debug/Test/Hash Arg.title"] == "Search #1 hash"
    assert parsed["guitool.Debug/Test/Hash Arg.needsfile"] == "true"

    quote_cmd = parsed["guitool.Debug/Test/Quoted Arg.cmd"]
    assert '--format="%h %s"' in quote_cmd
    assert r"C:\tmp\x" in quote_cmd
    assert quote_cmd.startswith("python ")
    assert parsed["guitool.Debug/Test/Quoted Arg.title"] == 'Format "%h %s"'
    assert parsed["guitool.Debug/Test/Quoted Arg.background"] == "true"

    # Raw lines in file must double-quote every cmd value.
    cmd_lines = [
        line.strip()
        for line in out_cfg.read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("cmd = ")
    ]
    assert len(cmd_lines) == 2
    for line in cmd_lines:
        rhs = line.split("=", 1)[1].strip()
        assert rhs.startswith('"') and rhs.endswith('"')


def test_default_manifest_roundtrip_in_tmp_path(tmp_path: Path) -> None:
    specs = gcg.default_manifest()
    out_cfg = tmp_path / "cola-tools.gitconfig"
    _, verified = gcg.generate_config(out_cfg, specs, ROOT)
    parsed = _git_config_list(out_cfg)
    assert parsed == verified
    assert len(specs) >= 40

    # All 5 required menu trees must be populated.
    for prefix in ("Debug/AST/", "Debug/Git/", "Debug/E2E/", "Debug/Trace/", "Debug/Impact/"):
        matching = [s for s in specs if s.name.startswith(prefix)]
        assert matching, f"Missing tools under {prefix}"

    # Both debugkit.py and cola_bridge.py must be referenced.
    cmds = [v for k, v in parsed.items() if k.endswith(".cmd")]
    assert any("tools/debugkit.py" in c for c in cmds)
    assert any("tools/cola_bridge.py" in c for c in cmds)


def test_no_duplicate_names_or_shortcuts_and_no_builtin_conflicts() -> None:
    specs = gcg.default_manifest()
    names = [s.name for s in specs]
    assert len(names) == len(set(names)), "Duplicate tool names found"

    shortcuts = [s.shortcut for s in specs if s.shortcut]
    assert len(shortcuts) == len(specs), "Every default tool should have a shortcut"
    normalized = [gcg.normalize_shortcut(sc) for sc in shortcuts]
    assert len(normalized) == len(set(normalized)), "Duplicate shortcuts found"

    for sc in normalized:
        assert sc not in FORBIDDEN_BUILTINS, f"Shortcut conflicts with built-in: {sc}"
        assert "alt" in sc and "ctrl" in sc and "shift" in sc, f"Unexpected shortcut namespace: {sc}"


def test_all_cmds_python_only_no_shell_tokens(tmp_path: Path) -> None:
    out_cfg = tmp_path / "cola-tools.gitconfig"
    gcg.generate_config(out_cfg, gcg.default_manifest(), ROOT)
    parsed = _git_config_list(out_cfg)
    cmds = [v for k, v in parsed.items() if k.endswith(".cmd")]
    assert len(cmds) >= 40
    for cmd in cmds:
        assert cmd.startswith("python "), f"cmd must start with 'python ': {cmd!r}"
        for pat in FORBIDDEN_SHELL_RE:
            assert not pat.search(cmd), f"Forbidden shell token in cmd: {cmd!r}"


def test_rejects_duplicates_builtins_and_shell_tokens(tmp_path: Path) -> None:
    # Duplicate name
    try:
        gcg.validate_manifest([
            gcg.ToolSpec("Debug/AST/A", "debugkit", "ast-parse", shortcut="Ctrl+Shift+Alt+A"),
            gcg.ToolSpec("Debug/AST/A", "debugkit", "ast-symbols", shortcut="Ctrl+Shift+Alt+B"),
        ])
        raise AssertionError("Expected duplicate name failure")
    except ValueError:
        pass

    # Duplicate shortcut (even with different modifier order/case)
    try:
        gcg.validate_manifest([
            gcg.ToolSpec("Debug/AST/A", "debugkit", "ast-parse", shortcut="Ctrl+Shift+Alt+A"),
            gcg.ToolSpec("Debug/AST/B", "debugkit", "ast-symbols", shortcut="alt+shift+ctrl+a"),
        ])
        raise AssertionError("Expected duplicate shortcut failure")
    except ValueError:
        pass

    # Built-in shortcut collision
    for bad_sc in ("Ctrl+S", "Ctrl+E", "Ctrl+D", "Ctrl+J", "Ctrl+K", "Ctrl+L", "Ctrl+Enter", "Ctrl+I", "Ctrl+U", "Ctrl+R"):
        try:
            gcg.validate_manifest([
                gcg.ToolSpec("Debug/AST/A", "debugkit", "ast-parse", shortcut=bad_sc),
            ])
            raise AssertionError(f"Expected built-in shortcut rejection for {bad_sc}")
        except ValueError:
            pass

    # Forbidden shell token
    for bad_token in ("sh -c", "awk", "sed", "grep", "bash"):
        try:
            gcg.generate_config(
                tmp_path / "bad.gitconfig",
                [gcg.ToolSpec("Debug/AST/Bad", "debugkit", "ast-parse", extra_args=(bad_token,))],
                ROOT,
            )
            raise AssertionError(f"Expected shell token rejection for {bad_token}")
        except ValueError:
            pass


def test_repo_checked_in_cola_tools_gitconfig_is_in_sync() -> None:
    repo_cfg = ROOT / "cola-tools.gitconfig"
    assert repo_cfg.exists(), "cola-tools.gitconfig must exist at repo root"
    verified = gcg.verify_gitconfig(repo_cfg, gcg.default_manifest(), ROOT)
    assert len([k for k in verified if k.endswith(".cmd")]) >= 40


def test_subcommands_match_debugkit_and_cola_bridge() -> None:
    import argparse  # noqa: E402
    import debugkit  # noqa: E402

    ap = debugkit.build_parser()
    subparsers_actions = [
        a for a in ap._actions if isinstance(a, argparse._SubParsersAction)
    ]
    debugkit_cmds = set(subparsers_actions[0].choices.keys())
    cola_bridge_cmds = {
        "e2e-run",
        "e2e-changed",
        "e2e-smoke",
        "e2e-file",
        "cdp-probe",
        "cdp-playwright",
        "open-report",
        "status",
        "trace",
    }

    specs = gcg.default_manifest()
    used_debugkit = set()
    used_bridge = set()
    for spec in specs:
        if spec.module == "debugkit":
            assert spec.subcommand in debugkit_cmds, f"Unknown debugkit subcommand: {spec.subcommand}"
            used_debugkit.add(spec.subcommand)
        elif spec.module == "cola_bridge":
            assert spec.subcommand in cola_bridge_cmds, f"Unknown cola_bridge subcommand: {spec.subcommand}"
            used_bridge.add(spec.subcommand)
        else:
            raise AssertionError(f"Unexpected module {spec.module!r}")

    core_debugkit = {
        "ast-summary",
        "complexity",
        "imports",
        "deadcode",
        "git-forensics",
        "bisect-plan",
        "trace-parse",
        "error-triage",
        "diff-impact",
        "offline-audit",
        "env-diag",
        "selftest",
    }
    assert used_debugkit <= debugkit_cmds, f"Unknown debugkit cmds: {used_debugkit - debugkit_cmds}"
    assert core_debugkit <= used_debugkit, f"Uncovered core debugkit cmds: {core_debugkit - used_debugkit}"
    assert used_bridge == cola_bridge_cmds, f"Uncovered cola_bridge cmds: {cola_bridge_cmds - used_bridge}"


def test_cli_roundtrip_and_dump_manifest(tmp_path: Path) -> None:
    out_cfg = tmp_path / "cli.gitconfig"
    gen_proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"), "--output", str(out_cfg), "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    payload = json.loads(gen_proc.stdout)
    assert payload["status"] == "generated"
    assert payload["tools"] >= 40

    ver_proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"), "--output", str(out_cfg), "--verify-only", "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    assert json.loads(ver_proc.stdout)["status"] == "verified"

    dump_proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"), "--dump-manifest"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    dumped = json.loads(dump_proc.stdout)
    assert isinstance(dumped, list) and len(dumped) >= 40


def test_portable_generation_and_rematerialize(tmp_path: Path) -> None:
    portable_cfg = tmp_path / "portable.gitconfig"
    proc = subprocess.run(
        [
            sys.executable,
            str(TOOLS_DIR / "gen_cola_config.py"),
            "--portable",
            "--strict",
            "--output",
            str(portable_cfg),
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    summary = json.loads(proc.stdout)
    assert summary["portable"] is True
    assert summary["strict"] is True

    parsed = _git_config_list(portable_cfg)
    cmds = [v for k, v in parsed.items() if k.endswith(".cmd")]
    assert len(cmds) >= 48
    for cmd in cmds:
        assert "{{E2E_ROOT}}/tools/" in cmd, f"Expected portable placeholder in {cmd!r}"
        assert str(ROOT.as_posix()) not in cmd, f"Absolute host path leaked into portable cmd: {cmd!r}"

    # Verify custom portable token also round-trips
    custom_cfg = tmp_path / "portable_custom.gitconfig"
    _, verified = gcg.generate_config(
        custom_cfg,
        gcg.default_manifest(),
        ROOT,
        portable=True,
        portable_token="$WORKSPACE_ROOT",
        strict=True,
    )
    assert any("$WORKSPACE_ROOT/tools/debugkit.py" in v for k, v in verified.items() if k.endswith(".cmd"))


def test_install_and_uninstall_dry_run_and_apply(tmp_path: Path) -> None:
    fake_global = tmp_path / "global.gitconfig"
    target_cfg = tmp_path / "cola-tools.gitconfig"
    gcg.generate_config(target_cfg, gcg.default_manifest(), ROOT)

    # Dry-run install (default) must NOT create or mutate fake_global
    res_dry = gcg.install_include_path(target_cfg, apply=False, global_config_file=fake_global)
    assert res_dry["action"] == "dry_run_would_install"
    assert not fake_global.exists()

    # Apply install must add forward-slash path
    res_apply = gcg.install_include_path(target_cfg, apply=True, global_config_file=fake_global)
    assert res_apply["action"] == "installed"
    paths = gcg.get_installed_include_paths(fake_global)
    assert paths == [target_cfg.resolve().as_posix()]
    assert "\\" not in paths[0]

    # Second apply must be idempotent (no duplicate)
    res_again = gcg.install_include_path(target_cfg, apply=True, global_config_file=fake_global)
    assert res_again["action"] == "already_installed"
    assert gcg.get_installed_include_paths(fake_global) == [target_cfg.resolve().as_posix()]

    # Dry-run uninstall must preserve include.path
    res_un_dry = gcg.uninstall_include_path(target_cfg, apply=False, global_config_file=fake_global)
    assert res_un_dry["action"] == "dry_run_would_uninstall"
    assert gcg.get_installed_include_paths(fake_global) == [target_cfg.resolve().as_posix()]

    # Apply uninstall via CLI (--uninstall --apply) removes entry cleanly
    cli_un = subprocess.run(
        [
            sys.executable,
            str(TOOLS_DIR / "gen_cola_config.py"),
            "--output",
            str(target_cfg),
            "--uninstall",
            "--apply",
            "--global-config-file",
            str(fake_global),
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    assert json.loads(cli_un.stdout)["action"] == "uninstalled"
    assert gcg.get_installed_include_paths(fake_global) == []

    # Second uninstall is idempotent
    res_un_again = gcg.uninstall_include_path(target_cfg, apply=True, global_config_file=fake_global)
    assert res_un_again["action"] == "not_installed"


def _assert_python_path_roundtrip(tmp_path: Path, python_path: str, expected_prefix: str, filename: str) -> None:
    out_cfg = tmp_path / filename
    _, verified = gcg.generate_config(
        out_cfg,
        gcg.default_manifest(),
        ROOT,
        python_path=python_path,
    )
    parsed = _git_config_list(out_cfg)
    assert parsed == verified
    cmds = [v for k, v in parsed.items() if k.endswith(".cmd")]
    assert len(cmds) == 48
    for cmd in cmds:
        assert cmd.startswith(expected_prefix), f"Expected {expected_prefix!r} in {cmd!r}"


def test_python_path_default(tmp_path: Path) -> None:
    _assert_python_path_roundtrip(tmp_path, "python", "python ", "py_default.gitconfig")


def test_python_path_python3(tmp_path: Path) -> None:
    _assert_python_path_roundtrip(tmp_path, "python3", "python3 ", "py_python3.gitconfig")


def test_python_path_absolute_venv(tmp_path: Path) -> None:
    _assert_python_path_roundtrip(
        tmp_path,
        "/opt/e2e-venv/bin/python",
        "/opt/e2e-venv/bin/python ",
        "py_venv.gitconfig",
    )


def _prepare_reports(directory: Path) -> None:
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--emit-manifest", str(directory / "cola-emitted-snapshot.json")],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--bootstrap-reports", str(directory)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )


def test_summary_artifact_included_in_checksum_manifest(tmp_path: Path) -> None:
    _prepare_reports(tmp_path)
    summary = tmp_path / "cola-summary.json"
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--report-dir", str(tmp_path),
         "--json-out", str(summary), "--checksum-manifest"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    lines = (tmp_path / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    digests = {name: digest for digest, name in (line.split("  ", 1) for line in lines)}
    assert set(digests) == {
        "cola-emitted-snapshot.json",
        "cola-manifest-snapshot.json",
        "cola-verify.json",
        "cola-prompts.json",
        "cola-drift.json",
        "cola-modules.json",
        "cola-summary.json",
    }
    assert digests["cola-summary.json"] == hashlib.sha256(summary.read_bytes()).hexdigest()


def test_tampered_summary_detected_by_checksum(tmp_path: Path) -> None:
    _prepare_reports(tmp_path)
    summary = tmp_path / "cola-summary.json"
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--report-dir", str(tmp_path),
         "--json-out", str(summary), "--checksum-manifest"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    stored = (tmp_path / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    expected = next(line for line in stored if line.endswith("  cola-summary.json"))
    payload = json.loads(summary.read_text(encoding="utf-8"))
    payload["checks"]["verify"]["ok"] = False
    summary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    actual = f"{hashlib.sha256(summary.read_bytes()).hexdigest()}  cola-summary.json"
    assert expected != actual


def test_bootstrap_portable_token_produces_artifacts(tmp_path: Path) -> None:
    portable_cfg = tmp_path / "external.gitconfig"
    gcg.generate_config(portable_cfg, gcg.default_manifest(), ROOT, portable=True, portable_token="{{ROOT}}")
    before = portable_cfg.read_bytes()
    assert b"{{ROOT}}/tools/" in before
    report_dir = tmp_path / "artifacts"
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--bootstrap-reports", str(report_dir),
         "--output", str(portable_cfg),
         "--portable-token", "{{ROOT}}",
         "--repo-root", str(ROOT),
         "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert set(payload["artifacts"]) == {
        "cola-manifest-snapshot.json", "cola-verify.json", "cola-prompts.json",
        "cola-drift.json", "cola-modules.json", "SHA256SUMS.txt",
    }
    verify = json.loads((report_dir / "cola-verify.json").read_text(encoding="utf-8"))
    assert verify["ok"] is True
    assert verify["keys"] == 165
    assert verify["portable"] is True
    assert verify["portable_token"] == "{{ROOT}}"
    assert portable_cfg.read_bytes() == before


def test_bootstrap_portable_token_summary_passes(tmp_path: Path) -> None:
    portable_cfg = tmp_path / "external.gitconfig"
    gcg.generate_config(portable_cfg, gcg.default_manifest(), ROOT, portable=True, portable_token="{{ROOT}}")
    report_dir = tmp_path / "artifacts"
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--bootstrap-reports", str(report_dir),
         "--output", str(portable_cfg),
         "--portable-token", "{{ROOT}}",
         "--repo-root", str(ROOT)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    summary = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--report-dir", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert summary.returncode == 0
    assert summary.stdout.count("PASS") == 6
    assert "FAIL" not in summary.stdout


def test_docs_linux_vm_chain_snippet_smoke() -> None:
    doc = (ROOT / "docs" / "GIT-COLA-AUTO.md").read_text(encoding="utf-8")
    chain = next(
        line for line in doc.splitlines()
        if line.startswith("python3 /workspace/") and "--bootstrap-reports" in line
    )
    for required in (
        "--bootstrap-reports",
        "--output",
        "--python-path python3",
        "--repo-root /workspace/playwright-offline-e2e",
        "--json",
        "--report-summary",
        "--report-dir",
        "&&",
    ):
        assert required in chain, f"Linux VM chain missing {required!r}"
    assert "--portable-token" in doc
    assert "--repo-root" in doc


def test_bootstrap_custom_output_then_report_summary(tmp_path: Path) -> None:
    custom_cfg = tmp_path / "custom.gitconfig"
    gcg.generate_config(custom_cfg, gcg.default_manifest(), ROOT)
    report_dir = tmp_path / "artifacts"
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--bootstrap-reports", str(report_dir), "--output", str(custom_cfg)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    verify = json.loads((report_dir / "cola-verify.json").read_text(encoding="utf-8"))
    assert verify["ok"] is True
    assert verify["output"] == str(custom_cfg)
    summary = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--report-dir", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert summary.returncode == 0
    assert summary.stdout.count("PASS") == 6


def test_bootstrap_reports_custom_output_config(tmp_path: Path) -> None:
    custom_cfg = tmp_path / "custom.gitconfig"
    gcg.generate_config(custom_cfg, gcg.default_manifest(), ROOT)
    before = custom_cfg.read_bytes()
    report_dir = tmp_path / "artifacts-custom"
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--bootstrap-reports", str(report_dir), "--output", str(custom_cfg), "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    verify = json.loads((report_dir / "cola-verify.json").read_text(encoding="utf-8"))
    assert verify["ok"] is True
    assert verify["output"] == str(custom_cfg)
    assert custom_cfg.read_bytes() == before


def test_bootstrap_reports_python3_interpreter(tmp_path: Path) -> None:
    py3_cfg = tmp_path / "python3.gitconfig"
    gcg.generate_config(py3_cfg, gcg.default_manifest(), ROOT, python_path="python3")
    report_dir = tmp_path / "artifacts-py3"
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--bootstrap-reports", str(report_dir), "--output", str(py3_cfg), "--python-path", "python3"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    verify = json.loads((report_dir / "cola-verify.json").read_text(encoding="utf-8"))
    assert verify["ok"] is True
    assert verify["python_path"] == "python3"
    summary = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--report-dir", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert summary.stdout.count("PASS") == 6


def test_verify_all_flexible_allows_missing_snapshot(tmp_path: Path) -> None:
    report_dir = tmp_path / "artifacts"
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--verify-all", "--report-dir", str(report_dir),
         "--summary-strict", "--allow-missing-snapshot", "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["relaxed"] is True
    assert not (report_dir / "cola-emitted-snapshot.json").exists()
    emitted = payload["summary"]["checks"]["emitted"]
    assert emitted["ok"] is True
    assert emitted["detail"] == "missing (allowed)"


def test_verify_all_default_hard_gate_still_fails_on_missing(tmp_path: Path) -> None:
    report_dir = tmp_path / "artifacts"
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--verify-all", "--report-dir", str(report_dir),
         "--summary-strict", "--allow-missing-snapshot"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert not (report_dir / "cola-emitted-snapshot.json").exists()
    hard = gcg.summarize_reports(
        report_dir,
        strict_optional=True,
        allow_missing_snapshot=False,
        allow_missing_modules=False,
    )
    assert hard["ok"] is False
    assert hard["checks"]["emitted"]["ok"] is False
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--require-all", "--report-dir", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0
    assert "emitted  FAIL" in proc.stdout


def test_verify_all_json_out_artifact_validity(tmp_path: Path) -> None:
    report_dir = tmp_path / "artifacts"
    gate = tmp_path / "gate.json"
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--verify-all", "--report-dir", str(report_dir),
         "--json-out", str(gate), "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    payload = json.loads(gate.read_text(encoding="utf-8"))
    assert payload == json.loads(proc.stdout)
    assert payload["rc"] == 0
    assert payload["ok"] is True
    assert payload["mode"] == "require-all"
    assert set(payload["checks"]) == {"verify", "prompts", "drift", "manifest", "modules", "emitted"}
    assert "cola-emitted-snapshot.json" in payload["artifacts"]
    assert "SHA256SUMS.txt" in payload["artifacts"]


def test_verify_all_json_out_with_require_all_rc_zero(tmp_path: Path) -> None:
    report_dir = tmp_path / "artifacts"
    gate = report_dir / "cola-gate.json"
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--verify-all", "--require-all", "--report-dir", str(report_dir),
         "--json-out", str(gate)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert proc.returncode == 0
    payload = json.loads(gate.read_text(encoding="utf-8"))
    assert payload["mode"] == "require-all"
    assert payload["rc"] == 0
    assert payload["relaxed"] is False
    assert all(check["ok"] for check in payload["checks"].values())


def test_verify_all_dry_run_plans_without_writes(tmp_path: Path) -> None:
    report_dir = tmp_path / "artifacts"
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--verify-all", "--report-dir", str(report_dir), "--dry-run", "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["dry_run"] is True
    assert payload["ok"] is True
    assert "cola-emitted-snapshot.json" in payload["artifacts"]
    assert "SHA256SUMS.txt" in payload["artifacts"]
    assert len(payload["steps"]) >= 2
    assert not report_dir.exists()
    assert list(tmp_path.iterdir()) == []


def test_verify_all_dry_run_human_output_and_flexible_plan(tmp_path: Path) -> None:
    report_dir = tmp_path / "artifacts"
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--verify-all", "--report-dir", str(report_dir),
         "--summary-strict", "--allow-missing-snapshot", "--dry-run"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert proc.returncode == 0
    assert "verify-all dry-run" in proc.stdout
    assert "cola-verify.json" in proc.stdout
    assert "cola-emitted-snapshot.json" not in proc.stdout
    assert list(tmp_path.iterdir()) == []


def test_verify_all_gate_fresh_repo(tmp_path: Path) -> None:
    report_dir = tmp_path / "artifacts"
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--verify-all", "--report-dir", str(report_dir), "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["verify_all"] is True
    assert payload["bootstrap"]["ok"] is True
    assert payload["summary"]["ok"] is True
    expected = {
        "cola-emitted-snapshot.json", "cola-manifest-snapshot.json", "cola-verify.json",
        "cola-prompts.json", "cola-drift.json", "cola-modules.json", "SHA256SUMS.txt",
    }
    assert {p.name for p in report_dir.iterdir()} == expected


def test_verify_all_gate_fails_on_injected_drift(tmp_path: Path) -> None:
    manifest = tmp_path / "drift_manifest.json"
    rows = []
    for spec in gcg.default_manifest():
        row = spec.to_dict()
        if row["name"] == "Debug/AST/Repo AST Summary":
            row["subcommand"] = "no-such-subcommand"
            row["function"] = "no-such-subcommand"
        rows.append(row)
    manifest.write_text(json.dumps(rows), encoding="utf-8")
    report_dir = tmp_path / "artifacts"
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--verify-all", "--report-dir", str(report_dir),
         "--manifest", str(manifest), "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0
    payload = json.loads(proc.stdout)
    assert payload["ok"] is False
    assert payload["bootstrap"]["ok"] is False


def test_require_all_fails_on_missing_or_stale_optional_artifacts(tmp_path: Path) -> None:
    report_dir = tmp_path / "artifacts"
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--bootstrap-reports", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    # Missing emitted snapshot alone must fail under --require-all
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--require-all", "--report-dir", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0
    assert "emitted  FAIL" in proc.stdout

    # --require-all overrides --allow-missing-* opt-outs
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--require-all", "--allow-missing-snapshot", "--allow-missing-modules",
         "--report-dir", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0


def test_require_all_passes_on_complete_fresh_bootstrap(tmp_path: Path) -> None:
    report_dir = tmp_path / "artifacts"
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--emit-manifest", str(report_dir / "cola-emitted-snapshot.json")],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--bootstrap-reports", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    out = report_dir / "cola-summary.json"
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--require-all", "--report-dir", str(report_dir),
         "--json-out", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert proc.stdout.count("PASS") == 6
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["require_all"] is True
    assert payload["ok"] is True
    assert all(check["ok"] for check in payload["checks"].values())


def test_strict_fails_on_missing_modules_by_default(tmp_path: Path) -> None:
    _prepare_reports(tmp_path)
    (tmp_path / "cola-modules.json").unlink()
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--summary-strict", "--report-dir", str(tmp_path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0
    assert "modules  FAIL" in proc.stdout
    assert "missing (strict requires modules artifact)" in proc.stdout


def test_strict_allow_missing_modules_passes(tmp_path: Path) -> None:
    _prepare_reports(tmp_path)
    (tmp_path / "cola-modules.json").unlink()
    out = tmp_path / "cola-summary.json"
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--summary-strict", "--allow-missing-modules",
         "--report-dir", str(tmp_path), "--json-out", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert proc.returncode == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["ok"] is True
    assert payload["allow_missing_modules"] is True
    assert payload["checks"]["modules"]["ok"] is True
    assert payload["checks"]["modules"]["detail"] == "missing (allowed)"


def test_strict_fails_on_missing_emitted_snapshot(tmp_path: Path) -> None:
    report_dir = tmp_path / "artifacts"
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--bootstrap-reports", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert not (report_dir / "cola-emitted-snapshot.json").exists()
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--summary-strict", "--report-dir", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0
    assert "emitted  FAIL" in proc.stdout
    assert "missing (strict requires emitted snapshot)" in proc.stdout


def test_strict_allow_missing_snapshot_passes(tmp_path: Path) -> None:
    report_dir = tmp_path / "artifacts"
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--bootstrap-reports", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    out = report_dir / "cola-summary.json"
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--summary-strict", "--allow-missing-snapshot",
         "--report-dir", str(report_dir), "--json-out", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert proc.returncode == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["ok"] is True
    assert payload["allow_missing_snapshot"] is True
    assert payload["checks"]["emitted"]["ok"] is True
    assert payload["checks"]["emitted"]["detail"] == "missing (allowed)"


def test_strict_fails_on_tampered_emitted_snapshot_digest(tmp_path: Path) -> None:
    gen = [sys.executable, str(TOOLS_DIR / "gen_cola_config.py")]
    report_dir = tmp_path / "artifacts"
    subprocess.run(
        [*gen, "--emit-manifest", str(report_dir / "cola-emitted-snapshot.json")],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    subprocess.run(
        [*gen, "--bootstrap-reports", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    emitted = report_dir / "cola-emitted-snapshot.json"
    emitted.write_text(emitted.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    proc = subprocess.run(
        [*gen, "--report-summary", "--summary-strict", "--report-dir", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0
    assert "emitted  FAIL" in proc.stdout


def test_strict_full_chain_six_checks_pass(tmp_path: Path) -> None:
    gen = [sys.executable, str(TOOLS_DIR / "gen_cola_config.py")]
    report_dir = tmp_path / "artifacts"
    subprocess.run(
        [*gen, "--emit-manifest", str(report_dir / "cola-emitted-snapshot.json")],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    subprocess.run(
        [*gen, "--bootstrap-reports", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    proc = subprocess.run(
        [*gen, "--report-summary", "--summary-strict", "--report-dir", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert proc.stdout.count("PASS") == 6
    assert "FAIL" not in proc.stdout


def test_full_chain_strict_fails_on_tampered_modules_digest(tmp_path: Path) -> None:
    gen = [sys.executable, str(TOOLS_DIR / "gen_cola_config.py")]
    report_dir = tmp_path / "artifacts"
    subprocess.run(
        [*gen, "--emit-manifest", str(report_dir / "cola-manifest-snapshot.json")],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    subprocess.run(
        [*gen, "--bootstrap-reports", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    modules_file = report_dir / "cola-modules.json"
    modules_file.write_text(modules_file.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    proc = subprocess.run(
        [*gen, "--report-summary", "--summary-strict", "--report-dir", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0
    assert "modules  FAIL" in proc.stdout


def test_full_chain_emits_manifest_snapshot(tmp_path: Path) -> None:
    gen = [sys.executable, str(TOOLS_DIR / "gen_cola_config.py")]
    report_dir = tmp_path / "artifacts"
    subprocess.run(
        [*gen, "--emit-manifest", str(report_dir / "cola-emitted-snapshot.json")],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    subprocess.run(
        [*gen, "--emit-manifest", str(report_dir / "cola-manifest-snapshot.json")],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    subprocess.run(
        [*gen, "--bootstrap-reports", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    snapshot = report_dir / "cola-manifest-snapshot.json"
    assert snapshot.is_file()
    assert len(json.loads(snapshot.read_text(encoding="utf-8"))) == 48
    proc = subprocess.run(
        [*gen, "--report-summary", "--summary-strict", "--report-dir", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert proc.stdout.count("PASS") == 6


def test_docs_ci_chains_use_summary_strict() -> None:
    doc = (ROOT / "docs" / "GIT-COLA-AUTO.md").read_text(encoding="utf-8")
    lines = doc.splitlines()
    ps_chain = next(
        line for line in lines
        if line.startswith("py -3 ") and "if ($LASTEXITCODE" in line and "--report-summary" in line
    )
    assert "--require-all" in ps_chain
    bash_chain = next(
        line for line in lines
        if line.startswith("python3 /workspace/") and "--bootstrap-reports" in line
    )
    assert "--require-all" in bash_chain


def test_docs_summary_strict_flexible_alternative_documented() -> None:
    doc = (ROOT / "docs" / "GIT-COLA-AUTO.md").read_text(encoding="utf-8")
    assert "--summary-strict" in doc
    assert "--allow-missing-snapshot" in doc
    assert "--allow-missing-modules" in doc
    assert "ignores those opt-outs" in doc


def test_live_full_chain_require_all_passes(tmp_path: Path) -> None:
    gen = [sys.executable, str(TOOLS_DIR / "gen_cola_config.py")]
    report_dir = tmp_path / "artifacts"
    subprocess.run(
        [*gen, "--emit-manifest", str(report_dir / "cola-emitted-snapshot.json")],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    subprocess.run(
        [*gen, "--bootstrap-reports", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    proc = subprocess.run(
        [*gen, "--report-summary", "--require-all", "--report-dir", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert proc.returncode == 0
    assert proc.stdout.count("PASS") == 6
    assert "FAIL" not in proc.stdout


def test_live_chain_summary_strict_on_fresh_bootstrap(tmp_path: Path) -> None:
    report_dir = tmp_path / "artifacts"
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--emit-manifest", str(report_dir / "cola-emitted-snapshot.json")],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--bootstrap-reports", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--summary-strict", "--report-dir", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert proc.returncode == 0
    assert proc.stdout.count("PASS") == 6
    assert "FAIL" not in proc.stdout


def test_report_summary_modules_check_pass(tmp_path: Path) -> None:
    _prepare_reports(tmp_path)
    out = tmp_path / "cola-summary.json"
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--report-dir", str(tmp_path), "--json-out", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["ok"] is True
    assert payload["checks"]["modules"]["ok"] is True
    assert "2 modules, digest ok" == payload["checks"]["modules"]["detail"]


def test_report_summary_missing_or_tampered_modules_fails(tmp_path: Path) -> None:
    _prepare_reports(tmp_path)
    modules_file = tmp_path / "cola-modules.json"
    modules_file.unlink()
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--summary-strict", "--report-dir", str(tmp_path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0
    assert "modules" in proc.stdout and "FAIL" in proc.stdout

    _prepare_reports(tmp_path)
    modules_file = tmp_path / "cola-modules.json"
    rows = json.loads(modules_file.read_text(encoding="utf-8"))
    rows[0]["exists"] = False
    modules_file.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--summary-strict", "--report-dir", str(tmp_path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0
    assert "modules  FAIL" in proc.stdout


def test_report_summary_strict_passes_on_fresh_bootstrap(tmp_path: Path) -> None:
    _prepare_reports(tmp_path)
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--summary-strict", "--report-dir", str(tmp_path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert proc.stdout.count("PASS") == 6
    assert "FAIL" not in proc.stdout


def test_report_summary_default_tolerates_stale_modules(tmp_path: Path) -> None:
    _prepare_reports(tmp_path)
    modules_file = tmp_path / "cola-modules.json"
    modules_file.unlink()
    out = tmp_path / "cola-summary.json"
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--report-dir", str(tmp_path), "--json-out", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert proc.returncode == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["ok"] is True
    assert payload["strict_optional"] is False
    assert payload["checks"]["modules"]["ok"] is True
    assert payload["checks"]["modules"]["detail"] == "missing (allowed)"


def test_bootstrap_writes_modules_json(tmp_path: Path) -> None:
    report_dir = tmp_path / "artifacts"
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--bootstrap-reports", str(report_dir), "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    modules_file = report_dir / "cola-modules.json"
    assert modules_file.is_file()
    rows = json.loads(modules_file.read_text(encoding="utf-8"))
    assert {row["module"] for row in rows} == set(gcg.MODULE_FILES)
    assert all(row["exists"] is True for row in rows)


def test_bootstrap_checksum_covers_modules_json(tmp_path: Path) -> None:
    report_dir = tmp_path / "artifacts"
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--bootstrap-reports", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    lines = (report_dir / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    digests = {name: digest for digest, name in (line.split("  ", 1) for line in lines)}
    modules_file = report_dir / "cola-modules.json"
    assert digests["cola-modules.json"] == hashlib.sha256(modules_file.read_bytes()).hexdigest()
    assert len(digests) == 5


def test_bootstrap_reports_creates_all_artifacts(tmp_path: Path) -> None:
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--bootstrap-reports", str(tmp_path), "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    expected = {
        "cola-manifest-snapshot.json",
        "cola-verify.json",
        "cola-prompts.json",
        "cola-drift.json",
        "cola-modules.json",
        "SHA256SUMS.txt",
    }
    assert set(payload["artifacts"]) == expected
    assert {p.name for p in tmp_path.iterdir()} == expected
    verify = json.loads((tmp_path / "cola-verify.json").read_text(encoding="utf-8"))
    assert verify["ok"] is True and verify["tools"] == 48 and verify["keys"] == 165
    assert (tmp_path / "SHA256SUMS.txt").exists()


def test_report_summary_passes_after_bootstrap_on_empty_dir(tmp_path: Path) -> None:
    report_dir = tmp_path / "fresh-artifacts"
    assert not report_dir.exists()
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--bootstrap-reports", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--report-dir", str(report_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert proc.stdout.count("PASS") == 6
    assert "FAIL" not in proc.stdout
    assert "48 tools, 165 keys" in proc.stdout


def test_report_summary_json_out_artifact(tmp_path: Path) -> None:
    _prepare_reports(tmp_path)
    out = tmp_path / "cola-summary.json"
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--report-dir", str(tmp_path), "--json-out", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["ok"] is True
    assert set(payload["checks"]) == {"verify", "prompts", "drift", "manifest", "modules", "emitted"}
    assert all(check["ok"] for check in payload["checks"].values())


def test_ci_chain_produces_all_artifacts(tmp_path: Path) -> None:
    steps = [
        ["--bootstrap-reports", str(tmp_path)],
        ["--report-summary", "--report-dir", str(tmp_path), "--json-out", str(tmp_path / "cola-summary.json")],
    ]
    for step in steps:
        subprocess.run(
            [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"), *step],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
        )

    expected = [
        "cola-manifest-snapshot.json",
        "cola-verify.json",
        "cola-prompts.json",
        "cola-drift.json",
        "cola-modules.json",
        "cola-summary.json",
        "SHA256SUMS.txt",
    ]
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(expected)
    summary = json.loads((tmp_path / "cola-summary.json").read_text(encoding="utf-8"))
    assert summary["ok"] is True
    assert summary["checks"]["verify"]["detail"] == "48 tools, 165 keys"


def test_report_summary_all_ok(tmp_path: Path) -> None:
    _prepare_reports(tmp_path)
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--report-dir", str(tmp_path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    out = proc.stdout
    assert out.count("PASS") == 6
    assert "48 tools, 165 keys" in out
    assert "0 violations" in out
    assert "0 drift entries" in out


def test_report_summary_detects_failed_report(tmp_path: Path) -> None:
    _prepare_reports(tmp_path)
    (tmp_path / "cola-prompts.json").write_text(
        json.dumps({"ok": False, "tools": 48, "total_violations": 1,
                    "violations": ["Debug/Git/Broken: missing token"]}),
        encoding="utf-8",
    )
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--report-summary", "--report-dir", str(tmp_path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0
    assert "FAIL" in proc.stdout
    assert "1 violations" in proc.stdout
    assert proc.stdout.count("PASS") == 5


def test_emit_manifest_deterministic_ordering(tmp_path: Path) -> None:
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    for out in (first, second):
        subprocess.run(
            [
                sys.executable,
                str(TOOLS_DIR / "gen_cola_config.py"),
                "--emit-manifest",
                str(out),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
    assert first.read_bytes() == second.read_bytes()
    rows = json.loads(first.read_text(encoding="utf-8"))
    names = [row["name"] for row in rows]
    assert names == sorted(names)
    assert set(rows[0]) == {"name", "subcommand", "module", "shortcut", "flags"}
    assert len(rows) == 48


def test_emit_manifest_checksum_chain(tmp_path: Path) -> None:
    stale = tmp_path / "old-report.json"
    stale.write_text('{"stale": true}', encoding="utf-8")
    snapshot = tmp_path / "cola-manifest-snapshot.json"
    proc = subprocess.run(
        [
            sys.executable,
            str(TOOLS_DIR / "gen_cola_config.py"),
            "--emit-manifest",
            str(snapshot),
            "--checksum-manifest",
            "--clean-audit-dir",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    assert not stale.exists()
    assert "cleaned 1 stale audit file(s)" in proc.stdout
    lines = (tmp_path / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    expected = f"{hashlib.sha256(snapshot.read_bytes()).hexdigest()}  cola-manifest-snapshot.json"
    assert lines == [expected]
    assert len(json.loads(snapshot.read_text(encoding="utf-8"))) == 48


def test_stale_snapshot_digest_mismatch(tmp_path: Path) -> None:
    snapshot = tmp_path / "cola-manifest-snapshot.json"
    subprocess.run(
        [
            sys.executable,
            str(TOOLS_DIR / "gen_cola_config.py"),
            "--emit-manifest",
            str(snapshot),
            "--checksum-manifest",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    stored = (tmp_path / "SHA256SUMS.txt").read_text(encoding="utf-8").strip()
    rows = json.loads(snapshot.read_text(encoding="utf-8"))
    rows[0]["subcommand"] = "tampered-subcommand"
    snapshot.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    actual = hashlib.sha256(snapshot.read_bytes()).hexdigest()
    assert stored.split("  ", 1)[0] != actual
    assert stored != f"{actual}  cola-manifest-snapshot.json"


def test_emit_manifest_matches_gitconfig_actions(tmp_path: Path) -> None:
    snapshot = tmp_path / "snapshot.json"
    subprocess.run(
        [
            sys.executable,
            str(TOOLS_DIR / "gen_cola_config.py"),
            "--emit-manifest",
            str(snapshot),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    rows = json.loads(snapshot.read_text(encoding="utf-8"))
    parsed = _git_config_list(ROOT / "cola-tools.gitconfig")
    cmd_keys = [k for k in parsed if k.endswith(".cmd")]
    assert len(rows) == len(cmd_keys) == 48
    for row in rows:
        key = f"guitool.{row['name']}"
        assert f"{key}.cmd" in parsed
        assert f" {row['subcommand']}" in parsed[f"{key}.cmd"]
        assert parsed[f"{key}.shortcut"] == row["shortcut"]


def test_checksum_manifest_multiple_reports_and_clean_dir(tmp_path: Path) -> None:
    stale = tmp_path / "stale.json"
    stale.write_text('{"old": true}', encoding="utf-8")
    keep = tmp_path / "keep.txt"
    keep.write_text("do not delete", encoding="utf-8")

    verify_report = tmp_path / "cola-verify.json"
    first = subprocess.run(
        [
            sys.executable,
            str(TOOLS_DIR / "gen_cola_config.py"),
            "--verify-only",
            "--strict",
            "--json-out",
            str(verify_report),
            "--checksum-manifest",
            "--clean-audit-dir",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    assert not stale.exists()
    assert keep.exists()
    assert "cleaned 1 stale audit file(s)" in first.stdout

    prompts_report = tmp_path / "cola-prompts.json"
    subprocess.run(
        [
            sys.executable,
            str(TOOLS_DIR / "gen_cola_config.py"),
            "--check-prompts",
            "--json-out",
            str(prompts_report),
            "--checksum-manifest",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    lines = (tmp_path / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    expected = {
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}"
        for p in (verify_report, prompts_report)
    }
    assert set(lines) == expected
    assert len(lines) == 2


def test_checksum_manifest_detects_tampered_report(tmp_path: Path) -> None:
    report = tmp_path / "cola-verify.json"
    subprocess.run(
        [
            sys.executable,
            str(TOOLS_DIR / "gen_cola_config.py"),
            "--verify-only",
            "--strict",
            "--json-out",
            str(report),
            "--checksum-manifest",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    stored_line = (tmp_path / "SHA256SUMS.txt").read_text(encoding="utf-8").strip()
    stored_digest = stored_line.split("  ", 1)[0]

    report.write_text(report.read_text(encoding="utf-8").replace('"tools": 48', '"tools": 47'), encoding="utf-8")
    actual_digest = hashlib.sha256(report.read_bytes()).hexdigest()
    assert actual_digest != stored_digest
    assert stored_line != f"{actual_digest}  cola-verify.json"


def test_verify_only_external_portable_token(tmp_path: Path) -> None:
    external = tmp_path / "external.gitconfig"
    gcg.generate_config(
        external,
        gcg.default_manifest(),
        ROOT,
        portable=True,
        portable_token="{{TOKEN}}",
    )
    raw = external.read_text(encoding="utf-8")
    assert "{{TOKEN}}/tools/debugkit.py" in raw

    proc = subprocess.run(
        [
            sys.executable,
            str(TOOLS_DIR / "gen_cola_config.py"),
            "--verify-only",
            "--portable-token",
            "{{TOKEN}}",
            "--output",
            str(external),
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["status"] == "verified"
    assert payload["portable_token"] == "{{TOKEN}}"
    assert payload["tools"] == 48
    # Original on-disk config unchanged by in-memory rematerialization
    assert external.read_text(encoding="utf-8") == raw


def test_checksum_manifest_correctness(tmp_path: Path) -> None:
    artifact = tmp_path / "cola-verify.json"
    subprocess.run(
        [
            sys.executable,
            str(TOOLS_DIR / "gen_cola_config.py"),
            "--verify-only",
            "--strict",
            "--json-out",
            str(artifact),
            "--checksum-manifest",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    sums = tmp_path / "SHA256SUMS.txt"
    assert sums.exists()
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    lines = [line for line in sums.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert lines == [f"{digest}  cola-verify.json"]


def test_json_out_writes_valid_artifact(tmp_path: Path) -> None:
    artifact = tmp_path / "nested" / "audit.json"
    proc = subprocess.run(
        [
            sys.executable,
            str(TOOLS_DIR / "gen_cola_config.py"),
            "--verify-only",
            "--strict",
            "--json-out",
            str(artifact),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    assert artifact.exists()
    payload = json.loads(artifact.read_text(encoding="utf-8"))
    assert payload["status"] == "verified"
    assert payload["tools"] == 48
    assert payload["keys"] == 165
    assert payload["strict"] is True
    assert str(artifact) in proc.stdout


def test_check_prompts_json_out_artifact(tmp_path: Path) -> None:
    artifact = tmp_path / "prompts.json"
    proc = subprocess.run(
        [
            sys.executable,
            str(TOOLS_DIR / "gen_cola_config.py"),
            "--check-prompts",
            "--json-out",
            str(artifact),
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    assert artifact.exists()
    on_disk = json.loads(artifact.read_text(encoding="utf-8"))
    assert on_disk == json.loads(proc.stdout)
    assert on_disk["ok"] is True
    assert on_disk["total_violations"] == 0


def test_three_json_audit_reports_share_schema(tmp_path: Path) -> None:
    artifacts = {
        "verify": tmp_path / "verify.json",
        "prompts": tmp_path / "prompts.json",
        "drift": tmp_path / "drift.json",
    }
    invocations = [
        ("verify", ["--verify-only", "--strict"]),
        ("prompts", ["--check-prompts"]),
        ("drift", ["--diff-manifest"]),
    ]
    for name, args in invocations:
        subprocess.run(
            [
                sys.executable,
                str(TOOLS_DIR / "gen_cola_config.py"),
                *args,
                "--json-out",
                str(artifacts[name]),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )

    verify = json.loads(artifacts["verify"].read_text(encoding="utf-8"))
    prompts = json.loads(artifacts["prompts"].read_text(encoding="utf-8"))
    drift = json.loads(artifacts["drift"].read_text(encoding="utf-8"))

    for report in (verify, prompts, drift):
        assert report["ok"] is True
        assert report["tools"] == 48
    assert verify["status"] == "verified"
    assert verify["keys"] == 165
    assert isinstance(prompts["violations"], list) and prompts["violations"] == []
    assert isinstance(prompts["counts"], dict)
    assert drift["total_drift"] == 0
    assert isinstance(drift["configured"], dict) and isinstance(drift["parser"], dict)


def test_generation_rejects_conflicting_alias_early(tmp_path: Path) -> None:
    manifest = tmp_path / "conflict.json"
    manifest.write_text(json.dumps([
        {
            "name": "Debug/AST/Conflict",
            "module": "debugkit",
            "function": "ast-summary",
            "subcommand": "imports",
            "shortcut": "Ctrl+Shift+Alt+A",
        }
    ]), encoding="utf-8")
    try:
        gcg.validate_manifest(gcg.load_manifest(manifest))
        raise AssertionError("Expected alias conflict to fail validation")
    except ValueError as exc:
        assert "conflicting function/subcommand aliases" in str(exc)
        assert "ast-summary" in str(exc) and "imports" in str(exc)

    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--manifest", str(manifest), "--output", str(tmp_path / "out.gitconfig")],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0
    assert "conflicting function/subcommand aliases" in (proc.stderr + proc.stdout)
    assert not (tmp_path / "out.gitconfig").exists()


def test_generation_accepts_canonical_subcommand_key(tmp_path: Path) -> None:
    manifest = tmp_path / "canonical.json"
    manifest.write_text(json.dumps([
        {
            "name": "Debug/AST/Canonical",
            "module": "debugkit",
            "subcommand": "ast-summary",
            "shortcut": "Ctrl+Shift+Alt+C",
            "extra_args": ["."],
        }
    ]), encoding="utf-8")
    out = tmp_path / "out.gitconfig"
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--manifest", str(manifest), "--output", str(out), "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    assert json.loads(proc.stdout)["status"] == "generated"
    parsed = _git_config_list(out)
    assert parsed["guitool.Debug/AST/Canonical.cmd"] == (
        f'python "{resolved_debugkit()}" ast-summary .'
    )


def resolved_debugkit() -> str:
    return (ROOT / "tools" / "debugkit.py").resolve().as_posix()


def test_diff_manifest_alias_keys_function_and_subcommand(tmp_path: Path) -> None:
    for key in ("function", "subcommand"):
        entries = []
        for spec in gcg.default_manifest():
            row = {k: v for k, v in spec.to_dict().items() if k not in ("subcommand", "function", "function_alias")}
            row[key] = spec.subcommand
            entries.append(row)
        manifest = tmp_path / f"alias_{key}.json"
        manifest.write_text(json.dumps(entries), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
             "--manifest", str(manifest), "--diff-manifest", "--json"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
        )
        payload = json.loads(proc.stdout)
        assert payload["ok"] is True
        assert payload["total_drift"] == 0
        assert payload["alias_mismatches"] == []


def test_diff_manifest_alias_mismatch_detected(tmp_path: Path) -> None:
    manifest = tmp_path / "alias_bad.json"
    manifest.write_text(json.dumps([
        {
            "name": "Debug/AST/Conflicting Alias",
            "module": "debugkit",
            "function": "ast-summary",
            "subcommand": "imports",
            "shortcut": "Ctrl+Shift+Alt+B",
        }
    ]), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--manifest", str(manifest), "--diff-manifest", "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0
    payload = json.loads(proc.stdout)
    assert payload["ok"] is False
    assert payload["total_drift"] >= 1
    assert len(payload["alias_mismatches"]) == 1
    assert "ast-summary" in payload["alias_mismatches"][0]
    assert "imports" in payload["alias_mismatches"][0]


def test_diff_manifest_clean() -> None:
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"), "--diff-manifest", "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["total_drift"] == 0
    assert set(payload["configured"]) == {"debugkit", "cola_bridge"}
    assert len(payload["configured"]["cola_bridge"]) == 9


def test_diff_manifest_drift_detection() -> None:
    original = gcg.discover_tool_subcommands

    def mock_discover(script_path: Path) -> set[str]:
        if script_path.name == "debugkit.py":
            return {"ast-summary"}  # many configured-but-missing
        return {"e2e-run", "brand-new-bridge-cmd"}  # extra parser cmd

    gcg.discover_tool_subcommands = mock_discover
    try:
        report = gcg.diff_manifest(gcg.default_manifest(), ROOT)
    finally:
        gcg.discover_tool_subcommands = original

    assert report["ok"] is False
    assert report["total_drift"] > 0
    assert any(x.startswith("debugkit:") for x in report["configured_but_missing"])
    assert "cola_bridge:brand-new-bridge-cmd" in report["parser_but_unconfigured"]


def test_list_modules_enumerates_registry() -> None:
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"), "--list-modules"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    assert len(lines) == len(gcg.MODULE_FILES) == 2
    for module in gcg.MODULE_FILES:
        matching = [line for line in lines if line.startswith(module + "\t")]
        assert len(matching) == 1
        assert "exists=True" in matching[0]
        assert "tools/" in matching[0]


def test_list_modules_json_variant() -> None:
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"), "--list-modules", "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    rows = json.loads(proc.stdout)
    assert len(rows) == 2
    assert {row["module"] for row in rows} == set(gcg.MODULE_FILES)
    for row in rows:
        assert row["exists"] is True
        assert row["script"].endswith(gcg.MODULE_FILES[row["module"]])


def test_module_registry_rejects_unknown_module(tmp_path: Path) -> None:
    try:
        gcg.resolve_module_script("bogus_module", ROOT)
        raise AssertionError("Expected unknown module error")
    except ValueError as exc:
        assert "Unknown module" in str(exc)
        assert "cola_bridge" in str(exc) and "debugkit" in str(exc)

    manifest = tmp_path / "bad_module.json"
    manifest.write_text(json.dumps([
        {
            "name": "Debug/Bogus/Action",
            "module": "bogus_module",
            "subcommand": "run",
            "shortcut": "Ctrl+Shift+Alt+B",
        }
    ]), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--manifest", str(manifest), "--output", str(tmp_path / "out.gitconfig")],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0
    assert "Unknown module" in (proc.stderr + proc.stdout)


def test_module_registry_known_modules_resolve_to_existing_files() -> None:
    for module, rel in gcg.MODULE_FILES.items():
        path = gcg.resolve_module_script(module, ROOT)
        assert path.is_file(), f"Missing script for {module}: {path}"
        assert path.parent == (ROOT / "tools").resolve()
        assert path.as_posix().endswith(rel)


def test_check_prompts_unknown_module_requires_token(tmp_path: Path) -> None:
    manifest = tmp_path / "custom_module.json"
    manifest.write_text(json.dumps([
        {
            "name": "Debug/Custom/Needs Token",
            "module": "custom_tool",
            "function": "do-thing",
            "argprompt": "Value",
            "shortcut": "Ctrl+Shift+Alt+A",
        }
    ]), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--manifest", str(manifest), "--check-prompts", "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0
    payload = json.loads(proc.stdout)
    assert payload["ok"] is False
    assert any("argprompt without $ARGS" in item for item in payload["violations"])


def test_check_prompts_allowlist_exemption_via_monkeypatch() -> None:
    spec = gcg.ToolSpec(
        "Debug/Custom/Exempt", "custom_tool", "do-thing", argprompt="Value"
    )
    flagged = gcg.check_prompts([spec])
    assert flagged["ok"] is False

    original = gcg.PROMPT_TOKEN_EXEMPT_MODULES
    gcg.PROMPT_TOKEN_EXEMPT_MODULES = original | {"custom_tool"}
    try:
        exempt = gcg.check_prompts([spec])
    finally:
        gcg.PROMPT_TOKEN_EXEMPT_MODULES = original
    assert exempt["ok"] is True
    assert exempt["total_violations"] == 0


def test_check_prompts_cola_bridge_env_exemption(tmp_path: Path) -> None:
    manifest = tmp_path / "bridge_ok.json"
    manifest.write_text(json.dumps([
        {
            "name": "Debug/E2E/Audit Changed Branch",
            "module": "cola_bridge",
            "function": "e2e-changed",
            "argprompt": "Base ref (e.g. HEAD~1 or origin/main)",
            "shortcut": "Ctrl+Shift+Alt+X",
        }
    ]), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--manifest", str(manifest), "--check-prompts", "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["total_violations"] == 0
    assert payload["counts"]["argprompt"] == 1
    # Generation also accepts this action (no token required for bridge)
    subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--manifest", str(manifest), "--output", str(tmp_path / "bridge.gitconfig")],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )


def test_check_prompts_flags_orphan_token_on_bridge(tmp_path: Path) -> None:
    manifest = tmp_path / "bridge_orphan.json"
    manifest.write_text(json.dumps([
        {
            "name": "Debug/E2E/Orphan Bridge Token",
            "module": "cola_bridge",
            "function": "status",
            "extra_args": ['"$ARGS"', '"$REVISION"'],
            "shortcut": "Ctrl+Shift+Alt+Y",
        }
    ]), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"),
         "--manifest", str(manifest), "--check-prompts", "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0
    payload = json.loads(proc.stdout)
    assert payload["ok"] is False
    assert payload["total_violations"] == 2
    assert all("without" in item and "prompt" in item for item in payload["violations"])


def test_check_prompts_default_manifest() -> None:
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"), "--check-prompts", "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["total_violations"] == 0
    assert payload["counts"]["argprompt"] > 0
    assert payload["counts"]["revprompt"] > 0


def test_check_prompts_detects_violations(tmp_path: Path) -> None:
    bad = [
        {
            "name": "Debug/Git/Missing Token",
            "module": "debugkit",
            "function": "git-forensics",
            "argprompt": "Base ref",
        },
        {
            "name": "Debug/E2E/Orphan Token",
            "module": "debugkit",
            "function": "status",
            "extra_args": ['"$ARGS"', '"$REVISION"'],
        },
    ]
    manifest = tmp_path / "prompt_manifest.json"
    manifest.write_text(json.dumps(bad), encoding="utf-8")

    proc = subprocess.run(
        [
            sys.executable,
            str(TOOLS_DIR / "gen_cola_config.py"),
            "--manifest",
            str(manifest),
            "--check-prompts",
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert proc.returncode != 0
    payload = json.loads(proc.stdout)
    assert payload["ok"] is False
    assert payload["total_violations"] == 3
    joined = " ".join(payload["violations"])
    assert "Missing Token" in joined and "Orphan Token" in joined


def test_portable_rematerialize_with_python3_roundtrip(tmp_path: Path) -> None:
    portable_cfg = tmp_path / "remat_source.gitconfig"
    gcg.generate_config(
        portable_cfg,
        gcg.default_manifest(),
        ROOT,
        portable=True,
        python_path="python3",
    )
    text = portable_cfg.read_text(encoding="utf-8")
    assert "{{E2E_ROOT}}/tools/" in text

    remat_cfg = tmp_path / "remat_linux.gitconfig"
    remat_cfg.write_text(text.replace("{{E2E_ROOT}}", "/opt/e2e"), encoding="utf-8")

    parsed = _git_config_list(remat_cfg)
    expected = gcg.expected_entries(
        gcg.default_manifest(),
        Path("/opt/e2e"),
        python_path="python3",
    )
    assert parsed == expected
    cmds = [v for k, v in parsed.items() if k.endswith(".cmd")]
    assert len(cmds) == 48
    assert all(c.startswith('python3 "/opt/e2e/tools/') for c in cmds)


def test_install_handles_backslash_stored_paths(tmp_path: Path) -> None:
    fake_global = tmp_path / "global.gitconfig"
    target_cfg = tmp_path / "cola-tools.gitconfig"
    target_posix = target_cfg.resolve().as_posix()
    target_windows = target_posix.replace("/", "\\")

    # Simulate an older install that stored backslashes (git config needs them escaped on disk)
    fixture_value = target_windows.replace("\\", "\\\\")
    fake_global.write_text(f'[include]\n\tpath = {fixture_value}\n', encoding="utf-8")
    assert gcg.get_installed_include_paths(fake_global) == [target_windows]

    res = gcg.install_include_path(target_cfg, apply=True, global_config_file=fake_global)
    assert res["action"] == "already_installed"
    assert gcg.get_installed_include_paths(fake_global) == [target_windows]

    # Uninstall must match and remove the backslash spelling
    un = gcg.uninstall_include_path(target_cfg, apply=True, global_config_file=fake_global)
    assert un["action"] == "uninstalled"
    assert un["matched_values"] == [target_windows]
    assert gcg.get_installed_include_paths(fake_global) == []


def test_strict_mode_detects_missing_subcommands(tmp_path: Path) -> None:
    # Real repo config must pass --verify-only --strict
    ok_proc = subprocess.run(
        [
            sys.executable,
            str(TOOLS_DIR / "gen_cola_config.py"),
            "--output",
            str(ROOT / "cola-tools.gitconfig"),
            "--verify-only",
            "--strict",
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    assert json.loads(ok_proc.stdout)["strict"] is True

    bad_manifest = [
        {
            "name": "Debug/AST/Phantom Debugkit",
            "module": "debugkit",
            "function": "no-such-cmd-xyz",
            "shortcut": "Ctrl+Shift+Alt+A",
        },
        {
            "name": "Debug/E2E/Phantom Bridge",
            "module": "cola_bridge",
            "function": "bogus-bridge-cmd",
            "shortcut": "Ctrl+Shift+Alt+B",
        },
    ]
    manifest_path = tmp_path / "bad_manifest.json"
    manifest_path.write_text(json.dumps(bad_manifest), encoding="utf-8")
    bad_cfg = tmp_path / "bad_strict.gitconfig"

    # Non-strict generation succeeds, then --strict verification catches both missing subcommands
    gcg.generate_config(bad_cfg, gcg.load_manifest(manifest_path), ROOT, strict=False)
    try:
        gcg.verify_gitconfig(bad_cfg, gcg.load_manifest(manifest_path), ROOT, strict=True)
        raise AssertionError("Expected strict verification to fail on missing subcommands")
    except AssertionError as exc:
        msg = str(exc)
        assert "no-such-cmd-xyz" in msg
        assert "bogus-bridge-cmd" in msg

    fail_proc = subprocess.run(
        [
            sys.executable,
            str(TOOLS_DIR / "gen_cola_config.py"),
            "--manifest",
            str(manifest_path),
            "--output",
            str(bad_cfg),
            "--verify-only",
            "--strict",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert fail_proc.returncode != 0
    combined = fail_proc.stdout + fail_proc.stderr
    assert "no-such-cmd-xyz" in combined
    assert "bogus-bridge-cmd" in combined


def test_shortcut_count_equals_tool_count() -> None:
    specs = gcg.default_manifest()
    parsed = _git_config_list(ROOT / "cola-tools.gitconfig")
    cmd_keys = [k for k in parsed if k.endswith(".cmd")]
    shortcut_keys = [k for k in parsed if k.endswith(".shortcut")]
    assert len(specs) == len(cmd_keys) == len(shortcut_keys) == 48
    shortcuts = [parsed[k] for k in shortcut_keys]
    assert len({gcg.normalize_shortcut(s) for s in shortcuts}) == len(specs)


def test_prompt_token_validation_and_list_actions_cli(tmp_path: Path) -> None:
    # argprompt/revprompt on debugkit actions must be passed through to the CLI
    for spec in gcg.default_manifest():
        if spec.module != "debugkit":
            continue
        if spec.argprompt is not None:
            assert any("$ARGS" in a for a in spec.extra_args), f"{spec.name}: missing $ARGS token"
        if spec.revprompt is not None:
            assert any("$REVISION" in a for a in spec.extra_args), f"{spec.name}: missing $REVISION token"

    try:
        gcg.validate_manifest([
            gcg.ToolSpec(
                "Debug/Git/Broken Prompt",
                "debugkit",
                "git-forensics",
                argprompt="Base ref",
            )
        ])
        raise AssertionError("Expected prompt-token validation failure")
    except ValueError as exc:
        assert "$ARGS" in str(exc)

    listing = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"), "--list-actions"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    lines = [line for line in listing.stdout.splitlines() if line.strip()]
    assert len(lines) == 48
    assert all(line.count("\t") == 2 for line in lines)

    listing_json = subprocess.run(
        [
            sys.executable,
            str(TOOLS_DIR / "gen_cola_config.py"),
            "--list-actions",
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    payload = json.loads(listing_json.stdout)
    assert len(payload) == 48
    assert all({"name", "target", "shortcut"} <= set(row) for row in payload)


def _run_standalone() -> int:
    tests = [
        obj
        for name, obj in globals().items()
        if name.startswith("test_") and callable(obj)
    ]
    for fn in tests:
        sig = inspect.signature(fn)
        if "tmp_path" in sig.parameters:
            with tempfile.TemporaryDirectory() as td:
                fn(Path(td))
        else:
            fn()
        print(f"PASS {fn.__name__}")
    print(f"ALL {len(tests)} TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(_run_standalone())



