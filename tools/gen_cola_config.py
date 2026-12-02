#!/usr/bin/env python3
"""Generate and verify Git Cola ``cola-tools.gitconfig`` from a tool manifest.

Pure Python stdlib. Writes ``[guitool "Debug/..."]`` sections calling either
``tools/debugkit.py`` or ``tools/cola_bridge.py`` with no shell wrappers.
Every ``cmd`` value is emitted as a double-quoted git-config string with
backslashes and inner quotes escaped so ``#`` and quotes survive intact.
After writing, runs ``git config --file <out> --list`` and verifies exact
round-trip equality for every generated key and value.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = REPO_ROOT / "cola-tools.gitconfig"
DEFAULT_PORTABLE_TOKEN = "{{E2E_ROOT}}"
DEFAULT_PYTHON_PATH = "python"

MODULE_FILES = {
    "debugkit": "tools/debugkit.py",
    "cola_bridge": "tools/cola_bridge.py",
}

# Modules in this set read Git Cola's ARGS/REVISION from os.environ directly,
# so their manifest actions do not need "$ARGS"/"$REVISION" CLI tokens.
PROMPT_TOKEN_EXEMPT_MODULES: frozenset[str] = frozenset({"cola_bridge"})

FORBIDDEN_SHELL_PATTERNS = (
    re.compile(r"\bsh\s+-c\b", re.IGNORECASE),
    re.compile(r"\bbash\b", re.IGNORECASE),
    re.compile(r"\bawk\b", re.IGNORECASE),
    re.compile(r"\bsed\b", re.IGNORECASE),
    re.compile(r"\bgrep\b", re.IGNORECASE),
    re.compile(r"\bcmd\s+/c\b", re.IGNORECASE),
    re.compile(r"\bpowershell\b", re.IGNORECASE),
    re.compile(r"\bpwsh\b", re.IGNORECASE),
)

# Built-in Git Cola shortcuts that custom guitools must never override.
FORBIDDEN_SHORTCUTS = frozenset({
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
    "ctrl+q",
    "ctrl+w",
    "ctrl+c",
    "ctrl+v",
    "ctrl+x",
    "ctrl+z",
    "ctrl+a",
    "ctrl+f",
})

REQUIRED_MENU_TREES = (
    "Debug/AST/",
    "Debug/Git/",
    "Debug/E2E/",
    "Debug/Trace/",
    "Debug/Impact/",
)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    module: str
    subcommand: str
    needsfile: bool = False
    background: bool = False
    confirm: bool = False
    argprompt: str | None = None
    revprompt: str | None = None
    shortcut: str | None = None
    title: str | None = None
    noconsole: bool = False
    norescan: bool = False
    revunmerged: bool = False
    prompt: str | None = None
    extra_args: tuple[str, ...] = field(default_factory=tuple)
    function_alias: str | None = None

    @classmethod
    def from_dict(cls, raw: dict) -> "ToolSpec":
        subcommand = raw.get("subcommand") if raw.get("subcommand") is not None else raw.get("function")
        function_alias = None
        if raw.get("subcommand") is not None and raw.get("function") is not None:
            if str(raw["function"]) != str(subcommand):
                function_alias = str(raw["function"])
        if not raw.get("name"):
            raise ValueError(f"Tool entry missing 'name': {raw!r}")
        if not raw.get("module"):
            raise ValueError(f"Tool entry {raw['name']!r} missing 'module'")
        if not subcommand:
            raise ValueError(f"Tool entry {raw['name']!r} missing 'subcommand'/'function'")
        extra = raw.get("extra_args") or ()
        if isinstance(extra, str):
            extra = (extra,)
        return cls(
            name=str(raw["name"]),
            module=str(raw["module"]),
            subcommand=str(subcommand),
            needsfile=bool(raw.get("needsfile", False)),
            background=bool(raw.get("background", False)),
            confirm=bool(raw.get("confirm", False)),
            argprompt=str(raw["argprompt"]) if raw.get("argprompt") is not None else None,
            revprompt=str(raw["revprompt"]) if raw.get("revprompt") is not None else None,
            shortcut=str(raw["shortcut"]) if raw.get("shortcut") is not None else None,
            title=str(raw["title"]) if raw.get("title") is not None else None,
            noconsole=bool(raw.get("noconsole", False)),
            norescan=bool(raw.get("norescan", False)),
            revunmerged=bool(raw.get("revunmerged", False)),
            prompt=str(raw["prompt"]) if raw.get("prompt") is not None else None,
            extra_args=tuple(str(x) for x in extra),
            function_alias=function_alias,
        )

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "module": self.module,
            "function": self.subcommand,
            "subcommand": self.subcommand,
            "needsfile": self.needsfile,
            "background": self.background,
            "confirm": self.confirm,
            "argprompt": self.argprompt,
            "revprompt": self.revprompt,
            "shortcut": self.shortcut,
            "title": self.title,
            "noconsole": self.noconsole,
            "norescan": self.norescan,
            "revunmerged": self.revunmerged,
            "prompt": self.prompt,
            "extra_args": list(self.extra_args),
            "function_alias": self.function_alias,
        }


DEFAULT_MANIFEST_RAW: list[dict] = [
    # --- Debug/AST/ (10 actions) ---
    {
        "name": "Debug/AST/Repo AST Summary",
        "module": "debugkit",
        "function": "ast-summary",
        "extra_args": [".", "--write-ops"],
        "background": True,
        "shortcut": "Ctrl+Shift+Alt+A",
        "title": "Summarize repository AST counts and risky constructs",
    },
    {
        "name": "Debug/AST/Repo AST JSON",
        "module": "debugkit",
        "function": "ast-summary",
        "extra_args": [".", "--format", "json", "--write-ops"],
        "shortcut": "Ctrl+Shift+Alt+B",
        "title": "Emit repository AST summary as JSON",
    },
    {
        "name": "Debug/AST/Selected File AST",
        "module": "debugkit",
        "function": "ast-summary",
        "extra_args": ['"$FILENAME"'],
        "needsfile": True,
        "shortcut": "Ctrl+Shift+Alt+C",
        "title": "Summarize AST of selected file",
    },
    {
        "name": "Debug/AST/Tools AST Summary",
        "module": "debugkit",
        "function": "ast-summary",
        "extra_args": ["tools"],
        "shortcut": "Ctrl+Shift+Alt+D",
        "title": "Summarize AST of tools directory",
    },
    {
        "name": "Debug/AST/Repo Complexity Top 25",
        "module": "debugkit",
        "function": "complexity",
        "extra_args": [".", "--threshold", "10", "--top", "25", "--write-ops"],
        "shortcut": "Ctrl+Shift+Alt+E",
        "title": "Rank top 25 complex functions in repo",
    },
    {
        "name": "Debug/AST/Selected File Complexity",
        "module": "debugkit",
        "function": "complexity",
        "extra_args": ['"$FILENAME"', "--threshold", "5", "--top", "50"],
        "needsfile": True,
        "shortcut": "Ctrl+Shift+Alt+F",
        "title": "Rank AST complexity in selected file",
    },
    {
        "name": "Debug/AST/Import Graph Repo",
        "module": "debugkit",
        "function": "imports",
        "extra_args": [".", "--write-ops"],
        "shortcut": "Ctrl+Shift+Alt+G",
        "title": "Build local import graph and detect cycles",
    },
    {
        "name": "Debug/AST/Import Graph Selected File",
        "module": "debugkit",
        "function": "imports",
        "extra_args": ['"$FILENAME"'],
        "needsfile": True,
        "shortcut": "Ctrl+Shift+Alt+H",
        "title": "Inspect imports of selected Python file",
    },
    {
        "name": "Debug/AST/Dead Code Scan",
        "module": "debugkit",
        "function": "deadcode",
        "extra_args": [".", "--write-ops"],
        "background": True,
        "shortcut": "Ctrl+Shift+Alt+I",
        "title": "Find defined-but-unreferenced symbols in repo",
    },
    {
        "name": "Debug/AST/Dead Code Include Tests",
        "module": "debugkit",
        "function": "deadcode",
        "extra_args": [".", "--include-tests", "--write-ops"],
        "background": True,
        "shortcut": "Ctrl+Shift+Alt+J",
        "title": "Dead code scan including test files",
    },
    # --- Debug/Git/ (10 actions) ---
    {
        "name": "Debug/Git/Show Cola Env",
        "module": "cola_bridge",
        "function": "status",
        "shortcut": "Ctrl+Shift+Alt+K",
        "title": "Show Git Cola injected environment variables",
    },
    {
        "name": "Debug/Git/Forensics Full Repo",
        "module": "debugkit",
        "function": "git-forensics",
        "extra_args": ["--max-commits", "500", "--top", "15", "--write-ops"],
        "shortcut": "Ctrl+Shift+Alt+L",
        "title": "Analyze git churn, bus factor, and large blobs",
    },
    {
        "name": "Debug/Git/Forensics JSON",
        "module": "debugkit",
        "function": "git-forensics",
        "extra_args": ["--format", "json", "--write-ops"],
        "shortcut": "Ctrl+Shift+Alt+M",
        "title": "Emit git forensics report as JSON",
    },
    {
        "name": "Debug/Git/Forensics Since Ref",
        "module": "debugkit",
        "function": "git-forensics",
        "extra_args": ['"$ARGS"', "--top", "20"],
        "argprompt": "Base ref (e.g. HEAD~10 or origin/main)",
        "shortcut": "Ctrl+Shift+Alt+N",
        "title": "Analyze git forensics since base ref",
    },
    {
        "name": "Debug/Git/Forensics Selected Revision",
        "module": "debugkit",
        "function": "git-forensics",
        "extra_args": ['"$REVISION"', "--top", "20"],
        "revprompt": "Select revision for git forensics",
        "shortcut": "Ctrl+Shift+Alt+O",
        "title": "Analyze git forensics from selected revision",
    },
    {
        "name": "Debug/Git/Forensics Recent 50",
        "module": "debugkit",
        "function": "git-forensics",
        "extra_args": ["--max-commits", "50", "--top", "10"],
        "shortcut": "Ctrl+Shift+Alt+P",
        "title": "Quick git forensics over last 50 commits",
    },
    {
        "name": "Debug/Git/Bisect Plan Last 10",
        "module": "debugkit",
        "function": "bisect-plan",
        "extra_args": ["HEAD~10", "HEAD"],
        "shortcut": "Ctrl+Shift+Alt+Q",
        "title": "Print safe git bisect runbook for HEAD~10..HEAD",
    },
    {
        "name": "Debug/Git/Bisect Plan Custom Range",
        "module": "debugkit",
        "function": "bisect-plan",
        "extra_args": ['"$ARGS"', "HEAD"],
        "argprompt": "Known-good revision (e.g. HEAD~20)",
        "shortcut": "Ctrl+Shift+Alt+R",
        "title": "Print git bisect runbook from good ref to HEAD",
    },
    {
        "name": "Debug/Git/Bisect Plan Smoke",
        "module": "debugkit",
        "function": "bisect-plan",
        "extra_args": ["HEAD~10", "HEAD", "--test-expr", "smoke"],
        "shortcut": "Ctrl+Shift+Alt+S",
        "title": "Print git bisect runbook targeting smoke tests",
    },
    {
        "name": "Debug/Git/Worktree Diff Impact",
        "module": "debugkit",
        "function": "diff-impact",
        "extra_args": ["HEAD", "--include-worktree", "--write-ops"],
        "shortcut": "Ctrl+Shift+Alt+T",
        "title": "Map uncommitted changes to impacted tests",
    },
    # --- Debug/E2E/ (10 actions) ---
    {
        "name": "Debug/E2E/Run Full Suite",
        "module": "cola_bridge",
        "function": "e2e-run",
        "background": True,
        "shortcut": "Ctrl+Shift+Alt+U",
        "title": "Run full offline Playwright E2E suite",
    },
    {
        "name": "Debug/E2E/Run Smoke Suite",
        "module": "cola_bridge",
        "function": "e2e-smoke",
        "background": True,
        "shortcut": "Ctrl+Shift+Alt+V",
        "title": "Run fast offline E2E smoke suite",
    },
    {
        "name": "Debug/E2E/Test Selected File",
        "module": "cola_bridge",
        "function": "e2e-file",
        "needsfile": True,
        "shortcut": "Ctrl+Shift+Alt+W",
        "title": "Run pytest tests matching selected file",
    },
    {
        "name": "Debug/E2E/Audit Changed Branch",
        "module": "cola_bridge",
        "function": "e2e-changed",
        "argprompt": "Base ref (e.g. HEAD~1 or origin/main)",
        "shortcut": "Ctrl+Shift+Alt+X",
        "title": "Audit changed code via tools/e2e_audit.py",
    },
    {
        "name": "Debug/E2E/Probe Chrome CDP",
        "module": "cola_bridge",
        "function": "cdp-probe",
        "shortcut": "Ctrl+Shift+Alt+Y",
        "title": "Probe offline Chrome CDP endpoint",
    },
    {
        "name": "Debug/E2E/Playwright via CDP",
        "module": "cola_bridge",
        "function": "cdp-playwright",
        "background": True,
        "shortcut": "Ctrl+Shift+Alt+Z",
        "title": "Run Playwright smoke suite over Chrome CDP",
    },
    {
        "name": "Debug/E2E/Open HTML Report",
        "module": "cola_bridge",
        "function": "open-report",
        "shortcut": "Ctrl+Shift+Alt+0",
        "title": "Open local E2E HTML report in Chrome",
    },
    {
        "name": "Debug/E2E/Triage JUnit Failures",
        "module": "debugkit",
        "function": "error-triage",
        "extra_args": ["artifacts/junit.xml", "--top", "15", "--write-ops"],
        "shortcut": "Ctrl+Shift+Alt+1",
        "title": "Group artifacts/junit.xml failures by root cause",
    },
    {
        "name": "Debug/E2E/Triage JUnit JSON",
        "module": "debugkit",
        "function": "error-triage",
        "extra_args": ["artifacts/junit.xml", "--format", "json"],
        "shortcut": "Ctrl+Shift+Alt+2",
        "title": "Emit JUnit failure triage as JSON",
    },
    {
        "name": "Debug/E2E/Debugkit Self-Test",
        "module": "debugkit",
        "function": "selftest",
        "extra_args": ["--format", "json"],
        "shortcut": "Ctrl+Shift+Alt+3",
        "title": "Run debugkit offline self-test suite",
    },
    {
        "name": "Debug/E2E/Offline Readiness Audit",
        "module": "debugkit",
        "function": "offline-audit",
        "extra_args": [".", "--write-ops"],
        "shortcut": "Ctrl+Shift+Alt+F11",
        "title": "Scan code and configs for non-loopback URLs and external imports",
    },
    # --- Debug/Trace/ (8 actions) ---
    {
        "name": "Debug/Trace/Capture Git Trace",
        "module": "cola_bridge",
        "function": "trace",
        "shortcut": "Ctrl+Shift+Alt+4",
        "title": "Capture GIT_TRACE snapshot into artifacts",
    },
    {
        "name": "Debug/Trace/Parse Selected Trace File",
        "module": "debugkit",
        "function": "trace-parse",
        "extra_args": ['"$FILENAME"'],
        "needsfile": True,
        "shortcut": "Ctrl+Shift+Alt+5",
        "title": "Auto-detect and parse selected trace artifact",
    },
    {
        "name": "Debug/Trace/Parse JUnit XML",
        "module": "debugkit",
        "function": "trace-parse",
        "extra_args": ["artifacts/junit.xml", "--kind", "junit", "--write-ops"],
        "shortcut": "Ctrl+Shift+Alt+6",
        "title": "Parse artifacts/junit.xml via trace-parse",
    },
    {
        "name": "Debug/Trace/Parse Playwright Zip",
        "module": "debugkit",
        "function": "trace-parse",
        "extra_args": ['"$FILENAME"', "--kind", "playwright-zip"],
        "needsfile": True,
        "shortcut": "Ctrl+Shift+Alt+7",
        "title": "Inspect selected Playwright trace ZIP archive",
    },
    {
        "name": "Debug/Trace/Parse Git Trace File",
        "module": "debugkit",
        "function": "trace-parse",
        "extra_args": ['"$FILENAME"', "--kind", "git-trace"],
        "needsfile": True,
        "shortcut": "Ctrl+Shift+Alt+8",
        "title": "Parse selected GIT_TRACE log file",
    },
    {
        "name": "Debug/Trace/Parse Trace Prompted Path",
        "module": "debugkit",
        "function": "trace-parse",
        "extra_args": ['"$ARGS"', "--format", "json"],
        "argprompt": "Path to git-trace, junit.xml, or trace.zip",
        "shortcut": "Ctrl+Shift+Alt+9",
        "title": "Parse prompted trace file path as JSON",
    },
    {
        "name": "Debug/Trace/Triage JUnit Top 25",
        "module": "debugkit",
        "function": "error-triage",
        "extra_args": ["artifacts/junit.xml", "--top", "25"],
        "shortcut": "Ctrl+Shift+Alt+F1",
        "title": "Rank top 25 slowest tests and failure groups",
    },
    {
        "name": "Debug/Trace/Debugkit Selftest Text",
        "module": "debugkit",
        "function": "selftest",
        "shortcut": "Ctrl+Shift+Alt+F2",
        "title": "Run debugkit selftest with human-readable output",
    },
    {
        "name": "Debug/Trace/Environment Diagnostics",
        "module": "debugkit",
        "function": "env-diag",
        "extra_args": ["--write-ops"],
        "shortcut": "Ctrl+Shift+Alt+F12",
        "title": "Inspect local Python, git, cola-ops, and offline environment state",
    },
    # --- Debug/Impact/ (8 actions) ---
    {
        "name": "Debug/Impact/Diff Impact HEAD~1",
        "module": "debugkit",
        "function": "diff-impact",
        "extra_args": ["HEAD~1", "--include-worktree", "--write-ops"],
        "shortcut": "Ctrl+Shift+Alt+F3",
        "title": "Map changed Python symbols since HEAD~1 to tests",
    },
    {
        "name": "Debug/Impact/Diff Impact Custom Ref",
        "module": "debugkit",
        "function": "diff-impact",
        "extra_args": ['"$ARGS"', "--include-worktree"],
        "argprompt": "Base ref (e.g. HEAD~1 or origin/main)",
        "shortcut": "Ctrl+Shift+Alt+F4",
        "title": "Map changed symbols from base ref to tests",
    },
    {
        "name": "Debug/Impact/Diff Impact Revision",
        "module": "debugkit",
        "function": "diff-impact",
        "extra_args": ['"$REVISION"', "--write-ops"],
        "revprompt": "Revision to analyze diff impact from",
        "shortcut": "Ctrl+Shift+Alt+F5",
        "title": "Map changed symbols from selected revision to tests",
    },
    {
        "name": "Debug/Impact/Diff Impact JSON",
        "module": "debugkit",
        "function": "diff-impact",
        "extra_args": ["HEAD~1", "--include-worktree", "--format", "json"],
        "shortcut": "Ctrl+Shift+Alt+F6",
        "title": "Emit diff impact analysis as JSON",
    },
    {
        "name": "Debug/Impact/Tests Complexity Audit",
        "module": "debugkit",
        "function": "complexity",
        "extra_args": ["tests", "--threshold", "8", "--top", "25"],
        "shortcut": "Ctrl+Shift+Alt+F7",
        "title": "Audit AST complexity across tests directory",
    },
    {
        "name": "Debug/Impact/Tools Import Graph",
        "module": "debugkit",
        "function": "imports",
        "extra_args": ["tools", "--write-ops"],
        "shortcut": "Ctrl+Shift+Alt+F8",
        "title": "Inspect import dependencies of tools directory",
    },
    {
        "name": "Debug/Impact/Mega-Guide AST Summary",
        "module": "debugkit",
        "function": "ast-summary",
        "extra_args": ["mega-guide"],
        "shortcut": "Ctrl+Shift+Alt+F9",
        "title": "Summarize AST of mega-guide tools and tests",
    },
    {
        "name": "Debug/Impact/Repo Complexity High Threshold",
        "module": "debugkit",
        "function": "complexity",
        "extra_args": [".", "--threshold", "15", "--top", "0", "--write-ops"],
        "confirm": True,
        "shortcut": "Ctrl+Shift+Alt+F10",
        "title": "List all repo functions with complexity >= 15",
    },
]


def default_manifest() -> list[ToolSpec]:
    return [ToolSpec.from_dict(item) for item in DEFAULT_MANIFEST_RAW]


def load_manifest(path: Path) -> list[ToolSpec]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "tools" in data:
        data = data["tools"]
    if not isinstance(data, list):
        raise ValueError(f"Manifest {path} must be a JSON list or {{\"tools\": [...]}}")
    return [ToolSpec.from_dict(item) for item in data]


def escape_gitconfig_string(value: str) -> str:
    """Escape a value for placement inside git-config double quotes."""
    if "\n" in value or "\r" in value:
        raise ValueError(f"Newlines are not allowed in gitconfig value: {value!r}")
    return value.replace("\\", "\\\\").replace('"', '\\"')


def format_gitconfig_value(value: str, *, always_quote: bool = False) -> str:
    """Format a git-config string value safely."""
    if "\n" in value or "\r" in value:
        raise ValueError(f"Newlines are not allowed in gitconfig value: {value!r}")
    needs_quotes = (
        always_quote
        or value == ""
        or value[0].isspace()
        or value[-1].isspace()
        or any(ch in value for ch in ('#', ';', '"', '\\'))
    )
    if needs_quotes:
        return f'"{escape_gitconfig_string(value)}"'
    return value


def format_section_header(tool_name: str) -> str:
    if "\n" in tool_name or "\r" in tool_name:
        raise ValueError(f"Newlines are not allowed in tool name: {tool_name!r}")
    escaped = escape_gitconfig_string(tool_name)
    return f'[guitool "{escaped}"]'


def normalize_shortcut(shortcut: str) -> str:
    parts = [p.strip().lower() for p in shortcut.split("+") if p.strip()]
    modifiers = sorted(p for p in parts[:-1])
    key = parts[-1:] or [""]
    return "+".join([*modifiers, *key])


def _valid_modules_text() -> str:
    return ", ".join(sorted(MODULE_FILES))


def resolve_module_script(module: str, repo_root: Path) -> Path:
    if module not in MODULE_FILES:
        raise ValueError(
            f"Unknown module {module!r}; valid modules: {_valid_modules_text()}"
        )
    rel = MODULE_FILES[module].lstrip("/")
    # Preserve POSIX-style absolute roots (e.g. /opt/e2e) verbatim; Windows
    # Path.resolve() would otherwise rewrite them to C:\opt\e2e.
    repo_posix = str(repo_root).replace("\\", "/")
    if repo_posix.startswith("/"):
        return Path(repo_posix.rstrip("/") + "/" + rel)
    path = (repo_root.resolve() / MODULE_FILES[module]).resolve()
    if not path.is_file():
        raise FileNotFoundError(
            f"Module {module!r} script is missing: {path} (expected under tools/)"
        )
    return path


def resolve_module_script_str(
    module: str,
    repo_root: Path,
    *,
    portable: bool = False,
    portable_token: str = DEFAULT_PORTABLE_TOKEN,
) -> str:
    if module not in MODULE_FILES:
        raise ValueError(
            f"Unknown module {module!r}; valid modules: {_valid_modules_text()}"
        )
    if portable:
        token = portable_token.rstrip("/\\")
        rel = MODULE_FILES[module]
        rel_posix = Path(rel).as_posix().lstrip("/")
        return f"{token}/{rel_posix}"
    return resolve_module_script(module, repo_root).as_posix()


def _format_cmd_arg(arg: str) -> str:
    if not arg:
        return '""'
    if len(arg) >= 2 and arg[0] == '"' and arg[-1] == '"':
        return arg
    if "=" in arg:
        _, rhs = arg.split("=", 1)
        if len(rhs) >= 2 and rhs[0] == '"' and rhs[-1] == '"':
            return arg
    if any(ch.isspace() for ch in arg):
        escaped = arg.replace('"', '\\"')
        return f'"{escaped}"'
    return arg


def format_python_token(python_path: str) -> str:
    """Return the interpreter token used at the start of every generated cmd."""
    if not python_path.strip():
        raise ValueError("--python-path must not be empty")
    if "\n" in python_path or "\r" in python_path:
        raise ValueError("--python-path must not contain newlines")
    if any(ch.isspace() for ch in python_path):
        if python_path.startswith('"') and python_path.endswith('"'):
            return python_path
        return f'"{python_path}"'
    return python_path


def build_cmd(
    spec: ToolSpec,
    repo_root: Path,
    *,
    portable: bool = False,
    portable_token: str = DEFAULT_PORTABLE_TOKEN,
    python_path: str = DEFAULT_PYTHON_PATH,
) -> str:
    script_posix = resolve_module_script_str(
        spec.module,
        repo_root,
        portable=portable,
        portable_token=portable_token,
    )
    parts = [format_python_token(python_path), f'"{script_posix}"', spec.subcommand]
    for extra in spec.extra_args:
        parts.append(_format_cmd_arg(extra))
    cmd = " ".join(parts)
    validate_cmd(cmd, spec.name, python_path=python_path)
    return cmd


def validate_cmd(
    cmd: str,
    tool_name: str = "<unknown>",
    *,
    python_path: str = DEFAULT_PYTHON_PATH,
) -> None:
    prefix = format_python_token(python_path) + " "
    if not cmd.startswith(prefix):
        raise ValueError(f"Tool {tool_name!r} cmd must start with {prefix!r}: {cmd!r}")
    if "\n" in cmd or "\r" in cmd:
        raise ValueError(f"Tool {tool_name!r} cmd contains newline: {cmd!r}")
    for pattern in FORBIDDEN_SHELL_PATTERNS:
        if pattern.search(cmd):
            raise ValueError(
                f"Tool {tool_name!r} cmd contains forbidden shell token ({pattern.pattern}): {cmd!r}"
            )


def validate_manifest(specs: Iterable[ToolSpec]) -> list[ToolSpec]:
    items = list(specs)
    seen_names: set[str] = set()
    seen_shortcuts: dict[str, str] = {}
    for spec in items:
        if spec.function_alias:
            raise ValueError(
                f"Tool {spec.name!r} has conflicting function/subcommand aliases: "
                f"function={spec.function_alias!r}, subcommand={spec.subcommand!r}"
            )
        if spec.name in seen_names:
            raise ValueError(f"Duplicate tool name: {spec.name!r}")
        seen_names.add(spec.name)
        if spec.shortcut:
            norm = normalize_shortcut(spec.shortcut)
            if norm in FORBIDDEN_SHORTCUTS:
                raise ValueError(
                    f"Tool {spec.name!r} uses forbidden built-in shortcut: {spec.shortcut!r}"
                )
            if norm in seen_shortcuts:
                raise ValueError(
                    f"Duplicate shortcut {spec.shortcut!r} on {spec.name!r} "
                    f"(already used by {seen_shortcuts[norm]!r})"
                )
            seen_shortcuts[norm] = spec.name
        # Modules outside PROMPT_TOKEN_EXEMPT_MODULES do not read Git Cola env
        # vars themselves: prompt-driven actions must pass the injected value
        # through an explicit "$ARGS"/"$REVISION" token.
        if spec.module not in PROMPT_TOKEN_EXEMPT_MODULES:
            checks = (
                ("argprompt", "$ARGS"),
                ("revprompt", "$REVISION"),
            )
            for attr, token in checks:
                if getattr(spec, attr) is not None and not any(
                    token in arg for arg in spec.extra_args
                ):
                    raise ValueError(
                        f"Tool {spec.name!r} has {attr} but no {token!r} token in extra_args; "
                        "debugkit cannot read Git Cola env vars on its own"
                    )
    return items


def list_modules(repo_root: Path) -> list[dict[str, object]]:
    """Enumerate registered modules with resolved script paths and on-disk status."""
    rows: list[dict[str, object]] = []
    for module in sorted(MODULE_FILES):
        try:
            path = resolve_module_script(module, repo_root)
            rows.append({
                "module": module,
                "script": path.as_posix(),
                "exists": path.is_file(),
            })
        except (ValueError, FileNotFoundError) as exc:
            rows.append({"module": module, "script": "", "exists": False, "error": str(exc)})
    return rows


def bootstrap_reports(
    report_dir: Path,
    specs: Iterable[ToolSpec],
    repo_root: Path,
    *,
    config_path: Path = DEFAULT_OUTPUT,
    python_path: str = DEFAULT_PYTHON_PATH,
    rematerialize_token: str | None = None,
    portable_token: str | None = None,
) -> dict[str, object]:
    """Run all audits into a directory so --report-summary always has fresh inputs."""
    specs = list(specs)
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []

    paths = {
        "manifest": report_dir / "cola-manifest-snapshot.json",
        "verify": report_dir / "cola-verify.json",
        "prompts": report_dir / "cola-prompts.json",
        "drift": report_dir / "cola-drift.json",
    }
    write_manifest_snapshot(paths["manifest"], specs)

    try:
        actual = verify_gitconfig(
            config_path,
            specs,
            repo_root,
            python_path=python_path,
            rematerialize_token=rematerialize_token,
            strict=True,
        )
        verify_payload = {
            "status": "verified",
            "ok": True,
            "output": str(config_path),
            "tools": len(specs),
            "keys": len(actual),
            "portable": bool(rematerialize_token),
            "portable_token": portable_token,
            "python_path": python_path,
            "strict": True,
        }
    except Exception as exc:
        verify_payload = {"status": "failed", "ok": False, "error": str(exc), "tools": len(specs)}
        errors.append(f"verify: {exc}")
    write_json_artifact(paths["verify"], verify_payload)

    prompts = check_prompts(specs)
    write_json_artifact(paths["prompts"], prompts)
    if not prompts["ok"]:
        errors.append(f"prompts: {prompts['total_violations']} violations")

    drift = diff_manifest(specs, repo_root)
    write_json_artifact(paths["drift"], drift)
    if not drift["ok"]:
        errors.append(f"drift: {drift['total_drift']} entries")

    modules_path = report_dir / "cola-modules.json"
    write_json_artifact(modules_path, list_modules(repo_root))

    checksum = write_checksum_manifest(report_dir)
    return {
        "ok": not errors,
        "dir": str(report_dir),
        "artifacts": [p.name for p in [*paths.values(), modules_path, checksum]],
        "errors": errors,
    }


def summarize_reports(
    report_dir: Path,
    *,
    strict_optional: bool = False,
    allow_missing_snapshot: bool = False,
    allow_missing_modules: bool = False,
) -> dict[str, object]:
    """Combine existing JSON audit reports into one local-only summary.

    The four core checks always gate the result. The optional module-registry
    check only gates when ``strict_optional`` is enabled (``--summary-strict``).
    The emitted snapshot gates under strict mode unless explicitly allowed to
    be missing (``--allow-missing-snapshot``).
    """
    report_dir = Path(report_dir)
    files = {
        "verify": report_dir / "cola-verify.json",
        "prompts": report_dir / "cola-prompts.json",
        "drift": report_dir / "cola-drift.json",
        "manifest": report_dir / "cola-manifest-snapshot.json",
        "modules": report_dir / "cola-modules.json",
        "emitted": report_dir / "cola-emitted-snapshot.json",
    }
    result: dict[str, object] = {}
    ok = True

    def load(name: str) -> dict | list | None:
        path = files[name]
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return None

    verify = load("verify")
    if isinstance(verify, dict):
        verify_ok = bool(verify.get("ok")) and verify.get("status") == "verified"
        result["verify"] = {
            "ok": verify_ok,
            "detail": f"{verify.get('tools', '?')} tools, {verify.get('keys', '?')} keys",
        }
    else:
        verify_ok = False
        result["verify"] = {"ok": False, "detail": "missing or invalid"}
    ok = ok and verify_ok

    prompts = load("prompts")
    if isinstance(prompts, dict):
        prompts_ok = bool(prompts.get("ok"))
        violations = prompts.get("total_violations", len(prompts.get("violations", [])))
        result["prompts"] = {"ok": prompts_ok, "detail": f"{violations} violations"}
    else:
        prompts_ok = False
        result["prompts"] = {"ok": False, "detail": "missing or invalid"}
    ok = ok and prompts_ok

    drift = load("drift")
    if isinstance(drift, dict):
        drift_ok = bool(drift.get("ok"))
        result["drift"] = {"ok": drift_ok, "detail": f"{drift.get('total_drift', '?')} drift entries"}
    else:
        drift_ok = False
        result["drift"] = {"ok": False, "detail": "missing or invalid"}
    ok = ok and drift_ok

    manifest = load("manifest")
    checksum_file = report_dir / "SHA256SUMS.txt"
    stored: dict[str, str] = {}
    if checksum_file.exists():
        for line in checksum_file.read_text(encoding="utf-8").splitlines():
            if "  " in line:
                digest, name = line.split("  ", 1)
                stored[name.strip()] = digest.strip()

    def digest_matches(name: str) -> bool:
        path = files[name]
        return bool(stored.get(path.name)) and (
            stored.get(path.name) == hashlib.sha256(path.read_bytes()).hexdigest()
        )

    manifest_digest_ok = digest_matches("manifest") if isinstance(manifest, list) else False
    manifest_ok = isinstance(manifest, list) and bool(manifest) and manifest_digest_ok
    result["manifest"] = {
        "ok": manifest_ok,
        "detail": f"{len(manifest) if isinstance(manifest, list) else '?'} tools, digest {'ok' if manifest_digest_ok else 'missing/stale'}",
    }
    ok = ok and manifest_ok

    modules = load("modules")
    if modules is None:
        modules_ok = allow_missing_modules or not strict_optional
        modules_detail = "missing (allowed)" if modules_ok else "missing (strict requires modules artifact)"
    else:
        modules_digest_ok = digest_matches("modules") if isinstance(modules, list) else False
        modules_ok = isinstance(modules, list) and bool(modules) and modules_digest_ok
        modules_detail = (
            f"{len(modules)} modules, digest {'ok' if modules_digest_ok else 'missing/stale'}"
        )
    result["modules"] = {
        "ok": modules_ok,
        "detail": modules_detail,
        "strict": strict_optional,
    }

    emitted = load("emitted")
    if emitted is None:
        emitted_ok = allow_missing_snapshot or not strict_optional
        emitted_detail = (
            "missing (allowed)" if emitted_ok else "missing (strict requires emitted snapshot)"
        )
    else:
        emitted_digest_ok = digest_matches("emitted") if isinstance(emitted, list) else False
        emitted_ok = isinstance(emitted, list) and bool(emitted) and emitted_digest_ok
        emitted_detail = (
            f"{len(emitted)} tools, digest {'ok' if emitted_digest_ok else 'missing/stale'}"
        )
    result["emitted"] = {
        "ok": emitted_ok,
        "detail": emitted_detail,
        "strict": strict_optional,
    }
    if strict_optional:
        ok = ok and emitted_ok

    if strict_optional:
        ok = ok and modules_ok

    return {
        "ok": ok,
        "report_dir": str(report_dir),
        "strict_optional": strict_optional,
        "allow_missing_snapshot": allow_missing_snapshot,
        "allow_missing_modules": allow_missing_modules,
        "checks": result,
    }


def clean_audit_dir(directory: Path) -> list[str]:
    """Remove only stale *.json and SHA256SUMS.txt from an audit output dir."""
    directory = Path(directory)
    if not directory.exists():
        return []
    protected = {REPO_ROOT.resolve(), Path.home().resolve()}
    if directory.resolve() in protected:
        raise ValueError(f"Refusing to clean a protected directory: {directory}")
    removed: list[str] = []
    for pattern in ("*.json", "SHA256SUMS.txt"):
        for path in sorted(directory.glob(pattern)):
            if path.is_file():
                path.unlink()
                removed.append(path.name)
    return removed


def write_manifest_snapshot(path: Path, specs: Iterable[ToolSpec]) -> Path:
    """Write a deterministic, byte-stable JSON snapshot of resolved tools."""
    rows = [
        {
            "name": s.name,
            "subcommand": s.subcommand,
            "module": s.module,
            "shortcut": s.shortcut,
            "flags": {
                "needsfile": s.needsfile,
                "background": s.background,
                "confirm": s.confirm,
                "noconsole": s.noconsole,
                "norescan": s.norescan,
                "revunmerged": s.revunmerged,
            },
        }
        for s in sorted(specs, key=lambda item: item.name)
    ]
    return write_json_artifact(path, rows)


def write_checksum_manifest(directory: Path) -> Path:
    """Write SHA256SUMS.txt for all JSON audit reports in a directory."""
    directory = Path(directory)
    lines = []
    for report in sorted(directory.glob("*.json")):
        digest = hashlib.sha256(report.read_bytes()).hexdigest()
        lines.append(f"{digest}  {report.name}")
    out = directory / "SHA256SUMS.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return out


def write_json_artifact(path: Path, payload: object) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def diff_manifest(specs: Iterable[ToolSpec], repo_root: Path) -> dict[str, object]:
    """Compare configured subcommands against sibling tool parser registries."""
    items = list(specs)
    configured: dict[str, sorted] = {}
    discovered: dict[str, sorted] = {}
    configured_but_missing: list[str] = []
    parser_but_unconfigured: list[str] = []
    alias_mismatches: list[str] = []
    for module in sorted({s.module for s in items}):
        configured[module] = sorted({s.subcommand for s in items if s.module == module})
        script = resolve_module_script(module, repo_root)
        discovered[module] = sorted(discover_tool_subcommands(script))
        for sub in configured[module]:
            if sub not in discovered[module]:
                configured_but_missing.append(f"{module}:{sub}")
        for sub in discovered[module]:
            if sub not in configured[module]:
                parser_but_unconfigured.append(f"{module}:{sub}")
        for spec in (s for s in items if s.module == module):
            alias = spec.function_alias
            if alias and alias != spec.subcommand:
                alias_mismatches.append(
                    f"{spec.name}: function={alias!r} conflicts with subcommand={spec.subcommand!r}"
                )
    total = (
        len(configured_but_missing)
        + len(parser_but_unconfigured)
        + len(alias_mismatches)
    )
    return {
        "ok": total == 0,
        "tools": len(items),
        "configured": configured,
        "parser": discovered,
        "configured_but_missing": configured_but_missing,
        "parser_but_unconfigured": parser_but_unconfigured,
        "alias_mismatches": alias_mismatches,
        "total_drift": total,
    }


def check_prompts(specs: Iterable[ToolSpec]) -> dict[str, object]:
    """Audit prompt/token consistency across a manifest.

    - A prompt (argprompt/revprompt) should reach the CLI as "$ARGS"/"$REVISION".
      cola_bridge actions are exempt from presence checks because the bridge
      reads those variables directly from os.environ.
    - No action without a prompt should reference those tokens.
    """
    specs = list(specs)
    violations: list[str] = []
    counts = {"argprompt": 0, "revprompt": 0, "token_without_prompt": 0, "missing_token": 0}
    for spec in specs:
        all_args = " ".join(spec.extra_args)
        has_args_token = "$ARGS" in all_args
        has_revision_token = "$REVISION" in all_args

        if spec.argprompt is not None:
            counts["argprompt"] += 1
            if spec.module not in PROMPT_TOKEN_EXEMPT_MODULES and not has_args_token:
                violations.append(f"{spec.name}: argprompt without $ARGS token")
                counts["missing_token"] += 1
        elif has_args_token:
            violations.append(f"{spec.name}: $ARGS token without argprompt")
            counts["token_without_prompt"] += 1

        if spec.revprompt is not None:
            counts["revprompt"] += 1
            if spec.module not in PROMPT_TOKEN_EXEMPT_MODULES and not has_revision_token:
                violations.append(f"{spec.name}: revprompt without $REVISION token")
                counts["missing_token"] += 1
        elif has_revision_token:
            violations.append(f"{spec.name}: $REVISION token without revprompt")
            counts["token_without_prompt"] += 1

    return {
        "ok": not violations,
        "tools": len(specs),
        "violations": violations,
        "counts": counts,
        "total_violations": len(violations),
    }


def expected_entries(
    specs: Iterable[ToolSpec],
    repo_root: Path,
    *,
    portable: bool = False,
    portable_token: str = DEFAULT_PORTABLE_TOKEN,
    python_path: str = DEFAULT_PYTHON_PATH,
) -> dict[str, str]:
    expected: dict[str, str] = {}
    for spec in specs:
        prefix = f"guitool.{spec.name}"
        expected[f"{prefix}.cmd"] = build_cmd(
            spec,
            repo_root,
            portable=portable,
            portable_token=portable_token,
            python_path=python_path,
        )
        if spec.needsfile:
            expected[f"{prefix}.needsfile"] = "true"
        if spec.background:
            expected[f"{prefix}.background"] = "true"
        if spec.confirm:
            expected[f"{prefix}.confirm"] = "true"
        if spec.noconsole:
            expected[f"{prefix}.noconsole"] = "true"
        if spec.norescan:
            expected[f"{prefix}.norescan"] = "true"
        if spec.revunmerged:
            expected[f"{prefix}.revunmerged"] = "true"
        if spec.argprompt is not None:
            expected[f"{prefix}.argprompt"] = spec.argprompt
        if spec.revprompt is not None:
            expected[f"{prefix}.revprompt"] = spec.revprompt
        if spec.prompt is not None:
            expected[f"{prefix}.prompt"] = spec.prompt
        if spec.shortcut is not None:
            expected[f"{prefix}.shortcut"] = spec.shortcut
        if spec.title is not None:
            expected[f"{prefix}.title"] = spec.title
    return expected


def render_gitconfig(
    specs: Iterable[ToolSpec],
    repo_root: Path,
    *,
    portable: bool = False,
    portable_token: str = DEFAULT_PORTABLE_TOKEN,
    python_path: str = DEFAULT_PYTHON_PATH,
) -> str:
    validated = validate_manifest(specs)
    lines = [
        "# Auto-generated by tools/gen_cola_config.py — do not hand-edit.",
        (
            f"# Portable mode ({portable_token}): regenerate with "
            "python tools/gen_cola_config.py on the target machine before installing."
            if portable
            else "# Install: git config --global --add include.path \"<abs path>/cola-tools.gitconfig\""
        ),
        "# Every cmd is Python-only and double-quoted with inner quotes/backslashes escaped.",
        "",
    ]
    for spec in validated:
        cmd = build_cmd(
            spec,
            repo_root,
            portable=portable,
            portable_token=portable_token,
            python_path=python_path,
        )
        lines.append(format_section_header(spec.name))
        lines.append(f"    cmd = {format_gitconfig_value(cmd, always_quote=True)}")
        if spec.needsfile:
            lines.append("    needsfile = true")
        if spec.background:
            lines.append("    background = true")
        if spec.confirm:
            lines.append("    confirm = true")
        if spec.noconsole:
            lines.append("    noconsole = true")
        if spec.norescan:
            lines.append("    norescan = true")
        if spec.revunmerged:
            lines.append("    revunmerged = true")
        if spec.argprompt is not None:
            lines.append(f"    argprompt = {format_gitconfig_value(spec.argprompt)}")
        if spec.revprompt is not None:
            lines.append(f"    revprompt = {format_gitconfig_value(spec.revprompt)}")
        if spec.prompt is not None:
            lines.append(f"    prompt = {format_gitconfig_value(spec.prompt)}")
        if spec.shortcut is not None:
            lines.append(f"    shortcut = {format_gitconfig_value(spec.shortcut)}")
        if spec.title is not None:
            lines.append(f"    title = {format_gitconfig_value(spec.title)}")
        lines.append("")
    return "\n".join(lines)


def parse_gitconfig_list(cfg_path: Path) -> dict[str, str]:
    proc = subprocess.run(
        ["git", "config", "--file", str(cfg_path), "--list"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    parsed: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if not line:
            continue
        if "=" not in line:
            raise ValueError(f"Malformed git config --list line: {line!r}")
        key, value = line.split("=", 1)
        parsed[key] = value
    return parsed


def discover_tool_subcommands(script_path: Path) -> set[str]:
    """Inspect a target Python CLI tool and return its registered subcommands."""
    if not script_path.exists():
        raise FileNotFoundError(f"Target tool script not found for --strict check: {script_path}")

    # Fast path: import module if it exposes build_parser()
    mod_name = f"_strict_{script_path.stem}"
    spec = importlib.util.spec_from_file_location(mod_name, script_path)
    if spec is not None and spec.loader is not None:
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.modules.pop(mod_name, None)
        build_parser = getattr(mod, "build_parser", None)
        if callable(build_parser):
            parser = build_parser()
            for action in parser._actions:
                if isinstance(action, argparse._SubParsersAction):
                    return set(action.choices.keys())

    # Fallback: parse `tool.py --help` argparse `{cmd1,cmd2,...}` choices block
    proc = subprocess.run(
        [sys.executable, str(script_path), "--help"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    m = re.search(r"\{([a-zA-Z0-9_,-]+)\}", proc.stdout)
    if not m:
        raise ValueError(f"Could not discover subcommands from {script_path} --help output")
    return {item.strip() for item in m.group(1).split(",") if item.strip()}


def verify_strict_subcommands(
    parsed_cfg: dict[str, str],
    repo_root: Path,
    *,
    portable_token: str = DEFAULT_PORTABLE_TOKEN,
) -> dict[str, set[str]]:
    """Verify every guitool.*.cmd subcommand exists in the target script parser."""
    cache: dict[Path, set[str]] = {}
    errors: list[str] = []
    for key, cmd in sorted(parsed_cfg.items()):
        if not key.endswith(".cmd"):
            continue
        tokens = shlex.split(cmd, posix=True)
        if len(tokens) < 3:
            errors.append(f"{key}: invalid cmd structure {cmd!r}")
            continue
        raw_script = tokens[1]
        subcommand = tokens[2]
        token_prefix = portable_token.rstrip("/\\") + "/"
        if raw_script.startswith(token_prefix):
            rel = raw_script[len(token_prefix):]
            script_path = (repo_root.resolve() / rel).resolve()
        else:
            script_path = Path(raw_script).resolve()
        if script_path not in cache:
            cache[script_path] = discover_tool_subcommands(script_path)
        valid_cmds = cache[script_path]
        if subcommand not in valid_cmds:
            errors.append(
                f"{key}: unknown subcommand {subcommand!r} for {script_path.name} "
                f"(valid: {', '.join(sorted(valid_cmds))})"
            )
    if errors:
        raise AssertionError(
            "Strict verification failed - missing/unknown subcommands:\n  - "
            + "\n  - ".join(errors)
        )
    return {str(k): v for k, v in cache.items()}


def verify_gitconfig(
    cfg_path: Path,
    specs: Iterable[ToolSpec],
    repo_root: Path,
    *,
    portable: bool = False,
    portable_token: str = DEFAULT_PORTABLE_TOKEN,
    python_path: str = DEFAULT_PYTHON_PATH,
    rematerialize_token: str | None = None,
    strict: bool = False,
) -> dict[str, str]:
    expected = expected_entries(
        specs,
        repo_root,
        portable=portable,
        portable_token=portable_token,
        python_path=python_path,
    )
    actual = parse_gitconfig_list(cfg_path)
    if rematerialize_token:
        root_posix = str(repo_root).replace("\\", "/").rstrip("/")
        actual = {
            key: value.replace(rematerialize_token, root_posix) if key.endswith(".cmd") else value
            for key, value in actual.items()
        }
    missing = [k for k in expected if k not in actual]
    if missing:
        raise AssertionError(f"Missing keys in {cfg_path}: {missing[:10]}")
    extra = [k for k in actual if k not in expected]
    if extra:
        raise AssertionError(f"Unexpected extra keys in {cfg_path}: {extra[:10]}")
    mismatched = [
        (k, expected[k], actual[k])
        for k in expected
        if actual[k] != expected[k]
    ]
    if mismatched:
        first_k, exp_v, act_v = mismatched[0]
        raise AssertionError(
            f"Value mismatch for {first_k}: expected {exp_v!r}, got {act_v!r}"
        )
    if strict:
        verify_strict_subcommands(actual, repo_root, portable_token=portable_token)
    return actual


def generate_config(
    output_path: Path = DEFAULT_OUTPUT,
    manifest: Iterable[ToolSpec] | None = None,
    repo_root: Path = REPO_ROOT,
    *,
    portable: bool = False,
    portable_token: str = DEFAULT_PORTABLE_TOKEN,
    python_path: str = DEFAULT_PYTHON_PATH,
    strict: bool = False,
) -> tuple[Path, dict[str, str]]:
    specs = validate_manifest(default_manifest() if manifest is None else manifest)
    text = render_gitconfig(
        specs,
        repo_root,
        portable=portable,
        portable_token=portable_token,
        python_path=python_path,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(text, encoding="utf-8")
    verified = verify_gitconfig(
        output_path,
        specs,
        repo_root,
        portable=portable,
        portable_token=portable_token,
        python_path=python_path,
        strict=strict,
    )
    return output_path, verified


def _git_scope_args(global_config_file: Path | None) -> list[str]:
    if global_config_file is not None:
        return ["git", "config", "--file", str(global_config_file)]
    return ["git", "config", "--global"]


def get_installed_include_paths(global_config_file: Path | None = None) -> list[str]:
    cmd = [*_git_scope_args(global_config_file), "--get-all", "include.path"]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode == 1:
        return []
    if proc.returncode != 0:
        raise subprocess.CalledProcessError(proc.returncode, cmd, proc.stdout, proc.stderr)
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def _normalize_include_path(value: str) -> str:
    """Compare Windows/POSIX include.path spellings without editing stored values."""
    return value.strip().replace("\\", "/")


def install_include_path(
    cfg_path: Path,
    *,
    apply: bool = False,
    global_config_file: Path | None = None,
) -> dict[str, object]:
    target = cfg_path.resolve().as_posix()
    existing = get_installed_include_paths(global_config_file)
    already = target in {_normalize_include_path(p) for p in existing}
    planned = [*_git_scope_args(global_config_file), "--add", "include.path", target]
    if already:
        action = "already_installed"
    elif not apply:
        action = "dry_run_would_install"
    else:
        if global_config_file is not None:
            global_config_file.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            planned,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
        action = "installed"
    return {
        "action": action,
        "apply": apply,
        "path": target,
        "already_present": already,
        "command": " ".join(planned),
    }


def uninstall_include_path(
    cfg_path: Path,
    *,
    apply: bool = False,
    global_config_file: Path | None = None,
) -> dict[str, object]:
    target = cfg_path.resolve().as_posix()
    existing = get_installed_include_paths(global_config_file)
    matching = [p for p in existing if _normalize_include_path(p) == target]
    present = bool(matching)
    command_lists: list[list[str]] = []
    if present:
        for actual in matching:
            pattern = f"^{re.escape(actual)}$"
            command_lists.append(
                [*_git_scope_args(global_config_file), "--unset-all", "include.path", pattern]
            )
    if not present:
        action = "not_installed"
    elif not apply:
        action = "dry_run_would_uninstall"
    else:
        for cmd_list in command_lists:
            subprocess.run(
                cmd_list,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=True,
            )
        action = "uninstalled"
    return {
        "action": action,
        "apply": apply,
        "path": target,
        "was_present": present,
        "matched_values": matching,
        "command": " ; ".join(" ".join(c) for c in command_lists),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate and verify Git Cola Debug/* gitconfig")
    ap.add_argument("--manifest", type=Path, default=None, help="Optional JSON tool manifest")
    ap.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Output .gitconfig path")
    ap.add_argument("--repo-root", type=Path, default=REPO_ROOT, help="Repository root path")
    ap.add_argument("--portable", action="store_true", help="Emit portable placeholder paths instead of machine paths")
    ap.add_argument("--portable-token", default=None, help="Placeholder token for --portable; with --verify-only it rematerializes the token to the repo root")
    ap.add_argument("--python-path", default=DEFAULT_PYTHON_PATH, help="Interpreter token for every cmd (default: python; e.g. python3 or /opt/e2e-venv/bin/python)")
    ap.add_argument("--check-prompts", action="store_true", help="Audit prompt/token consistency and exit nonzero on violations")
    ap.add_argument("--diff-manifest", action="store_true", help="Compare manifest subcommands against sibling tool parsers (read-only)")
    ap.add_argument("--json-out", type=Path, default=None, help="Write audit result JSON to path (verify/check-prompts/diff-manifest)")
    ap.add_argument("--checksum-manifest", action="store_true", help="Write SHA256SUMS.txt for JSON reports in the --json-out directory")
    ap.add_argument("--clean-audit-dir", action="store_true", help="Before writing reports, delete stale *.json and SHA256SUMS.txt in --json-out dir only")
    ap.add_argument("--verify-only", action="store_true", help="Verify existing config without writing")
    ap.add_argument("--strict", action="store_true", help="Verify every cmd subcommand exists in target tool parser")
    ap.add_argument("--install", action="store_true", help="Add output file to global git include.path (dry-run unless --apply)")
    ap.add_argument("--uninstall", action="store_true", help="Remove output file from global git include.path (dry-run unless --apply)")
    ap.add_argument("--dry-run", action="store_true", help="Preview --install/--uninstall (default) or plan --verify-all artifacts without writing")
    ap.add_argument("--apply", action="store_true", help="Actually mutate git config for --install/--uninstall")
    ap.add_argument("--global-config-file", type=Path, default=None, help="Override target gitconfig file for --install/--uninstall")
    ap.add_argument("--emit-manifest", type=Path, default=None, help="Write deterministic JSON snapshot of resolved tools and exit")
    ap.add_argument("--list-modules", action="store_true", help="List registered modules with script path and exists-on-disk status")
    ap.add_argument("--report-summary", action="store_true", help="Combine existing JSON audit reports into one human-readable view")
    ap.add_argument("--summary-strict", action="store_true", help="With --report-summary, fail on stale/missing optional artifacts (cola-modules.json, cola-emitted-snapshot.json)")
    ap.add_argument("--allow-missing-snapshot", action="store_true", help="With --summary-strict, permit a missing cola-emitted-snapshot.json")
    ap.add_argument("--allow-missing-modules", action="store_true", help="With --summary-strict, permit a missing cola-modules.json")
    ap.add_argument("--require-all", action="store_true", help="Maximum rigor: gate all 6 summary checks, ignore --allow-missing-* opt-outs")
    ap.add_argument("--verify-all", action="store_true", help="One-command gate: bootstrap audits then require-all summary (writes to --report-dir)")
    ap.add_argument("--bootstrap-reports", type=Path, default=None, help="Run all audits with --json-out into a directory, then write SHA256SUMS.txt")
    ap.add_argument("--report-dir", type=Path, default=REPO_ROOT / "artifacts", help="Directory holding audit JSON reports for --report-summary")
    ap.add_argument("--dump-manifest", action="store_true", help="Print manifest JSON and exit")
    ap.add_argument("--list-actions", action="store_true", help="Print one line per action (name + module.subcommand) and exit")
    ap.add_argument("--json", action="store_true", help="Emit summary as JSON")
    args = ap.parse_args(argv)

    if args.install and args.uninstall:
        ap.error("Choose either --install or --uninstall, not both.")

    token = args.portable_token or DEFAULT_PORTABLE_TOKEN

    if args.list_modules:
        rows = list_modules(args.repo_root)
        if args.json:
            print(json.dumps(rows, indent=2))
        else:
            for row in rows:
                print(f"{row['module']}\t{row['script']}\texists={row['exists']}")
        return 0

    if args.bootstrap_reports:
        boot_specs = load_manifest(args.manifest) if args.manifest else default_manifest()
        boot = bootstrap_reports(
            args.bootstrap_reports,
            boot_specs,
            args.repo_root,
            config_path=args.output,
            python_path=args.python_path,
            rematerialize_token=(
                token if (args.portable_token and not args.portable) else None
            ),
            portable_token=args.portable_token,
        )
        if args.json:
            print(json.dumps(boot, indent=2))
        else:
            print(f"[gen-cola-config] bootstrap -> {boot['dir']}")
            for name in boot["artifacts"]:
                print("  " + str(name))
        return 0 if boot["ok"] else 1

    if args.verify_all:
        all_specs = load_manifest(args.manifest) if args.manifest else default_manifest()
        all_dir = args.report_dir
        relaxed = bool(
            not args.require_all
            and (args.summary_strict or args.allow_missing_snapshot or args.allow_missing_modules)
        )
        emit_planned = not (relaxed and args.allow_missing_snapshot)
        artifacts = [
            *(["cola-emitted-snapshot.json"] if emit_planned else []),
            "cola-manifest-snapshot.json",
            "cola-verify.json",
            "cola-prompts.json",
            "cola-drift.json",
            "cola-modules.json",
            "SHA256SUMS.txt",
        ]
        steps = [
            *(["emit-manifest -> cola-emitted-snapshot.json"] if emit_planned else []),
            "bootstrap-reports (verify+strict, prompts, drift, modules, checksum)",
            "report-summary (--require-all)" if not relaxed else "report-summary (--summary-strict + opt-outs)",
        ]
        if args.dry_run:
            plan = {
                "dry_run": True,
                "verify_all": True,
                "ok": True,
                "report_dir": str(all_dir),
                "steps": steps,
                "artifacts": artifacts,
            }
            if args.json:
                print(json.dumps(plan, indent=2))
            else:
                print(f"[gen-cola-config] verify-all dry-run ({all_dir})")
                for step in steps:
                    print("  step: " + step)
                for name in artifacts:
                    print("  artifact: " + name)
            return 0

        if emit_planned:
            write_manifest_snapshot(all_dir / "cola-emitted-snapshot.json", all_specs)
        boot = bootstrap_reports(
            all_dir,
            all_specs,
            args.repo_root,
            config_path=args.output,
            python_path=args.python_path,
            rematerialize_token=(
                token if (args.portable_token and not args.portable) else None
            ),
            portable_token=args.portable_token,
        )
        summary = summarize_reports(
            all_dir,
            strict_optional=True,
            allow_missing_snapshot=relaxed and args.allow_missing_snapshot,
            allow_missing_modules=relaxed and args.allow_missing_modules,
        )
        combined = {
            "ok": bool(boot["ok"]) and bool(summary["ok"]),
            "verify_all": True,
            "relaxed": relaxed,
            "report_dir": str(all_dir),
            "mode": "flexible" if relaxed else "require-all",
            "artifacts": artifacts,
            "checks": summary["checks"],
            "bootstrap": boot,
            "summary": summary,
        }
        combined["rc"] = 0 if combined["ok"] else 1
        if args.json_out:
            write_json_artifact(args.json_out, combined)
            if args.checksum_manifest:
                write_checksum_manifest(args.json_out.parent)
        if args.json:
            print(json.dumps(combined, indent=2))
        else:
            print(f"[gen-cola-config] verify-all: {'PASS' if combined['ok'] else 'FAIL'}")
            for name, check in summary["checks"].items():
                status = "PASS" if check["ok"] else "FAIL"
                print(f"  {name:8s} {status:4s} {check['detail']}")
        return 0 if combined["ok"] else 1

    if args.report_summary:
        strict_optional = args.summary_strict or args.require_all
        allow_snapshot = args.allow_missing_snapshot and not args.require_all
        allow_modules = args.allow_missing_modules and not args.require_all
        summary = summarize_reports(
            args.report_dir,
            strict_optional=strict_optional,
            allow_missing_snapshot=allow_snapshot,
            allow_missing_modules=allow_modules,
        )
        summary["require_all"] = args.require_all
        if args.json_out:
            write_json_artifact(args.json_out, summary)
            if args.checksum_manifest:
                write_checksum_manifest(args.json_out.parent)
        if args.json:
            print(json.dumps(summary, indent=2))
        else:
            print(f"[gen-cola-config] combined audit summary ({summary['report_dir']})")
            for name, check in summary["checks"].items():
                status = "PASS" if check["ok"] else "FAIL"
                print(f"  {name:8s} {status:4s} {check['detail']}")
        return 0 if summary["ok"] else 1

    cleaned: list[str] = []
    if (args.json_out or args.emit_manifest) and args.clean_audit_dir:
        target_dir = args.json_out.parent if args.json_out else args.emit_manifest.parent
        cleaned = clean_audit_dir(target_dir)
        print(f"[gen-cola-config] cleaned {len(cleaned)} stale audit file(s)")

    if args.manifest:
        raw_specs = load_manifest(args.manifest)
    else:
        raw_specs = default_manifest()

    if args.emit_manifest:
        out = write_manifest_snapshot(args.emit_manifest, raw_specs)
        if args.checksum_manifest:
            write_checksum_manifest(out.parent)
        print(f"[gen-cola-config] manifest snapshot -> {out}")
        return 0

    if args.check_prompts:
        report = check_prompts(raw_specs)
        if args.json_out:
            write_json_artifact(args.json_out, report)
            if args.checksum_manifest:
                write_checksum_manifest(args.json_out.parent)
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(
                f"[gen-cola-config] prompt check: {report['total_violations']} violations "
                f"({report['counts']['argprompt']} argprompt, {report['counts']['revprompt']} revprompt)"
            )
            for line in report["violations"]:
                print("  - " + line)
        return 0 if report["ok"] else 1

    if args.diff_manifest:
        drift = diff_manifest(raw_specs, args.repo_root)
        if args.json_out:
            write_json_artifact(args.json_out, drift)
            if args.checksum_manifest:
                write_checksum_manifest(args.json_out.parent)
        if args.json:
            print(json.dumps(drift, indent=2))
        else:
            print(f"[gen-cola-config] manifest drift: {drift['total_drift']} entries")
            for line in drift["configured_but_missing"]:
                print("  - configured but missing: " + line)
            for line in drift["parser_but_unconfigured"]:
                print("  - parser but unconfigured: " + line)
            for line in drift["alias_mismatches"]:
                print("  - alias mismatch: " + line)
        return 0 if drift["ok"] else 1

    specs = validate_manifest(raw_specs)

    if args.dump_manifest:
        print(json.dumps([s.to_dict() for s in specs], indent=2))
        return 0

    if args.list_actions:
        listing = [
            {"name": s.name, "target": f"{s.module}.{s.subcommand}", "shortcut": s.shortcut}
            for s in specs
        ]
        if args.json:
            print(json.dumps(listing, indent=2))
        else:
            for row in listing:
                print(f"{row['name']}\t{row['target']}\t{row['shortcut'] or '-'}")
        return 0

    apply_changes = bool(args.apply and not args.dry_run)

    if args.install:
        res = install_include_path(args.output, apply=apply_changes, global_config_file=args.global_config_file)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print(f"[gen-cola-config] {res['action']}: {res['path']}")
        return 0

    if args.uninstall:
        res = uninstall_include_path(args.output, apply=apply_changes, global_config_file=args.global_config_file)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print(f"[gen-cola-config] {res['action']}: {res['path']}")
        return 0

    if args.verify_only:
        actual = verify_gitconfig(
            args.output,
            specs,
            args.repo_root,
            portable=args.portable,
            portable_token=token,
            python_path=args.python_path,
            rematerialize_token=(
                token if (args.verify_only and args.portable_token and not args.portable) else None
            ),
            strict=args.strict,
        )
        summary = {
            "status": "verified",
            "ok": True,
            "output": str(args.output),
            "tools": len(specs),
            "keys": len(actual),
            "portable": args.portable,
            "portable_token": token if args.portable_token else None,
            "python_path": args.python_path,
            "strict": args.strict,
        }
    else:
        out, actual = generate_config(
            args.output,
            specs,
            args.repo_root,
            portable=args.portable,
            portable_token=token,
            python_path=args.python_path,
            strict=args.strict,
        )
        summary = {
            "status": "generated",
            "ok": True,
            "output": str(out),
            "tools": len(specs),
            "keys": len(actual),
            "portable": args.portable,
            "python_path": args.python_path,
            "strict": args.strict,
        }

    if args.json_out:
        write_json_artifact(args.json_out, summary)
        if args.checksum_manifest:
            write_checksum_manifest(args.json_out.parent)
        print(f"[gen-cola-config] JSON artifact -> {args.json_out}")
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"[gen-cola-config] {summary['status']}: {summary['tools']} tools, "
            f"{summary['keys']} keys -> {summary['output']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
