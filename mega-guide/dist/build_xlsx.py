#!/usr/bin/env python3
"""Pure-stdlib XLSX writer. No openpyxl, no network, no external tools.

Writes SETUP.xlsx with multiple sheets from embedded structured data.
The XLSX is a ZIP of OOXML parts with inline strings.
"""
from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "SETUP.xlsx"


def esc(v: object) -> str:
    return (str(v).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def col(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def sheet_xml(name: str, rows: list[list[object]]) -> str:
    parts = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
             '<sheetData>']
    for ri, row in enumerate(rows, 1):
        parts.append(f'<row r="{ri}">')
        for ci, val in enumerate(row, 1):
            ref = f"{col(ci)}{ri}"
            parts.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{esc(val)}</t></is></c>')
        parts.append('</row>')
    parts.append('</sheetData></worksheet>')
    return "".join(parts)


SHEETS: dict[str, list[list[object]]] = {
    "Overview": [
        ["Item", "Value", "Notes"],
        ["Guide", "Offline E2E Development, Analysis & Insight Mega Setup", "Single source of truth is MASTER.md"],
        ["Target", "Airgapped Linux x86-64 VM + system Chrome", "No WAN at runtime"],
        ["Host tooling", "Python 3 + git", "No sh/awk/sed/grep/jq/curl inside VM"],
        ["Browser", "Chrome for Testing (pinned)", "PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH or --chrome-path"],
        ["Inputs", "MASTER.md + SETUP.xlsx + tests/*.py", "Three-input pipeline"],
        ["Outputs", "dist/ bundle + report.html + manifest.json", "Portable to another environment"],
        ["Safety", "No Firefox/Edge/IE, no WSL, no DA-Ubuntu", "Chrome only"],
    ],
    "EnvVars": [
        ["Variable", "Value", "Scope", "Required", "Rationale"],
        ["PIP_NO_INDEX", "1", "install", "yes", "Forbid PyPI, wheels only"],
        ["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD", "1", "install", "yes", "No browser download"],
        ["PLAYWRIGHT_BROWSERS_PATH", "/opt/pw-browsers", "runtime", "no", "Fixed local cache"],
        ["PW_TEST_HTML_REPORT_OPEN", "never", "runtime", "yes", "No browser auto-open"],
        ["TZ", "UTC", "runtime", "yes", "Deterministic time"],
        ["LANG", "C.UTF-8", "runtime", "yes", "Deterministic locale"],
        ["LC_ALL", "C.UTF-8", "runtime", "yes", "Deterministic collation"],
        ["PYTHONHASHSEED", "0", "runtime", "yes", "Stable set/dict order"],
        ["NO_COLOR", "1", "runtime", "no", "Clean logs"],
        ["E2E_BASE_REF", "HEAD~1", "runtime", "no", "Changed-code baseline"],
        ["NO_PROXY", "localhost,127.0.0.1,::1", "runtime", "yes", "Keep loopback direct"],
        ["HTTP_PROXY", "", "runtime", "no", "Never public proxy"],
        ["HTTPS_PROXY", "", "runtime", "no", "Never public proxy"],
        ["CHROME_BIN", "/opt/chrome-for-testing/chrome-linux64/chrome", "runtime", "no", "Binary override"],
        ["PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH", "/opt/chrome-for-testing/chrome-linux64/chrome", "runtime", "no", "Pinned Chrome for Testing binary"],
        ["PLAYWRIGHT_BROWSERS_PATH", "/opt/pw-browsers", "runtime", "no", "Chrome for Testing cache root"],
    ],
    "ChromeFlags": [
        ["Flag", "Category", "Effect", "Keep"],
        ["--no-first-run", "determinism", "Skip first-run dialog", "yes"],
        ["--no-default-browser-check", "determinism", "Skip default-browser prompt", "yes"],
        ["--disable-background-networking", "offline", "Kill background requests", "yes"],
        ["--disable-component-update", "offline", "No component downloads", "yes"],
        ["--disable-client-side-phishing-detection", "offline", "No reputation lookups", "yes"],
        ["--disable-sync", "offline", "No account sync", "yes"],
        ["--disable-extensions", "determinism", "No surprise extensions", "yes"],
        ["--disable-dev-shm-usage", "container", "Avoid /dev/shm exhaustion", "yes"],
        ["--no-sandbox", "container", "Root-safe launch", "root only"],
        ["--force-color-profile=srgb", "determinism", "Stable screenshot colors", "yes"],
        ["--host-resolver-rules=MAP * 0.0.0.0, EXCLUDE localhost", "offline", "DNS-level offlining", "yes"],
        ["--disable-web-security", "forbidden", "Hides real bugs", "NO"],
    ],
    "PytestFlags": [
        ["Flag", "Purpose", "Default"],
        ["-ra", "Summary of all outcomes", "yes"],
        ["--strict-markers", "Unknown markers are errors", "yes"],
        ["--strict-config", "Config typos are errors", "yes"],
        ["--tb=short", "Compact tracebacks", "yes"],
        ["--durations=15", "Show 15 slowest tests", "yes"],
        ["--browser=chrome", "System Chrome", "yes"],
        ["--browser-channel=chrome", "Avoid browser download", "yes"],
        ["--video=on", "Record video", "yes"],
        ["--screenshot=only-on-failure", "Screenshot policy", "yes"],
        ["--trace=retain-on-failure", "Trace policy", "yes"],
        ["--junitxml=artifacts/junit.xml", "Machine-readable results", "yes"],
        ["--html=artifacts/report.html", "Self-contained HTML report", "yes"],
        ["--cov=.", "Coverage measurement", "yes"],
        ["--timeout=60", "Per-test timeout", "yes"],
        ["-n 4 --dist=loadscope", "Parallel workers", "optional"],
    ],
    "Actions": [
        ["Category", "Action", "Subcommand", "Shortcut", "Safety"],
        ["Analytics", "LOC selected file", "loc", "Ctrl+Alt+L", "read-only"],
        ["Analytics", "Language breakdown", "langstats", "", "read-only"],
        ["Analytics", "Largest files", "largest", "", "read-only"],
        ["Churn", "Churn 30 days", "churn30", "Ctrl+Alt+C", "read-only"],
        ["Churn", "Hotspots", "hotspots", "Ctrl+Alt+H", "read-only"],
        ["Authors", "Contributors", "contributors", "Ctrl+Alt+A", "read-only"],
        ["Insights", "TODO scan", "todos", "Ctrl+Alt+T", "read-only"],
        ["Insights", "Secret scan", "secrets", "", "read-only"],
        ["Repo", "Object size", "objectsize", "Ctrl+Alt+R", "read-only"],
        ["Observability", "Health snapshot", "health_snapshot", "Ctrl+Alt+Shift+R", "read-only"],
        ["Observability", "Event log", "events_log", "Ctrl+Alt+Shift+L", "local write"],
        ["Observability", "Span start", "span_start", "Ctrl+Alt+Shift+S", "local write"],
        ["Utility", "Stage all and commit", "commit_stage_all", "Shift+Alt+S", "confirm"],
        ["Utility", "Soft undo", "undo_soft", "", "confirm"],
        ["Utility", "Reset to upstream", "reset_hard", "", "confirm"],
    ],
    "Tests": [
        ["File", "Focus", "Fixture", "Marker", "Offline"],
        ["test_repo_scan.py", "Route inventory", "page", "repo", "yes"],
        ["test_code_changes.py", "Changed-code impact", "base_url", "changes", "yes"],
        ["test_offline_guard_snippets.py", "Network abort rules", "context", "offline", "yes"],
        ["test_health_snippets.py", "Console/pageerror capture", "page", "e2e", "yes"],
        ["test_cdp_snippets.py", "CDP attach", "browser", "e2e", "yes"],
        ["test_gitcola_snippets.py", "guitool config parsing", "none", "unit", "yes"],
        ["test_pipeline_snippets.py", "Bundle generation", "tmp_path", "unit", "yes"],
        ["test_xlsx_snippets.py", "XLSX read/write", "tmp_path", "unit", "yes"],
        ["test_migration_snippets.py", "Portability checks", "tmp_path", "unit", "yes"],
    ],
    "Risks": [
        ["Risk", "Impact", "Mitigation", "Owner", "Status"],
        ["WAN leak", "Data exfiltration", "Resolver rules + route abort + offline mode", "platform", "controlled"],
        ["Browser download", "Install failure", "SKIP_BROWSER_DOWNLOAD + staged wheels", "platform", "controlled"],
        ["gitk exec failure", "History viewer broken", "Quoted absolute path", "desktop", "controlled"],
        ["Non-Python tools", "Portability failure", "Python-only actions", "desktop", "controlled"],
        ["Flaky timing", "False failures", "TZ/locale/reduced-motion pinned", "qa", "controlled"],
        ["Secret in artifacts", "Disclosure", "Restrict artifacts dir, no tokens in fixtures", "security", "watch"],
        ["Provider limit", "Agent stoppage", "Local deterministic build scripts", "coordinator", "mitigated"],
    ],
    "Checklist": [
        ["#", "Item", "Done"],
        *[[str(i), f"Verification step {i}", ""] for i in range(1, 101)],
    ],
}


def build() -> None:
    names = list(SHEETS)
    content_types = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
        '<Default Extension="xml" ContentType="application/xml"/>',
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
    ]
    for i in range(1, len(names) + 1):
        content_types.append(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
    content_types.append('</Types>')

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    wb = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
          '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>']
    rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
    for i, name in enumerate(names, 1):
        wb.append(f'<sheet name="{esc(name)}" sheetId="{i}" r:id="rId{i}"/>')
        rels.append(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>')
    wb.append('</sheets></workbook>')
    rels.append(f'<Relationship Id="rId{len(names)+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>')
    rels.append('</Relationships>')

    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="1"><fill><patternFill patternType="none"/></fill></fills>'
        '<borders count="1"><border/></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
        '</styleSheet>'
    )

    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "".join(content_types))
        z.writestr("_rels/.rels", root_rels)
        z.writestr("xl/workbook.xml", "".join(wb))
        z.writestr("xl/_rels/workbook.xml.rels", "".join(rels))
        z.writestr("xl/styles.xml", styles)
        for i, name in enumerate(names, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", sheet_xml(name, SHEETS[name]))
    print(f"wrote {OUT} with {len(names)} sheets")


if __name__ == "__main__":
    build()
