#!/usr/bin/env python3
"""Three-input migration pipeline.

Inputs:  MASTER.md  +  SETUP.xlsx  +  tests/*.py
Output:  dist/ bundle (guide, spreadsheet, tests, manifest, checksums, bundles.zip)

Pure Python stdlib. No network. No shell utilities. Copy dist/ to any machine.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for c in iter(lambda: f.read(65536), b""):
            h.update(c)
    return h.hexdigest()


def inputs(root: Path) -> list[Path]:
    out = []
    for name in ("MASTER.md", "SETUP.xlsx"):
        p = root / name
        if p.exists():
            out.append(p)
    out.extend(sorted((root / "tests").glob("test_*.py")))
    return out


def build(root: Path, dist: Path) -> dict:
    dist.mkdir(parents=True, exist_ok=True)
    (dist / "tests").mkdir(exist_ok=True)
    copied = []
    for p in inputs(root):
        rel = p.relative_to(root)
        target = dist / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
        copied.append(rel.as_posix())

    for tool in ("build_xlsx.py", "pipeline.py"):
        src = root / "tools" / tool
        if src.exists():
            shutil.copy2(src, dist / tool)
    if (root / "playwright-offline-e2e").exists():
        shutil.copytree(root / "playwright-offline-e2e", dist / "playwright-offline-e2e", dirs_exist_ok=True)

    manifest = {
        "schema": "mega-e2e-bundle/1.0",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source_root": str(root),
        "file_count": len(copied),
        "files": [{"path": c, "sha256": sha256(dist / c), "bytes": (dist / c).stat().st_size} for c in copied],
        "env_recommendations": {
            "PIP_NO_INDEX": "1",
            "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD": "1",
            "PLAYWRIGHT_BROWSERS_PATH": "/opt/pw-browsers",
            "PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH": "/opt/chrome-for-testing/chrome-linux64/chrome",
            "PW_TEST_HTML_REPORT_OPEN": "never",
            "TZ": "UTC", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "PYTHONHASHSEED": "0",
        },
    }
    (dist / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    lines = [f"{f['sha256']}  {f['path']}" for f in manifest["files"]]
    (dist / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    with zipfile.ZipFile(dist / "bundle.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(dist.rglob("*")):
            if p.is_file() and p.name != "bundle.zip":
                z.write(p, p.relative_to(dist).as_posix())
    return manifest


def verify(dist: Path) -> bool:
    m = json.loads((dist / "manifest.json").read_text(encoding="utf-8"))
    for f in m["files"]:
        p = dist / f["path"]
        if not p.exists() or sha256(p) != f["sha256"]:
            return False
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--dist", default=str(ROOT / "dist"))
    args = ap.parse_args()
    m = build(Path(args.root), Path(args.dist))
    ok = verify(Path(args.dist))
    print(json.dumps({"files": m["file_count"], "verify": "PASS" if ok else "FAIL",
                      "dist": args.dist}, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
