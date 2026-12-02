#!/usr/bin/env python3
"""Offline codebase debugging & analysis toolkit (pure Python 3.10+ stdlib).

Zero external dependencies. Zero shell utilities. Zero network calls.
Every report is local-only, deterministic (sorted), and optionally persisted
as indented JSON inside ``$(git rev-parse --git-path cola-ops)``.
"""
from __future__ import annotations

import argparse
import ast
import datetime
import io
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import traceback
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from dataclasses import dataclass
from pathlib import Path
from typing import Any

TOOL_VERSION = "1.0.0"

SKIP_DIRS: frozenset[str] = frozenset({
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "artifacts",
    "dist",
    "build",
    ".eggs",
})

STDLIB_MODULES: frozenset[str] = frozenset(
    getattr(sys, "stdlib_module_names", frozenset(sys.builtin_module_names))
)

RISKY_CALL_NAMES: frozenset[str] = frozenset({"eval", "exec"})
RISKY_MODULES: frozenset[str] = frozenset({"pickle", "_pickle", "cPickle", "subprocess"})
RISKY_ATTR_CALLS: dict[tuple[str, str], str] = {
    ("os", "system"): "shell",
    ("os", "popen"): "shell",
    ("tempfile", "mktemp"): "tempfile",
}
BLOCKING_CALL_NAMES: frozenset[str] = frozenset({
    "open", "read", "write", "readline", "readlines", "writelines",
    "sleep", "run", "wait", "communicate", "execute", "input",
})
LICENSE_RISK_TABLE: dict[str, str] = {
    "pytest": "MIT",
    "requests": "Apache-2.0",
    "urllib3": "MIT",
    "numpy": "BSD-3-Clause",
    "pandas": "BSD-3-Clause",
    "cryptography": "Apache-2.0 OR BSD-3-Clause",
    "pyyaml": "MIT",
    "beautifulsoup4": "MIT",
    "lxml": "BSD-3-Clause",
    "playwright": "Apache-2.0",
    "gpl-package": "copyleft (GPL)",
    "gpl_package": "copyleft (GPL)",
}

COMPLEXITY_BRANCH_NODES: tuple[type[ast.AST], ...] = (
    ast.If,
    ast.IfExp,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ExceptHandler,
    ast.With,
    ast.AsyncWith,
)

DEADCODE_EXEMPT_NAMES: frozenset[str] = frozenset({
    "main",
    "pytest_configure",
    "pytest_addoption",
    "pytest_report_header",
    "pytest_collection_modifyitems",
    "pytest_generate_tests",
    "setup",
    "teardown",
})


# ---------------------------------------------------------------------------
# Subprocess git & path helpers (pure stdlib, no shell)
# ---------------------------------------------------------------------------


def _git_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update({
        "LC_ALL": "C.UTF-8",
        "LANG": "C.UTF-8",
        "GIT_TERMINAL_PROMPT": "0",
    })
    return env


def run_git(
    repo: Path,
    *args: str,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_git_env(),
        check=check,
    )


def resolve_git_root(start: Path) -> Path | None:
    target = start if start.is_dir() else start.parent
    if not target.exists():
        return None
    proc = run_git(target, "rev-parse", "--show-toplevel")
    if proc.returncode != 0:
        return None
    out = proc.stdout.strip()
    return Path(out) if out else None


def git_has_head(repo: Path) -> bool:
    proc = run_git(repo, "rev-parse", "--verify", "HEAD")
    return proc.returncode == 0


def resolve_ops_dir(target: Path, override: str | None = None) -> Path:
    if override:
        return Path(override).resolve()
    base = target if target.is_dir() else target.parent
    if not base.exists():
        base = Path.cwd()
    proc = run_git(base, "rev-parse", "--git-path", "cola-ops")
    if proc.returncode == 0 and proc.stdout.strip():
        raw = Path(proc.stdout.strip())
        if raw.is_absolute():
            return raw
        return (base / raw).resolve()
    return (base / ".cola-ops").resolve()


def write_json_artifact(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def _rel_posix(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def iter_python_files(target: Path) -> tuple[Path, list[Path], list[dict[str, str]]]:
    """Return (root_dir, sorted_py_files, collection_warnings)."""
    warnings: list[dict[str, str]] = []
    if not target.exists():
        raise FileNotFoundError(f"Path does not exist: {target}")
    if target.is_file():
        root = target.parent
        if target.suffix != ".py":
            warnings.append({
                "path": str(target),
                "warning": f"Non-.py file supplied ({target.suffix or 'no extension'}); attempting Python AST parse.",
            })
        return root, [target], warnings

    files: list[Path] = []
    for root_str, dirnames, filenames in os.walk(target):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        root_p = Path(root_str)
        for fname in sorted(filenames):
            if fname.endswith(".py"):
                files.append(root_p / fname)
    files.sort(key=lambda p: _rel_posix(p, target))
    return target, files, warnings


@dataclass
class ParsedPythonFile:
    path: Path
    rel_path: str
    tree: ast.Module | None
    source: str
    error: str | None = None
    unicode_warning: str | None = None


def parse_python_file(path: Path, root: Path) -> ParsedPythonFile:
    rel = _rel_posix(path, root)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return ParsedPythonFile(path=path, rel_path=rel, tree=None, source="", error=f"OSError: {exc}")

    unicode_warning: str | None = None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        unicode_warning = f"Non-UTF-8 bytes decoded with replacement: {exc}"
        text = raw.decode("utf-8", errors="replace")

    if not text.strip():
        return ParsedPythonFile(
            path=path,
            rel_path=rel,
            tree=ast.Module(body=[], type_ignores=[]),
            source=text,
            unicode_warning=unicode_warning,
        )

    try:
        tree = ast.parse(text, filename=str(path))
    except (SyntaxError, RecursionError, ValueError) as exc:
        return ParsedPythonFile(
            path=path,
            rel_path=rel,
            tree=None,
            source=text,
            error=f"{type(exc).__name__}: {exc}",
            unicode_warning=unicode_warning,
        )

    return ParsedPythonFile(
        path=path,
        rel_path=rel,
        tree=tree,
        source=text,
        unicode_warning=unicode_warning,
    )


# ---------------------------------------------------------------------------
# 1. ast-summary
# ---------------------------------------------------------------------------


def _import_time_side_effects(tree: ast.Module) -> list[dict[str, Any]]:
    effects: list[dict[str, Any]] = []
    io_names = {"open", "system", "popen", "run", "write", "read", "remove", "unlink", "makedirs"}

    def scan(node: ast.AST) -> None:
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                func = sub.func
                if isinstance(func, ast.Name):
                    name = func.id
                elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
                    name = f"{func.value.id}.{func.attr}"
                elif isinstance(func, ast.Attribute):
                    name = func.attr
                else:
                    name = type(func).__name__
                leaf = name.split(".")[-1]
                kind = "import-time-io" if leaf in io_names else "import-time-call"
                effects.append({
                    "line": getattr(sub, "lineno", 0),
                    "kind": kind,
                    "detail": f"top-level {name}(...)",
                })
            elif isinstance(sub, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                effects.append({
                    "line": getattr(sub, "lineno", 0),
                    "kind": "import-time-comprehension",
                    "detail": f"top-level {type(sub).__name__}",
                })

    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        scan(stmt)
    return effects


def _cycle_risk_imports(tree: ast.Module) -> list[dict[str, Any]]:
    """Imports hidden from a static top-level graph (lazy or conditional)."""
    out: list[dict[str, Any]] = []

    def visit(node: ast.AST, deferred: bool, context: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                visit(child, True, f"function:{child.name}")
            elif isinstance(child, (ast.If, ast.Try, ast.While, ast.For, ast.AsyncFor, ast.With, ast.AsyncWith)):
                visit(child, True, type(child).__name__)
            elif isinstance(child, ast.Import):
                for alias in child.names:
                    if deferred:
                        out.append({
                            "line": child.lineno,
                            "module": alias.name,
                            "context": context,
                            "detail": f"deferred import {alias.name} in {context}",
                        })
            elif isinstance(child, ast.ImportFrom):
                if deferred:
                    out.append({
                        "line": child.lineno,
                        "module": child.module or "",
                        "context": context,
                        "detail": f"deferred from-import {(child.module or '.')} in {context}",
                    })
            else:
                visit(child, deferred, context)

    visit(tree, False, "module")
    return sorted(out, key=lambda x: (x["line"], x["module"], x["context"]))


def analyze_ast_summary(
    target: Path,
    mutation_hints: bool = False,
    decorator_audit: bool = False,
    comprehension_audit: bool = False,
) -> dict[str, Any]:
    root, py_files, warnings = iter_python_files(target)
    totals = Counter({
        "files": 0,
        "parsed_files": 0,
        "error_files": 0,
        "functions": 0,
        "async_functions": 0,
        "classes": 0,
        "imports": 0,
        "loops": 0,
        "excepts": 0,
        "asserts": 0,
        "bare_excepts": 0,
        "broad_excepts": 0,
        "import_time_effects": 0,
        "cycle_risk_imports": 0,
    })
    files_report: list[dict[str, Any]] = []
    flags: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    for fpath in py_files:
        totals["files"] += 1
        parsed = parse_python_file(fpath, root)
        if parsed.unicode_warning:
            warnings.append({"path": parsed.rel_path, "warning": parsed.unicode_warning})
        if parsed.error or parsed.tree is None:
            totals["error_files"] += 1
            errors.append({"file": parsed.rel_path, "error": parsed.error or "Unknown parse failure"})
            continue

        totals["parsed_files"] += 1
        counts = Counter({
            "functions": 0,
            "async_functions": 0,
            "classes": 0,
            "imports": 0,
            "loops": 0,
            "excepts": 0,
        })
        top_symbols: list[dict[str, Any]] = []

        for node in parsed.tree.body:
            if isinstance(node, ast.FunctionDef):
                top_symbols.append({"name": node.name, "kind": "function", "line": node.lineno})
            elif isinstance(node, ast.AsyncFunctionDef):
                top_symbols.append({"name": node.name, "kind": "async_function", "line": node.lineno})
            elif isinstance(node, ast.ClassDef):
                top_symbols.append({"name": node.name, "kind": "class", "line": node.lineno})
            elif isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        top_symbols.append({"name": tgt.id, "kind": "variable", "line": node.lineno})
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                top_symbols.append({"name": node.target.id, "kind": "variable", "line": node.lineno})

        module_aliases: dict[str, str] = {}
        symbol_aliases: dict[str, tuple[str, str]] = {}

        # Pass 1: collect counts, top-level symbols, imports, and alias tables.
        for node in ast.walk(parsed.tree):
            if isinstance(node, ast.FunctionDef):
                counts["functions"] += 1
            elif isinstance(node, ast.AsyncFunctionDef):
                counts["functions"] += 1
                counts["async_functions"] += 1
            elif isinstance(node, ast.ClassDef):
                counts["classes"] += 1
            elif isinstance(node, ast.Import):
                counts["imports"] += 1
                for alias in node.names:
                    top_mod = alias.name.split(".", 1)[0]
                    bound_name = (alias.asname or top_mod).split(".", 1)[0]
                    module_aliases[bound_name] = top_mod
                    if top_mod in RISKY_MODULES:
                        flags.append({
                            "file": parsed.rel_path,
                            "line": node.lineno,
                            "kind": "pickle" if "pickle" in top_mod.lower() else top_mod,
                            "detail": f"import {alias.name}" + (f" as {alias.asname}" if alias.asname else ""),
                        })
            elif isinstance(node, ast.ImportFrom):
                counts["imports"] += 1
                mod = node.module or ""
                top_mod = mod.split(".", 1)[0]
                for alias in node.names:
                    bound = alias.asname or alias.name
                    if mod:
                        symbol_aliases[bound] = (top_mod, alias.name)
                if top_mod in RISKY_MODULES:
                    flags.append({
                        "file": parsed.rel_path,
                        "line": node.lineno,
                        "kind": "pickle" if "pickle" in top_mod.lower() else top_mod,
                        "detail": f"from {mod} import {', '.join(a.name + (f' as {a.asname}' if a.asname else '') for a in node.names)}",
                    })
                if any(alias.name == "*" for alias in node.names):
                    flags.append({
                        "file": parsed.rel_path,
                        "line": node.lineno,
                        "kind": "wildcard-import",
                        "detail": f"from {mod} import *",
                    })
            elif isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
                counts["loops"] += 1
            elif isinstance(node, ast.ExceptHandler):
                counts["excepts"] += 1
                if node.type is None:
                    totals["bare_excepts"] += 1
                    flags.append({
                        "file": parsed.rel_path,
                        "line": node.lineno,
                        "kind": "bare-except",
                        "detail": "except: with no exception type",
                    })
                elif isinstance(node.type, ast.Name) and node.type.id in ("Exception", "BaseException"):
                    totals["broad_excepts"] += 1
                    flags.append({
                        "file": parsed.rel_path,
                        "line": node.lineno,
                        "kind": "broad-except",
                        "detail": f"except {node.type.id}: catches nearly everything",
                    })

        # Pass 2: flag dangerous calls (including resolved module/symbol aliases).
        for node in ast.walk(parsed.tree):
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                value = node.value
                if (
                    isinstance(value, ast.Constant) and isinstance(value.value, str)
                    and any(
                        isinstance(t, ast.Name)
                        and any(tok in t.id.upper() for tok in ("PASSWORD", "SECRET", "TOKEN", "API_KEY"))
                        for t in targets
                    )
                ):
                    flags.append({
                        "file": parsed.rel_path,
                        "line": node.lineno,
                        "kind": "hardcoded-secret",
                        "detail": "literal assigned to credential-like name",
                    })
            if isinstance(node, ast.Assert):
                totals["asserts"] += 1
                flags.append({
                    "file": parsed.rel_path,
                    "line": node.lineno,
                    "kind": "assert",
                    "detail": "assert statement",
                })
            elif isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name):
                    if func.id in RISKY_CALL_NAMES:
                        flags.append({
                            "file": parsed.rel_path,
                            "line": node.lineno,
                            "kind": func.id,
                            "detail": f"call {func.id}(...)",
                        })
                    elif func.id in symbol_aliases:
                        orig_mod, orig_sym = symbol_aliases[func.id]
                        if orig_mod in RISKY_MODULES:
                            kind = "pickle" if "pickle" in orig_mod.lower() else orig_mod
                            flags.append({
                                "file": parsed.rel_path,
                                "line": node.lineno,
                                "kind": kind,
                                "detail": f"call {func.id}(...) -> {orig_mod}.{orig_sym}",
                            })
                        elif orig_mod == "builtins" and orig_sym in RISKY_CALL_NAMES:
                            flags.append({
                                "file": parsed.rel_path,
                                "line": node.lineno,
                                "kind": orig_sym,
                                "detail": f"call {func.id}(...) -> builtins.{orig_sym}",
                            })
                        else:
                            risky_kind = RISKY_ATTR_CALLS.get((orig_mod, orig_sym))
                            if risky_kind:
                                flags.append({
                                    "file": parsed.rel_path,
                                    "line": node.lineno,
                                    "kind": risky_kind,
                                    "detail": f"call {func.id}(...) -> {orig_mod}.{orig_sym}",
                                })
                elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
                    resolved_mod = module_aliases.get(func.value.id, func.value.id)
                    if resolved_mod in RISKY_MODULES:
                        kind = "pickle" if "pickle" in resolved_mod.lower() else resolved_mod
                        alias_note = (
                            f" -> {resolved_mod}.{func.attr}"
                            if resolved_mod != func.value.id
                            else ""
                        )
                        flags.append({
                            "file": parsed.rel_path,
                            "line": node.lineno,
                            "kind": kind,
                            "detail": f"call {func.value.id}.{func.attr}(...){alias_note}",
                        })
                    risky_kind = RISKY_ATTR_CALLS.get((resolved_mod, func.attr))
                    if risky_kind:
                        flags.append({
                            "file": parsed.rel_path,
                            "line": node.lineno,
                            "kind": risky_kind,
                            "detail": f"call {func.value.id}.{func.attr}(...) -> {resolved_mod}.{func.attr}",
                        })
                    if resolved_mod in ("hashlib", "random") and func.attr in ("md5", "sha1", "random", "randint"):
                        flags.append({
                            "file": parsed.rel_path,
                            "line": node.lineno,
                            "kind": "weak-crypto",
                            "detail": f"call {func.value.id}.{func.attr}(...)",
                        })

                # shell=True is a high-signal shell-injection pattern
                if any(
                    kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                    for kw in node.keywords
                ):
                    flags.append({
                        "file": parsed.rel_path,
                        "line": node.lineno,
                        "kind": "shell=True",
                        "detail": "subprocess-style call with shell=True",
                    })

                # getattr(module, 'dangerous_name')(...) / __import__(...)
                if (
                    isinstance(func, ast.Call)
                    and isinstance(func.func, ast.Name)
                    and func.func.id == "getattr"
                    and len(func.args) >= 2
                    and isinstance(func.args[0], ast.Name)
                    and isinstance(func.args[1], ast.Constant)
                    and isinstance(func.args[1].value, str)
                ):
                    dyn_mod = module_aliases.get(func.args[0].id, func.args[0].id)
                    dyn_attr = func.args[1].value
                    if dyn_mod in RISKY_MODULES or (dyn_mod, dyn_attr) in RISKY_ATTR_CALLS or dyn_attr in RISKY_CALL_NAMES:
                        flags.append({
                            "file": parsed.rel_path,
                            "line": node.lineno,
                            "kind": "dynamic_call",
                            "detail": f"getattr({func.args[0].id}, {dyn_attr!r})(...)" ,
                        })
                if isinstance(func, ast.Name) and func.id == "__import__":
                    flags.append({
                        "file": parsed.rel_path,
                        "line": node.lineno,
                        "kind": "dynamic_import",
                        "detail": "__import__(...) dynamic module load",
                    })

        for key in ("functions", "async_functions", "classes", "imports", "loops", "excepts"):
            totals[key] += counts[key]

        for eff in _import_time_side_effects(parsed.tree):
            totals[eff["kind"]] = totals.get(eff["kind"], 0) + 1
            totals["import_time_effects"] += 1
            flags.append({
                "file": parsed.rel_path,
                "line": eff["line"],
                "kind": eff["kind"],
                "detail": eff["detail"],
            })

        if decorator_audit:
            for node in ast.walk(parsed.tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                for dec in node.decorator_list:
                    if isinstance(dec, ast.Call):
                        name = ast.unparse(dec.func) if hasattr(ast, "unparse") else type(dec.func).__name__
                        flags.append({
                            "file": parsed.rel_path,
                            "line": dec.lineno,
                            "kind": "decorator-side-effect",
                            "detail": f"decorator {name}(...) evaluated at import time on {node.name}",
                        })

        if comprehension_audit:
            for node in ast.walk(parsed.tree):
                if not isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                    continue
                safe_calls = {
                    "range", "str", "int", "float", "len", "enumerate", "zip",
                    "sorted", "list", "set", "dict", "tuple", "abs", "min", "max", "sum",
                }

                def call_name(call: ast.Call) -> str:
                    if isinstance(call.func, ast.Name):
                        return call.func.id
                    if isinstance(call.func, ast.Attribute):
                        return call.func.attr
                    return ""

                calls = [
                    n for n in ast.walk(node)
                    if isinstance(n, ast.Call) and n is not node and call_name(n) not in safe_calls
                ]
                nested = [
                    n for n in ast.walk(node)
                    if n is not node and isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp))
                ]
                if calls or nested:
                    flags.append({
                        "file": parsed.rel_path,
                        "line": node.lineno,
                        "kind": "comprehension-side-effect",
                        "detail": f"{type(node).__name__}: calls={len(calls)} nested_comprehensions={len(nested)}",
                    })

        if mutation_hints:
            for node in ast.walk(parsed.tree):
                if isinstance(node, ast.Compare):
                    ops = ", ".join(type(op).__name__ for op in node.ops)
                    flags.append({
                        "file": parsed.rel_path,
                        "line": node.lineno,
                        "kind": "mutation-candidate",
                        "detail": f"comparison [{ops}] at line {node.lineno}",
                    })
                elif isinstance(node, ast.BoolOp):
                    flags.append({
                        "file": parsed.rel_path,
                        "line": node.lineno,
                        "kind": "mutation-candidate",
                        "detail": f"boolean operator {type(node.op).__name__}",
                    })

        for async_fn in ast.walk(parsed.tree):
            if not isinstance(async_fn, ast.AsyncFunctionDef):
                continue
            for sub in ast.walk(async_fn):
                if not isinstance(sub, ast.Call):
                    continue
                fn = sub.func
                if isinstance(fn, ast.Name):
                    call_name = fn.id
                elif isinstance(fn, ast.Attribute):
                    call_name = fn.attr
                else:
                    continue
                if call_name in BLOCKING_CALL_NAMES:
                    flags.append({
                        "file": parsed.rel_path,
                        "line": sub.lineno,
                        "kind": "async-blocking-call",
                        "detail": f"blocking {call_name}(...) inside async def {async_fn.name}",
                    })

        cycle_imports = _cycle_risk_imports(parsed.tree)
        totals["cycle_risk_imports"] += len(cycle_imports)
        for ci in cycle_imports:
            flags.append({
                "file": parsed.rel_path,
                "line": ci["line"],
                "kind": "cycle-risk-import",
                "detail": ci["detail"],
            })

        top_symbols.sort(key=lambda s: (s["line"], s["name"], s["kind"]))
        files_report.append({
            "file": parsed.rel_path,
            "counts": dict(sorted(counts.items())),
            "top_level_symbols": top_symbols,
        })

    flags.sort(key=lambda fl: (fl["file"], fl["line"], fl["kind"], fl["detail"]))
    errors.sort(key=lambda e: e["file"])
    flag_counts = dict(sorted(Counter(f["kind"] for f in flags).items()))

    return {
        "command": "ast-summary",
        "target": str(target),
        "totals": dict(sorted(totals.items())),
        "flag_counts": flag_counts,
        "flags": flags,
        "files": files_report,
        "errors": errors,
        "warnings": warnings,
    }


def format_ast_summary(data: dict[str, Any]) -> str:
    t = data["totals"]
    lines = [
        f"AST Summary: {data['target']}",
        (
            f"Files: {t['files']} (parsed={t['parsed_files']}, errors={t['error_files']}) | "
            f"Functions: {t['functions']} (async={t['async_functions']}) | "
            f"Classes: {t['classes']} | Imports: {t['imports']} | "
            f"Loops: {t['loops']} | Excepts: {t['excepts']} (bare={t['bare_excepts']}, broad={t['broad_excepts']}) | "
            f"Import-time effects: {t['import_time_effects']}"
        ),
    ]
    if data["flag_counts"]:
        summary = ", ".join(f"{k}={v}" for k, v in data["flag_counts"].items())
        lines.append(f"Flagged constructs: {summary}")
    else:
        lines.append("Flagged constructs: none")

    for f in data["files"]:
        syms = ", ".join(f"{s['name']}:{s['kind']}@{s['line']}" for s in f["top_level_symbols"][:12])
        if len(f["top_level_symbols"]) > 12:
            syms += f", ... (+{len(f['top_level_symbols']) - 12} more)"
        c = f["counts"]
        lines.append(
            f"  - {f['file']}: fn={c['functions']} cls={c['classes']} imp={c['imports']} "
            f"loop={c['loops']} exc={c['excepts']}"
            + (f" | symbols: [{syms}]" if syms else "")
        )

    if data["flags"]:
        lines.append("Flags:")
        for fl in data["flags"][:50]:
            lines.append(f"  [{fl['kind']}] {fl['file']}:{fl['line']} — {fl['detail']}")
        if len(data["flags"]) > 50:
            lines.append(f"  ... (+{len(data['flags']) - 50} more flags)")

    if data["errors"]:
        lines.append("Parse errors:")
        for err in data["errors"]:
            lines.append(f"  ! {err['file']}: {err['error']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 2. complexity
# ---------------------------------------------------------------------------


def _score_function_body(fn_node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Compute cyclomatic-ish score for a function without double-counting nested scopes."""
    score = 1
    stack: list[ast.AST] = list(fn_node.body)
    match_cls = getattr(ast, "match_case", None)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            # Nested definitions are scored independently.
            continue
        if isinstance(node, COMPLEXITY_BRANCH_NODES):
            score += 1
        elif match_cls is not None and isinstance(node, match_cls):
            score += 1
        elif isinstance(node, ast.BoolOp):
            score += max(0, len(node.values) - 1)
        elif isinstance(node, ast.comprehension):
            score += 1 + len(node.ifs)
        stack.extend(ast.iter_child_nodes(node))
    return score


def _max_nesting_depth(fn_node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    best = 0
    stack: list[tuple[ast.AST, int]] = [(n, 0) for n in fn_node.body]
    nesting_nodes = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try)
    while stack:
        node, depth = stack.pop()
        if node is not fn_node and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(node, nesting_nodes):
            depth += 1
            best = max(best, depth)
        stack.extend((child, depth) for child in ast.iter_child_nodes(node))
    return best


def _collect_functions_recursive(
    node: ast.AST,
    prefix: str,
    rel_file: str,
    out: list[dict[str, Any]],
) -> None:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.ClassDef):
            next_prefix = f"{prefix}.{child.name}" if prefix else child.name
            _collect_functions_recursive(child, next_prefix, rel_file, out)
        elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            qual = f"{prefix}.{child.name}" if prefix else child.name
            end_line = getattr(child, "end_lineno", child.lineno) or child.lineno
            out.append({
                "file": rel_file,
                "qualname": qual,
                "kind": "async_function" if isinstance(child, ast.AsyncFunctionDef) else "function",
                "line": child.lineno,
                "lines": max(1, end_line - child.lineno + 1),
                "complexity": _score_function_body(child),
                "nesting": _max_nesting_depth(child),
                "bool_ops": sum(
                    1 for n in ast.walk(child)
                    if isinstance(n, (ast.BoolOp, ast.UnaryOp))
                    and (isinstance(n, ast.BoolOp) or isinstance(n.op, ast.Not))
                ),
            })
            _collect_functions_recursive(child, f"{qual}.<locals>", rel_file, out)
        else:
            _collect_functions_recursive(child, prefix, rel_file, out)


def analyze_complexity(
    target: Path,
    threshold: int = 10,
    top: int = 25,
    churn: bool = False,
    coverage_path: Path | None = None,
) -> dict[str, Any]:
    root, py_files, warnings = iter_python_files(target)
    entries: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    for fpath in py_files:
        parsed = parse_python_file(fpath, root)
        if parsed.unicode_warning:
            warnings.append({"path": parsed.rel_path, "warning": parsed.unicode_warning})
        if parsed.error or parsed.tree is None:
            errors.append({"file": parsed.rel_path, "error": parsed.error or "Unknown parse failure"})
            continue
        _collect_functions_recursive(parsed.tree, "", parsed.rel_path, entries)

    entries.sort(key=lambda r: (-r["complexity"], r["file"], r["line"], r["qualname"]))
    if coverage_path is not None and coverage_path.exists():
        try:
            cov = _parse_coverage_xml_dict(coverage_path)
            missed_by_file: dict[str, set[int]] = {}
            for f in cov.get("files", []):
                missed_by_file[f["file"]] = set(f.get("missed_lines_sample", []))
            for entry in entries:
                missed_all = next(
                    (v for k, v in missed_by_file.items() if k == entry["file"] or k.endswith("/" + entry["file"])),
                    set(),
                )
                end = entry["line"] + entry["lines"] - 1
                entry["missed_lines"] = sorted(m for m in missed_all if entry["line"] <= m <= end)
                entry["covered_lines"] = max(0, entry["lines"] - len(entry["missed_lines"]))
        except (ValueError, OSError, ET.ParseError):
            pass
    scores = [e["complexity"] for e in entries]
    above = [e for e in entries if e["complexity"] >= threshold]

    file_agg: dict[str, dict[str, Any]] = {}
    for e in entries:
        rec = file_agg.setdefault(e["file"], {
            "file": e["file"],
            "functions": 0,
            "total_complexity": 0,
            "max_complexity": 0,
            "max_nesting": 0,
            "above_threshold": 0,
        })
        rec["functions"] += 1
        rec["total_complexity"] += e["complexity"]
        rec["max_complexity"] = max(rec["max_complexity"], e["complexity"])
        rec["max_nesting"] = max(rec["max_nesting"], e["nesting"])
        if e["complexity"] >= threshold:
            rec["above_threshold"] += 1
    file_rows = sorted(
        file_agg.values(),
        key=lambda r: (-r["total_complexity"], -r["above_threshold"], r["file"]),
    )
    churn_hotspots: list[dict[str, Any]] = []
    if churn:
        git_root = resolve_git_root(target)
        for row in file_rows:
            commits = 0
            if git_root is not None and git_has_head(git_root):
                cp = run_git(git_root, "rev-list", "--count", "HEAD", "--", row["file"])
                if cp.returncode == 0 and cp.stdout.strip().isdigit():
                    commits = int(cp.stdout.strip())
            row["churn_commits"] = commits
            row["churn_weighted_score"] = row["total_complexity"] * (1 + commits)
        churn_hotspots = sorted(
            file_rows,
            key=lambda r: (-r["churn_weighted_score"], -r["total_complexity"], r["file"]),
        )

    return {
        "command": "complexity",
        "target": str(target),
        "threshold": threshold,
        "summary": {
            "total_functions": len(entries),
            "max_complexity": max(scores) if scores else 0,
            "avg_complexity": round(sum(scores) / len(scores), 2) if scores else 0.0,
            "above_threshold": len(above),
            "max_nesting": max((e["nesting"] for e in entries), default=0),
            "file_count": len(file_rows),
        },
        "ranked": entries[:top] if top > 0 else entries,
        "file_hotspots": file_rows[: max(1, min(top, 15))] if top > 0 else file_rows,
        "churn_hotspots": churn_hotspots[: max(1, min(top, 15))] if churn else [],
        "all_count": len(entries),
        "errors": errors,
        "warnings": warnings,
    }


def format_complexity(data: dict[str, Any]) -> str:
    s = data["summary"]
    lines = [
        f"Complexity Report: {data['target']}",
        (
            f"Functions: {s['total_functions']} | Max: {s['max_complexity']} | "
            f"Avg: {s['avg_complexity']} | >= {data['threshold']}: {s['above_threshold']} | "
            f"Max nesting: {s['max_nesting']} | Files: {s['file_count']}"
        ),
    ]
    if data["ranked"]:
        lines.append("Function hotspots:")
    if not data["ranked"]:
        lines.append("  (no functions found)")
    for idx, row in enumerate(data["ranked"], 1):
        flag = " [HIGH]" if row["complexity"] >= data["threshold"] else ""
        lines.append(
            f"  {idx:>2}. score={row['complexity']:>2} nest={row['nesting']} boolops={row.get('bool_ops', 0)} | {row['file']}:{row['line']} "
            f"{row['qualname']} ({row['lines']}L){flag}"
        )
    if any("missed_lines" in e for e in data["ranked"]):
        lines.append("Function coverage annotation:")
        for row in data["ranked"][:10]:
            lines.append(
                f"  - {row['file']}::{row['qualname']} "
                f"covered={row.get('covered_lines', 0)} missed={row.get('missed_lines', [])}"
            )
    if data["file_hotspots"]:
        lines.append("File hotspots (aggregate complexity):")
        for fh in data["file_hotspots"][:10]:
            lines.append(
                f"  - {fh['file']}: total={fh['total_complexity']} "
                f"fns={fh['functions']} max={fh['max_complexity']} "
                f"nest={fh['max_nesting']} high={fh['above_threshold']}"
            )
    if data.get("churn_hotspots"):
        lines.append("Churn-weighted hotspots (complexity x commits):")
        for fh in data["churn_hotspots"][:10]:
            lines.append(
                f"  - {fh['file']}: weighted={fh['churn_weighted_score']} "
                f"complexity={fh['total_complexity']} commits={fh['churn_commits']}"
            )
    if data["errors"]:
        lines.append("Parse errors:")
        for err in data["errors"]:
            lines.append(f"  ! {err['file']}: {err['error']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 3. imports
# ---------------------------------------------------------------------------


def _module_name_for_path(rel_posix: str) -> str:
    p = Path(rel_posix)
    parts = list(p.parts)
    if parts[-1] == "__init__.py":
        parts = parts[:-1]
    else:
        parts[-1] = p.stem
    return ".".join(parts) if parts else "__init__"


def _resolve_relative_import(current_mod: str, is_pkg_init: bool, level: int, module: str | None) -> str:
    if level <= 0:
        return module or ""
    parts = current_mod.split(".") if current_mod else []
    if not is_pkg_init and parts:
        parts = parts[:-1]
    up = level - 1
    if up > 0:
        parts = parts[:-up] if up <= len(parts) else []
    if module:
        parts.extend(module.split("."))
    return ".".join(p for p in parts if p)


def _find_cycles_tarjan_and_simple(graph: dict[str, list[str]]) -> list[list[str]]:
    """Find deterministic strongly connected cycles and sample simple cycle paths."""
    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    sccs: list[list[str]] = []

    def strongconnect(node: str) -> None:
        nonlocal index_counter
        indices[node] = index_counter
        lowlink[node] = index_counter
        index_counter += 1
        stack.append(node)
        on_stack.add(node)

        for nxt in sorted(graph.get(node, [])):
            if nxt not in indices:
                strongconnect(nxt)
                lowlink[node] = min(lowlink[node], lowlink[nxt])
            elif nxt in on_stack:
                lowlink[node] = min(lowlink[node], indices[nxt])

        if lowlink[node] == indices[node]:
            comp: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == node:
                    break
            if len(comp) > 1 or (len(comp) == 1 and comp[0] in graph.get(comp[0], [])):
                sccs.append(sorted(comp))

    for n in sorted(graph):
        if n not in indices:
            strongconnect(n)

    # Extract canonical simple cycle representative per SCC
    cycles: list[list[str]] = []
    for comp in sorted(sccs):
        comp_set = set(comp)
        start = comp[0]
        # BFS/DFS shortest cycle from start back to start within comp_set
        found: list[str] | None = None
        dfs_stack: list[tuple[str, list[str]]] = [(start, [start])]
        visited_paths: set[str] = set()
        while dfs_stack:
            curr, path = dfs_stack.pop(0)
            for nxt in sorted(graph.get(curr, [])):
                if nxt not in comp_set:
                    continue
                if nxt == start:
                    found = path + [start]
                    break
                if nxt not in path and nxt not in visited_paths:
                    visited_paths.add(nxt)
                    dfs_stack.append((nxt, path + [nxt]))
            if found:
                break
        cycles.append(found or comp)
    return cycles


def _longest_import_chains(graph: dict[str, list[str]], limit: int = 10) -> list[list[str]]:
    chains: list[list[str]] = []
    for start in sorted(graph):
        best = [start]
        stack: list[list[str]] = [[start]]
        while stack:
            path = stack.pop()
            if len(path) > len(best):
                best = path
            if len(path) >= 32:
                continue
            for nxt in graph.get(path[-1], []):
                if nxt not in path:
                    stack.append(path + [nxt])
        chains.append(best)
    chains.sort(key=lambda p: (-len(p), p))
    return chains[:limit]


def analyze_imports(target: Path, layers: list[str] | None = None, cost: bool = False) -> dict[str, Any]:
    root, py_files, warnings = iter_python_files(target)
    errors: list[dict[str, str]] = []

    file_to_mod: dict[str, str] = {}
    local_modules: set[str] = set()
    local_top_names: set[str] = set()
    pkg_prefix = root.name if (root.is_dir() and (root / "__init__.py").exists()) else ""

    for fpath in py_files:
        rel = _rel_posix(fpath, root)
        mod = _module_name_for_path(rel)
        if pkg_prefix:
            mod = pkg_prefix if mod == "__init__" else f"{pkg_prefix}.{mod}"
        file_to_mod[rel] = mod
        local_modules.add(mod)
        if mod:
            local_top_names.add(mod.split(".", 1)[0])

    # Map unique local module leaf names (e.g. `debugkit` -> `tools.debugkit`) when
    # scripts/tests add `tools/` or `src/` to sys.path, without shadowing stdlib.
    leaf_candidates: dict[str, list[str]] = defaultdict(list)
    for mod in sorted(local_modules):
        leaf = mod.rsplit(".", 1)[-1]
        if leaf and leaf not in STDLIB_MODULES:
            leaf_candidates[leaf].append(mod)
    local_short_map: dict[str, str] = {
        leaf: mods[0] for leaf, mods in leaf_candidates.items() if len(mods) == 1
    }

    local_graph: dict[str, set[str]] = {mod: set() for mod in sorted(local_modules)}
    stdlib_used: set[str] = set()
    external_used: set[str] = set()
    per_file: list[dict[str, Any]] = []

    def resolve_local_target(mod_name: str) -> str | None:
        if mod_name in local_modules:
            return mod_name
        # Check longest matching module prefix (e.g. from pkg.mod import symbol)
        parts = mod_name.split(".")
        for end in range(len(parts), 0, -1):
            candidate = ".".join(parts[:end])
            if candidate in local_modules:
                return candidate
        top_part = parts[0]
        if top_part in local_short_map:
            return local_short_map[top_part]
        return None

    for fpath in py_files:
        parsed = parse_python_file(fpath, root)
        if parsed.unicode_warning:
            warnings.append({"path": parsed.rel_path, "warning": parsed.unicode_warning})
        if parsed.error or parsed.tree is None:
            errors.append({"file": parsed.rel_path, "error": parsed.error or "Unknown parse failure"})
            continue

        cur_mod = file_to_mod[parsed.rel_path]
        is_pkg_init = parsed.path.name == "__init__.py"
        f_local: set[str] = set()
        f_stdlib: set[str] = set()
        f_external: set[str] = set()

        for node in ast.walk(parsed.tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    local_hit = resolve_local_target(alias.name)
                    top = alias.name.split(".", 1)[0]
                    if local_hit:
                        f_local.add(local_hit)
                        if local_hit != cur_mod:
                            local_graph.setdefault(cur_mod, set()).add(local_hit)
                    elif top in STDLIB_MODULES:
                        f_stdlib.add(top)
                        stdlib_used.add(top)
                    else:
                        f_external.add(top)
                        external_used.add(top)
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    resolved = _resolve_relative_import(cur_mod, is_pkg_init, node.level, node.module)
                    alias_hits: list[str] = []
                    for alias in node.names:
                        cand = f"{resolved}.{alias.name}" if resolved else alias.name
                        if cand in local_modules:
                            alias_hits.append(cand)
                    if alias_hits:
                        for hit in alias_hits:
                            f_local.add(hit)
                            if hit != cur_mod:
                                local_graph.setdefault(cur_mod, set()).add(hit)
                    else:
                        matched = resolve_local_target(resolved) if resolved else None
                        target_name = matched or resolved or "."
                        f_local.add(target_name)
                        if matched and matched != cur_mod:
                            local_graph.setdefault(cur_mod, set()).add(matched)
                else:
                    mod_name = node.module or ""
                    alias_hits = []
                    if mod_name:
                        for alias in node.names:
                            cand = f"{mod_name}.{alias.name}"
                            if cand in local_modules:
                                alias_hits.append(cand)
                    if alias_hits:
                        for hit in alias_hits:
                            f_local.add(hit)
                            if hit != cur_mod:
                                local_graph.setdefault(cur_mod, set()).add(hit)
                    else:
                        local_hit = resolve_local_target(mod_name) if mod_name else None
                        top = mod_name.split(".", 1)[0] if mod_name else ""
                        if local_hit:
                            f_local.add(local_hit)
                            if local_hit != cur_mod:
                                local_graph.setdefault(cur_mod, set()).add(local_hit)
                        elif top in STDLIB_MODULES:
                            f_stdlib.add(top)
                            stdlib_used.add(top)
                        elif top:
                            f_external.add(top)
                            external_used.add(top)

        per_file.append({
            "file": parsed.rel_path,
            "module": cur_mod,
            "local": sorted(f_local),
            "stdlib": sorted(f_stdlib),
            "external": sorted(f_external),
        })

    graph_dict = {k: sorted(v) for k, v in sorted(local_graph.items())}
    cycles = _find_cycles_tarjan_and_simple(graph_dict)
    longest_chains = _longest_import_chains(graph_dict)
    layer_violations: list[dict[str, Any]] = []
    if layers:
        def layer_idx(module: str) -> int:
            hits = [
                i for i, prefix in enumerate(layers)
                if module == prefix or module.startswith(prefix + ".")
            ]
            return min(hits) if hits else len(layers)

        for src, deps in graph_dict.items():
            for dst in deps:
                sidx, didx = layer_idx(src), layer_idx(dst)
                if sidx > didx:
                    layer_violations.append({
                        "from": src,
                        "to": dst,
                        "from_layer": layers[sidx] if sidx < len(layers) else "<unassigned>",
                        "to_layer": layers[didx] if didx < len(layers) else "<unassigned>",
                    })
        layer_violations.sort(key=lambda v: (v["from"], v["to"]))

    cycle_depth: dict[str, int] = {}
    for cyc in cycles:
        depth = len(cyc) - 1 if len(cyc) > 1 and cyc[0] == cyc[-1] else len(cyc)
        for mod in set(cyc):
            cycle_depth[mod] = max(cycle_depth.get(mod, 0), depth)
    cycle_depth_heatmap = [
        {"module": mod, "max_cycle_len": depth}
        for mod, depth in sorted(cycle_depth.items(), key=lambda x: (-x[1], x[0]))
    ]

    import_cost: list[dict[str, Any]] = []
    if cost:
        for entry in per_file:
            p = root / entry["file"]
            parsed = parse_python_file(p, root)
            effects = _import_time_side_effects(parsed.tree) if parsed.tree is not None else []
            top_stmts = len(parsed.tree.body) if parsed.tree is not None else 0
            import_cost.append({
                "module": entry["module"],
                "file": entry["file"],
                "top_level_statements": top_stmts,
                "import_time_effects": len(effects),
                "cost_score": top_stmts + 5 * len(effects),
            })
        import_cost.sort(key=lambda r: (-r["cost_score"], r["file"]))

    license_hints = [
        {
            "module": module,
            "risk": LICENSE_RISK_TABLE.get(module.lower(), "unknown"),
            "note": "Verify manually against installed package metadata (airgap: no network lookup).",
        }
        for module in sorted(external_used)
    ]

    return {
        "command": "imports",
        "target": str(target),
        "local_modules": sorted(local_modules),
        "local_graph": graph_dict,
        "cycles": cycles,
        "cycle_depth_heatmap": cycle_depth_heatmap,
        "longest_chains": longest_chains,
        "max_chain_depth": max((len(c) for c in longest_chains), default=0),
        "layers": layers or [],
        "layer_violations": layer_violations,
        "stdlib": sorted(stdlib_used),
        "external": sorted(external_used),
        "license_hints": license_hints,
        "import_cost": import_cost,
        "files": per_file,
        "errors": errors,
        "warnings": warnings,
    }


def format_imports(data: dict[str, Any]) -> str:
    lines = [
        f"Import Graph: {data['target']}",
        (
            f"Local modules: {len(data['local_modules'])} | "
            f"Cycles: {len(data['cycles'])} | "
            f"Stdlib: {len(data['stdlib'])} | External: {len(data['external'])}"
        ),
        f"External packages: {', '.join(data['external']) if data['external'] else 'none'}",
        f"Stdlib modules: {', '.join(data['stdlib']) if data['stdlib'] else 'none'}",
    ]
    if data.get("import_cost"):
        lines.append("Import-time cost ranking (statements + 5x side effects):")
        for c in data["import_cost"][:10]:
            lines.append(
                f"  - {c['file']}: score={c['cost_score']} "
                f"stmts={c['top_level_statements']} effects={c['import_time_effects']}"
            )
    if data.get("license_hints"):
        lines.append("License-risk hints (heuristic; verify manually):")
        for h in data["license_hints"]:
            lines.append(f"  - {h['module']}: {h['risk']} — {h['note']}")
    if data["cycles"]:
        lines.append("Cycles detected:")
        for cyc in data["cycles"]:
            lines.append("  ! " + " -> ".join(cyc))
    else:
        lines.append("Cycles detected: none")
    if data.get("cycle_depth_heatmap"):
        lines.append("Cycle-depth heatmap (max cycle length per module):")
        for h in data["cycle_depth_heatmap"][:10]:
            lines.append(f"  - {h['module']}: {h['max_cycle_len']}")
    lines.append(f"Max local import chain depth: {data['max_chain_depth']}")
    if data.get("longest_chains"):
        lines.append("Longest import chains:")
        for chain in data["longest_chains"][:5]:
            lines.append("  " + " -> ".join(chain))
    if data.get("layers"):
        lines.append(f"Declared layers (high to low): {data['layers']}")
        lines.append(f"Layer violations: {len(data['layer_violations'])}")
        for v in data["layer_violations"][:15]:
            lines.append(f"  ! {v['from']} [{v['from_layer']}] -> {v['to']} [{v['to_layer']}]")
    lines.append("Local edges:")
    any_edge = False
    for mod, deps in data["local_graph"].items():
        if deps:
            any_edge = True
            lines.append(f"  {mod} -> {', '.join(deps)}")
    if not any_edge:
        lines.append("  (no intra-project local edges)")
    if data["errors"]:
        lines.append("Parse errors:")
        for err in data["errors"]:
            lines.append(f"  ! {err['file']}: {err['error']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 4. deadcode
# ---------------------------------------------------------------------------


def _extract_all_exports(tree: ast.Module) -> set[str]:
    exported: set[str] = set()
    for node in tree.body:
        elements: list[ast.AST] = []
        if isinstance(node, ast.Assign):
            elements = [node.value]
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name) and node.target.id == "__all__":
            elements = [node.value]
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            call = node.value
            if (
                isinstance(call.func, ast.Attribute)
                and call.func.attr in ("append", "extend")
                and isinstance(call.func.value, ast.Name)
                and call.func.value.id == "__all__"
            ):
                elements = list(call.args)
        for elem in elements:
            if isinstance(elem, (ast.List, ast.Tuple, ast.Set)):
                for elt in elem.elts:
                    if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                        exported.add(elt.value)
            elif isinstance(elem, ast.Constant) and isinstance(elem.value, str):
                exported.add(elem.value)
    return exported


def _collect_console_entrypoint_symbols(root: Path) -> set[str]:
    """Read function names from pyproject script tables without external deps."""
    out: set[str] = set()
    candidates = [root / "pyproject.toml"]
    if root.name != "__init__" and root.parent != root:
        candidates.append(root.parent / "pyproject.toml")
    for cfg in candidates:
        if not cfg.exists():
            continue
        try:
            lines = cfg.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        in_scripts = False
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("["):
                in_scripts = stripped.lower() in (
                    "[project.scripts]", "[project.gui-scripts]", "[tool.poetry.scripts]"
                )
                continue
            if not in_scripts or "=" not in stripped:
                continue
            value = stripped.split("=", 1)[1].strip().strip('"\'')
            name = value.split(":")[-1].strip().split(".")[-1]
            if name.isidentifier():
                out.add(name)
    return out


def _is_overload_decorator(dec: ast.AST) -> bool:
    if isinstance(dec, ast.Call):
        dec = dec.func
    if isinstance(dec, ast.Name):
        return dec.id == "overload"
    if isinstance(dec, ast.Attribute):
        return dec.attr == "overload" and isinstance(dec.value, ast.Name) and dec.value.id in ("typing", "t")
    return False


def analyze_deadcode(target: Path, include_tests: bool = False) -> dict[str, Any]:
    root, py_files, warnings = iter_python_files(target)
    errors: list[dict[str, str]] = []
    definitions: list[dict[str, Any]] = []
    referenced_names: set[str] = set()
    exports: set[str] = set()
    dynamic_ref_sites = 0

    for fpath in py_files:
        parsed = parse_python_file(fpath, root)
        if parsed.unicode_warning:
            warnings.append({"path": parsed.rel_path, "warning": parsed.unicode_warning})
        if parsed.error or parsed.tree is None:
            errors.append({"file": parsed.rel_path, "error": parsed.error or "Unknown parse failure"})
            continue

        exports.update(_extract_all_exports(parsed.tree))
        is_test_file = Path(parsed.rel_path).name.startswith("test_") or "tests/" in parsed.rel_path

        for node in parsed.tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                kind = (
                    "class"
                    if isinstance(node, ast.ClassDef)
                    else ("async_function" if isinstance(node, ast.AsyncFunctionDef) else "function")
                )
                has_decorators = bool(node.decorator_list)
                is_fixture = any(_is_fixture_decorator(d) for d in node.decorator_list)
                is_overload = any(_is_overload_decorator(d) for d in node.decorator_list)
                is_entrypoint = node.name in ("main", "cli")
                is_dunder = node.name.startswith("__") and node.name.endswith("__")
                is_test_fn = node.name.startswith("test_") or node.name.startswith("Test")
                exempt = (
                    is_dunder
                    or node.name in DEADCODE_EXEMPT_NAMES
                    or node.name in exports
                    or has_decorators
                    or is_fixture
                    or is_overload
                    or is_entrypoint
                    or (is_test_fn and is_test_file and not include_tests)
                )
                definitions.append({
                    "file": parsed.rel_path,
                    "name": node.name,
                    "kind": kind,
                    "line": node.lineno,
                    "exempt": exempt,
                })

        for node in ast.walk(parsed.tree):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                referenced_names.add(node.id)
            elif isinstance(node, ast.Attribute):
                referenced_names.add(node.attr)
            elif isinstance(node, ast.alias):
                referenced_names.add(node.name.split(".")[-1])
                if node.asname:
                    referenced_names.add(node.asname)
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in ("getattr", "setattr", "delattr", "hasattr")
                and len(node.args) >= 2
                and isinstance(node.args[1], ast.Constant)
                and isinstance(node.args[1].value, str)
            ):
                referenced_names.add(node.args[1].value)
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in ("getattr", "setattr", "globals")
            ):
                dynamic_ref_sites += 1
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "parametrize"
                and len(node.args) >= 2
            ):
                for elt in ast.walk(node.args[1]):
                    if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                        referenced_names.add(elt.value)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                for arg in (*node.args.args, *node.args.kwonlyargs):
                    referenced_names.add(arg.arg)

    exports.update(_collect_console_entrypoint_symbols(root))

    # Also treat `from mod import sym` `names` as references
    for fpath in py_files:
        parsed = parse_python_file(fpath, root)
        if parsed.tree is None:
            continue
        for node in ast.walk(parsed.tree):
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    referenced_names.add(alias.name)
                    if parsed.path.name == "__init__.py":
                        exports.add(alias.name)
                        if alias.asname:
                            exports.add(alias.asname)

    attr_reads: set[str] = set()
    class_attr_candidates: list[dict[str, Any]] = []
    for fpath in py_files:
        parsed = parse_python_file(fpath, root)
        if parsed.tree is None:
            continue
        for node in ast.walk(parsed.tree):
            if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
                attr_reads.add(node.attr)
        for node in ast.walk(parsed.tree):
            if not isinstance(node, ast.ClassDef):
                continue
            init_fn = next(
                (n for n in node.body if isinstance(n, ast.FunctionDef) and n.name == "__init__"),
                None,
            )
            if init_fn is None:
                continue
            for stmt in ast.walk(init_fn):
                targets = stmt.targets if isinstance(stmt, ast.Assign) else []
                for tgt in targets:
                    if (
                        isinstance(tgt, ast.Attribute)
                        and isinstance(tgt.value, ast.Name)
                        and tgt.value.id in ("self", "cls")
                        and isinstance(tgt.ctx, ast.Store)
                    ):
                        class_attr_candidates.append({
                            "file": parsed.rel_path,
                            "class": node.name,
                            "attribute": tgt.attr,
                            "line": getattr(tgt, "lineno", init_fn.lineno),
                        })
    unused_class_attrs = [
        {**c, "reason": "assigned in __init__, never read in scanned tree"}
        for c in class_attr_candidates
        if c["attribute"] not in attr_reads
    ]
    unused_class_attrs.sort(key=lambda c: (c["file"], c["line"], c["class"], c["attribute"]))

    unreferenced: list[dict[str, Any]] = []
    dynamic_hints: list[dict[str, Any]] = []
    exempt_skipped = 0
    for d in definitions:
        if d["exempt"]:
            exempt_skipped += 1
            continue
        if d["name"] not in referenced_names and d["name"] not in exports:
            unreferenced.append({
                "file": d["file"],
                "name": d["name"],
                "kind": d["kind"],
                "line": d["line"],
            })
            if dynamic_ref_sites:
                dynamic_hints.append({
                    "file": d["file"],
                    "name": d["name"],
                    "line": d["line"],
                    "reason": f"{dynamic_ref_sites} dynamic getattr/setattr/globals call site(s) in scanned tree",
                })

    unreferenced.sort(key=lambda u: (u["file"], u["line"], u["name"]))
    limitations = [
        "Heuristic AST name scan only: does not track dynamic lookup via getattr(), globals(), or importlib.",
        "Decorated functions/classes, dunders, __all__ exports, and pytest test_* symbols are excluded to reduce false positives.",
        "Cross-repository callers, CLI entrypoints, or string-based dispatch outside the scanned path are not visible.",
        "Class-attribute scan only checks attributes assigned via self/cls in __init__ and never read anywhere in the scanned tree; descriptors, properties, and dataclass fields may be false positives.",
    ]

    return {
        "command": "deadcode",
        "target": str(target),
        "total_top_level_definitions": len(definitions),
        "exempt_skipped": exempt_skipped,
        "unreferenced_count": len(unreferenced),
        "unreferenced": unreferenced,
        "unused_class_attrs": unused_class_attrs,
        "dynamic_ref_sites": dynamic_ref_sites,
        "possibly_dynamic": dynamic_hints,
        "limitations": limitations,
        "errors": errors,
        "warnings": warnings,
    }


def format_deadcode(data: dict[str, Any]) -> str:
    lines = [
        f"Deadcode Heuristic Scan: {data['target']}",
        (
            f"Top-level defs: {data['total_top_level_definitions']} | "
            f"Exempt/decorated skipped: {data['exempt_skipped']} | "
            f"Unreferenced candidates: {data['unreferenced_count']}"
        ),
    ]
    if data["unreferenced"]:
        lines.append("Candidates:")
        for u in data["unreferenced"]:
            lines.append(f"  - {u['file']}:{u['line']} [{u['kind']}] {u['name']}")
    else:
        lines.append("Candidates: none")
    if data.get("unused_class_attrs"):
        lines.append("Unused class attributes (heuristic):")
        for a in data["unused_class_attrs"]:
            lines.append(f"  - {a['file']}:{a['line']} {a['class']}.{a['attribute']}")
    if data.get("possibly_dynamic"):
        lines.append("Possibly dynamic references (getattr/setattr/globals present):")
        for h in data["possibly_dynamic"][:10]:
            lines.append(f"  ? {h['file']}:{h['line']} {h['name']} — {h['reason']}")
    lines.append("Heuristic limits:")
    for lim in data["limitations"]:
        lines.append(f"  * {lim}")
    if data["errors"]:
        lines.append("Parse errors:")
        for err in data["errors"]:
            lines.append(f"  ! {err['file']}: {err['error']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 5. git-forensics
# ---------------------------------------------------------------------------


def _score_commit_message(subject: str) -> list[str]:
    issues: list[str] = []
    s = subject.strip()
    if not s:
        issues.append("empty_subject")
        return issues
    if len(s) < 10:
        issues.append("too_short(<10)")
    if len(s) > 72:
        issues.append("too_long(>72)")
    if s.endswith("."):
        issues.append("trailing_period")
    low = s.lower()
    if any(tok in low.split() for tok in ("wip", "fixup", "squash", "tmp", "temp", "asdf", "test")):
        issues.append("wip_or_placeholder")
    return issues


def analyze_git_forensics(
    repo: Path,
    base: str | None = None,
    max_commits: int = 500,
    top: int = 15,
    stale_days: int = 90,
    trend_window: int = 10,
    overlap: bool = False,
    exit_risk: bool = False,
    blob_risk: bool = False,
    blob_threshold: int = 100000,
    decay: bool = False,
    pairing: bool = False,
    size_dist: bool = False,
) -> dict[str, Any]:
    git_root = resolve_git_root(repo)
    if git_root is None:
        raise ValueError(f"Not a git repository: {repo}")

    if not git_has_head(git_root):
        return {
            "command": "git-forensics",
            "repo": str(git_root),
            "base": base,
            "empty_repo": True,
            "commits_analyzed": 0,
            "bus_factor": {"bus_factor_50pct": 0, "authors": []},
            "churn_per_file": [],
            "hot_files": [],
            "last_touch": [],
            "commit_quality": {"score": 100.0, "total_commits": 0, "flagged_commits": []},
            "large_blobs": [],
            "ownership": [],
            "commit_cadence": {"by_weekday": {}, "by_hour": {}},
            "extension_stats": [],
            "stale_files": [],
            "hotspot_trends": [],
        }

    rev_spec = "HEAD"
    if base:
        chk = run_git(git_root, "rev-parse", "--verify", base)
        if chk.returncode != 0:
            raise ValueError(f"Unknown git base ref: {base}")
        rev_spec = f"{base}..HEAD"

    log_proc = run_git(
        git_root,
        "log",
        rev_spec,
        f"-n{max_commits}",
        "--no-renames",
        "--date=iso-strict",
        "--pretty=format:@@@COMMIT@@@%H%x09%an%x09%ae%x09%aI%x09%s",
        "--numstat",
    )
    if log_proc.returncode != 0:
        raise RuntimeError(f"git log failed: {log_proc.stderr.strip()}")

    file_stats: dict[str, dict[str, Any]] = {}
    author_stats: dict[str, dict[str, Any]] = {}
    commit_count = 0
    flagged_commits: list[dict[str, Any]] = []
    cur_commit: dict[str, str] | None = None
    by_weekday: Counter[str] = Counter()
    by_hour: Counter[str] = Counter()
    commits_file_churn: list[dict[str, int]] = []
    type_counts: Counter[str] = Counter()
    per_author_types: dict[str, Counter[str]] = defaultdict(Counter)

    for line in log_proc.stdout.splitlines():
        if line.startswith("@@@COMMIT@@@"):
            payload = line[len("@@@COMMIT@@@"):]
            parts = payload.split("\t", 4)
            sha = parts[0] if len(parts) > 0 else ""
            author = parts[1] if len(parts) > 1 else "unknown"
            email = parts[2] if len(parts) > 2 else ""
            date = parts[3] if len(parts) > 3 else ""
            subject = parts[4] if len(parts) > 4 else ""
            cur_commit = {"sha": sha, "author": author, "email": email, "date": date, "subject": subject}
            commit_count += 1
            if len(date) >= 13:
                try:
                    weekday = datetime.date.fromisoformat(date[:10]).strftime("%a")
                    by_weekday[weekday] += 1
                except ValueError:
                    pass
                by_hour[date[11:13]] += 1

            commits_file_churn.append({})
            a_rec = author_stats.setdefault(author, {
                "author": author,
                "commits": 0,
                "added": 0,
                "deleted": 0,
                "files": set(),
                "subjects": [],
            })
            a_rec["commits"] += 1
            a_rec["subjects"].append(subject)

            issues = _score_commit_message(subject)
            match = re.match(r"^([A-Za-z][\w-]*)(?:\([^)]*\))?!?:\s", subject)
            if match:
                type_counts[match.group(1).lower()] += 1
                per_author_types[author][match.group(1).lower()] += 1
            else:
                type_counts["<non-conventional>"] += 1
                per_author_types[author]["<non-conventional>"] += 1
            if issues:
                flagged_commits.append({
                    "sha": sha[:10],
                    "author": author,
                    "subject": subject,
                    "issues": issues,
                })
            continue

        if not line.strip() or cur_commit is None:
            continue

        cols = line.split("\t", 2)
        if len(cols) == 3:
            add_s, del_s, fpath = cols
            added = int(add_s) if add_s.isdigit() else 0
            deleted = int(del_s) if del_s.isdigit() else 0
            commits_file_churn[-1][fpath] = commits_file_churn[-1].get(fpath, 0) + added + deleted
            f_rec = file_stats.setdefault(fpath, {
                "file": fpath,
                "commits": 0,
                "added": 0,
                "deleted": 0,
                "total_churn": 0,
                "last_touch": cur_commit["date"],
                "authors": set(),
                "author_commits": Counter(),
                "last_author_commit": {},
            })
            f_rec["commits"] += 1
            f_rec["author_commits"][cur_commit["author"]] += 1
            f_rec["last_author_commit"][cur_commit["author"]] = commit_count - 1
            f_rec["added"] += added
            f_rec["deleted"] += deleted
            f_rec["total_churn"] += added + deleted
            if cur_commit["date"] > f_rec["last_touch"]:
                f_rec["last_touch"] = cur_commit["date"]
            f_rec["authors"].add(cur_commit["author"])

            a_rec = author_stats[cur_commit["author"]]
            a_rec["added"] += added
            a_rec["deleted"] += deleted
            a_rec["files"].add(fpath)

    churn_rows = [
        {
            "file": r["file"],
            "commits": r["commits"],
            "added": r["added"],
            "deleted": r["deleted"],
            "total_churn": r["total_churn"],
            "last_touch": r["last_touch"],
            "unique_authors": len(r["authors"]),
        }
        for r in file_stats.values()
    ]
    churn_rows.sort(key=lambda r: (-r["total_churn"], -r["commits"], r["file"]))

    ownership: list[dict[str, Any]] = []
    for r in file_stats.values():
        ranked_authors = sorted(r["author_commits"].items(), key=lambda x: (-x[1], x[0]))
        if not ranked_authors:
            continue
        owner, owner_commits = ranked_authors[0]
        share = round((owner_commits / r["commits"]) * 100.0, 2) if r["commits"] else 0.0
        ownership.append({
            "file": r["file"],
            "owner": owner,
            "owner_commits": owner_commits,
            "total_commits": r["commits"],
            "ownership_pct": share,
        })
    ownership.sort(key=lambda o: (-o["ownership_pct"], -o["total_commits"], o["file"]))

    ext_counter: Counter[str] = Counter()
    for r in file_stats.values():
        suffix = Path(r["file"]).suffix.lower() or "<none>"
        ext_counter[suffix] += 1
    extension_stats = [
        {"extension": ext, "files": count} for ext, count in sorted(ext_counter.items())
    ]

    hot_files = sorted(churn_rows, key=lambda r: (-r["commits"], -r["total_churn"], r["file"]))[:top]
    last_touch = sorted(
        [{"file": r["file"], "last_touch": r["last_touch"], "commits": r["commits"]} for r in churn_rows],
        key=lambda r: (r["last_touch"], r["file"]),
        reverse=True,
    )[:top]

    authors_list = []
    for a in author_stats.values():
        share = round((a["commits"] / commit_count) * 100.0, 2) if commit_count else 0.0
        authors_list.append({
            "author": a["author"],
            "commits": a["commits"],
            "share_pct": share,
            "added": a["added"],
            "deleted": a["deleted"],
            "files_touched": len(a["files"]),
        })
    authors_list.sort(key=lambda a: (-a["commits"], a["author"]))

    bus_factor = 0
    cum = 0
    for a in authors_list:
        bus_factor += 1
        cum += a["commits"]
        if commit_count == 0 or cum * 2 >= commit_count:
            break

    stale_files: list[dict[str, Any]] = []
    today = datetime.date.today()
    for r in churn_rows:
        raw_date = r["last_touch"][:10]
        try:
            last = datetime.date.fromisoformat(raw_date)
        except ValueError:
            continue
        age = (today - last).days
        if age >= stale_days:
            stale_files.append({
                "file": r["file"],
                "last_touch": r["last_touch"][:10],
                "age_days": age,
                "total_churn": r["total_churn"],
                "commits": r["commits"],
            })
    stale_files.sort(key=lambda s: (-s["age_days"], s["file"]))

    recent_window = commits_file_churn[: max(0, trend_window)]
    prior_window = commits_file_churn[trend_window: trend_window * 2]
    trend_acc: dict[str, dict[str, int]] = {}
    for idx, window in enumerate((prior_window, recent_window)):
        for rec in window:
            for f, churn in rec.items():
                t = trend_acc.setdefault(f, {"prior": 0, "recent": 0})
                t["prior" if idx == 0 else "recent"] += churn
    hotspot_trends = [
        {
            "file": f,
            "prior_churn": t["prior"],
            "recent_churn": t["recent"],
            "churn_delta": t["recent"] - t["prior"],
            "trend": "rising" if t["recent"] > t["prior"] else ("falling" if t["recent"] < t["prior"] else "flat"),
        }
        for f, t in trend_acc.items()
    ]
    hotspot_trends.sort(key=lambda h: (-h["churn_delta"], -h["recent_churn"], h["file"]))

    quality_score = (
        round(((commit_count - len(flagged_commits)) / commit_count) * 100.0, 2)
        if commit_count
        else 100.0
    )
    compliance_pct = (
        round(((commit_count - type_counts.get("<non-conventional>", 0)) / commit_count) * 100.0, 2)
        if commit_count
        else 100.0
    )
    author_compliance = [
        {
            "author": author,
            "commits": sum(counts.values()),
            "conventional_pct": round(
                ((sum(counts.values()) - counts.get("<non-conventional>", 0)) / max(1, sum(counts.values()))) * 100.0,
                2,
            ),
            "types": dict(sorted(counts.items())),
        }
        for author, counts in sorted(per_author_types.items())
    ]

    # Large blobs via git rev-list + git cat-file --batch-check (no shell pipes)
    rev_proc = run_git(git_root, "rev-list", "--objects", "--all")
    large_blobs: list[dict[str, Any]] = []
    if rev_proc.returncode == 0 and rev_proc.stdout.strip():
        cat_proc = subprocess.run(
            ["git", "-C", str(git_root), "cat-file", "--batch-check=%(objecttype)\t%(objectname)\t%(objectsize)\t%(rest)"],
            input=rev_proc.stdout,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_git_env(),
        )
        if cat_proc.returncode == 0:
            seen_oids: set[str] = set()
            for bline in cat_proc.stdout.splitlines():
                bparts = bline.split("\t", 3)
                if len(bparts) >= 3 and bparts[0] == "blob":
                    oid = bparts[1]
                    if oid in seen_oids:
                        continue
                    seen_oids.add(oid)
                    size_b = int(bparts[2]) if bparts[2].isdigit() else 0
                    path_str = bparts[3] if len(bparts) > 3 else ""
                    large_blobs.append({
                        "oid": oid[:12],
                        "bytes": size_b,
                        "kb": round(size_b / 1024.0, 2),
                        "path": path_str,
                    })
            large_blobs.sort(key=lambda b: (-b["bytes"], b["path"], b["oid"]))
            large_blobs = large_blobs[:top]

    result: dict[str, Any] = {
        "command": "git-forensics",
        "repo": str(git_root),
        "base": base,
        "empty_repo": False,
        "commits_analyzed": commit_count,
        "bus_factor": {
            "bus_factor_50pct": bus_factor,
            "authors": authors_list,
        },
        "churn_per_file": churn_rows[:top],
        "hot_files": hot_files,
        "last_touch": last_touch,
        "commit_quality": {
            "score": quality_score,
            "total_commits": commit_count,
            "flagged_count": len(flagged_commits),
            "flagged_commits": flagged_commits[:top],
        },
        "conventional_compliance": {
            "pct": compliance_pct,
            "type_counts": dict(sorted(type_counts.items())),
            "by_author": author_compliance,
        },
        "large_blobs": large_blobs,
        "ownership": ownership[:top],
        "commit_cadence": {
            "by_weekday": dict(sorted(by_weekday.items())),
            "by_hour": dict(sorted(by_hour.items())),
        },
        "extension_stats": extension_stats,
        "stale_files": stale_files[:top],
        "hotspot_trends": hotspot_trends[:top],
        "stale_days": stale_days,
        "trend_window": trend_window,
    }

    if overlap and not result.get("empty_repo"):
        overlap_rows: list[dict[str, Any]] = []
        for r in file_stats.values():
            ranked = sorted(r["author_commits"].items(), key=lambda x: (-x[1], x[0]))
            if len(ranked) < 2:
                continue
            top_author, top_commits = ranked[0]
            second_author, second_commits = ranked[1]
            overlap_rows.append({
                "file": r["file"],
                "unique_authors": len(ranked),
                "top_author": top_author,
                "top_commits": top_commits,
                "second_author": second_author,
                "second_commits": second_commits,
                "handoff": second_commits >= max(1, top_commits // 2),
            })
        overlap_rows.sort(
            key=lambda o: (-o["unique_authors"], -o["second_commits"], o["file"])
        )
        result["author_overlap"] = overlap_rows[:top]
        result["handoff_hotspots"] = [o for o in overlap_rows if o["handoff"]][:top]

    if exit_risk and not result.get("empty_repo"):
        risks: list[dict[str, Any]] = []
        for author, rec in sorted(author_stats.items()):
            recent = rec["subjects"][-3:]
            if recent and all(
                re.match(r"^(revert|fixup!|squash!)", s.strip(), flags=re.IGNORECASE) for s in recent
            ):
                risks.append({
                    "author": author,
                    "kind": "revert-or-fixup-streak",
                    "detail": f"last {len(recent)} commits are reverts/fixups: {recent}",
                })
        cutoff = max(0, commit_count - max(1, trend_window * 2))
        for hot in hot_files[:5]:
            f_rec = file_stats.get(hot["file"], {})
            for author, last_idx in f_rec.get("last_author_commit", {}).items():
                if last_idx < cutoff and author_stats[author]["commits"] >= 2:
                    risks.append({
                        "author": author,
                        "kind": "stopped-contributing-to-hot-file",
                        "detail": f"{author} last touched {hot['file']} at commit index {last_idx}",
                    })
        risks.sort(key=lambda r: (r["kind"], r["author"]))
        result["author_exit_risks"] = risks[:top]

    if blob_risk and not result.get("empty_repo"):
        result["blob_path_risks"] = [
            {
                "path": blob["path"],
                "bytes": blob["bytes"],
                "oid": blob["oid"],
                "reason": f"historical blob exceeds {blob_threshold} bytes",
            }
            for blob in large_blobs
            if blob["bytes"] > blob_threshold
        ]

    if decay and not result.get("empty_repo"):
        decay_rows: list[dict[str, Any]] = []
        for r in churn_rows:
            raw_date = r["last_touch"][:10]
            try:
                age = (datetime.date.today() - datetime.date.fromisoformat(raw_date)).days
            except ValueError:
                continue
            decay_rows.append({
                "file": r["file"],
                "age_days": age,
                "commits": r["commits"],
                "total_churn": r["total_churn"],
                "decay_score": round(max(0, age) / (1 + r["total_churn"] / 10.0), 2),
            })
        decay_rows.sort(key=lambda d: (-d["decay_score"], d["file"]))
        result["file_decay"] = decay_rows[:top]

    if pairing and not result.get("empty_repo"):
        pair_counter: Counter[tuple[str, str]] = Counter()
        for r in file_stats.values():
            authors = sorted(r["authors"])
            for i, a in enumerate(authors):
                for b in authors[i + 1:]:
                    pair_counter[(a, b)] += 1
        result["author_pairing"] = [
            {"author_a": a, "author_b": b, "shared_files": count}
            for (a, b), count in sorted(pair_counter.items(), key=lambda x: (-x[1], x[0]))
        ][:top]

    if size_dist and not result.get("empty_repo"):
        sizes = sorted(sum(rec.values()) for rec in commits_file_churn)
        if sizes:
            mid = len(sizes) // 2
            median = sizes[mid] if len(sizes) % 2 else round((sizes[mid - 1] + sizes[mid]) / 2.0, 2)
            p95_idx = min(len(sizes) - 1, math.ceil(0.95 * len(sizes)) - 1)
            buckets: Counter[str] = Counter()
            for size in sizes:
                if size == 0:
                    buckets["0"] += 1
                elif size <= 10:
                    buckets["1-10"] += 1
                elif size <= 100:
                    buckets["11-100"] += 1
                elif size <= 1000:
                    buckets["101-1000"] += 1
                else:
                    buckets[">1000"] += 1
            result["commit_size_distribution"] = {
                "commits": len(sizes),
                "median_lines": median,
                "p95_lines": sizes[p95_idx],
                "max_lines": sizes[-1],
                "histogram": dict(sorted(buckets.items())),
            }

    return result


def format_git_forensics(data: dict[str, Any]) -> str:
    if data.get("empty_repo"):
        return f"Git Forensics: {data['repo']}\nEmpty repository (no HEAD commits yet)."

    lines = [
        f"Git Forensics: {data['repo']} (base={data['base'] or 'ALL'}, commits={data['commits_analyzed']})",
        f"Bus factor (50% commits): {data['bus_factor']['bus_factor_50pct']} author(s)",
    ]
    for a in data["bus_factor"]["authors"]:
        lines.append(
            f"  - {a['author']}: {a['commits']} commits ({a['share_pct']}%), "
            f"+{a['added']}/-{a['deleted']} across {a['files_touched']} files"
        )
    lines.append("Hot files (by commits/churn):")
    for f in data["hot_files"]:
        lines.append(
            f"  - {f['file']}: commits={f['commits']} churn={f['total_churn']} "
            f"(+{f['added']}/-{f['deleted']}) last={f['last_touch']}"
        )
    cq = data["commit_quality"]
    lines.append(
        f"Commit message quality: {cq['score']}% clean "
        f"({cq['flagged_count']}/{cq['total_commits']} flagged)"
    )
    for fc in cq["flagged_commits"][:10]:
        lines.append(f"  ! {fc['sha']} ({fc['author']}): '{fc['subject']}' -> {', '.join(fc['issues'])}")
    comp = data.get("conventional_compliance")
    if comp:
        lines.append(f"Conventional commits: {comp['pct']}% | types: {comp['type_counts']}")
        for a in comp["by_author"][:5]:
            lines.append(f"  - {a['author']}: {a['conventional_pct']}% ({a['commits']} commits)")
    lines.append("Largest git blobs:")
    for b in data["large_blobs"][:10]:
        lines.append(f"  - {b['bytes']:>9} B ({b['kb']:>7} KB) {b['oid']} {b['path']}")
    if data.get("ownership"):
        lines.append("File ownership (top author share):")
        for o in data["ownership"][:10]:
            lines.append(
                f"  - {o['file']}: {o['owner']} {o['ownership_pct']}% "
                f"({o['owner_commits']}/{o['total_commits']} commits)"
            )
    cadence = data.get("commit_cadence", {})
    if cadence.get("by_weekday") or cadence.get("by_hour"):
        lines.append(f"Commit cadence by weekday: {cadence.get('by_weekday', {})}")
        lines.append(f"Commit cadence by hour (UTC offset from git): {cadence.get('by_hour', {})}")
    if data.get("extension_stats"):
        stats = ", ".join(f"{e['extension']}={e['files']}" for e in data["extension_stats"])
        lines.append(f"Touched file extensions: {stats}")
    if data.get("stale_files"):
        lines.append(f"Stale files (>={data.get('stale_days', 90)} days):")
        for s in data["stale_files"][:10]:
            lines.append(f"  - {s['file']}: {s['age_days']}d (last={s['last_touch']}, churn={s['total_churn']})")
    if data.get("hotspot_trends"):
        lines.append(f"Hotspot trends (last {data.get('trend_window', 10)} vs prior commits):")
        for h in data["hotspot_trends"][:10]:
            lines.append(f"  - {h['file']}: {h['trend']} delta={h['churn_delta']} ({h['prior_churn']} -> {h['recent_churn']})")
    if data.get("coverage_gaps"):
        lines.append("Coverage gaps on changed symbols:")
        for g in data["coverage_gaps"][:15]:
            lines.append(f"  - {g['file']}::{g['symbol']} missed lines {g['missed_lines']}")
    if data.get("author_overlap") is not None:
        lines.append("Author overlap (shared files):")
        for o in data["author_overlap"][:10]:
            lines.append(
                f"  - {o['file']}: {o['unique_authors']} authors, "
                f"{o['top_author']}({o['top_commits']}) / {o['second_author']}({o['second_commits']})"
                + (" [HANDOFF]" if o["handoff"] else "")
            )
        lines.append(f"Handoff hotspots: {len(data.get('handoff_hotspots', []))}")
    if data.get("author_exit_risks") is not None:
        lines.append("Author exit-risk signals:")
        for r in data["author_exit_risks"][:10]:
            lines.append(f"  - {r['author']} [{r['kind']}]: {r['detail']}")
    if data.get("blob_path_risks") is not None:
        lines.append("Large-blob path risks:")
        for b in data["blob_path_risks"][:10]:
            lines.append(f"  - {b['path']}: {b['bytes']} bytes ({b['oid']}) — {b['reason']}")
    if data.get("file_decay") is not None:
        lines.append("File-age decay scores (older + low churn = higher risk):")
        for d in data["file_decay"][:10]:
            lines.append(
                f"  - {d['file']}: decay={d['decay_score']} age={d['age_days']}d churn={d['total_churn']}"
            )
    if data.get("author_pairing") is not None:
        lines.append("Author pairing (shared files):")
        for p in data["author_pairing"][:10]:
            lines.append(f"  - {p['author_a']} + {p['author_b']}: {p['shared_files']} shared files")
    if data.get("commit_size_distribution"):
        sd = data["commit_size_distribution"]
        lines.append(
            f"Commit size distribution: median={sd['median_lines']} p95={sd['p95_lines']} "
            f"max={sd['max_lines']} histogram={sd['histogram']}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 6. bisect-plan
# ---------------------------------------------------------------------------


def build_bisect_plan(
    repo: Path,
    good: str,
    bad: str,
    test_expr: str | None = None,
    test_template: str | None = None,
) -> dict[str, Any]:
    git_root = resolve_git_root(repo)
    repo_str = str(git_root or repo)
    good_sha = None
    bad_sha = None
    commit_span = None
    warnings: list[str] = []

    if git_root is not None and git_has_head(git_root):
        g_proc = run_git(git_root, "rev-parse", "--verify", good)
        b_proc = run_git(git_root, "rev-parse", "--verify", bad)
        if g_proc.returncode == 0:
            good_sha = g_proc.stdout.strip()
        else:
            warnings.append(f"Ref '{good}' did not resolve locally.")
        if b_proc.returncode == 0:
            bad_sha = b_proc.stdout.strip()
        else:
            warnings.append(f"Ref '{bad}' did not resolve locally.")
        if good_sha and bad_sha:
            cnt = run_git(git_root, "rev-list", "--count", f"{good_sha}..{bad_sha}")
            if cnt.returncode == 0 and cnt.stdout.strip().isdigit():
                commit_span = int(cnt.stdout.strip())
    else:
        warnings.append("Target is not an initialized git repo with commits; emitting template plan.")

    est_steps = math.ceil(math.log2(commit_span + 1)) if commit_span and commit_span > 0 else None

    target_test = test_expr or "tests"
    if test_template is not None:
        if "{test}" not in test_template and "{target}" not in test_template:
            raise ValueError("test_template must contain a {test} or {target} placeholder")
        python_runner = test_template.replace("{test}", target_test).replace("{target}", target_test)
    else:
        python_runner = (
            f'python -c "import subprocess, sys; '
            f'rc = subprocess.call([sys.executable, \'-m\', \'pytest\', \'-q\', \'--no-cov\', {target_test!r}]); '
            f'sys.exit(1 if rc else 0)"'
        )
    stdlib_runner = (
        'python -c "import pathlib, py_compile, sys; '
        '[py_compile.compile(str(p), doraise=True) for p in pathlib.Path(\'.\').rglob(\'*.py\')]"'
    )
    steps = [
        f"git -C \"{repo_str}\" status --short",
        f"git -C \"{repo_str}\" bisect start",
        f"git -C \"{repo_str}\" bisect bad {bad}",
        f"git -C \"{repo_str}\" bisect good {good}",
        "# Run automated Python test bisect (exits 0=good, 1-124/126-127=bad, 125=skip):",
        f"git -C \"{repo_str}\" bisect run {python_runner}",
        "# Or pure-stdlib compile check (zero deps):",
        f"git -C \"{repo_str}\" bisect run {stdlib_runner}",
        "# Flaky/unknown revision? Skip it instead of mislabeling:",
        f"git -C \"{repo_str}\" bisect skip",
        f"git -C \"{repo_str}\" bisect skip <first-bad> <last-bad>",
        "# In an automated `bisect run`, exit code 125 means 'skip this commit':",
        "#   python -c \"import sys; sys.exit(125)  # flaky/unknown result\"",
        f"git -C \"{repo_str}\" bisect log",
        f"git -C \"{repo_str}\" bisect reset",
    ]

    skip_guidance = [
        "Use `git bisect skip` when the current checkout cannot be tested (build broken, flaky test, missing fixture).",
        "A `bisect run` script should exit 125 for indeterminate results so git skips that commit rather than mislabeling it.",
        "Skipping too many commits collapses the range; inspect `git bisect log` and re-run with a narrower good/bad pair if needed.",
    ]

    return {
        "command": "bisect-plan",
        "repo": repo_str,
        "good": good,
        "bad": bad,
        "good_sha": good_sha,
        "bad_sha": bad_sha,
        "commits_in_range": commit_span,
        "estimated_steps": est_steps,
        "executed": False,
        "python_test_command": python_runner,
        "test_template": test_template,
        "stdlib_check_command": stdlib_runner,
        "commands": steps,
        "skip_guidance": skip_guidance,
        "warnings": warnings,
    }


def format_bisect_plan(data: dict[str, Any]) -> str:
    lines = [
        f"Git Bisect Plan (dry-run runbook, NOT executed): {data['repo']}",
        f"Good: {data['good']} ({data['good_sha'] or 'unresolved'}) -> Bad: {data['bad']} ({data['bad_sha'] or 'unresolved'})",
    ]
    if data["commits_in_range"] is not None:
        lines.append(
            f"Range commits: {data['commits_in_range']} | Estimated bisect steps: ~{data['estimated_steps']}"
        )
    if data["warnings"]:
        for w in data["warnings"]:
            lines.append(f"  [warn] {w}")
    lines.append("Runbook commands:")
    for cmd in data["commands"]:
        lines.append(f"  {cmd}")
    if data.get("skip_guidance"):
        lines.append("Skip guidance for flaky/unknown revisions:")
        for note in data["skip_guidance"]:
            lines.append(f"  * {note}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 7. trace-parse
# ---------------------------------------------------------------------------


_GIT_TRACE_RE = re.compile(
    r"^(?P<time>\d{2}:\d{2}:\d{2}(?:\.\d+)?)\s+(?P<src>\S+:\d+)\s+trace:\s+(?P<msg>.*)$"
)


def _parse_git_trace_text(text: str, file_path: Path) -> dict[str, Any]:
    categories: Counter[str] = Counter()
    commands: list[str] = []
    timestamps: list[str] = []
    errors: list[str] = []
    trace_lines = 0
    argv_anomalies: list[dict[str, Any]] = []
    suspicious_patterns = (
        ("force-push", r"push\b.*(--force|-f\b)"),
        ("no-verify", r"--no-verify"),
        ("hard-reset", r"reset\s+--hard"),
        ("branch-delete", r"branch\s+(-D|--delete)"),
        ("clean-force", r"clean\s+-fd"),
    )

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = _GIT_TRACE_RE.match(line)
        if m:
            trace_lines += 1
            timestamps.append(m.group("time"))
            msg = m.group("msg")
            cat = msg.split(":", 1)[0].split(" ", 1)[0]
            categories[cat] += 1
            if "run_command:" in msg or "built-in:" in msg:
                commands.append(msg)
                for label, pattern in suspicious_patterns:
                    if re.search(pattern, msg, flags=re.IGNORECASE):
                        argv_anomalies.append({
                            "line": len(timestamps),
                            "pattern": label,
                            "detail": msg[:200],
                        })
        elif line.startswith("trace:"):
            trace_lines += 1
            msg = line[len("trace:"):].strip()
            cat = msg.split(":", 1)[0].split(" ", 1)[0] if msg else "trace"
            categories[cat] += 1
        elif any(tok in line.lower() for tok in ("fatal:", "error:")):
            errors.append(line)

    return {
        "command": "trace-parse",
        "kind": "git-trace",
        "file": str(file_path),
        "total_lines": len(text.splitlines()),
        "trace_lines": trace_lines,
        "time_span": {
            "first": timestamps[0] if timestamps else None,
            "last": timestamps[-1] if timestamps else None,
        },
        "categories": dict(sorted(categories.items())),
        "commands": commands[:50],
        "errors": errors[:25],
        "argv_anomalies": argv_anomalies,
    }


def _parse_junit_xml_dict(file_path: Path) -> dict[str, Any]:
    raw = file_path.read_text(encoding="utf-8", errors="replace")
    if not raw.strip():
        raise ValueError(f"Empty XML file: {file_path}")
    root = ET.fromstring(raw)
    suites = list(root.iter("testsuite"))
    suite_times: list[dict[str, Any]] = []
    for suite in suites:
        try:
            stime = float(suite.attrib.get("time", 0) or 0)
        except ValueError:
            stime = 0.0
        suite_times.append({"name": suite.attrib.get("name", ""), "time": stime})
    suite_outliers: list[dict[str, Any]] = []
    if len(suite_times) >= 3:
        vals = [s["time"] for s in suite_times]
        mean = sum(vals) / len(vals)
        sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / len(vals))
        if sd > 0:
            suite_outliers = sorted(
                (s for s in suite_times if s["time"] > mean + 2 * sd),
                key=lambda s: -s["time"],
            )
    cases: list[dict[str, Any]] = []
    status_counts: Counter[str] = Counter()

    for tc in root.iter("testcase"):
        classname = tc.attrib.get("classname", "")
        name = tc.attrib.get("name", "")
        try:
            dur = float(tc.attrib.get("time", 0) or 0)
        except ValueError:
            dur = 0.0
        failures = list(tc.iter("failure"))
        errs = list(tc.iter("error"))
        skipped = list(tc.iter("skipped"))
        if failures:
            status = "failure"
            detail = failures[0].attrib.get("message", "") or (failures[0].text or "")
            etype = failures[0].attrib.get("type", "Failure")
        elif errs:
            status = "error"
            detail = errs[0].attrib.get("message", "") or (errs[0].text or "")
            etype = errs[0].attrib.get("type", "Error")
        elif skipped:
            status = "skipped"
            detail = skipped[0].attrib.get("message", "")
            etype = "Skipped"
        else:
            status = "passed"
            detail = ""
            etype = ""
        status_counts[status] += 1
        cases.append({
            "classname": classname,
            "name": name,
            "time": dur,
            "status": status,
            "type": etype,
            "message": detail.strip()[:400],
        })

    slowest = sorted(cases, key=lambda c: (-c["time"], c["classname"], c["name"]))[:10]
    total_time = round(sum(c["time"] for c in cases), 4)
    return {
        "command": "trace-parse",
        "kind": "junit-xml",
        "file": str(file_path),
        "suite_count": len(suites),
        "suite_outliers": suite_outliers,
        "totals": {
            "total": len(cases),
            "passed": status_counts["passed"],
            "failure": status_counts["failure"],
            "error": status_counts["error"],
            "skipped": status_counts["skipped"],
            "time_seconds": total_time,
        },
        "slowest": slowest,
        "failures": [c for c in cases if c["status"] in ("failure", "error")][:25],
    }


def _parse_playwright_zip(file_path: Path) -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    event_types: Counter[str] = Counter()
    failure_categories: Counter[str] = Counter()
    actions: list[str] = []
    errors: list[str] = []
    network_urls: list[str] = []
    non_loopback_hosts: set[str] = set()
    network_methods: Counter[str] = Counter()
    network_status_classes: Counter[str] = Counter()
    screenshots = 0
    resources = 0
    ndjson_records = 0
    screenshot_sizes: list[dict[str, Any]] = []
    loopback = {"", "localhost", "127.0.0.1", "::1"}

    action_timestamps: list[float] = []
    action_durations: list[dict[str, Any]] = []
    last_ts: float | None = None
    with zipfile.ZipFile(file_path, "r") as zf:
        for info in sorted(zf.infolist(), key=lambda i: i.filename):
            entries.append({
                "name": info.filename,
                "size": info.file_size,
                "compressed": info.compress_size,
            })
            lower = info.filename.lower()
            if lower.endswith((".png", ".jpg", ".jpeg", ".webp")):
                screenshots += 1
                screenshot_sizes.append({"name": info.filename, "bytes": info.file_size})
            if lower.startswith("resources/"):
                resources += 1
            if lower.endswith((".trace", ".network", ".stacks")):
                try:
                    raw = zf.read(info.filename).decode("utf-8", errors="replace")
                except Exception as exc:
                    errors.append(f"Failed reading {info.filename}: {exc}")
                    continue
                for line in raw.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    ndjson_records += 1
                    if isinstance(obj, dict):
                        ev_type = str(obj.get("type", "unknown"))
                        event_types[ev_type] += 1
                        method = obj.get("method") or obj.get("apiName")
                        if method:
                            actions.append(str(method))
                            dur_ms = obj.get("duration") or obj.get("wallTime")
                            secs = float(dur_ms) / 1000.0 if isinstance(dur_ms, (int, float)) else None
                            if secs is None and last_ts is not None and isinstance(obj.get("timestamp"), (int, float)):
                                secs = max(0.0, (float(obj["timestamp"]) - last_ts) / 1000.0)
                            if secs is not None:
                                action_durations.append({"action": str(method), "seconds": round(secs, 4)})
                        if isinstance(obj.get("timestamp"), (int, float)):
                            last_ts = float(obj["timestamp"])
                        raw_ts = obj.get("timestamp") or obj.get("startTime") or obj.get("time")
                        if isinstance(raw_ts, (int, float)):
                            action_timestamps.append(float(raw_ts))
                        if obj.get("error"):
                            err_text = str(obj["error"])[:300]
                            errors.append(err_text)
                            low = err_text.lower()
                            if "timeout" in low or "timed out" in low:
                                category = "timeout"
                            elif "selector" in low or "locator" in low or "strict mode" in low:
                                category = "selector"
                            elif "net::" in low or "network" in low or "econn" in low:
                                category = "network"
                            elif "detached" in low or "element is not attached" in low:
                                category = "detached-element"
                            else:
                                category = "other"
                            failure_categories[category] += 1
                        # Inspect Playwright network snapshot URLs if present
                        req = obj.get("snapshot", {}).get("request") if isinstance(obj.get("snapshot"), dict) else None
                        resp = obj.get("snapshot", {}).get("response") if isinstance(obj.get("snapshot"), dict) else None
                        if isinstance(req, dict):
                            method = req.get("method")
                            if isinstance(method, str):
                                network_methods[method.upper()] += 1
                        status = resp.get("status") if isinstance(resp, dict) else obj.get("status")
                        if isinstance(status, (int, float)):
                            network_status_classes[f"{int(status) // 100}xx"] += 1
                        url = (req.get("url") if isinstance(req, dict) else None) or obj.get("url")
                        if isinstance(url, str) and url.startswith(("http://", "https://")):
                            network_urls.append(url)
                            host = url.split("://", 1)[1].split("/", 1)[0].split(":", 1)[0].strip("[]").lower()
                            if host not in loopback:
                                non_loopback_hosts.add(host)

    screenshot_outliers: list[dict[str, Any]] = []
    if len(screenshot_sizes) >= 3:
        sizes = [s["bytes"] for s in screenshot_sizes]
        mean = sum(sizes) / len(sizes)
        sd = math.sqrt(sum((v - mean) ** 2 for v in sizes) / len(sizes))
        if sd > 0:
            screenshot_outliers = sorted(
                (s for s in screenshot_sizes if s["bytes"] > mean + 2 * sd),
                key=lambda s: -s["bytes"],
            )

    return {
        "command": "trace-parse",
        "kind": "playwright-zip",
        "file": str(file_path),
        "archive_entries": len(entries),
        "total_uncompressed_bytes": sum(e["size"] for e in entries),
        "screenshots": screenshots,
        "screenshot_outliers": screenshot_outliers,
        "resources": resources,
        "ndjson_records": ndjson_records,
        "event_types": dict(sorted(event_types.items())),
        "failure_categories": dict(sorted(failure_categories.items())),
        "actions": sorted(set(actions))[:50],
        "action_durations": action_durations,
        "action_timing": {
            "timestamp_count": len(action_timestamps),
            "first_ms": min(action_timestamps) if action_timestamps else None,
            "last_ms": max(action_timestamps) if action_timestamps else None,
            "span_ms": round(max(action_timestamps) - min(action_timestamps), 3) if action_timestamps else 0.0,
        },
        "network_url_count": len(network_urls),
        "network_methods": dict(sorted(network_methods.items())),
        "network_status_classes": dict(sorted(network_status_classes.items())),
        "non_loopback_hosts": sorted(non_loopback_hosts),
        "errors": errors[:25],
        "entries": entries[:50],
    }


def _parse_coverage_xml_dict(file_path: Path) -> dict[str, Any]:
    raw = file_path.read_text(encoding="utf-8", errors="replace")
    if not raw.strip():
        raise ValueError(f"Empty XML file: {file_path}")
    root = ET.fromstring(raw)
    if root.tag != "coverage":
        raise ValueError(f"Expected <coverage> root tag in {file_path}, got <{root.tag}>")

    def _float_attr(elem: ET.Element, key: str, default: float = 0.0) -> float:
        try:
            return float(elem.attrib.get(key, default) or default)
        except ValueError:
            return default

    def _int_attr(elem: ET.Element, key: str, default: int = 0) -> int:
        try:
            return int(float(elem.attrib.get(key, default) or default))
        except ValueError:
            return default

    file_stats: dict[str, dict[str, Any]] = {}
    for cls_el in root.iter("class"):
        fname = cls_el.attrib.get("filename") or cls_el.attrib.get("name") or "<unknown>"
        rec = file_stats.setdefault(fname, {
            "file": fname,
            "lines_valid": 0,
            "lines_covered": 0,
            "missed_lines": [],
            "class_rates": [],
        })
        rec["class_rates"].append(_float_attr(cls_el, "line-rate", 0.0))
        lines_el = cls_el.find("lines")
        if lines_el is not None:
            for line_el in lines_el.findall("line"):
                num = _int_attr(line_el, "number", 0)
                hits = _int_attr(line_el, "hits", 0)
                rec["lines_valid"] += 1
                if hits > 0:
                    rec["lines_covered"] += 1
                elif num > 0:
                    rec["missed_lines"].append(num)

    files_out: list[dict[str, Any]] = []
    for fname, rec in file_stats.items():
        lv = rec["lines_valid"]
        lc = rec["lines_covered"]
        if lv > 0:
            rate = round((lc / lv) * 100.0, 2)
        else:
            avg_r = sum(rec["class_rates"]) / len(rec["class_rates"]) if rec["class_rates"] else 0.0
            rate = round(avg_r * 100.0, 2)
        missed = sorted(set(rec["missed_lines"]))
        files_out.append({
            "file": fname,
            "line_rate_pct": rate,
            "lines_valid": lv,
            "lines_covered": lc,
            "missed_count": len(missed),
            "missed_lines_sample": missed[:20],
        })

    files_out.sort(key=lambda r: (r["line_rate_pct"], -r["missed_count"], r["file"]))

    line_rate_pct = round(_float_attr(root, "line-rate", 0.0) * 100.0, 2)
    branch_rate_pct = round(_float_attr(root, "branch-rate", 0.0) * 100.0, 2)
    lines_valid = _int_attr(root, "lines-valid", sum(f["lines_valid"] for f in files_out))
    lines_covered = _int_attr(root, "lines-covered", sum(f["lines_covered"] for f in files_out))
    branches_valid = _int_attr(root, "branches-valid", 0)
    branches_covered = _int_attr(root, "branches-covered", 0)

    return {
        "command": "trace-parse",
        "kind": "coverage-xml",
        "file": str(file_path),
        "summary": {
            "line_rate_pct": line_rate_pct,
            "branch_rate_pct": branch_rate_pct,
            "lines_valid": lines_valid,
            "lines_covered": lines_covered,
            "branches_valid": branches_valid,
            "branches_covered": branches_covered,
            "file_count": len(files_out),
        },
        "worst_covered_files": files_out[:15],
        "files": files_out,
    }


_PYTEST_LOG_LEVEL_RE = re.compile(
    r"^(?:\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\s+)?"
    r"(?:\[(?P<lvl1>DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL)\]|(?P<lvl2>DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL)\s+)"
    r"(?P<rest>.*)$"
)
_PYTEST_OUTCOME_RE = re.compile(r"^(?P<kind>FAILED|ERROR)\s+(?P<target>\S+?)(?:\s+-\s+(?P<msg>.*))?$")
_PYTEST_WARN_RE = re.compile(r"\b([A-Za-z0-9_]*Warning):\s*(.+)")


def _parse_pytest_log_dict(file_path: Path) -> dict[str, Any]:
    text = file_path.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        raise ValueError(f"Empty pytest log file: {file_path}")

    level_counts: Counter[str] = Counter()
    warning_groups: dict[str, dict[str, Any]] = {}
    error_groups: dict[str, dict[str, Any]] = {}
    failed_tests: list[str] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        m_lvl = _PYTEST_LOG_LEVEL_RE.match(line)
        if m_lvl:
            lvl = (m_lvl.group("lvl1") or m_lvl.group("lvl2") or "INFO").upper()
            if lvl == "WARN":
                lvl = "WARNING"
            level_counts[lvl] += 1
            body = m_lvl.group("rest").strip()
            norm = _normalize_error_message(body)
            if lvl == "WARNING":
                g = warning_groups.setdefault(norm, {"message": norm, "sample": body[:240], "count": 0})
                g["count"] += 1
            elif lvl in ("ERROR", "CRITICAL"):
                g = error_groups.setdefault(norm, {"message": norm, "sample": body[:240], "count": 0})
                g["count"] += 1
            continue

        m_out = _PYTEST_OUTCOME_RE.match(line)
        if m_out:
            kind = m_out.group("kind")
            target = m_out.group("target")
            msg = (m_out.group("msg") or f"{kind} {target}").strip()
            level_counts[kind] += 1
            failed_tests.append(target)
            norm = _normalize_error_message(msg)
            g = error_groups.setdefault(norm, {"message": norm, "sample": msg[:240], "count": 0})
            g["count"] += 1
            continue

        m_warn = _PYTEST_WARN_RE.search(line)
        if m_warn:
            wtype, wbody = m_warn.group(1), m_warn.group(2).strip()
            level_counts["WARNING"] += 1
            norm = f"{wtype}: {_normalize_error_message(wbody)}"
            g = warning_groups.setdefault(norm, {"message": norm, "sample": f"{wtype}: {wbody}"[:240], "count": 0})
            g["count"] += 1

    warnings_ranked = sorted(warning_groups.values(), key=lambda x: (-x["count"], x["message"]))
    errors_ranked = sorted(error_groups.values(), key=lambda x: (-x["count"], x["message"]))

    return {
        "command": "trace-parse",
        "kind": "pytest-log",
        "file": str(file_path),
        "total_lines": len(text.splitlines()),
        "level_counts": dict(sorted(level_counts.items())),
        "warning_total": sum(w["count"] for w in warnings_ranked),
        "error_total": sum(e["count"] for e in errors_ranked),
        "warning_frequency": warnings_ranked[:25],
        "error_frequency": errors_ranked[:25],
        "failed_tests": sorted(set(failed_tests))[:50],
    }


def _parse_git_trace2_text(text: str, file_path: Path) -> dict[str, Any]:
    """Parse GIT_TRACE2 text lines and GIT_TRACE2_EVENT JSON lines."""
    categories: Counter[str] = Counter()
    commands: list[str] = []
    errors: list[str] = []
    events = 0
    json_events = 0
    malformed_json = 0

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("{"):
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                malformed_json += 1
                continue
            if not isinstance(obj, dict) or "event" not in obj:
                malformed_json += 1
                continue
            events += 1
            json_events += 1
            ev = str(obj["event"])
            categories[ev] += 1
            data = obj.get("data")
            if isinstance(data, dict):
                argv = data.get("argv")
                if isinstance(argv, list) and argv:
                    commands.append(" ".join(str(x) for x in argv[:12]))
            continue

        if "trace2:" in line:
            events += 1
            body = line.split("trace2:", 1)[1].strip()
            ev = body.split(":", 1)[0].strip()
            categories[ev or "unknown"] += 1
            if ev in ("child_start", "exec", "builtin"):
                commands.append(body[:240])
            if any(tok in body.lower() for tok in ("fatal:", "error:")):
                errors.append(body[:300])
            continue

        m = _GIT_TRACE_RE.match(line)
        if not m:
            if any(tok in line.lower() for tok in ("fatal:", "error:")):
                errors.append(line)
            continue
        msg = m.group("msg")
        if not msg.startswith("trace2:"):
            continue
        events += 1
        body = msg[len("trace2:"):].strip()
        ev = body.split(":", 1)[0].strip()
        categories[ev or "unknown"] += 1
        if ev in ("child_start", "exec", "builtin"):
            commands.append(body[:240])
        if any(tok in body.lower() for tok in ("fatal:", "error:")):
            errors.append(body[:300])

    return {
        "command": "trace-parse",
        "kind": "git-trace2",
        "file": str(file_path),
        "total_lines": len(text.splitlines()),
        "events": events,
        "json_events": json_events,
        "malformed_json_lines": malformed_json,
        "categories": dict(sorted(categories.items())),
        "commands": commands[:50],
        "errors": errors[:25],
    }


def _action_profile(data: dict[str, Any], top: int) -> list[dict[str, Any]]:
    rows = data.get("action_durations", [])
    return sorted(rows, key=lambda r: (-r["seconds"], r["action"]))[:top]


def _zip_integrity(file_path: Path) -> dict[str, Any]:
    corrupted: list[str] = []
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            bad = zf.testzip()
            if bad:
                corrupted.append(bad)
            for info in zf.infolist():
                try:
                    zf.read(info.filename)
                except (zipfile.BadZipFile, OSError, RuntimeError):
                    if info.filename not in corrupted:
                        corrupted.append(info.filename)
    except (zipfile.BadZipFile, OSError) as exc:
        return {"status": "FAIL", "error": str(exc), "corrupted_members": corrupted}
    return {
        "status": "PASS" if not corrupted else "FAIL",
        "corrupted_members": sorted(corrupted),
    }


def analyze_trace_parse(
    file_path: Path,
    kind: str = "auto",
    profile: int = 10,
    allow_hosts: list[str] | None = None,
    screenshot_outliers: bool = False,
    integrity: bool = False,
) -> dict[str, Any]:
    if not file_path.exists():
        raise FileNotFoundError(f"Trace file does not exist: {file_path}")
    if file_path.is_dir():
        raise IsADirectoryError(f"Expected file, got directory: {file_path}")

    chosen = kind
    if chosen == "auto":
        if zipfile.is_zipfile(file_path):
            chosen = "playwright-zip"
        else:
            head = file_path.read_bytes()[:4096].decode("utf-8", errors="replace").lstrip()
            if file_path.suffix.lower() == ".xml" or head.startswith("<"):
                chosen = "coverage-xml" if "<coverage" in head[:512] else "junit"
            else:
                head_lines = head.splitlines()[:50]
                has_git_trace = any(
                    _GIT_TRACE_RE.match(ln.strip()) or ln.strip().startswith("trace:")
                    for ln in head_lines
                )
                has_git_trace2 = any(
                    "trace2:" in ln or (ln.startswith("{") and '"event"' in ln)
                    for ln in head_lines
                )
                if has_git_trace2:
                    chosen = "git-trace2"
                elif has_git_trace:
                    chosen = "git-trace"
                elif (
                    file_path.name.lower().startswith("pytest")
                    or file_path.suffix.lower() == ".log"
                    or any(
                        _PYTEST_LOG_LEVEL_RE.match(ln.strip())
                        or _PYTEST_OUTCOME_RE.match(ln.strip())
                        or _PYTEST_WARN_RE.search(ln)
                        for ln in head.splitlines()[:50]
                    )
                ):
                    chosen = "pytest-log"
                else:
                    chosen = "git-trace"

    if chosen == "playwright-zip":
        data = _parse_playwright_zip(file_path)
        if integrity:
            data["zip_integrity"] = _zip_integrity(file_path)
        if not screenshot_outliers:
            data["screenshot_outliers"] = []
        data["profile"] = _action_profile(data, profile)
        if allow_hosts is not None:
            allowed = {h.strip().lower() for h in allow_hosts if h.strip()}
            violations = sorted(set(data.get("non_loopback_hosts", [])) - allowed)
            data["host_verdict"] = {
                "status": "PASS" if not violations else "FAIL",
                "allowed_hosts": sorted(allowed),
                "violations": violations,
            }
        return data
    if chosen == "coverage-xml":
        return _parse_coverage_xml_dict(file_path)
    if chosen == "junit":
        data = _parse_junit_xml_dict(file_path)
        data["profile"] = sorted(
            ({"name": c["classname"] + "::" + c["name"], "seconds": c["time"]} for c in data["slowest"]),
            key=lambda x: (-x["seconds"], x["name"]),
        )[:profile]
        return data
    if chosen == "pytest-log":
        return _parse_pytest_log_dict(file_path)
    if chosen == "git-trace":
        text = file_path.read_text(encoding="utf-8", errors="replace")
        return _parse_git_trace_text(text, file_path)
    if chosen == "git-trace2":
        text = file_path.read_text(encoding="utf-8", errors="replace")
        return _parse_git_trace2_text(text, file_path)
    raise ValueError(f"Unsupported trace kind: {chosen}")


def format_trace_parse(data: dict[str, Any]) -> str:
    kind = data["kind"]
    lines = [f"Trace Parse ({kind}): {data['file']}"]
    if kind == "git-trace":
        lines.append(
            f"Lines: {data['total_lines']} | Trace events: {data['trace_lines']} | "
            f"Span: {data['time_span']['first']} -> {data['time_span']['last']}"
        )
        lines.append(f"Categories: {data['categories'] or 'none'}")
        for cmd in data["commands"][:15]:
            lines.append(f"  cmd: {cmd}")
        for err in data["errors"][:10]:
            lines.append(f"  err: {err}")
        if data.get("argv_anomalies"):
            lines.append("Suspicious git argv:")
            for a in data["argv_anomalies"][:10]:
                lines.append(f"  ! [{a['pattern']}] {a['detail']}")
    elif kind == "git-trace2":
        lines.append(
            f"Lines: {data['total_lines']} | Trace2 events: {data['events']} | "
            f"Categories: {data['categories'] or 'none'}"
        )
        for cmd in data["commands"][:15]:
            lines.append(f"  cmd: {cmd}")
        for err in data["errors"][:10]:
            lines.append(f"  err: {err}")
    elif kind == "junit-xml":
        t = data["totals"]
        lines.append(
            f"Suites: {data['suite_count']} | Total: {t['total']} "
            f"(passed={t['passed']}, failure={t['failure']}, error={t['error']}, skipped={t['skipped']}) | "
            f"Time: {t['time_seconds']}s"
        )
        for c in data["slowest"][:5]:
            lines.append(f"  slow: {c['time']}s {c['classname']}::{c['name']} [{c['status']}]")
        if data.get("suite_outliers"):
            lines.append("Suite time outliers (> mean + 2 stdev):")
            for s in data["suite_outliers"][:10]:
                lines.append(f"  - {s['name']}: {s['time']}s")
        if data.get("profile"):
            lines.append("Action profile (top slowest):")
            for p in data["profile"][:10]:
                lines.append(f"  - {p['seconds']:>7.4f}s {p['name']}")
    elif kind == "coverage-xml":
        s = data["summary"]
        lines.append(
            f"Line rate: {s['line_rate_pct']}% ({s['lines_covered']}/{s['lines_valid']}) | "
            f"Branch rate: {s['branch_rate_pct']}% ({s['branches_covered']}/{s['branches_valid']}) | "
            f"Files: {s['file_count']}"
        )
        lines.append("Worst covered files:")
        for fc in data["worst_covered_files"][:10]:
            lines.append(
                f"  - {fc['line_rate_pct']:>6.2f}% ({fc['lines_covered']}/{fc['lines_valid']}) "
                f"missed={fc['missed_count']} {fc['file']}"
            )
    elif kind == "pytest-log":
        lines.append(
            f"Lines: {data['total_lines']} | Levels: {data['level_counts'] or 'none'} | "
            f"Warnings: {data['warning_total']} | Errors: {data['error_total']}"
        )
        for e in data["error_frequency"][:10]:
            lines.append(f"  err ({e['count']}x): {e['message']}")
        for w in data["warning_frequency"][:10]:
            lines.append(f"  warn ({w['count']}x): {w['message']}")
    elif kind == "playwright-zip":
        lines.append(
            f"Entries: {data['archive_entries']} | Bytes: {data['total_uncompressed_bytes']} | "
            f"Screenshots: {data['screenshots']} | NDJSON records: {data['ndjson_records']}"
        )
        lines.append(f"Event types: {data['event_types'] or 'none'}")
        if data.get("zip_integrity"):
            zi = data["zip_integrity"]
            lines.append(
                f"  ZIP CRC integrity: [{zi['status']}] corrupted={zi['corrupted_members']}"
                + (f" error={zi['error']}" if zi.get("error") else "")
            )
        if data.get("screenshot_outliers"):
            lines.append("Screenshot size outliers (> mean + 2 stdev):")
            for s in data["screenshot_outliers"][:10]:
                lines.append(f"  - {s['name']}: {s['bytes']} bytes")
        if data.get("failure_categories"):
            cats = ", ".join(f"{k}={v}" for k, v in data["failure_categories"].items())
            lines.append(f"Failure root-cause hints: {cats}")
        lines.append(f"Actions: {', '.join(data['actions'][:20]) if data['actions'] else 'none'}")
        timing = data.get("action_timing", {})
        if timing.get("timestamp_count"):
            lines.append(
                f"Action timestamps: {timing['timestamp_count']} events, "
                f"span={timing['span_ms']}ms ({timing['first_ms']} -> {timing['last_ms']})"
            )
        if data.get("profile"):
            lines.append("Action profile (top slowest):")
            for p in data["profile"][:10]:
                lines.append(f"  - {p['seconds']:>7.4f}s {p['action']}")
        lines.append(
            f"Network URLs: {data.get('network_url_count', 0)} | "
            f"Non-loopback hosts: {', '.join(data.get('non_loopback_hosts', [])) or 'none'}"
        )
        if data.get("network_methods") or data.get("network_status_classes"):
            lines.append(
                f"  Network methods: {data.get('network_methods', {})} | "
                f"status classes: {data.get('network_status_classes', {})}"
            )
        if data.get("host_verdict"):
            hv = data["host_verdict"]
            lines.append(
                f"  Host allowlist: [{hv['status']}] allowed={hv['allowed_hosts']} "
                f"violations={hv['violations']}"
            )
        for err in data["errors"][:10]:
            lines.append(f"  err: {err}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 8. error-triage
# ---------------------------------------------------------------------------


def _normalize_error_message(msg: str) -> str:
    first_line = (msg or "").strip().splitlines()[0] if (msg or "").strip() else ""
    norm = re.sub(r"0x[0-9a-fA-F]+", "0xADDR", first_line)
    norm = re.sub(r"(?<![A-Za-z0-9_])\d+(?:\.\d+)?", "<N>", norm)
    return norm[:160] or "<no-message>"


_PYTEST_DURATION_RE = re.compile(r"^\s*(?P<secs>\d+(?:\.\d+)?)s\s+(?:call|setup|teardown)\s+(?P<test>\S+)")


def _analyze_error_triage_single(junit_path: Path, top: int = 10) -> dict[str, Any]:
    if not junit_path.exists():
        raise FileNotFoundError(f"Report file does not exist: {junit_path}")
    raw = junit_path.read_text(encoding="utf-8", errors="replace")
    if not raw.strip():
        raise ValueError(f"Report file is empty: {junit_path}")

    # Support pytest.log triage when a .log / non-XML text file is provided
    stripped = raw.lstrip()
    text_lines = raw.splitlines()
    if junit_path.suffix.lower() != ".xml" and not stripped.startswith("<"):
        log_data = _parse_pytest_log_dict(junit_path)
        root_causes = [
            {
                "type": "LogError",
                "normalized_message": e["message"],
                "sample_message": e["sample"],
                "count": e["count"],
                "tests": log_data["failed_tests"],
            }
            for e in log_data["error_frequency"]
        ] + [
            {
                "type": "Warning",
                "normalized_message": w["message"],
                "sample_message": w["sample"],
                "count": w["count"],
                "tests": [],
            }
            for w in log_data["warning_frequency"]
        ]
        root_causes.sort(key=lambda g: (-g["count"], g["type"], g["normalized_message"]))
        slowest: list[dict[str, Any]] = []
        for line in text_lines:
            m = _PYTEST_DURATION_RE.match(line)
            if m:
                try:
                    secs = float(m.group("secs"))
                except ValueError:
                    continue
                slowest.append({"test": m.group("test"), "time": secs})
        slowest.sort(key=lambda c: (-c["time"], c["test"]))
        return {
            "command": "error-triage",
            "source_kind": "pytest-log",
            "file": str(junit_path),
            "totals": {
                "testcases": len(log_data["failed_tests"]),
                "failures": log_data["error_total"],
                "errors": log_data["warning_total"],
                "unique_root_causes": len(root_causes),
            },
            "warning_frequency": log_data["warning_frequency"][:top],
            "error_frequency": log_data["error_frequency"][:top],
            "root_causes": root_causes[:top],
            "all_root_causes": root_causes,
            "slowest_tests": slowest[:top],
        }

    root = ET.fromstring(raw)
    if root.tag == "coverage":
        cov_data = _parse_coverage_xml_dict(junit_path)
        worst = cov_data["worst_covered_files"][:top]
        cov_root_causes = [
            {
                "type": "LowCoverage",
                "normalized_message": f"{f['line_rate_pct']}% covered ({f['missed_count']} missed lines)",
                "sample_message": f["file"],
                "count": f["missed_count"],
                "tests": [f["file"]],
            }
            for f in cov_data["worst_covered_files"]
        ]
        return {
            "command": "error-triage",
            "source_kind": "coverage-xml",
            "file": str(junit_path),
            "totals": {
                "testcases": cov_data["summary"]["file_count"],
                "failures": sum(1 for f in cov_data["files"] if f["line_rate_pct"] < 100.0),
                "errors": 0,
                "unique_root_causes": len(worst),
            },
            "coverage_summary": cov_data["summary"],
            "root_causes": cov_root_causes[:top],
            "all_root_causes": cov_root_causes,
            "slowest_tests": [],
        }

    groups: dict[tuple[str, str], dict[str, Any]] = {}
    all_cases: list[dict[str, Any]] = []
    passing_tests: list[str] = []
    total_failures = 0
    total_errors = 0

    for tc in root.iter("testcase"):
        classname = tc.attrib.get("classname", "")
        name = tc.attrib.get("name", "")
        full_name = f"{classname}::{name}" if classname else name
        try:
            dur = float(tc.attrib.get("time", 0) or 0)
        except ValueError:
            dur = 0.0
        all_cases.append({"test": full_name, "time": dur})
        if not any(len(list(tc.iter(tag))) > 0 for tag in ("failure", "error", "skipped")):
            passing_tests.append(full_name)

        for tag, is_err in (("failure", False), ("error", True)):
            for elem in tc.iter(tag):
                if is_err:
                    total_errors += 1
                else:
                    total_failures += 1
                etype = elem.attrib.get("type", tag.capitalize())
                msg = elem.attrib.get("message", "") or (elem.text or "")
                norm = _normalize_error_message(msg)
                key = (etype, norm)
                g = groups.setdefault(key, {
                    "type": etype,
                    "normalized_message": norm,
                    "sample_message": msg.strip()[:300],
                    "count": 0,
                    "tests": [],
                })
                g["count"] += 1
                if full_name not in g["tests"]:
                    g["tests"].append(full_name)

    root_causes = sorted(
        groups.values(),
        key=lambda g: (-g["count"], g["type"], g["normalized_message"]),
    )
    for rc in root_causes:
        rc["tests"].sort()

    slowest = sorted(all_cases, key=lambda c: (-c["time"], c["test"]))[:top]

    failure_clusters: dict[str, dict[str, Any]] = {}
    for tc in root.iter("testcase"):
        elems = list(tc.iter("failure")) + list(tc.iter("error"))
        if not elems:
            continue
        key = tc.attrib.get("classname") or tc.attrib.get("name") or "<unknown>"
        detail = elems[0].attrib.get("message", "") or (elems[0].text or "")
        cluster = failure_clusters.setdefault(key, {
            "source": key,
            "failure_count": 0,
            "messages": {},
            "tests": [],
        })
        cluster["failure_count"] += len(elems)
        norm = _normalize_error_message(detail)
        cluster["messages"][norm] = cluster["messages"].get(norm, 0) + 1
        name = tc.attrib.get("name", "")
        if name and name not in cluster["tests"]:
            cluster["tests"].append(name)
    clusters_out = []
    for key, cl in failure_clusters.items():
        dominant = sorted(cl["messages"].items(), key=lambda x: (-x[1], x[0]))[:3]
        cl["dominant_messages"] = [{"message": m, "count": c} for m, c in dominant]
        cl.pop("messages", None)
        cl["tests"].sort()
        clusters_out.append(cl)
    clusters_out.sort(key=lambda c: (-c["failure_count"], c["source"]))

    return {
        "command": "error-triage",
        "file": str(junit_path),
        "totals": {
            "testcases": len(all_cases),
            "failures": total_failures,
            "errors": total_errors,
            "unique_root_causes": len(root_causes),
        },
        "root_causes": root_causes[:top],
        "failure_clusters": clusters_out[:top],
        "all_root_causes": root_causes,
        "passing_tests": sorted(passing_tests),
        "slowest_tests": slowest,
    }


_ENV_FINGERPRINT_PATTERNS: tuple[tuple[str, str], ...] = (
    ("python-version", r"python\s*3\.\d+|python version|syntaxerror.*3\.\d+"),
    ("missing-module", r"no module named|modulenotfounderror|importerror"),
    ("os-path", r"filenotfounderror|permissionerror|c:\\|/usr/|no such file or directory"),
    ("locale-tz", r"locale|timezone|tzinfo|unicodedecodeerror|codec can't decode"),
)


def _env_fingerprints(root_causes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for label, pattern in _ENV_FINGERPRINT_PATTERNS:
        hits = [
            rc for rc in root_causes
            if re.search(pattern, str(rc.get("sample_message", "")), flags=re.IGNORECASE)
        ]
        if hits:
            out.append({
                "hint": label,
                "count": sum(h["count"] for h in hits),
                "sample": hits[0]["sample_message"][:200],
            })
    out.sort(key=lambda h: (-h["count"], h["hint"]))
    return out


def _failure_timeline(path: Path) -> list[dict[str, Any]]:
    """Bucket failure timestamps by minute from JUnit XML or pytest logs."""
    buckets: Counter[str] = Counter()
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    if raw.lstrip().startswith("<"):
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            return []
        for tc in root.iter("testcase"):
            if not any(len(list(tc.iter(tag))) > 0 for tag in ("failure", "error")):
                continue
            ts = tc.attrib.get("timestamp", "")
            if len(ts) >= 16:
                buckets[ts[:16]] += 1
    else:
        for line in raw.splitlines():
            if not re.search(r"\b(FAILED|ERROR)\b", line):
                continue
            m = re.search(r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})", line)
            if m:
                buckets[m.group(1)[:16].replace(" ", "T")] += 1
    return [{"minute": k, "failures": v} for k, v in sorted(buckets.items())]


def analyze_error_triage(
    junit_path: Path,
    top: int = 10,
    compare_path: Path | None = None,
    coverage_path: Path | None = None,
) -> dict[str, Any]:
    """Triage a report, optionally comparing root-cause counts and correlating coverage."""
    data = _analyze_error_triage_single(junit_path, top=top)
    data["failure_timeline"] = _failure_timeline(junit_path)
    data["env_fingerprints"] = _env_fingerprints(data.get("all_root_causes", []))
    if coverage_path is not None and coverage_path.exists():
        cov_hints: list[dict[str, Any]] = []
        try:
            cov = _parse_coverage_xml_dict(coverage_path)
            by_file = {f["file"]: f["line_rate_pct"] for f in cov.get("files", [])}
            failing = sorted({
                t for rc in data.get("all_root_causes", []) for t in rc.get("tests", [])
            })
            for test in failing:
                module = test.split("::", 1)[0].replace(".", "/")
                candidates = [
                    rate for name, rate in by_file.items()
                    if name == module + ".py" or name.endswith("/" + module + ".py")
                ]
                if candidates and min(candidates) < 80.0:
                    cov_hints.append({
                        "test": test,
                        "source_candidate": module + ".py",
                        "line_rate_pct": min(candidates),
                    })
        except (ValueError, OSError, ET.ParseError):
            cov_hints = []
        data["coverage_hints"] = cov_hints
    if compare_path is None:
        return data

    baseline = _analyze_error_triage_single(compare_path, top=top)
    baseline_counts = {
        (r["type"], r["normalized_message"]): r["count"]
        for r in baseline.get("all_root_causes", [])
    }
    cur_failing = {
        t for r in data.get("all_root_causes", []) for t in r.get("tests", [])
    }
    base_failing = {
        t for r in baseline.get("all_root_causes", []) for t in r.get("tests", [])
    }
    cur_passing = set(data.get("passing_tests", []))
    base_passing = set(baseline.get("passing_tests", []))
    flaky_hints = sorted((cur_failing & base_passing) | (base_failing & cur_passing))

    cur_timings = {t["test"]: t["time"] for t in data.get("slowest_tests", [])}
    base_timings = {t["test"]: t["time"] for t in baseline.get("slowest_tests", [])}
    slow_test_deltas = [
        {
            "test": name,
            "current_seconds": cur_timings.get(name, 0.0),
            "baseline_seconds": base_timings.get(name, 0.0),
            "delta_seconds": round(cur_timings.get(name, 0.0) - base_timings.get(name, 0.0), 4),
        }
        for name in sorted(set(cur_timings) | set(base_timings))
    ]
    slow_test_deltas.sort(key=lambda d: (-d["delta_seconds"], d["test"]))

    retry_markers: list[dict[str, Any]] = []
    for label, path in (("current", junit_path), ("baseline", compare_path)):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        retry_hits = sum(
            len(re.findall(pattern, text, flags=re.IGNORECASE))
            for pattern in (r"@pytest\.mark\.flaky", r"--reruns\b", r"pytest\.rerun", r"\bretry\b")
        )
        if retry_hits:
            retry_markers.append({"source": label, "file": str(path), "marker_hits": retry_hits})
    current_counts = {
        (r["type"], r["normalized_message"]): r["count"]
        for r in data.get("all_root_causes", [])
    }
    deltas: list[dict[str, Any]] = []
    for key in sorted(set(current_counts) | set(baseline_counts)):
        cur = current_counts.get(key, 0)
        prev = baseline_counts.get(key, 0)
        if cur == prev:
            continue
        rtype, msg = key
        if prev == 0:
            status = "new"
        elif cur == 0:
            status = "resolved"
        elif cur > prev:
            status = "regressed"
        else:
            status = "improved"
        deltas.append({
            "type": rtype,
            "normalized_message": msg,
            "current": cur,
            "baseline": prev,
            "delta": cur - prev,
            "status": status,
        })
    deltas.sort(key=lambda d: (-d["delta"], d["type"], d["normalized_message"]))
    data["comparison"] = {
        "baseline": str(compare_path),
        "regressed_count": sum(1 for d in deltas if d["status"] in ("new", "regressed")),
        "resolved_count": sum(1 for d in deltas if d["status"] in ("resolved", "improved")),
        "deltas": deltas,
        "flaky_hints": flaky_hints,
        "slow_test_deltas": slow_test_deltas,
        "retry_markers": retry_markers,
    }
    return data


def format_error_triage(data: dict[str, Any]) -> str:
    t = data["totals"]
    lines = [
        f"Error Triage: {data['file']}",
        (
            f"Testcases: {t['testcases']} | Failures: {t['failures']} | "
            f"Errors: {t['errors']} | Unique root causes: {t['unique_root_causes']}"
        ),
    ]
    if data["root_causes"]:
        lines.append("Top root causes:")
        for idx, rc in enumerate(data["root_causes"], 1):
            sample_tests = ", ".join(rc["tests"][:5])
            if len(rc["tests"]) > 5:
                sample_tests += f", ... (+{len(rc['tests']) - 5} more)"
            lines.append(
                f"  {idx:>2}. ({rc['count']}x) [{rc['type']}] {rc['normalized_message']} "
                f"| tests: [{sample_tests}]"
            )
    else:
        lines.append("Top root causes: none (all passing)")
    if data.get("failure_clusters"):
        lines.append("Failure clusters by source:")
        for cl in data["failure_clusters"][:10]:
            dom = ", ".join(f"{m['message']}({m['count']}x)" for m in cl["dominant_messages"][:2])
            lines.append(f"  - {cl['source']}: {cl['failure_count']} failures | dominant: {dom}")
    lines.append("Slowest tests:")
    for sc in data["slowest_tests"]:
        lines.append(f"  - {sc['time']:>7.3f}s  {sc['test']}")
    comp = data.get("comparison")
    if comp:
        lines.append(
            f"Comparison vs {comp['baseline']}: "
            f"regressed/new={comp['regressed_count']} resolved/improved={comp['resolved_count']}"
        )
        for d in comp["deltas"][:10]:
            lines.append(f"  {d['status']:>9} {d['current']} vs {d['baseline']} [{d['type']}] {d['normalized_message']}")
        if comp.get("slow_test_deltas"):
            lines.append("Slowest-test regressions:")
            for d in comp["slow_test_deltas"][:5]:
                lines.append(
                    f"  - {d['test']}: +{d['delta_seconds']}s "
                    f"({d['baseline_seconds']}s -> {d['current_seconds']}s)"
                )
        if comp.get("flaky_hints"):
            lines.append(f"  flaky hints: {', '.join(comp['flaky_hints'][:10])}")
        if comp.get("retry_markers"):
            lines.append(f"  retry markers: {comp['retry_markers']}")
    if data.get("coverage_hints"):
        lines.append("Coverage-correlation hints (failing test source under 80%):")
        for h in data["coverage_hints"][:10]:
            lines.append(f"  - {h['test']}: {h['source_candidate']} at {h['line_rate_pct']}%")
    if data.get("failure_timeline"):
        lines.append("Failure-burst timeline (per minute):")
        for t in data["failure_timeline"][:15]:
            lines.append(f"  - {t['minute']}: {t['failures']} failures")
    if data.get("env_fingerprints"):
        lines.append("Environment fingerprint hints:")
        for h in data["env_fingerprints"]:
            lines.append(f"  - {h['hint']} ({h['count']}x): {h['sample']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 9. diff-impact
# ---------------------------------------------------------------------------


def _extract_python_symbols(parsed: ParsedPythonFile) -> list[str]:
    if parsed.tree is None:
        return []
    syms: list[str] = []
    for node in parsed.tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            syms.append(node.name)
        elif isinstance(node, ast.ClassDef):
            syms.append(node.name)
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    syms.append(sub.name)
        elif isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name):
                    syms.append(tgt.id)
    return sorted(set(syms))


def _ast_collect_refs(node: ast.AST) -> set[str]:
    """Collect all identifier-ish references from an AST subtree."""
    refs: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name):
            refs.add(sub.id)
        elif isinstance(sub, ast.Attribute):
            refs.add(sub.attr)
        elif isinstance(sub, ast.Import):
            for a in sub.names:
                refs.update(a.name.split("."))
                if a.asname:
                    refs.add(a.asname)
        elif isinstance(sub, ast.ImportFrom):
            if sub.module:
                refs.update(sub.module.split("."))
            for a in sub.names:
                refs.add(a.name)
                if a.asname:
                    refs.add(a.asname)
    return refs


def _collect_reexports(parsed: ParsedPythonFile) -> set[str]:
    """Names a module re-exports via `from x import y` or `__all__`."""
    if parsed.tree is None:
        return set()
    out: set[str] = set()
    for node in parsed.tree.body:
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name != "*":
                    out.add(alias.asname or alias.name)
        elif isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == "__all__" and isinstance(node.value, (ast.List, ast.Tuple, ast.Set)):
                    for elt in node.value.elts:
                        if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                            out.add(elt.value)
    return out


def _is_fixture_decorator(dec: ast.AST) -> bool:
    if isinstance(dec, ast.Attribute):
        return dec.attr == "fixture" and isinstance(dec.value, ast.Name) and dec.value.id == "pytest"
    if isinstance(dec, ast.Call):
        return _is_fixture_decorator(dec.func)
    if isinstance(dec, ast.Name):
        return dec.id == "fixture"
    return False


def _scan_fixture_definitions(path: Path, root: Path) -> dict[str, dict[str, Any]]:
    """Map fixture name -> {refs, params, line} from a conftest.py file."""
    parsed = parse_python_file(path, root)
    if parsed.error or parsed.tree is None:
        return {}
    result: dict[str, dict[str, Any]] = {}
    for node in parsed.tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not any(_is_fixture_decorator(d) for d in node.decorator_list):
            continue
        params = {a.arg for a in (*node.args.args, *node.args.kwonlyargs)}
        refs = _ast_collect_refs(node) - params
        result[node.name] = {
            "name": node.name,
            "line": node.lineno,
            "file": parsed.rel_path,
            "refs": sorted(refs),
            "params": sorted(params),
        }
    return result


def _scan_injected_fixtures(test_path: Path, root: Path) -> dict[str, set[str]]:
    """Map each test function name -> set of parameter names (potential fixtures)."""
    parsed = parse_python_file(test_path, root)
    if parsed.error or parsed.tree is None:
        return {}
    out: dict[str, set[str]] = {}
    for node in parsed.tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            out[node.name] = {a.arg for a in (*node.args.args, *node.args.kwonlyargs)}
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name.startswith("test_"):
                    out[f"{node.name}.{sub.name}"] = {a.arg for a in (*sub.args.args, *sub.args.kwonlyargs)}
    return out


def _scan_test_references(test_path: Path, root: Path) -> tuple[set[str], dict[str, set[str]], str | None]:
    """Return (file_level_refs, {test_func_name: refs}, parse_error)."""
    parsed = parse_python_file(test_path, root)
    if parsed.error or parsed.tree is None:
        # Token fallback
        tokens = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", parsed.source))
        return tokens, {}, parsed.error

    all_refs = _ast_collect_refs(parsed.tree)
    per_test: dict[str, set[str]] = {}
    for node in parsed.tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            per_test[node.name] = _ast_collect_refs(node)
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name.startswith("test_"):
                    per_test[f"{node.name}.{sub.name}"] = _ast_collect_refs(sub)
    return all_refs, per_test, None


def analyze_diff_impact(
    repo: Path,
    base: str = "HEAD~1",
    include_worktree: bool = False,
    risk: bool = False,
    coverage_path: Path | None = None,
    priority: bool = False,
    test_churn: bool = False,
) -> dict[str, Any]:
    git_root = resolve_git_root(repo)
    if git_root is None:
        raise ValueError(f"Not a git repository: {repo}")
    if not git_has_head(git_root):
        return {
            "command": "diff-impact",
            "repo": str(git_root),
            "base": base,
            "empty_repo": True,
            "changed_files": [],
            "symbol_map": {},
            "impacted_tests": [],
            "unmapped_changed": [],
        }

    changed: set[str] = set()
    diff_proc = run_git(git_root, "diff", "--name-only", f"{base}..HEAD")
    if diff_proc.returncode != 0:
        # Fallback when e.g. HEAD~1 doesn't exist in 1-commit repo
        diff_proc = run_git(git_root, "show", "--pretty=format:", "--name-only", "HEAD")
    if diff_proc.returncode == 0:
        changed.update(line.strip() for line in diff_proc.stdout.splitlines() if line.strip())

    if include_worktree:
        wt = run_git(git_root, "diff", "--name-only")
        if wt.returncode == 0:
            changed.update(line.strip() for line in wt.stdout.splitlines() if line.strip())
        cached = run_git(git_root, "diff", "--cached", "--name-only")
        if cached.returncode == 0:
            changed.update(line.strip() for line in cached.stdout.splitlines() if line.strip())

    changed_sorted = sorted(changed)
    symbol_map: dict[str, list[str]] = {}
    reexport_map: dict[str, list[str]] = {}
    stem_map: dict[str, str] = {}

    for rel in changed_sorted:
        p = git_root / rel
        if p.suffix == ".py" and p.exists():
            parsed = parse_python_file(p, git_root)
            syms = set(_extract_python_symbols(parsed))
            reexports = _collect_reexports(parsed)
            syms.update(reexports)
            symbol_map[rel] = sorted(syms)
            reexport_map[rel] = sorted(reexports)
            stem_map[rel] = p.stem
        else:
            symbol_map[rel] = []
            reexport_map[rel] = []
            stem_map[rel] = Path(rel).stem

    # Collect test files and conftest.py fixtures
    test_files: list[Path] = []
    conftest_files: list[Path] = []
    for _, py_list, _ in [iter_python_files(git_root)]:
        for pyf in py_list:
            rel_p = _rel_posix(pyf, git_root)
            if pyf.name == "conftest.py":
                conftest_files.append(pyf)
            if pyf.name.startswith("test_") or "/tests/" in f"/{rel_p}":
                test_files.append(pyf)

    all_changed_symbols: set[str] = set()
    for ch_file in changed_sorted:
        all_changed_symbols.update(symbol_map.get(ch_file, []))
    all_changed_symbols.update(stem_map.values())

    # Map fixture name -> matched changed files/symbols based on fixture body refs.
    fixture_impacts: list[dict[str, Any]] = []
    fixtures_by_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for cf in sorted(conftest_files, key=lambda p: _rel_posix(p, git_root)):
        for fname, finfo in _scan_fixture_definitions(cf, git_root).items():
            refs = set(finfo["refs"])
            matched_files: set[str] = set()
            matched_syms: set[str] = set()
            for ch_file in changed_sorted:
                ch_syms = set(symbol_map.get(ch_file, []))
                hits = ch_syms & refs
                if hits or stem_map.get(ch_file) in refs:
                    matched_files.add(ch_file)
                    matched_syms.update(hits)
            finfo["matched_changed_files"] = sorted(matched_files)
            finfo["matched_symbols"] = sorted(matched_syms)
            fixtures_by_name[fname].append(finfo)
            if matched_files:
                fixture_impacts.append({
                    "fixture": fname,
                    "conftest": finfo["file"],
                    "line": finfo["line"],
                    "matched_changed_files": sorted(matched_files),
                    "matched_symbols": sorted(matched_syms),
                })
    fixture_impacts.sort(key=lambda f: (f["fixture"], f["conftest"]))

    injected_by_test: dict[str, dict[str, set[str]]] = {}
    for tf in test_files:
        injected_by_test[_rel_posix(tf, git_root)] = _scan_injected_fixtures(tf, git_root)

    impacted: list[dict[str, Any]] = []
    covered_changed: set[str] = set()

    for tf in sorted(test_files, key=lambda p: _rel_posix(p, git_root)):
        tf_rel = _rel_posix(tf, git_root)
        file_refs, per_test_refs, _ = _scan_test_references(tf, git_root)
        matched_syms: set[str] = set()
        matched_files: set[str] = set()
        matched_test_funcs: list[str] = []
        via_fixtures: list[str] = []

        for ch_file in changed_sorted:
            if tf_rel == ch_file:
                matched_files.add(ch_file)
                continue
            syms = set(symbol_map.get(ch_file, []))
            stem = stem_map[ch_file]
            sym_hits = syms & file_refs
            stem_hit = stem in file_refs or Path(ch_file).name in file_refs
            if sym_hits or stem_hit:
                matched_files.add(ch_file)
                matched_syms.update(sym_hits)

        # Fixture injection: a test that requests a fixture inherits the
        # fixture's linkage to changed symbols even if never naming them.
        injections = injected_by_test.get(tf_rel, {})
        for tname, params in injections.items():
            for fname in sorted(params):
                for finfo in fixtures_by_name.get(fname, []):
                    if not finfo["matched_changed_files"]:
                        continue
                    if fname not in via_fixtures:
                        via_fixtures.append(fname)
                    matched_files.update(finfo["matched_changed_files"])
                    matched_syms.update(finfo["matched_symbols"])

        if matched_files:
            covered_changed.update(matched_files)
            target_tokens = matched_syms | {stem_map[f] for f in matched_files}
            for tname, trefs in sorted(per_test_refs.items()):
                if trefs & target_tokens:
                    matched_test_funcs.append(tname)
            # Tests reached only via fixture injection still count.
            for tname, params in sorted(injections.items()):
                if any(p in via_fixtures for p in params) and tname not in matched_test_funcs:
                    matched_test_funcs.append(tname)
            if matched_syms:
                confidence = "high"
            elif via_fixtures or any(symbol_map.get(f) for f in matched_files):
                confidence = "medium"
            else:
                confidence = "low"
            impacted.append({
                "test_file": tf_rel,
                "matched_changed_files": sorted(matched_files),
                "matched_symbols": sorted(matched_syms),
                "matched_test_functions": matched_test_funcs,
                "via_fixtures": via_fixtures,
                "confidence": confidence,
            })

    unmapped = sorted(set(changed_sorted) - covered_changed)
    result: dict[str, Any] = {
        "command": "diff-impact",
        "repo": str(git_root),
        "base": base,
        "empty_repo": False,
        "changed_files": changed_sorted,
        "symbol_map": symbol_map,
        "reexport_map": reexport_map,
        "fixture_impacts": fixture_impacts,
        "impacted_tests": impacted,
        "unmapped_changed": unmapped,
    }

    if risk and not result["empty_repo"]:
        ref_counts: dict[str, int] = defaultdict(int)
        for imp in impacted:
            for sym in imp["matched_symbols"]:
                ref_counts[sym] += 1
        complexity_by_symbol: dict[str, int] = {}
        for ch_file in changed_sorted:
            p = git_root / ch_file
            if not p.exists() or p.suffix != ".py":
                continue
            parsed = parse_python_file(p, git_root)
            if parsed.tree is None:
                continue
            for node in ast.walk(parsed.tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    complexity_by_symbol[node.name] = max(
                        complexity_by_symbol.get(node.name, 0), _score_function_body(node)
                    )
        churn_by_file: dict[str, int] = {}
        for ch_file in changed_sorted:
            cp = run_git(git_root, "rev-list", "--count", "HEAD", "--", ch_file)
            churn_by_file[ch_file] = int(cp.stdout.strip()) if cp.returncode == 0 and cp.stdout.strip().isdigit() else 0
        risk_rows: list[dict[str, Any]] = []
        for ch_file in changed_sorted:
            churn = churn_by_file.get(ch_file, 0)
            for sym in symbol_map.get(ch_file, []):
                cx = complexity_by_symbol.get(sym, 1)
                refs = ref_counts.get(sym, 0)
                score = cx * (1 + refs) * (1 + min(churn, 10))
                risk_rows.append({
                    "symbol": sym,
                    "file": ch_file,
                    "complexity": cx,
                    "test_references": refs,
                    "file_churn_commits": churn,
                    "risk_score": score,
                })
        risk_rows.sort(key=lambda r: (-r["risk_score"], r["file"], r["symbol"]))
        result["symbol_risk"] = risk_rows

    if coverage_path is not None and coverage_path.exists():
        try:
            cov = _parse_coverage_xml_dict(coverage_path)
            cov_by_file = {f["file"]: set(f["missed_lines_sample"]) for f in cov.get("files", [])}
            for ch_file in changed_sorted:
                matches = [
                    missed for name, missed in cov_by_file.items()
                    if name == ch_file or name.endswith("/" + ch_file)
                ]
                if not matches:
                    continue
                missed_all = set().union(*matches)
                p = git_root / ch_file
                if not p.exists() or p.suffix != ".py":
                    result.setdefault("coverage_gaps", []).append({
                        "file": ch_file, "symbol": "<file>", "missed_lines": sorted(missed_all)[:20],
                    })
                    continue
                parsed = parse_python_file(p, git_root)
                if parsed.tree is None:
                    continue
                sym_lines = [
                    (n.name, n.lineno)
                    for n in ast.walk(parsed.tree)
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                ]
                sym_lines.sort(key=lambda x: x[1])
                for idx, (sym, line) in enumerate(sym_lines):
                    end = sym_lines[idx + 1][1] - 1 if idx + 1 < len(sym_lines) else 10**9
                    hit = sorted(m for m in missed_all if line <= m <= end)
                    if hit:
                        result.setdefault("coverage_gaps", []).append({
                            "file": ch_file,
                            "symbol": sym,
                            "line": line,
                            "missed_lines": hit[:20],
                        })
            result["coverage_summary"] = cov.get("summary", {})
        except (ValueError, OSError, ET.ParseError):
            result["coverage_gaps"] = []

    if priority and not result.get("empty_repo"):
        priorities: list[dict[str, Any]] = []
        for imp in impacted:
            files = imp["matched_changed_files"]
            score = (
                10 * len(imp["matched_symbols"])
                + 5 * len(imp["matched_test_functions"])
                + 3 * len(files)
                + (2 * len(imp.get("via_fixtures", [])))
            )
            priorities.append({
                "test_file": imp["test_file"],
                "priority_score": score,
                "matched_symbols": imp["matched_symbols"],
                "matched_changed_files": files,
                "via_fixtures": imp.get("via_fixtures", []),
            })
        priorities.sort(key=lambda p: (-p["priority_score"], p["test_file"]))
        result["test_priorities"] = priorities

    if test_churn and not result.get("empty_repo"):
        churn_ranking: list[dict[str, Any]] = []
        for imp in impacted:
            cp = run_git(git_root, "rev-list", "--count", "HEAD", "--", imp["test_file"])
            commits = int(cp.stdout.strip()) if cp.returncode == 0 and cp.stdout.strip().isdigit() else 0
            churn_ranking.append({
                "test_file": imp["test_file"],
                "test_churn_commits": commits,
                "confidence": imp.get("confidence", "unknown"),
            })
        churn_ranking.sort(key=lambda r: (-r["test_churn_commits"], r["test_file"]))
        result["test_churn_ranking"] = churn_ranking

    return result


def format_diff_impact(data: dict[str, Any]) -> str:
    if data.get("empty_repo"):
        return f"Diff Impact: {data['repo']}\nEmpty repository (no HEAD commits yet)."
    lines = [
        f"Diff Impact: {data['repo']} (base={data['base']})",
        f"Changed files: {len(data['changed_files'])} | Impacted test files: {len(data['impacted_tests'])} | Unmapped: {len(data['unmapped_changed'])}",
    ]
    for f in data["changed_files"]:
        syms = data["symbol_map"].get(f, [])
        rex = data.get("reexport_map", {}).get(f, [])
        lines.append(f"  changed: {f} -> symbols={syms[:12]}" + (f" reexports={rex[:8]}" if rex else ""))
    if data.get("fixture_impacts"):
        lines.append("Fixture impacts:")
        for fi in data["fixture_impacts"]:
            lines.append(
                f"  - {fi['fixture']} ({fi['conftest']}:{fi['line']}): "
                f"files={fi['matched_changed_files']} symbols={fi['matched_symbols']}"
            )
    if data["impacted_tests"]:
        lines.append("Impacted tests:")
        for imp in data["impacted_tests"]:
            fi_note = f" via_fixtures={imp['via_fixtures']}" if imp.get("via_fixtures") else ""
            lines.append(
                f"  - {imp['test_file']}: files={imp['matched_changed_files']} "
                f"symbols={imp['matched_symbols']} tests={imp['matched_test_functions']}{fi_note} "
                f"confidence={imp.get('confidence', 'unknown')}"
            )
    if data.get("symbol_risk") is not None:
        lines.append("Symbol risk (complexity x references x churn):")
        for rr in data["symbol_risk"][:15]:
            lines.append(
                f"  - {rr['risk_score']:>5} {rr['file']}::{rr['symbol']} "
                f"(cx={rr['complexity']} refs={rr['test_references']} churn={rr['file_churn_commits']})"
            )
    if data.get("test_churn_ranking"):
        lines.append("Test churn ranking:")
        for r in data["test_churn_ranking"][:15]:
            lines.append(
                f"  - {r['test_file']}: commits={r['test_churn_commits']} confidence={r['confidence']}"
            )
    if data.get("test_priorities"):
        lines.append("Test execution priority (ranked):")
        for p in data["test_priorities"][:15]:
            lines.append(
                f"  - score={p['priority_score']:>3} {p['test_file']} "
                f"symbols={p['matched_symbols']} files={p['matched_changed_files']}"
            )
    if data.get("coverage_gaps"):
        lines.append("Coverage gaps on changed symbols:")
        for g in data["coverage_gaps"][:15]:
            lines.append(f"  - {g['file']}::{g['symbol']} missed lines {g['missed_lines']}")
    if data["unmapped_changed"]:
        lines.append(f"Unmapped changed files: {', '.join(data['unmapped_changed'])}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 10. offline-audit & env-diag (airgap / workstation readiness)
# ---------------------------------------------------------------------------


_URL_RE = re.compile(r"https?://([A-Za-z0-9.\-:\[\]]+)(?:/[^\s\"'`<>)]*)?")
_LOOPBACK_HOSTS: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1", "0.0.0.0", "ip6-localhost"})


def _is_loopback_host(host: str) -> bool:
    h = host.strip("[]").lower()
    if h in _LOOPBACK_HOSTS:
        return True
    if h == "::1" or h.startswith("::ffff:127."):
        return True
    if h.startswith("127.") or h == "localhost.localdomain":
        return True
    return False


_TELEMETRY_PATTERNS: tuple[tuple[str, str], ...] = (
    ("google-analytics", r"google-analytics|googletagmanager|gtag\("),
    ("sentry", r"sentry(?:\.io|_dsn|[-.]cdn)?"),
    ("datadog", r"datadoghq|datadog"),
    ("statsd", r"statsd|udp://|:\s*8125\b"),
    ("otlp", r":\s*4317\b|opentelemetry"),
)


_CODE_CONFIG_EXTS: frozenset[str] = frozenset({
    ".py", ".sh", ".toml", ".json", ".yml", ".yaml", ".ini", ".cfg", ".gitconfig",
})


def analyze_offline_audit(target: Path, include_docs: bool = False) -> dict[str, Any]:
    if not target.exists():
        raise FileNotFoundError(f"Path does not exist: {target}")

    allowed_exts = set(_CODE_CONFIG_EXTS)
    if include_docs:
        allowed_exts.update({".md", ".txt", ".html"})

    files_to_scan: list[Path] = []
    if target.is_file():
        files_to_scan = [target]
    else:
        for root_str, dirnames, filenames in os.walk(target):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
            root_p = Path(root_str)
            for fname in sorted(filenames):
                fp = root_p / fname
                if fp.suffix.lower() in allowed_exts or fname in ("Dockerfile", "Makefile"):
                    files_to_scan.append(fp)

    base = target.parent if target.is_file() else target
    url_findings: list[dict[str, Any]] = []
    telemetry_findings: list[dict[str, Any]] = []
    for fp in sorted(files_to_scan, key=lambda p: _rel_posix(p, base)):
        rel = _rel_posix(fp, base)
        try:
            text = fp.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        seen_urls: set[str] = set()

        def record_url(url: str, line_no: int) -> None:
            m0 = _URL_RE.search(url)
            if not m0:
                return
            host_port = m0.group(1).strip("[]")
            host = host_port.split(":", 1)[0].lower()
            if _is_loopback_host(host):
                return
            key = (url, line_no)
            if key in seen_urls:
                return
            seen_urls.add(key)
            url_findings.append({"file": rel, "line": line_no, "host": host, "url": url[:160]})

        for lineno, line in enumerate(text.splitlines(), 1):
            for label, pattern in _TELEMETRY_PATTERNS:
                if re.search(pattern, line, flags=re.IGNORECASE):
                    telemetry_findings.append({
                        "file": rel,
                        "line": lineno,
                        "pattern": label,
                        "detail": line.strip()[:160],
                    })
            for m in _URL_RE.finditer(line):
                record_url(m.group(0), lineno)

        # AST pass: reconstruct f-strings / concatenated raw strings split across parts
        if fp.suffix.lower() == ".py":
            try:
                py_tree = ast.parse(text, filename=str(fp))
            except (SyntaxError, ValueError, RecursionError):
                py_tree = None
            if py_tree is not None:
                for node in ast.walk(py_tree):
                    if isinstance(node, ast.JoinedStr):
                        pieces = [
                            v.value for v in node.values
                            if isinstance(v, ast.Constant) and isinstance(v.value, str)
                        ]
                        if pieces:
                            record_url("".join(pieces), getattr(node, "lineno", 0))
                    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
                        left = node.left
                        right = node.right
                        if (
                            isinstance(left, ast.Constant) and isinstance(left.value, str)
                            and isinstance(right, ast.Constant) and isinstance(right.value, str)
                        ):
                            record_url(left.value + right.value, getattr(node, "lineno", 0))

    # External import check on Python files
    imp_data = analyze_imports(target) if (target.is_dir() or target.suffix == ".py") else {"external": []}
    url_findings.sort(key=lambda r: (r["file"], r["line"], r["host"], r["url"]))
    telemetry_findings.sort(key=lambda r: (r["file"], r["line"], r["pattern"]))
    hosts = sorted({u["host"] for u in url_findings})

    return {
        "command": "offline-audit",
        "target": str(target),
        "files_scanned": len(files_to_scan),
        "non_loopback_url_count": len(url_findings),
        "non_loopback_hosts": hosts,
        "external_python_imports": imp_data.get("external", []),
        "telemetry_finding_count": len(telemetry_findings),
        "telemetry_findings": telemetry_findings[:100],
        "url_findings": url_findings[:100],
    }


def format_offline_audit(data: dict[str, Any]) -> str:
    lines = [
        f"Offline Readiness Audit: {data['target']}",
        (
            f"Files scanned: {data['files_scanned']} | "
            f"Non-loopback URLs: {data['non_loopback_url_count']} | "
            f"External Python imports: {len(data['external_python_imports'])}"
        ),
        f"External imports: {', '.join(data['external_python_imports']) or 'none'}",
        f"Non-loopback hosts: {', '.join(data['non_loopback_hosts']) or 'none'}",
        f"Telemetry/DNS endpoint signals: {data.get('telemetry_finding_count', 0)}",
    ]
    for t in data.get("telemetry_findings", [])[:15]:
        lines.append(f"  - {t['file']}:{t['line']} [{t['pattern']}] {t['detail']}")
    for f in data["url_findings"][:25]:
        lines.append(f"  - {f['file']}:{f['line']} [{f['host']}] {f['url']}")
    return "\n".join(lines)


def analyze_env_diag(repo: Path) -> dict[str, Any]:
    git_proc = run_git(repo if repo.exists() else Path.cwd(), "--version")
    git_ver = git_proc.stdout.strip() if git_proc.returncode == 0 else "unavailable"
    git_root = resolve_git_root(repo)
    ops_dir = resolve_ops_dir(repo)
    temp_dir = Path(tempfile.gettempdir())
    env_keys = (
        "TZ",
        "LANG",
        "LC_ALL",
        "PYTHONHASHSEED",
        "PIP_NO_INDEX",
        "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD",
        "PLAYWRIGHT_BROWSERS_PATH",
        "E2E_BASE_REF",
        "NO_COLOR",
    )
    offline_env = {k: os.environ.get(k) for k in env_keys}
    recommended = {
        "PIP_NO_INDEX": "1",
        "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD": "1",
        "TZ": "UTC",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONHASHSEED": "0",
        "NO_COLOR": "1",
    }
    env_diff = [
        {
            "key": k,
            "recommended": v,
            "current": offline_env.get(k),
            "status": "OK" if offline_env.get(k) == v else "DIFF",
        }
        for k, v in sorted(recommended.items())
    ]
    posture: list[dict[str, str]] = []

    def add_check(name: str, ok: bool, detail: str) -> None:
        posture.append({"check": name, "status": "PASS" if ok else "WARN", "detail": detail})

    for var in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        val = os.environ.get(var)
        if not val:
            add_check(var, True, "unset")
            continue
        match = _URL_RE.search(val)
        host = match.group(1).split(":", 1)[0].strip("[]").lower() if match else val.lower()
        add_check(var, _is_loopback_host(host), f"proxy host {host!r}" + ("" if _is_loopback_host(host) else " (external proxy would break airgap)"))

    pw_skip = os.environ.get("PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD")
    add_check(
        "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD",
        pw_skip == "1",
        f"value={pw_skip!r}" + ("" if pw_skip == "1" else " (set to 1 to block browser downloads)"),
    )
    pip_no_index = os.environ.get("PIP_NO_INDEX")
    add_check(
        "PIP_NO_INDEX",
        pip_no_index == "1",
        f"value={pip_no_index!r}" + ("" if pip_no_index == "1" else " (set to 1 to block package downloads)"),
    )
    no_proxy = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
    external_no_proxy = sorted({
        entry.strip().lower()
        for entry in no_proxy.split(",")
        if entry.strip() and not _is_loopback_host(entry.strip().strip("[]"))
    })
    add_check(
        "NO_PROXY",
        not external_no_proxy,
        f"external entries={external_no_proxy}" if external_no_proxy else "loopback-only or unset",
    )

    return {
        "command": "env-diag",
        "python_version": sys.version.split()[0],
        "python_executable": sys.executable,
        "platform": sys.platform,
        "stdlib_module_count": len(STDLIB_MODULES),
        "git_version": git_ver,
        "git_root": str(git_root) if git_root else None,
        "cola_ops_dir": str(ops_dir),
        "temp_dir": str(temp_dir),
        "cwd": str(Path.cwd()),
        "offline_env": offline_env,
        "offline_posture": posture,
        "offline_recommended": recommended,
        "offline_env_diff": env_diff,
    }


def format_env_diag(data: dict[str, Any]) -> str:
    lines = [
        f"Env Diagnostics: Python {data['python_version']} ({data['platform']})",
        f"Git: {data['git_version']} | Root: {data['git_root'] or 'none'}",
        f"Cola Ops Dir: {data['cola_ops_dir']}",
        f"Temp Dir: {data['temp_dir']} | Stdlib modules: {data['stdlib_module_count']}",
        "Offline env vars:",
    ]
    for k, v in sorted(data["offline_env"].items()):
        lines.append(f"  {k}={v!r}")
    lines.append("Offline posture:")
    for chk in data.get("offline_posture", []):
        lines.append(f"  [{chk['status']}] {chk['check']}: {chk['detail']}")
    lines.append("Offline env recommended values (current vs recommended):")
    for d in data.get("offline_env_diff", []):
        lines.append(
            f"  [{d['status']}] {d['key']}: current={d['current']!r} recommended={d['recommended']!r}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 11. selftest
# ---------------------------------------------------------------------------


def _run_cli_captured(argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = main(argv)
    return rc, buf.getvalue()


def run_selftest() -> dict[str, Any]:
    results: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="debugkit-selftest-") as td:
        root = Path(td)
        pkg = root / "pkg"
        tests_dir = root / "tests"
        pkg.mkdir()
        tests_dir.mkdir()

        # Initialize git repo with deterministic local identity
        run_git(root, "init", check=True)
        run_git(root, "config", "user.name", "DebugKit Bot", check=True)
        run_git(root, "config", "user.email", "debugkit@local.invalid", check=True)

        (pkg / "__init__.py").write_text("", encoding="utf-8")
        (pkg / "alpha.py").write_text(
            "import json\n"
            "import subprocess\n"
            "CONFIG = open('/dev/null').read()\n"
            "from . import beta\n\n"
            "def compute_score(x: int) -> int:\n"
            "    if x > 10 and x < 100:\n"
            "        for i in range(x):\n"
            "            if i % 2 == 0:\n"
            "                return i\n"
            "    return beta.helper(x)\n\n"
            "def unused_helper() -> None:\n"
            "    assert True\n"
            "    eval('1+1')\n"
            "    import subprocess as sp\n"
            "    sp.run(['echo', 'hi'], shell=True)\n"
            "    getattr(sp, 'run')(['x'])\n"
            "    __import__('json')\n"
            "    try:\n"
            "        pass\n"
            "    except:\n"
            "        pass\n"
            "    try:\n"
            "        pass\n"
            "    except Exception:\n"
            "        pass\n",
            encoding="utf-8",
        )
        (pkg / "beta.py").write_text(
            "from . import alpha\n\n"
            "def helper(v: int) -> int:\n"
            "    return v + 1\n",
            encoding="utf-8",
        )
        (tests_dir / "test_alpha.py").write_text(
            "from pkg.alpha import compute_score\n\n"
            "def test_compute_score():\n"
            "    assert compute_score(12) == 0\n",
            encoding="utf-8",
        )

        run_git(root, "add", ".", check=True)
        run_git(root, "commit", "-m", "feat: initial package setup", check=True)
        run_git(root, "tag", "v0.1.0", check=True)

        # Second commit for diff-impact & forensics
        (pkg / "alpha.py").write_text(
            (pkg / "alpha.py").read_text(encoding="utf-8")
            + "\ndef extra_fn() -> int:\n    return 42\n",
            encoding="utf-8",
        )
        (pkg / "broken.py").write_text("def bad_syntax(:\n    pass\n", encoding="utf-8")
        run_git(root, "add", ".", check=True)
        run_git(root, "commit", "-m", "wip", check=True)

        # Synthetic traces
        git_trace = root / "git.trace"
        git_trace.write_text(
            "12:00:00.001000 git.c:450 trace: built-in: git status --short\n"
            "12:00:00.002000 run-command.c:654 trace: run_command: git-upload-pack\n",
            encoding="utf-8",
        )

        git_trace2 = root / "git2.trace"
        git_trace2.write_text(
            '12:00:00.100000 1234.5678 run-command.c:100 trace2:child_start: [0,"git","status"]\n'
            '{"event":"version","sid":"1234","time":"2026-12-01T12:00:00Z","data":{"exe":"git"}}\n'
            '{"event":"exit","sid":"1234","time":"2026-12-01T12:00:01Z","data":{"code":0}}\n',
            encoding="utf-8",
        )

        coverage_xml = root / "coverage.xml"
        coverage_xml.write_text(
            '<coverage line-rate="0.5" branch-rate="0.25" lines-covered="1" lines-valid="2" '
            'branches-covered="1" branches-valid="4">\n'
            '  <packages><package name="p"><classes>\n'
            '    <class name="a.py" filename="pkg/a.py" line-rate="0.5" branch-rate="0.25">\n'
            '      <lines><line number="1" hits="1"/><line number="2" hits="0"/></lines>\n'
            '    </class>\n'
            '  </classes></package></packages>\n'
            '</coverage>\n',
            encoding="utf-8",
        )

        pytest_log = root / "pytest.log"
        pytest_log.write_text(
            "2026-12-01T12:00:00 INFO collected 2 items\n"
            "2026-12-01T12:00:01 WARNING DeprecationWarning: legacy config\n"
            "FAILED tests/test_alpha.py::test_compute_score - AssertionError: bad\n",
            encoding="utf-8",
        )

        junit_xml = root / "junit.xml"
        junit_xml.write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<testsuite name="pytest" tests="3" failures="1" errors="1" skipped="0" time="1.5">\n'
            '  <testcase classname="tests.test_a" name="test_ok" time="0.100" />\n'
            '  <testcase classname="tests.test_a" name="test_fail" time="0.900">\n'
            '    <failure type="AssertionError" message="expected 1 got 2">trace</failure>\n'
            '  </testcase>\n'
            '  <testcase classname="tests.test_b" name="test_err" time="0.500">\n'
            '    <error type="RuntimeError" message="boom at 0x1234">trace</error>\n'
            '  </testcase>\n'
            '</testsuite>\n',
            encoding="utf-8",
        )

        pw_zip = root / "trace.zip"
        with zipfile.ZipFile(pw_zip, "w") as zf:
            zf.writestr(
                "0-trace.trace",
                json.dumps({"type": "action", "method": "page.goto", "timestamp": 100.0}) + "\n"
                + json.dumps({"type": "event", "method": "click", "timestamp": 250.5}) + "\n",
            )
            zf.writestr("resources/shot.png", b"\x89PNG\r\n\x1a\n")

        checks: list[tuple[str, list[str], str]] = [
            ("ast-summary", ["ast-summary", str(root), "--write-ops", "--repo", str(root)], "Flagged constructs:"),
            ("ast-summary:security", ["ast-summary", str(pkg / "alpha.py"), "--format", "json"], "shell=True"),
            ("ast-summary:excepts", ["ast-summary", str(pkg / "alpha.py"), "--format", "json"], "bare-except"),
            ("ast-summary:side-effects", ["ast-summary", str(pkg / "alpha.py"), "--format", "json"], "import-time-io"),
            ("complexity", ["complexity", str(pkg), "--write-ops", "--repo", str(root)], "nest="),
            ("imports", ["imports", str(pkg), "--write-ops", "--repo", str(root)], "Cycles detected:"),
            ("imports:chains", ["imports", str(pkg), "--format", "json"], "max_chain_depth"),
            ("deadcode", ["deadcode", str(root), "--write-ops", "--repo", str(root)], "unused_helper"),
            ("git-forensics", ["git-forensics", "--repo", str(root), "--write-ops"], "File ownership"),
            ("git-forensics:stale", ["git-forensics", "--stale-days", "0", "--repo", str(root)], "Stale files"),
            ("bisect-plan", ["bisect-plan", "v0.1.0", "HEAD", "--repo", str(root), "--write-ops"], "git -C"),
            ("bisect-plan:template", ["bisect-plan", "v0.1.0", "HEAD", "--test-template", "python -m pytest -q -k {test}", "--test-expr", "smoke", "--repo", str(root)], "-k smoke"),
            ("bisect-plan:skip", ["bisect-plan", "v0.1.0", "HEAD", "--repo", str(root)], "Skip guidance"),
            ("trace-parse:git", ["trace-parse", str(git_trace), "--write-ops", "--repo", str(root)], "built-in: git status"),
            ("trace-parse:git2", ["trace-parse", str(git_trace2), "--repo", str(root)], "Trace2 events:"),
            ("trace-parse:junit", ["trace-parse", str(junit_xml), "--write-ops", "--repo", str(root)], "junit-xml"),
            ("trace-parse:pw", ["trace-parse", str(pw_zip), "--write-ops", "--repo", str(root)], "Action timestamps:"),
            ("trace-parse:profile", ["trace-parse", str(pw_zip), "--profile", "2", "--repo", str(root)], "Action profile"),
            ("trace-parse:coverage", ["trace-parse", str(coverage_xml), "--repo", str(root)], "coverage-xml"),
            ("trace-parse:log", ["trace-parse", str(pytest_log), "--repo", str(root)], "pytest-log"),
            ("error-triage", ["error-triage", str(junit_xml), "--write-ops", "--repo", str(root)], "AssertionError"),
            ("error-triage:log", ["error-triage", str(pytest_log), "--repo", str(root)], "DeprecationWarning"),
            ("error-triage:compare", ["error-triage", str(junit_xml), "--compare", str(junit_xml), "--repo", str(root)], "Comparison vs"),
            ("diff-impact:risk", ["diff-impact", "v0.1.0", "--risk", "--repo", str(root)], "Symbol risk"),
            ("diff-impact:priority", ["diff-impact", "v0.1.0", "--priority", "--repo", str(root)], "Test execution priority"),
            ("diff-impact", ["diff-impact", "v0.1.0", "--repo", str(root), "--write-ops"], "test_alpha.py"),
            ("offline-audit", ["offline-audit", str(root), "--write-ops", "--repo", str(root)], "Offline Readiness Audit:"),
            ("env-diag", ["env-diag", "--repo", str(root), "--write-ops"], "Offline posture:"),
            ("env-diag:posture", ["env-diag", "--repo", str(root), "--format", "json"], "offline_posture"),
        ]

        for label, argv, needle in checks:
            try:
                rc, out = _run_cli_captured(argv)
                ok = rc == 0 and needle in out
                results.append({
                    "check": label,
                    "status": "PASS" if ok else "FAIL",
                    "returncode": rc,
                    "detail": "ok" if ok else f"missing '{needle}' in output",
                })
            except Exception as exc:
                results.append({
                    "check": label,
                    "status": "FAIL",
                    "returncode": 1,
                    "detail": f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=2)}",
                })

        ops_dir = resolve_ops_dir(root)
        json_files = {p.name for p in ops_dir.glob("*.json")} if ops_dir.exists() else set()
        expected_json = {
            "ast-summary.json",
            "bisect-plan.json",
            "complexity.json",
            "deadcode.json",
            "diff-impact.json",
            "env-diag.json",
            "error-triage.json",
            "git-forensics.json",
            "imports.json",
            "offline-audit.json",
            "trace-parse.json",
        }
        missing_json = sorted(expected_json - json_files)
        results.append({
            "check": "ops-json-artifacts",
            "status": "PASS" if not missing_json else "FAIL",
            "returncode": 0 if not missing_json else 1,
            "detail": (
                f"{len(json_files)} JSON files written in {ops_dir.name}"
                if not missing_json
                else f"missing ops JSONs: {missing_json}"
            ),
        })

    passed = sum(1 for r in results if r["status"] == "PASS")
    failed = sum(1 for r in results if r["status"] != "PASS")
    return {
        "command": "selftest",
        "passed": passed,
        "failed": failed,
        "total": len(results),
        "all_passed": failed == 0,
        "checks": results,
    }


def format_selftest(data: dict[str, Any]) -> str:
    lines = [
        f"DebugKit Selftest v{TOOL_VERSION}: {data['passed']}/{data['total']} PASS, {data['failed']} FAIL"
    ]
    for chk in data["checks"]:
        lines.append(f"  [{chk['status']}] {chk['check']}: {chk['detail']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI dispatch
# ---------------------------------------------------------------------------


def _make_common_parser(suppress_defaults: bool = False) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(add_help=False)
    d = argparse.SUPPRESS if suppress_defaults else None
    p.add_argument(
        "--format",
        choices=("text", "json"),
        default=argparse.SUPPRESS if suppress_defaults else "text",
        help="Stdout output format (default: text).",
    )
    p.add_argument(
        "--write-ops",
        action="store_true",
        default=argparse.SUPPRESS if suppress_defaults else False,
        help="Write indented JSON artifact under $(git rev-parse --git-path cola-ops).",
    )
    p.add_argument(
        "--ops-dir",
        default=d,
        help="Override ops directory for --write-ops.",
    )
    p.add_argument(
        "--json-out",
        default=d,
        help="Write indented JSON artifact to an explicit path.",
    )
    p.add_argument(
        "--repo",
        default=d,
        help="Git repository path (defaults to target path or CWD).",
    )
    return p


def build_parser() -> argparse.ArgumentParser:
    root_common = _make_common_parser(suppress_defaults=True)
    sub_common = _make_common_parser(suppress_defaults=False)

    ap = argparse.ArgumentParser(
        prog="debugkit",
        parents=[root_common],
        description="Offline Python stdlib codebase debugging & analysis toolkit.",
    )
    ap.add_argument("--version", action="version", version=f"debugkit {TOOL_VERSION}")
    sub = ap.add_subparsers(dest="command", required=True)

    p_ast = sub.add_parser("ast-summary", parents=[sub_common], help="Summarize Python AST counts, symbols, and risky constructs.")
    p_ast.add_argument("path", help="Python file or directory to scan.")
    p_ast.add_argument("--mutation-hints", action="store_true", help="Flag comparisons/boolean ops as mutation-test candidates.")
    p_ast.add_argument("--decorator-audit", action="store_true", help="Flag decorators evaluated at import time.")
    p_ast.add_argument("--comprehension-audit", action="store_true", help="Flag comprehensions with calls or nested comprehensions.")

    p_cmp = sub.add_parser("complexity", parents=[sub_common], help="Rank functions by cyclomatic-ish AST complexity.")
    p_cmp.add_argument("path", help="Python file or directory to scan.")
    p_cmp.add_argument("--threshold", type=int, default=10, help="Highlight functions at or above score (default: 10).")
    p_cmp.add_argument("--top", type=int, default=25, help="Max ranked functions to include (0=all).")
    p_cmp.add_argument("--churn", action="store_true", help="Weight file hotspots by local git commit churn.")
    p_cmp.add_argument("--coverage", default=None, help="Cobertura coverage.xml to annotate ranked functions.")

    p_imp = sub.add_parser("imports", parents=[sub_common], help="Build local import graph, detect cycles, classify stdlib vs external.")
    p_imp.add_argument("path", help="Python file or directory to scan.")
    p_imp.add_argument("--layers", default=None, help="Comma-separated package prefixes, high level first.")
    p_imp.add_argument("--cost", action="store_true", help="Rank modules by import-time work heuristic.")

    p_dead = sub.add_parser("deadcode", parents=[sub_common], help="Find defined-but-unreferenced top-level functions/classes (heuristic).")
    p_dead.add_argument("path", help="Python file or directory to scan.")
    p_dead.add_argument("--include-tests", action="store_true", help="Also scan test_* symbols inside test files.")

    p_git = sub.add_parser("git-forensics", parents=[sub_common], help="Analyze local git churn, bus factor, commit quality, and large blobs.")
    p_git.add_argument("base", nargs="?", default=None, help="Optional base revision (analyzes <base>..HEAD).")
    p_git.add_argument("--max-commits", type=int, default=500, help="Max commits to inspect (default: 500).")
    p_git.add_argument("--top", type=int, default=15, help="Top N rows per table (default: 15).")
    p_git.add_argument("--stale-days", type=int, default=90, help="Stale-file age threshold (default: 90).")
    p_git.add_argument("--trend-window", type=int, default=10, help="Commits per trend window (default: 10).")
    p_git.add_argument("--overlap", action="store_true", help="Report multi-author files and handoff hotspots.")
    p_git.add_argument("--exit-risk", action="store_true", help="Report author exit-risk signals (revert streaks, stalled hot files).")
    p_git.add_argument("--blob-risk", action="store_true", help="Flag large historical blobs by tracked path.")
    p_git.add_argument("--blob-threshold", type=int, default=100000, help="Blob-risk byte threshold (default: 100000).")
    p_git.add_argument("--decay", action="store_true", help="Score file-age decay risk (older + low churn).")
    p_git.add_argument("--pairing", action="store_true", help="Report author pairs sharing files.")
    p_git.add_argument("--size-dist", action="store_true", help="Commit changed-lines histogram with median/p95.")

    p_bis = sub.add_parser("bisect-plan", parents=[sub_common], help="Print a safe git bisect runbook with Python test templates.")
    p_bis.add_argument("good", help="Known-good revision.")
    p_bis.add_argument("bad", help="Known-bad revision.")
    p_bis.add_argument("--test-expr", default=None, help="Optional pytest target/expression for template.")
    p_bis.add_argument(
        "--test-template",
        default=None,
        help="Custom bisect test command with a {test} or {target} placeholder.",
    )

    p_tr = sub.add_parser("trace-parse", parents=[sub_common], help="Parse GIT_TRACE, JUnit XML, Cobertura coverage.xml, pytest.log, or Playwright trace ZIP.")
    p_tr.add_argument("file", help="Trace or log file path.")
    p_tr.add_argument(
        "--kind",
        choices=(
            "auto", "git-trace", "git-trace2", "junit",
            "playwright-zip", "coverage-xml", "pytest-log",
        ),
        default="auto",
    )
    p_tr.add_argument("--profile", type=int, default=10, help="Top-N slowest actions/tests profile (default: 10).")
    p_tr.add_argument("--allow-hosts", default=None, help="Comma-separated non-loopback hosts allowed in Playwright traces.")
    p_tr.add_argument("--screenshot-outliers", action="store_true", help="Report oversized Playwright screenshots.")
    p_tr.add_argument("--integrity", action="store_true", help="Validate Playwright trace ZIP CRC/checksums.")

    p_err = sub.add_parser("error-triage", parents=[sub_common], help="Group JUnit XML failures/errors by root cause and rank slowest tests.")
    p_err.add_argument("junit_xml", help="Path to JUnit XML report.")
    p_err.add_argument("--top", type=int, default=10, help="Max root causes / slowest tests (default: 10).")
    p_err.add_argument("--compare", default=None, help="Baseline report to compare root-cause counts against.")
    p_err.add_argument("--coverage", default=None, help="Optional Cobertura coverage.xml for failing-test coverage hints.")

    p_dif = sub.add_parser("diff-impact", parents=[sub_common], help="Map git diff changed Python symbols to referencing tests.")
    p_dif.add_argument("base", nargs="?", default="HEAD~1", help="Base git ref (default: HEAD~1).")
    p_dif.add_argument("--include-worktree", action="store_true", help="Include uncommitted staged/unstaged changes.")
    p_dif.add_argument("--risk", action="store_true", help="Rank changed symbols by complexity x references x churn.")
    p_dif.add_argument("--coverage", default=None, help="Optional Cobertura coverage.xml for changed-symbol coverage gaps.")
    p_dif.add_argument("--priority", action="store_true", help="Rank impacted tests by execution priority.")
    p_dif.add_argument("--test-churn", action="store_true", help="Rank referencing tests by their own git churn.")

    p_off = sub.add_parser("offline-audit", parents=[sub_common], help="Scan code/configs for non-loopback URLs and external imports.")
    p_off.add_argument("path", help="File or directory to audit.")
    p_off.add_argument("--include-docs", action="store_true", help="Also scan .md/.txt/.html documentation files.")

    sub.add_parser("env-diag", parents=[sub_common], help="Inspect local Python/git/cola-ops/offline environment state.")

    sub.add_parser("selftest", parents=[sub_common], help="Run self-contained throwaway verification across all subcommands.")

    return ap


def _emit_result(
    args: argparse.Namespace,
    payload: dict[str, Any],
    formatter: Any,
    ops_anchor: Path,
) -> None:
    written_paths: list[str] = []
    if getattr(args, "write_ops", False):
        ops_dir = resolve_ops_dir(ops_anchor, getattr(args, "ops_dir", None))
        out_path = write_json_artifact(ops_dir / f"{payload['command']}.json", payload)
        written_paths.append(str(out_path))
    if getattr(args, "json_out", None):
        out_path = write_json_artifact(Path(args.json_out), payload)
        written_paths.append(str(out_path))

    if getattr(args, "format", "text") == "json":
        print(json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True))
    else:
        print(formatter(payload))
        for wp in written_paths:
            print(f"[ops-json] {wp}")


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    cmd = args.command

    try:
        if cmd == "ast-summary":
            target = Path(args.path)
            payload = analyze_ast_summary(
                target,
                mutation_hints=args.mutation_hints,
                decorator_audit=args.decorator_audit,
                comprehension_audit=args.comprehension_audit,
            )
            _emit_result(args, payload, format_ast_summary, Path(args.repo) if args.repo else target)
            return 0

        if cmd == "complexity":
            target = Path(args.path)
            payload = analyze_complexity(
                target,
                threshold=args.threshold,
                top=args.top,
                churn=args.churn,
                coverage_path=Path(args.coverage) if args.coverage else None,
            )
            _emit_result(args, payload, format_complexity, Path(args.repo) if args.repo else target)
            return 0

        if cmd == "imports":
            target = Path(args.path)
            layers = [p.strip() for p in args.layers.split(",") if p.strip()] if args.layers else None
            payload = analyze_imports(target, layers=layers, cost=args.cost)
            _emit_result(args, payload, format_imports, Path(args.repo) if args.repo else target)
            return 0

        if cmd == "deadcode":
            target = Path(args.path)
            payload = analyze_deadcode(target, include_tests=args.include_tests)
            _emit_result(args, payload, format_deadcode, Path(args.repo) if args.repo else target)
            return 0

        if cmd == "git-forensics":
            repo = Path(args.repo) if args.repo else Path.cwd()
            payload = analyze_git_forensics(
                repo,
                base=args.base,
                max_commits=args.max_commits,
                top=args.top,
                stale_days=args.stale_days,
                trend_window=args.trend_window,
                overlap=args.overlap,
                exit_risk=args.exit_risk,
                blob_risk=args.blob_risk,
                blob_threshold=args.blob_threshold,
                decay=args.decay,
                pairing=args.pairing,
                size_dist=args.size_dist,
            )
            _emit_result(args, payload, format_git_forensics, repo)
            return 0

        if cmd == "bisect-plan":
            repo = Path(args.repo) if args.repo else Path.cwd()
            payload = build_bisect_plan(
                repo, good=args.good, bad=args.bad,
                test_expr=args.test_expr, test_template=args.test_template,
            )
            _emit_result(args, payload, format_bisect_plan, repo)
            return 0

        if cmd == "trace-parse":
            fpath = Path(args.file)
            allowed = [h.strip() for h in args.allow_hosts.split(",") if h.strip()] if args.allow_hosts else None
            payload = analyze_trace_parse(
                fpath,
                kind=args.kind,
                profile=args.profile,
                allow_hosts=allowed,
                screenshot_outliers=args.screenshot_outliers,
                integrity=args.integrity,
            )
            _emit_result(args, payload, format_trace_parse, Path(args.repo) if args.repo else fpath)
            return 0

        if cmd == "error-triage":
            jpath = Path(args.junit_xml)
            baseline = Path(args.compare) if args.compare else None
            payload = analyze_error_triage(
                jpath,
                top=args.top,
                compare_path=baseline,
                coverage_path=Path(args.coverage) if args.coverage else None,
            )
            _emit_result(args, payload, format_error_triage, Path(args.repo) if args.repo else jpath)
            return 0

        if cmd == "diff-impact":
            repo = Path(args.repo) if args.repo else Path.cwd()
            payload = analyze_diff_impact(
                repo,
                base=args.base,
                include_worktree=args.include_worktree,
                risk=args.risk,
                coverage_path=Path(args.coverage) if args.coverage else None,
                priority=args.priority,
                test_churn=args.test_churn,
            )
            _emit_result(args, payload, format_diff_impact, repo)
            return 0

        if cmd == "offline-audit":
            target = Path(args.path)
            payload = analyze_offline_audit(target, include_docs=args.include_docs)
            _emit_result(args, payload, format_offline_audit, Path(args.repo) if args.repo else target)
            return 0

        if cmd == "env-diag":
            repo = Path(args.repo) if args.repo else Path.cwd()
            payload = analyze_env_diag(repo)
            _emit_result(args, payload, format_env_diag, repo)
            return 0

        if cmd == "selftest":
            payload = run_selftest()
            _emit_result(args, payload, format_selftest, Path(args.repo) if args.repo else Path.cwd())
            return 0 if payload["all_passed"] else 1

    except (FileNotFoundError, IsADirectoryError, ValueError, ET.ParseError, zipfile.BadZipFile, RuntimeError) as exc:
        err_payload = {"command": cmd, "error": f"{type(exc).__name__}: {exc}"}
        if getattr(args, "format", "text") == "json":
            print(json.dumps(err_payload, indent=2, ensure_ascii=False, sort_keys=True))
        else:
            print(f"[debugkit error] {cmd}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
