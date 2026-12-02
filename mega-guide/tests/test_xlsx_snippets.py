"""Copy-paste snippet library: read/verify the pure-stdlib XLSX."""
from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

XLSX = Path(__file__).resolve().parent.parent / "SETUP.xlsx"


def snippet_sheet_names(path: Path) -> list[str]:
    import re
    with zipfile.ZipFile(path) as z:
        wb = z.read("xl/workbook.xml").decode("utf-8")
    return re.findall(r'<sheet name="([^"]+)"', wb)


def snippet_sheet_rows(path: Path, index: int) -> list[str]:
    import re
    with zipfile.ZipFile(path) as z:
        xml = z.read(f"xl/worksheets/sheet{index}.xml").decode("utf-8")
    return re.findall(r'<t[^>]*>(.*?)</t>', xml)


def test_xlsx_exists():
    assert XLSX.exists(), "run tools/build_xlsx.py first"


def test_xlsx_not_corrupt():
    with zipfile.ZipFile(XLSX) as z:
        assert z.testzip() is None


def test_sheet_names():
    names = snippet_sheet_names(XLSX)
    assert "EnvVars" in names and "ChromeFlags" in names and "Checklist" in names
    assert len(names) >= 8


def test_checklist_has_100_rows():
    rows = snippet_sheet_rows(XLSX, 8)
    assert any("100" in r for r in rows)
