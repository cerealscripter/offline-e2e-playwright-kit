"""Tests for tools/gen_cola_config.py and generated cola-tools.gitconfig.

Works both under pytest (``tmp_path`` fixture) and standalone via
``python tests/test_gen_cola_config.py``.
"""
from __future__ import annotations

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
        check=True,
    )
    assert json.loads(ver_proc.stdout)["status"] == "verified"

    dump_proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "gen_cola_config.py"), "--dump-manifest"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    dumped = json.loads(dump_proc.stdout)
    assert isinstance(dumped, list) and len(dumped) >= 40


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
