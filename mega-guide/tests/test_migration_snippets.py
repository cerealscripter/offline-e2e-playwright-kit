"""Copy-paste snippet library: portability / migration checks."""
from __future__ import annotations

import os
import shutil
from pathlib import Path


def snippet_copy_bundle(src: Path, dst: Path) -> list[str]:
    dst.mkdir(parents=True, exist_ok=True)
    copied = []
    for item in sorted(src.rglob("*")):
        if item.is_file() and "__pycache__" not in item.parts:
            rel = item.relative_to(src)
            target = dst / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
            copied.append(str(rel))
    return copied


def sniff_environment() -> dict:
    return {
        "os": os.name,
        "python": os.sys.version.split()[0],
        "cwd": os.getcwd(),
        "has_git": shutil.which("git") is not None,
    }


def test_copy_bundle_roundtrip(tmp_path):
    src = tmp_path / "src"; src.mkdir()
    (src / "MASTER.md").write_text("# guide", encoding="utf-8")
    (src / "tests").mkdir()
    (src / "tests" / "test_x.py").write_text("def test_x(): pass", encoding="utf-8")
    dst = tmp_path / "dst"
    copied = snippet_copy_bundle(src, dst)
    assert "MASTER.md" in copied and str(Path("tests") / "test_x.py") in copied
    assert (dst / "MASTER.md").read_text(encoding="utf-8") == "# guide"


def test_env_sniff():
    e = sniff_environment()
    assert "python" in e and "has_git" in e
