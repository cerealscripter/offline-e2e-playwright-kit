"""Copy-paste snippet library: gitconfig quoting rules (learned the hard way)."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest


def write_tool(tmp_path: Path, name: str, cmd: str) -> Path:
    """Always double-quote cmd and escape inner quotes/backslashes."""
    q = cmd.replace("\\", "\\\\").replace('"', '\\"')
    cfg = tmp_path / "tools.gitconfig"
    cfg.write_text(f'[guitool "{name}"]\n    cmd = "{q}"\n', encoding="utf-8")
    return cfg


def read_cmd(cfg: Path, name: str) -> str:
    out = subprocess.run(
        ["git", "config", "--file", str(cfg), "--get", f"guitool.{name}.cmd"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    return out


def test_hash_not_truncated(tmp_path):
    cfg = write_tool(tmp_path, "Commit", 'python tools.py commit -m "#$ARGS"')
    assert read_cmd(cfg, "Commit") == 'python tools.py commit -m "#$ARGS"'


def test_inner_quotes_survive(tmp_path):
    cfg = write_tool(tmp_path, "Log", 'python tools.py log --format="%h %s"')
    assert read_cmd(cfg, "Log") == 'python tools.py log --format="%h %s"'


def test_backslash_survives(tmp_path):
    cfg = write_tool(tmp_path, "Path", 'python tools.py echo C:\\tmp\\x')
    assert read_cmd(cfg, "Path") == 'python tools.py echo C:\\tmp\\x'


def test_python_only_no_shell(tmp_path):
    cfg = write_tool(tmp_path, "Loc", "python cola_tools.py loc")
    assert read_cmd(cfg, "Loc").startswith("python ")
