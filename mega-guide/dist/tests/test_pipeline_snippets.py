"""Copy-paste snippet library: three-input migration pipeline."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def snippet_manifest(root: Path, inputs: list[Path]) -> dict:
    return {
        "generator": "mega-e2e-guide/tools/pipeline.py",
        "inputs": [{"path": str(p.relative_to(root)), "sha256": sha256(p), "bytes": p.stat().st_size} for p in inputs],
        "outputs": [],
    }


def test_manifest_deterministic(tmp_path):
    a = tmp_path / "a.md"; a.write_text("hello", encoding="utf-8")
    m1 = snippet_manifest(tmp_path, [a])
    m2 = snippet_manifest(tmp_path, [a])
    assert m1 == m2


def test_manifest_json_roundtrip(tmp_path):
    a = tmp_path / "a.md"; a.write_text("hello", encoding="utf-8")
    m = snippet_manifest(tmp_path, [a])
    assert json.loads(json.dumps(m)) == m
