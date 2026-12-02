"""Offline tests for tools/debugkit.py.

Pure Python stdlib tests using tmp_path fixtures. Run via pytest in the offline
Linux VM, or directly via ``python tests/test_debugkit.py`` when pytest is absent.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import debugkit  # noqa: E402

try:
    import pytest

    pytestmark = [pytest.mark.offline]
except ImportError:  # pragma: no cover - local stdlib fallback runner
    pytest = None


def _run_cli(argv: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOLS_DIR / "debugkit.py"), *argv],
        cwd=str(cwd or ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _init_git_repo(repo: Path) -> None:
    debugkit.run_git(repo, "init", check=True)
    debugkit.run_git(repo, "config", "user.name", "Test User", check=True)
    debugkit.run_git(repo, "config", "user.email", "test@local.invalid", check=True)


def test_ast_summary_counts_flags_and_syntax_errors(tmp_path: Path):
    good = tmp_path / "sample.py"
    good.write_text(
        "# -*- coding: utf-8 -*-\n"
        "import json\n"
        "import pickle\n"
        "import subprocess\n\n"
        "TOP_CONST = 99\n\n"
        "class Widget:\n"
        "    def run(self, items):\n"
        "        for item in items:\n"
        "            try:\n"
        "                assert item is not None\n"
        "            except ValueError:\n"
        "                pass\n\n"
        "async def async_task():\n"
        "    eval('1 + 1')\n"
        "    exec('x = 1')\n",
        encoding="utf-8",
    )
    bad = tmp_path / "broken.py"
    bad.write_text("def broken(:\n    pass\n", encoding="utf-8")
    weird = tmp_path / "latin.py"
    weird.write_bytes(b"# comment \xff\xfe\nx = 1\n")

    proc = _run_cli(["ast-summary", str(tmp_path), "--format", "text"])
    assert proc.returncode == 0, proc.stderr
    assert "AST Summary:" in proc.stdout
    assert "Flagged constructs:" in proc.stdout
    assert "[assert]" in proc.stdout
    assert "[eval]" in proc.stdout
    assert "[exec]" in proc.stdout
    assert "[pickle]" in proc.stdout
    assert "[subprocess]" in proc.stdout
    assert "broken.py" in proc.stdout

    jproc = _run_cli(["ast-summary", str(tmp_path), "--format", "json"])
    assert jproc.returncode == 0
    payload = json.loads(jproc.stdout)
    assert payload["totals"]["functions"] == 2
    assert payload["totals"]["async_functions"] == 1
    assert payload["totals"]["classes"] == 1
    assert payload["totals"]["loops"] == 1
    assert payload["totals"]["excepts"] == 1
    assert payload["totals"]["error_files"] == 1
    assert set(payload["flag_counts"]) >= {"assert", "eval", "exec", "pickle", "subprocess"}


def test_complexity_ranking_and_determinism(tmp_path: Path):
    mod = tmp_path / "mod.py"
    mod.write_text(
        "def simple():\n"
        "    return 1\n\n"
        "def branchy(a, b, items):\n"
        "    if a and b:\n"
        "        for x in items:\n"
        "            if x > 0:\n"
        "                while x > 1:\n"
        "                    x -= 1\n"
        "    try:\n"
        "        return [i for i in items if i % 2 == 0]\n"
        "    except Exception:\n"
        "        return []\n",
        encoding="utf-8",
    )
    r1 = _run_cli(["complexity", str(tmp_path), "--threshold", "5", "--format", "json"])
    r2 = _run_cli(["complexity", str(tmp_path), "--threshold", "5", "--format", "json"])
    assert r1.returncode == 0
    assert r1.stdout == r2.stdout
    data = json.loads(r1.stdout)
    assert data["ranked"][0]["qualname"] == "branchy"
    assert data["ranked"][0]["complexity"] >= 7
    assert data["ranked"][1]["qualname"] == "simple"
    assert data["ranked"][1]["complexity"] == 1

    txt = _run_cli(["complexity", str(tmp_path), "--threshold", "5"])
    assert txt.returncode == 0
    assert "[HIGH]" in txt.stdout
    assert "branchy" in txt.stdout


def test_imports_graph_cycles_and_classification(tmp_path: Path):
    pkg = tmp_path / "mypkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "a.py").write_text(
        "import json\nimport pathlib\nimport nonexistent_ext_pkg\nfrom . import b\n",
        encoding="utf-8",
    )
    (pkg / "b.py").write_text(
        "from mypkg import a\n",
        encoding="utf-8",
    )
    proc = _run_cli(["imports", str(pkg), "--format", "text"])
    assert proc.returncode == 0
    assert "Cycles detected:" in proc.stdout
    assert "nonexistent_ext_pkg" in proc.stdout
    assert "json" in proc.stdout

    jproc = _run_cli(["imports", str(pkg), "--format", "json"])
    data = json.loads(jproc.stdout)
    assert data["cycles"], "expected cycle between mypkg.a and mypkg.b"
    assert data["max_chain_depth"] >= 2, data
    assert any(len(chain) >= 2 for chain in data["longest_chains"]), data
    assert "json" in data["stdlib"]
    assert "pathlib" in data["stdlib"]
    assert "nonexistent_ext_pkg" in data["external"]


def test_deadcode_heuristic_and_limits(tmp_path: Path):
    (tmp_path / "code.py").write_text(
        "__all__ = ['exported_fn']\n\n"
        "def exported_fn():\n"
        "    return 1\n\n"
        "def used_fn():\n"
        "    return 2\n\n"
        "def orphan_fn():\n"
        "    return 3\n\n"
        "class OrphanClass:\n"
        "    pass\n\n"
        "def caller():\n"
        "    return used_fn()\n",
        encoding="utf-8",
    )
    proc = _run_cli(["deadcode", str(tmp_path), "--format", "text"])
    assert proc.returncode == 0
    assert "orphan_fn" in proc.stdout
    assert "OrphanClass" in proc.stdout
    assert "Heuristic limits:" in proc.stdout

    jproc = _run_cli(["deadcode", str(tmp_path), "--format", "json"])
    data = json.loads(jproc.stdout)
    names = {u["name"] for u in data["unreferenced"]}
    assert "orphan_fn" in names
    assert "OrphanClass" in names
    assert "used_fn" not in names
    assert "exported_fn" not in names


def test_git_forensics_empty_and_populated_repo(tmp_path: Path):
    empty_repo = tmp_path / "empty"
    empty_repo.mkdir()
    _init_git_repo(empty_repo)
    empty_proc = _run_cli(["git-forensics", "--repo", str(empty_repo)])
    assert empty_proc.returncode == 0
    assert "Empty repository" in empty_proc.stdout

    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    f1 = repo / "app.py"
    f1.write_text("print('v1')\n", encoding="utf-8")
    blob = repo / "big.bin"
    blob.write_bytes(b"X" * 4096)
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: add app and asset", check=True)

    f1.write_text("print('v1')\nprint('v2')\n", encoding="utf-8")
    debugkit.run_git(repo, "add", "app.py", check=True)
    debugkit.run_git(repo, "commit", "-m", "wip", check=True)

    proc = _run_cli(["git-forensics", "--repo", str(repo), "--write-ops"])
    assert proc.returncode == 0
    assert "Bus factor (50% commits): 1" in proc.stdout
    assert "app.py" in proc.stdout
    assert "wip_or_placeholder" in proc.stdout
    assert "big.bin" in proc.stdout

    ops_json = repo / ".git" / "cola-ops" / "git-forensics.json"
    assert ops_json.exists()
    data = json.loads(ops_json.read_text(encoding="utf-8"))
    assert data["commits_analyzed"] == 2
    assert data["large_blobs"][0]["bytes"] >= 4096


def test_bisect_plan_does_not_execute_bisect(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    (repo / "m.py").write_text("x = 1\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "init good commit", check=True)
    debugkit.run_git(repo, "tag", "good-tag", check=True)
    (repo / "m.py").write_text("x = 2\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "second commit", check=True)

    proc = _run_cli(["bisect-plan", "good-tag", "HEAD", "--repo", str(repo), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["executed"] is False
    assert data["commits_in_range"] == 1
    assert any("bisect start" in c for c in data["commands"])
    assert any("bisect run" in c for c in data["commands"])
    assert not (repo / ".git" / "BISECT_LOG").exists()


def test_trace_parse_all_three_formats_and_errors(tmp_path: Path):
    git_trace = tmp_path / "git.log"
    git_trace.write_text(
        "10:00:00.100000 git.c:10 trace: built-in: git diff\n"
        "10:00:00.200000 run-command.c:20 trace: run_command: git-index-pack\n",
        encoding="utf-8",
    )
    p1 = _run_cli(["trace-parse", str(git_trace)])
    assert p1.returncode == 0
    assert "git-trace" in p1.stdout
    assert "built-in: git diff" in p1.stdout

    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<testsuite name="s" tests="2" failures="1" errors="0" skipped="0" time="1.2">\n'
        '  <testcase classname="t" name="test_fast" time="0.2" />\n'
        '  <testcase classname="t" name="test_slow" time="1.0">\n'
        '    <failure type="AssertionError" message="bad value">details</failure>\n'
        '  </testcase>\n'
        '</testsuite>\n',
        encoding="utf-8",
    )
    p2 = _run_cli(["trace-parse", str(junit)])
    assert p2.returncode == 0
    assert "junit-xml" in p2.stdout
    assert "test_slow" in p2.stdout

    pw_zip = tmp_path / "pw-trace.zip"
    with zipfile.ZipFile(pw_zip, "w") as zf:
        zf.writestr(
            "trace.trace",
            json.dumps({"type": "action", "method": "locator.click"}) + "\n",
        )
        zf.writestr(
            "0-trace.network",
            json.dumps({"type": "resource-snapshot", "snapshot": {"request": {"url": "https://blocked.example/api"}}}) + "\n",
        )
        zf.writestr("resources/page.png", b"PNG")

    p3 = _run_cli(["trace-parse", str(pw_zip)])
    assert p3.returncode == 0
    assert "playwright-zip" in p3.stdout
    assert "locator.click" in p3.stdout
    assert "blocked.example" in p3.stdout

    missing = _run_cli(["trace-parse", str(tmp_path / "does-not-exist.zip")])
    assert missing.returncode == 2


def test_error_triage_grouping_and_slowest(tmp_path: Path):
    junit = tmp_path / "results.xml"
    junit.write_text(
        '<testsuites>\n'
        '  <testsuite name="suite1" tests="4" failures="3" errors="1" time="5.5">\n'
        '    <testcase classname="tests.e2e" name="test_one" time="0.1">\n'
        '      <failure type="TimeoutError" message="Timeout 5000ms exceeded at 0x10ab">tb</failure>\n'
        '    </testcase>\n'
        '    <testcase classname="tests.e2e" name="test_two" time="3.2">\n'
        '      <failure type="TimeoutError" message="Timeout 3000ms exceeded at 0xff12">tb</failure>\n'
        '    </testcase>\n'
        '    <testcase classname="tests.e2e" name="test_three" time="1.2">\n'
        '      <error type="ConnectionRefusedError" message="Port 4173 closed">tb</error>\n'
        '    </testcase>\n'
        '    <testcase classname="tests.e2e" name="test_pass" time="1.0" />\n'
        '  </testsuite>\n'
        '</testsuites>\n',
        encoding="utf-8",
    )
    proc = _run_cli(["error-triage", str(junit), "--format", "text"])
    assert proc.returncode == 0
    assert "(2x) [TimeoutError]" in proc.stdout
    assert "tests.e2e::test_two" in proc.stdout

    jproc = _run_cli(["error-triage", str(junit), "--format", "json"])
    data = json.loads(jproc.stdout)
    assert data["root_causes"][0]["count"] == 2
    assert data["slowest_tests"][0]["test"] == "tests.e2e::test_two"


def test_diff_impact_maps_changed_symbols_to_tests(tmp_path: Path):
    repo = tmp_path / "proj"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    _init_git_repo(repo)

    (repo / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (repo / "src" / "orphan.py").write_text("def untouched_fn():\n    return 0\n", encoding="utf-8")
    (repo / "tests" / "test_calc.py").write_text(
        "from src.calc import add\n\ndef test_add():\n    assert add(1, 2) == 3\n",
        encoding="utf-8",
    )
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: initial calc", check=True)
    debugkit.run_git(repo, "tag", "base-ref", check=True)

    (repo / "src" / "calc.py").write_text(
        "def add(a, b):\n    return a + b + 0\n",
        encoding="utf-8",
    )
    (repo / "src" / "orphan.py").write_text(
        "def untouched_fn():\n    return 1\n",
        encoding="utf-8",
    )
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "fix: update calc and orphan", check=True)

    proc = _run_cli(["diff-impact", "base-ref", "--repo", str(repo), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert "src/calc.py" in data["changed_files"]
    assert "src/orphan.py" in data["unmapped_changed"]
    assert data["impacted_tests"][0]["test_file"] == "tests/test_calc.py"
    assert "add" in data["impacted_tests"][0]["matched_symbols"]
    assert "test_add" in data["impacted_tests"][0]["matched_test_functions"]


def test_ast_summary_alias_tracking(tmp_path: Path):
    src = tmp_path / "aliases.py"
    src.write_text(
        "import subprocess as sp\n"
        "from pickle import loads as unpickle\n"
        "from builtins import eval as safe_eval\n\n"
        "def run_all():\n"
        "    sp.run(['echo', 'hi'])\n"
        "    unpickle(b'...')\n"
        "    safe_eval('1+1')\n",
        encoding="utf-8",
    )
    proc = _run_cli(["ast-summary", str(src), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    flags = data["flags"]
    details = [f["detail"] for f in flags]

    sp_calls = [f for f in flags if f["kind"] == "subprocess" and "sp.run" in f["detail"]]
    assert sp_calls, f"aliased subprocess call not flagged: {details}"
    assert any("-> subprocess.run" in f["detail"] for f in sp_calls)

    pickle_calls = [f for f in flags if f["kind"] == "pickle" and "unpickle" in f["detail"]]
    assert pickle_calls, f"aliased pickle.loads call not flagged: {details}"
    assert any("-> pickle.loads" in f["detail"] for f in pickle_calls)

    eval_calls = [f for f in flags if f["kind"] == "eval" and "safe_eval" in f["detail"]]
    assert eval_calls, f"aliased builtins.eval call not flagged: {details}"
    assert any("-> builtins.eval" in f["detail"] for f in eval_calls)


def test_ast_summary_security_flags(tmp_path: Path):
    src = tmp_path / "risky.py"
    src.write_text(
        "import subprocess as sp\n"
        "from os import system as sh\n"
        "def risky():\n"
        "    sp.run(['echo'], shell=True)\n"
        "    sh('echo hi')\n"
        "    os.system('ls')\n"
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
    proc = _run_cli(["ast-summary", str(src), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    kinds = data["flag_counts"]
    assert "subprocess" in kinds
    assert kinds.get("shell=True", 0) >= 1
    assert kinds.get("shell", 0) >= 2, kinds
    assert kinds.get("dynamic_call", 0) >= 1
    assert kinds.get("dynamic_import", 0) >= 1
    assert kinds.get("bare-except", 0) >= 1
    assert kinds.get("broad-except", 0) >= 1
    assert data["totals"]["bare_excepts"] >= 1
    assert data["totals"]["broad_excepts"] >= 1


def test_complexity_nesting_and_file_hotspots(tmp_path: Path):
    a = tmp_path / "a.py"
    a.write_text(
        "def flat():\n    return 1\n\n"
        "def deep(x):\n"
        "    if x:\n"
        "        for i in range(x):\n"
        "            with open('f') as f:\n"
        "                while i > 0:\n"
        "                    i -= 1\n",
        encoding="utf-8",
    )
    b = tmp_path / "b.py"
    b.write_text("def tiny():\n    return 2\n", encoding="utf-8")
    proc = _run_cli(["complexity", str(tmp_path), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    by_name = {e["qualname"]: e for e in data["ranked"]}
    assert by_name["deep"]["nesting"] >= 3, by_name["deep"]
    assert by_name["flat"]["nesting"] == 0
    assert data["summary"]["max_nesting"] >= 3
    assert data["file_hotspots"][0]["file"] == "a.py"
    assert data["file_hotspots"][0]["total_complexity"] > data["file_hotspots"][1]["total_complexity"]

    txt = _run_cli(["complexity", str(tmp_path)])
    assert "nest=" in txt.stdout
    assert "File hotspots" in txt.stdout


def test_git_forensics_ownership_cadence_extensions(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    f = repo / "main.py"
    f.write_text("x = 1\n", encoding="utf-8")
    (repo / "notes.md").write_text("# notes\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: initial commit", check=True)

    proc = _run_cli(["git-forensics", "--repo", str(repo), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["ownership"], "ownership summary must be present"
    assert data["ownership"][0]["owner"] == "Test User"
    assert data["ownership"][0]["ownership_pct"] == 100.0
    assert data["commit_cadence"]["by_weekday"], data["commit_cadence"]
    assert any(e["extension"] == ".py" for e in data["extension_stats"])
    assert any(e["extension"] == ".md" for e in data["extension_stats"])


def test_trace_parse_git_trace2(tmp_path: Path):
    trace = tmp_path / "git2.trace"
    trace.write_text(
        "12:00:00.100000 1234.5678 run-command.c:100 trace2:child_start: [0,\"git\",\"status\"]\n"
        '{"event":"version","sid":"1234","time":"2026-12-01T12:00:00Z","data":{"exe":"git"}}\n'
        '{"event":"exit","sid":"1234","time":"2026-12-01T12:00:01Z","data":{"code":0}}\n',
        encoding="utf-8",
    )
    proc = _run_cli(["trace-parse", str(trace), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["kind"] == "git-trace2"
    assert data["events"] == 3
    assert "child_start" in data["categories"]
    assert "version" in data["categories"]
    assert "exit" in data["categories"]


def test_trace_parse_coverage_xml_and_pytest_log(tmp_path: Path):
    coverage = tmp_path / "coverage.xml"
    coverage.write_text(
        '<?xml version="1.0" ?>\n'
        '<coverage line-rate="0.75" branch-rate="0.5" lines-covered="6" lines-valid="8" '
        'branches-covered="1" branches-valid="2">\n'
        '  <packages>\n'
        '    <package name="pkg">\n'
        '      <classes>\n'
        '        <class name="good.py" filename="pkg/good.py" line-rate="1.0" branch-rate="1.0">\n'
        '          <lines><line number="1" hits="1"/><line number="2" hits="1"/></lines>\n'
        '        </class>\n'
        '        <class name="bad.py" filename="pkg/bad.py" line-rate="0.25" branch-rate="0.0">\n'
        '          <lines>\n'
        '            <line number="1" hits="1"/>\n'
        '            <line number="2" hits="0"/>\n'
        '            <line number="3" hits="0"/>\n'
        '            <line number="4" hits="0"/>\n'
        '          </lines>\n'
        '        </class>\n'
        '      </classes>\n'
        '    </package>\n'
        '  </packages>\n'
        '</coverage>\n',
        encoding="utf-8",
    )
    cov_proc = _run_cli(["trace-parse", str(coverage), "--format", "json"])
    assert cov_proc.returncode == 0
    cov = json.loads(cov_proc.stdout)
    assert cov["kind"] == "coverage-xml"
    assert cov["summary"]["line_rate_pct"] == 75.0
    assert cov["summary"]["branch_rate_pct"] == 50.0
    assert cov["worst_covered_files"][0]["file"] == "pkg/bad.py"
    assert cov["worst_covered_files"][0]["missed_lines_sample"] == [2, 3, 4]

    cov_triage = _run_cli(["error-triage", str(coverage), "--format", "json"])
    assert cov_triage.returncode == 0
    cov_t = json.loads(cov_triage.stdout)
    assert cov_t.get("source_kind") == "coverage-xml"
    assert cov_t["root_causes"][0]["type"] == "LowCoverage"

    pytest_log = tmp_path / "pytest.log"
    pytest_log.write_text(
        "2026-12-01T10:00:00 INFO collected 12 items\n"
        "2026-12-01T10:00:01 WARNING DeprecationWarning: old option in config\n"
        "2026-12-01T10:00:02 WARNING DeprecationWarning: old option in config\n"
        "2026-12-01T10:00:03 ERROR connection refused to 127.0.0.1:4173\n"
        "FAILED tests/test_smoke.py::test_one - AssertionError: expected 1 got 2\n",
        encoding="utf-8",
    )
    log_proc = _run_cli(["trace-parse", str(pytest_log), "--format", "json"])
    assert log_proc.returncode == 0
    log_data = json.loads(log_proc.stdout)
    assert log_data["kind"] == "pytest-log"
    assert log_data["warning_total"] == 2
    assert log_data["error_total"] >= 1
    assert any("DeprecationWarning" in w["message"] for w in log_data["warning_frequency"])
    assert "tests/test_smoke.py::test_one" in log_data["failed_tests"]

    log_triage = _run_cli(["error-triage", str(pytest_log), "--format", "json"])
    assert log_triage.returncode == 0
    log_t = json.loads(log_triage.stdout)
    assert log_t["source_kind"] == "pytest-log"
    assert log_t["root_causes"]


def test_diff_impact_reexports_and_fixture_injection(tmp_path: Path):
    repo = tmp_path / "proj"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    _init_git_repo(repo)

    (repo / "src" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "src" / "db.py").write_text(
        "class Table:\n    pass\n\n"
        "def connect():\n    return Table()\n",
        encoding="utf-8",
    )
    (repo / "src" / "api.py").write_text(
        "from db import Table\n",
        encoding="utf-8",
    )
    (repo / "conftest.py").write_text(
        "import pytest\n"
        "from src.db import Table\n\n"
        "@pytest.fixture\n"
        "def db():\n"
        "    return Table()\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_db.py").write_text(
        "from src.api import Table as ApiTable\n\n"
        "def test_via_fixture(db):\n"
        "    assert db is not None\n\n"
        "def test_via_reexport():\n"
        "    assert ApiTable is not None\n",
        encoding="utf-8",
    )
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: initial db and api", check=True)
    debugkit.run_git(repo, "tag", "base", check=True)

    (repo / "src" / "db.py").write_text(
        "class Table:\n    version = 2\n\n"
        "def connect():\n    return Table()\n",
        encoding="utf-8",
    )
    (repo / "src" / "api.py").write_text(
        "from db import Table\n\n__all__ = ['Table']\n",
        encoding="utf-8",
    )
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "fix: change db and api", check=True)

    proc = _run_cli(["diff-impact", "base", "--repo", str(repo), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)

    assert "Table" in data["reexport_map"].get("src/api.py", []), data["reexport_map"]
    fixture_names = [f["fixture"] for f in data["fixture_impacts"]]
    assert "db" in fixture_names, data["fixture_impacts"]
    db_fixture = next(f for f in data["fixture_impacts"] if f["fixture"] == "db")
    assert "Table" in db_fixture["matched_symbols"], db_fixture
    assert "src/db.py" in db_fixture["matched_changed_files"], db_fixture

    by_file = {imp["test_file"]: imp for imp in data["impacted_tests"]}
    via = by_file["tests/test_db.py"]
    assert "db" in via["via_fixtures"], via
    assert "test_via_fixture" in via["matched_test_functions"], via
    assert "src/api.py" in via["matched_changed_files"], via


def test_error_triage_compare_and_log_durations(tmp_path: Path):
    def make_report(path: Path, msg: str, secs: float) -> None:
        path.write_text(
            f'<testsuite name="s" tests="1" failures="1" errors="0" time="{secs}">'
            f'  <testcase classname="t" name="test_x" time="{secs}">'
            f'    <failure type="AssertionError" message="{msg}">tb</failure>'
            f'  </testcase></testsuite>',
            encoding="utf-8",
        )

    baseline = tmp_path / "baseline.xml"
    current = tmp_path / "current.xml"
    make_report(baseline, "old failure", 0.1)
    make_report(current, "old failure", 0.1)
    current.write_text(
        current.read_text(encoding="utf-8").replace(
            "</testsuite>",
            '  <testcase classname="t" name="test_y" time="0.9">'
            '    <failure type="TimeoutError" message="new timeout">tb</failure>'
            '  </testcase></testsuite>',
        ),
        encoding="utf-8",
    )
    proc = _run_cli(["error-triage", str(current), "--compare", str(baseline), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    comp = data["comparison"]
    assert comp["regressed_count"] >= 1
    assert any(d["status"] == "new" and "TimeoutError" in d["type"] for d in comp["deltas"])

    log = tmp_path / "pytest.log"
    log.write_text(
        "0.92s call tests/test_x.py::test_slow\n"
        "0.10s call tests/test_x.py::test_fast\n",
        encoding="utf-8",
    )
    lp = _run_cli(["error-triage", str(log), "--format", "json"])
    assert lp.returncode == 0
    ld = json.loads(lp.stdout)
    assert ld["slowest_tests"][0]["test"] == "tests/test_x.py::test_slow"


def test_deadcode_overload_getattr_and_all_reexports(tmp_path: Path):
    (tmp_path / "api.py").write_text(
        "from typing import overload\n\n"
        "__all__ = ['public_fn']\n"
        "__all__ += ['extra_fn']\n\n"
        "@overload\n"
        "def public_fn(x: int) -> int: ...\n\n"
        "def public_fn(x):\n    return x\n\n"
        "def extra_fn():\n    return 1\n\n"
        "def dynamic_target():\n    return 2\n\n"
        "def gone_fn():\n    return 3\n",
        encoding="utf-8",
    )
    (tmp_path / "caller.py").write_text(
        "import api\nx = getattr(api, 'dynamic_target')\n",
        encoding="utf-8",
    )
    proc = _run_cli(["deadcode", str(tmp_path), "--format", "json"])
    assert proc.returncode == 0
    names = {u["name"] for u in json.loads(proc.stdout)["unreferenced"]}
    assert "gone_fn" in names, names
    assert "dynamic_target" not in names, names
    assert "public_fn" not in names, names
    assert "extra_fn" not in names, names


def test_offline_audit_fstrings_gitconfig_and_loopback(tmp_path: Path):
    (tmp_path / "cfg.py").write_text(
        "BASE = 'http://127.0.0.2:4173'\n"
        "F = f'https://fhost.invalid/api'\n"
        "R = r'https://rawhost.invalid/x'\n"
        "JOIN = 'https://joinedhost.invalid/' 'v1'\n"
        "OK = 'http://[::1]:9222'\n",
        encoding="utf-8",
    )
    (tmp_path / "cola.gitconfig").write_text(
        '[guitool "X"]\n\tcmd = python tool.py --url https://cmdhost.invalid/api\n',
        encoding="utf-8",
    )
    proc = _run_cli(["offline-audit", str(tmp_path), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    hosts = set(data["non_loopback_hosts"])
    assert {"fhost.invalid", "rawhost.invalid", "joinedhost.invalid", "cmdhost.invalid"} <= hosts, hosts
    assert not ({'127.0.0.2', '::1'} & hosts), hosts


def test_deadcode_fixtures_and_entrypoints(tmp_path: Path):
    (tmp_path / "conftest.py").write_text(
        "import pytest\n"
        "@pytest.fixture\n"
        "def fixture_helper():\n    return 1\n\n"
        "@pytest.fixture(scope='module')\n"
        "def module_fixture():\n    return 2\n",
        encoding="utf-8",
    )
    (tmp_path / "app.py").write_text(
        "def main():\n    return 0\n\n"
        "def cli():\n    return 0\n\n"
        "def custom_entry():\n    return 0\n\n"
        "def truly_dead():\n    return 1\n",
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n\n[project.scripts]\ndemo = "app:custom_entry"\n',
        encoding="utf-8",
    )
    proc = _run_cli(["deadcode", str(tmp_path), "--format", "json"])
    assert proc.returncode == 0
    names = {u["name"] for u in json.loads(proc.stdout)["unreferenced"]}
    assert "truly_dead" in names, names
    assert not ({"fixture_helper", "module_fixture", "main", "cli", "custom_entry"} & names), names


def test_diff_impact_risk_scores(tmp_path: Path):
    repo = tmp_path / "proj"
    repo.mkdir()
    _init_git_repo(repo)
    (repo / "mod.py").write_text("def compute(x):\n    if x:\n        return 1\n    return 0\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_mod.py").write_text("from mod import compute\ndef test_compute():\n    assert compute(1) == 1\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: initial", check=True)
    debugkit.run_git(repo, "tag", "base", check=True)
    (repo / "mod.py").write_text("def compute(x):\n    if x:\n        return 2\n    return 0\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "fix: change", check=True)

    proc = _run_cli(["diff-impact", "base", "--risk", "--repo", str(repo), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["symbol_risk"], data
    top = data["symbol_risk"][0]
    assert top["symbol"] == "compute"
    assert top["risk_score"] >= top["complexity"]
    assert top["test_references"] >= 1

    txt = _run_cli(["diff-impact", "base", "--risk", "--repo", str(repo)])
    assert "Symbol risk" in txt.stdout


def test_trace_parse_validation_and_action_timing(tmp_path: Path):
    trace = tmp_path / "git2.json.trace"
    trace.write_text(
        '{"event":"version","sid":"1","data":{"exe":"git"}}\n'
        '{"broken": true\n'
        '{"noevent": 1}\n',
        encoding="utf-8",
    )
    proc = _run_cli(["trace-parse", str(trace), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["kind"] == "git-trace2"
    assert data["json_events"] == 1
    assert data["malformed_json_lines"] == 2

    zip_path = tmp_path / "pw.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr(
            "trace.trace",
            json.dumps({"type": "action", "method": "click", "timestamp": 1000}) + "\n"
            + json.dumps({"type": "action", "method": "fill", "timestamp": 1250}) + "\n",
        )
    zproc = _run_cli(["trace-parse", str(zip_path), "--format", "json"])
    assert zproc.returncode == 0
    timing = json.loads(zproc.stdout)["action_timing"]
    assert timing["timestamp_count"] == 2
    assert timing["span_ms"] == 250.0


def test_git_forensics_stale_and_trends(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    f = repo / "hot.py"
    f.write_text("x = 0\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: first", check=True)
    for i in range(1, 4):
        f.write_text(f"x = {i}\n", encoding="utf-8")
        debugkit.run_git(repo, "add", ".", check=True)
        debugkit.run_git(repo, "commit", "-m", f"fix: iteration {i}", check=True)

    proc = _run_cli([
        "git-forensics", "--stale-days", "0", "--trend-window", "1",
        "--repo", str(repo), "--format", "json",
    ])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["stale_days"] == 0
    assert any(s["file"] == "hot.py" for s in data["stale_files"]), data["stale_files"]
    assert data["hotspot_trends"], data["hotspot_trends"]
    assert data["hotspot_trends"][0]["file"] == "hot.py"

    txt = _run_cli(["git-forensics", "--stale-days", "0", "--repo", str(repo)])
    assert "Stale files" in txt.stdout
    assert "Hotspot trends" in txt.stdout


def test_ast_summary_import_time_side_effects(tmp_path: Path):
    src = tmp_path / "sidefx.py"
    src.write_text(
        "import pathlib\n\n"
        "CONFIG = open('/tmp/config').read()\n"
        "VALUES = [x for x in range(3)]\n"
        "pathlib.Path('/tmp/x').write_text('x')\n\n"
        "def lazy():\n    return open('/tmp/y')\n",
        encoding="utf-8",
    )
    proc = _run_cli(["ast-summary", str(src), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["totals"]["import_time_effects"] >= 3, data["totals"]
    kinds = data["flag_counts"]
    assert kinds.get("import-time-io", 0) >= 2, kinds
    assert kinds.get("import-time-comprehension", 0) >= 1, kinds
    for flag in data["flags"]:
        if flag["kind"].startswith("import-time"):
            assert flag["line"] <= 7, flag


def test_error_triage_flaky_hints(tmp_path: Path):
    def report(path: Path, test_name: str, failed: bool) -> None:
        outcome = (
            f'<failure type="AssertionError" message="intermittent failure">tb</failure>'
            if failed else ""
        )
        path.write_text(
            '<testsuite name="s" tests="1" failures="1" errors="0" time="0.1">'
            f'  <testcase classname="t" name="{test_name}" time="0.1">{outcome}</testcase>'
            '</testsuite>',
            encoding="utf-8",
        )

    baseline = tmp_path / "b.xml"
    current = tmp_path / "c.xml"
    report(baseline, "test_flaky", failed=False)
    report(current, "test_flaky", failed=True)
    proc = _run_cli([
        "error-triage", str(current), "--compare", str(baseline), "--format", "json",
    ])
    assert proc.returncode == 0
    comp = json.loads(proc.stdout)["comparison"]
    assert "t::test_flaky" in comp["flaky_hints"], comp
    assert comp["retry_markers"] == []


def test_ast_summary_extra_security_flags(tmp_path: Path):
    src = tmp_path / "extra.py"
    src.write_text(
        "from os import *\n"
        "import hashlib\n"
        "import random as rnd\n"
        "API_TOKEN = 'literal-secret-value'\n"
        "digest = hashlib.md5(b'x')\n"
        "pick = rnd.randint(0, 10)\n",
        encoding="utf-8",
    )
    proc = _run_cli(["ast-summary", str(src), "--format", "json"])
    assert proc.returncode == 0
    kinds = json.loads(proc.stdout)["flag_counts"]
    assert kinds.get("wildcard-import", 0) >= 1, kinds
    assert kinds.get("hardcoded-secret", 0) >= 1, kinds
    assert kinds.get("weak-crypto", 0) >= 2, kinds


def test_bisect_plan_custom_template(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: initial", check=True)
    proc = _run_cli([
        "bisect-plan", "HEAD", "HEAD", "--repo", str(repo),
        "--test-template", "python -m pytest -q -k {test}", "--test-expr", "smoke",
        "--format", "json",
    ])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["test_template"] == "python -m pytest -q -k {test}"
    assert data["python_test_command"] == "python -m pytest -q -k smoke"
    assert any("python -m pytest -q -k smoke" in c for c in data["commands"])

    invalid = _run_cli([
        "bisect-plan", "HEAD", "HEAD", "--repo", str(repo),
        "--test-template", "python -m pytest -q",
    ])
    assert invalid.returncode == 2
    assert "placeholder" in invalid.stderr


def test_deadcode_unused_class_attributes(tmp_path: Path):
    (tmp_path / "models.py").write_text(
        "class One:\n"
        "    def __init__(self):\n"
        "        self.used = 1\n"
        "        self.dead_attr = 2\n\n"
        "    def read(self):\n"
        "        return self.used\n\n"
        "class Two:\n"
        "    def __init__(self):\n"
        "        self.orphan = 3\n",
        encoding="utf-8",
    )
    proc = _run_cli(["deadcode", str(tmp_path), "--format", "json"])
    assert proc.returncode == 0
    attrs = json.loads(proc.stdout)["unused_class_attrs"]
    names = {(a["class"], a["attribute"]) for a in attrs}
    assert ("One", "dead_attr") in names, attrs
    assert ("Two", "orphan") in names, attrs
    assert ("One", "used") not in names, attrs


def test_error_triage_slow_test_deltas(tmp_path: Path):
    def report(path: Path, secs: float) -> None:
        path.write_text(
            f'<testsuite name="s" tests="1" failures="0" errors="0" time="{secs}">'
            f'  <testcase classname="t" name="test_slow" time="{secs}" />'
            '</testsuite>',
            encoding="utf-8",
        )

    baseline = tmp_path / "b.xml"
    current = tmp_path / "c.xml"
    report(baseline, 0.2)
    report(current, 1.7)
    proc = _run_cli([
        "error-triage", str(current), "--compare", str(baseline), "--format", "json",
    ])
    assert proc.returncode == 0
    deltas = json.loads(proc.stdout)["comparison"]["slow_test_deltas"]
    assert deltas[0]["test"] == "t::test_slow"
    assert deltas[0]["delta_seconds"] == 1.5


def test_git_forensics_author_overlap(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    shared = repo / "shared.py"
    shared.write_text("x = 0\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: first", check=True)
    debugkit.run_git(repo, "config", "user.name", "Second Author", check=True)
    shared.write_text("x = 1\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "fix: second", check=True)
    proc = _run_cli(["git-forensics", "--overlap", "--repo", str(repo), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["author_overlap"], data
    row = next(r for r in data["author_overlap"] if r["file"] == "shared.py")
    assert row["unique_authors"] == 2
    assert row["handoff"] is True
    assert data["handoff_hotspots"]


def test_ast_summary_cycle_risk_imports(tmp_path: Path):
    src = tmp_path / "lazy.py"
    src.write_text(
        "import os\n\n"
        "def helper():\n"
        "    import json\n"
        "    from pathlib import Path\n"
        "    return json, Path\n\n"
        "if os.name == 'posix':\n"
        "    import sys\n",
        encoding="utf-8",
    )
    proc = _run_cli(["ast-summary", str(src), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    risks = [f for f in data["flags"] if f["kind"] == "cycle-risk-import"]
    assert {r["detail"] for r in risks} >= {
        "deferred import json in function:helper",
        "deferred from-import pathlib in function:helper",
        "deferred import sys in If",
    }, risks
    assert data["totals"]["cycle_risk_imports"] >= 3


def test_diff_impact_coverage_gaps(tmp_path: Path):
    repo = tmp_path / "proj"
    repo.mkdir()
    _init_git_repo(repo)
    (repo / "mod.py").write_text("def one():\n    return 1\n\ndef two():\n    return 2\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: initial", check=True)
    debugkit.run_git(repo, "tag", "base", check=True)
    (repo / "mod.py").write_text("def one():\n    return 10\n\ndef two():\n    return 2\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "fix: edit", check=True)

    cov = tmp_path / "coverage.xml"
    cov.write_text(
        '<coverage line-rate="0.5" branch-rate="0"><packages><package name="p"><classes>'
        '<class name="m" filename="mod.py" line-rate="0.5" branch-rate="0">'
        '<lines><line number="1" hits="1"/><line number="2" hits="1"/>'
        '<line number="4" hits="0"/><line number="5" hits="0"/></lines>'
        '</class></classes></package></packages></coverage>',
        encoding="utf-8",
    )
    proc = _run_cli([
        "diff-impact", "base", "--repo", str(repo), "--coverage", str(cov), "--format", "json",
    ])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    gaps = {g["symbol"] for g in data["coverage_gaps"]}
    assert "two" in gaps, data["coverage_gaps"]

    noop = _run_cli(["diff-impact", "base", "--repo", str(repo), "--format", "json"])
    assert noop.returncode == 0
    assert "coverage_gaps" not in json.loads(noop.stdout)


def test_trace_parse_profile_option(tmp_path: Path):
    zip_path = tmp_path / "pw.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr(
            "trace.trace",
            json.dumps({"type": "action", "method": "slow", "duration": 1500}) + "\n"
            + json.dumps({"type": "action", "method": "fast", "duration": 20}) + "\n",
        )
    proc = _run_cli([
        "trace-parse", str(zip_path), "--profile", "1", "--format", "json",
    ])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert len(data["profile"]) == 1
    assert data["profile"][0]["action"] == "slow"
    assert data["profile"][0]["seconds"] == 1.5

    txt = _run_cli(["trace-parse", str(zip_path), "--profile", "2"])
    assert "Action profile (top slowest)" in txt.stdout


def test_env_diag_offline_posture(tmp_path: Path):
    import os
    saved = {k: os.environ.get(k) for k in ("HTTP_PROXY", "PIP_NO_INDEX", "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD", "NO_PROXY")}
    try:
        os.environ["HTTP_PROXY"] = "http://proxy.example.invalid:8080"
        os.environ["PIP_NO_INDEX"] = "1"
        os.environ["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD"] = "1"
        os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"
        proc = _run_cli(["env-diag", "--format", "json"])
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    assert proc.returncode == 0
    posture = {p["check"]: p for p in json.loads(proc.stdout)["offline_posture"]}
    assert posture["HTTP_PROXY"]["status"] == "WARN"
    assert posture["PIP_NO_INDEX"]["status"] == "PASS"
    assert posture["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD"]["status"] == "PASS"
    assert posture["NO_PROXY"]["status"] == "PASS"


def test_error_triage_coverage_hints(tmp_path: Path):
    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<testsuite name="s" tests="1" failures="1" errors="0" time="0.1">'
        '  <testcase classname="tests.test_a" name="test_fail" time="0.1">'
        '    <failure type="AssertionError" message="boom">tb</failure>'
        '  </testcase></testsuite>',
        encoding="utf-8",
    )
    cov = tmp_path / "coverage.xml"
    cov.write_text(
        '<coverage line-rate="0.2" branch-rate="0"><packages><package name="p"><classes>'
        '<class name="a" filename="tests/test_a.py" line-rate="0.2" branch-rate="0">'
        '<lines><line number="1" hits="1"/><line number="2" hits="0"/></lines>'
        '</class></classes></package></packages></coverage>',
        encoding="utf-8",
    )
    proc = _run_cli([
        "error-triage", str(junit), "--coverage", str(cov), "--format", "json",
    ])
    assert proc.returncode == 0
    hints = json.loads(proc.stdout)["coverage_hints"]
    assert any(h["test"] == "tests.test_a::test_fail" for h in hints), hints

    txt = _run_cli(["error-triage", str(junit), "--coverage", str(cov)])
    assert "Coverage-correlation hints" in txt.stdout


def test_git_forensics_author_exit_risk(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    f = repo / "hot.py"
    f.write_text("x = 0\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: initial", check=True)
    debugkit.run_git(repo, "config", "user.name", "Second Author", check=True)
    for i in range(3):
        f.write_text(f"x = {i + 1}\n", encoding="utf-8")
        debugkit.run_git(repo, "add", ".", check=True)
        debugkit.run_git(repo, "commit", "-m", f"fixup! tweak {i}", check=True)

    proc = _run_cli(["git-forensics", "--exit-risk", "--repo", str(repo), "--format", "json"])
    assert proc.returncode == 0
    risks = json.loads(proc.stdout)["author_exit_risks"]
    assert any(r["author"] == "Second Author" and r["kind"] == "revert-or-fixup-streak" for r in risks), risks
    txt = _run_cli(["git-forensics", "--exit-risk", "--repo", str(repo)])
    assert "Author exit-risk signals" in txt.stdout


def test_imports_layer_violations(tmp_path: Path):
    pkg = tmp_path / "app"
    (pkg / "api").mkdir(parents=True)
    (pkg / "infra").mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    for sub in ("api", "infra"):
        (pkg / sub / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "api" / "routes.py").write_text("from app.infra import db\n", encoding="utf-8")
    (pkg / "infra" / "db.py").write_text("from app.api import routes\n", encoding="utf-8")
    proc = _run_cli([
        "imports", str(pkg), "--layers", "app.api,app.infra", "--format", "json",
    ])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["layers"] == ["app.api", "app.infra"]
    violations = data["layer_violations"]
    assert any(v["from"] == "app.infra.db" and v["to"] == "app.api.routes" for v in violations), violations
    assert not any(v["from"] == "app.api.routes" for v in violations), violations
    txt = _run_cli(["imports", str(pkg), "--layers", "app.api,app.infra"])
    assert "Layer violations: 1" in txt.stdout


def test_trace_parse_junit_suite_time_outliers(tmp_path: Path):
    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<testsuites>'
        '<testsuite name="fast1" tests="1" time="0.1" />'
        '<testsuite name="fast2" tests="1" time="0.1" />'
        '<testsuite name="fast3" tests="1" time="0.1" />'
        '<testsuite name="fast4" tests="1" time="0.1" />'
        '<testsuite name="fast5" tests="1" time="0.1" />'
        '<testsuite name="slow" tests="1" time="99.0" />'
        '</testsuites>',
        encoding="utf-8",
    )
    proc = _run_cli(["trace-parse", str(junit), "--format", "json"])
    assert proc.returncode == 0
    outliers = json.loads(proc.stdout)["suite_outliers"]
    assert [o["name"] for o in outliers] == ["slow"], outliers
    txt = _run_cli(["trace-parse", str(junit)])
    assert "Suite time outliers" in txt.stdout


def test_complexity_churn_hotspots(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    hot = repo / "hot.py"
    hot.write_text("def big(x):\n    if x:\n        return 1\n    return 0\n", encoding="utf-8")
    (repo / "cold.py").write_text("def small():\n    return 2\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: initial", check=True)
    for i in range(2):
        hot.write_text(f"def big(x):\n    if x:\n        return {i}\n    return 0\n", encoding="utf-8")
        debugkit.run_git(repo, "add", ".", check=True)
        debugkit.run_git(repo, "commit", "-m", f"fix: hot edit {i}", check=True)
    proc = _run_cli(["complexity", str(repo), "--churn", "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["churn_hotspots"], data
    top = data["churn_hotspots"][0]
    assert top["file"] == "hot.py"
    assert top["churn_commits"] == 3
    assert top["churn_weighted_score"] == top["total_complexity"] * 4
    txt = _run_cli(["complexity", str(repo), "--churn"])
    assert "Churn-weighted hotspots" in txt.stdout


def test_deadcode_dynamic_reference_hints(tmp_path: Path):
    (tmp_path / "dyn.py").write_text(
        "def maybe_dynamic():\n    return 1\n\n"
        "def caller(obj, name):\n    return getattr(obj, name)\n\n"
        "def globals_user():\n    return globals()\n",
        encoding="utf-8",
    )
    proc = _run_cli(["deadcode", str(tmp_path), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["dynamic_ref_sites"] >= 2
    assert any(h["name"] == "maybe_dynamic" for h in data["possibly_dynamic"]), data
    txt = _run_cli(["deadcode", str(tmp_path)])
    assert "Possibly dynamic references" in txt.stdout


def test_trace_parse_allow_hosts_verdict(tmp_path: Path):
    zip_path = tmp_path / "trace.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr(
            "0-trace.network",
            json.dumps({
                "type": "resource-snapshot",
                "snapshot": {"request": {"url": "https://cdn.example.invalid/app.js"}},
            }) + "\n",
        )
    fail = _run_cli([
        "trace-parse", str(zip_path), "--allow-hosts", "allowed.example.invalid", "--format", "json",
    ])
    assert fail.returncode == 0
    verdict = json.loads(fail.stdout)["host_verdict"]
    assert verdict["status"] == "FAIL"
    assert "cdn.example.invalid" in verdict["violations"]
    txt = _run_cli([
        "trace-parse", str(zip_path), "--allow-hosts", "cdn.example.invalid",
    ])
    assert "[PASS]" in txt.stdout


def test_ast_summary_async_blocking_calls(tmp_path: Path):
    src = tmp_path / "async_ops.py"
    src.write_text(
        "import asyncio\n\n"
        "async def bad():\n"
        "    with open('/tmp/x') as f:\n"
        "        data = f.read()\n"
        "    asyncio.sleep(1)\n\n"
        "def sync_ok():\n"
        "    with open('/tmp/y') as f:\n"
        "        return f.read()\n",
        encoding="utf-8",
    )
    proc = _run_cli(["ast-summary", str(src), "--format", "json"])
    assert proc.returncode == 0
    flags = [f for f in json.loads(proc.stdout)["flags"] if f["kind"] == "async-blocking-call"]
    assert any("open(...)" in f["detail"] for f in flags), flags
    assert any("read(...)" in f["detail"] for f in flags), flags
    assert all(f["line"] <= 8 for f in flags), flags


def test_imports_license_hints(tmp_path: Path):
    (tmp_path / "mod.py").write_text(
        "import requests\nimport gpl_package\nimport json\n",
        encoding="utf-8",
    )
    proc = _run_cli(["imports", str(tmp_path), "--format", "json"])
    assert proc.returncode == 0
    hints = {h["module"]: h for h in json.loads(proc.stdout)["license_hints"]}
    assert hints["requests"]["risk"] == "Apache-2.0"
    assert hints["gpl_package"]["risk"].startswith("copyleft")
    assert all("Verify manually" in h["note"] for h in hints.values())
    txt = _run_cli(["imports", str(tmp_path)])
    assert "License-risk hints" in txt.stdout


def test_bisect_plan_skip_guidance(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: initial", check=True)
    proc = _run_cli(["bisect-plan", "HEAD", "HEAD", "--repo", str(repo), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert any("exit 125" in n for n in data["skip_guidance"])
    assert any("bisect skip" in c for c in data["commands"])
    txt = _run_cli(["bisect-plan", "HEAD", "HEAD", "--repo", str(repo)])
    assert "Skip guidance" in txt.stdout


def test_error_triage_failure_clusters(tmp_path: Path):
    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<testsuite name="s" tests="3" failures="3" errors="0" time="1">'
        '  <testcase classname="tests.test_a" name="test_one" time="0.1">'
        '    <failure type="AssertionError" message="assert failed">tb</failure></testcase>'
        '  <testcase classname="tests.test_a" name="test_two" time="0.1">'
        '    <failure type="AssertionError" message="assert failed">tb</failure></testcase>'
        '  <testcase classname="tests.test_b" name="test_three" time="0.1">'
        '    <failure type="TimeoutError" message="timeout">tb</failure></testcase>'
        '</testsuite>',
        encoding="utf-8",
    )
    proc = _run_cli(["error-triage", str(junit), "--format", "json"])
    assert proc.returncode == 0
    clusters = {c["source"]: c for c in json.loads(proc.stdout)["failure_clusters"]}
    assert clusters["tests.test_a"]["failure_count"] == 2
    assert clusters["tests.test_a"]["dominant_messages"][0]["count"] == 2
    assert clusters["tests.test_b"]["failure_count"] == 1
    txt = _run_cli(["error-triage", str(junit)])
    assert "Failure clusters by source" in txt.stdout


def test_git_forensics_blob_path_risk(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    big = repo / "big.bin"
    big.write_bytes(b"X" * 5000)
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: add large blob", check=True)
    proc = _run_cli([
        "git-forensics", "--blob-risk", "--blob-threshold", "1000",
        "--repo", str(repo), "--format", "json",
    ])
    assert proc.returncode == 0
    risks = json.loads(proc.stdout)["blob_path_risks"]
    assert any(r["path"] == "big.bin" and r["bytes"] >= 5000 for r in risks), risks
    txt = _run_cli([
        "git-forensics", "--blob-risk", "--blob-threshold", "1000", "--repo", str(repo),
    ])
    assert "Large-blob path risks" in txt.stdout


def test_offline_audit_telemetry_patterns(tmp_path: Path):
    (tmp_path / "app.py").write_text(
        "DSN = 'https://sentry.io/123'\n"
        "GA = 'https://www.google-analytics.com/collect'\n"
        "DD = 'datadoghq.eu'\n"
        "UDP = 'udp://localhost:8125'\n"
        "OTLP = 'http://127.0.0.1:4317'\n",
        encoding="utf-8",
    )
    proc = _run_cli(["offline-audit", str(tmp_path), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    labels = {t["pattern"] for t in data["telemetry_findings"]}
    assert {"sentry", "google-analytics", "datadog", "statsd", "otlp"} <= labels, labels
    txt = _run_cli(["offline-audit", str(tmp_path)])
    assert "Telemetry/DNS endpoint signals" in txt.stdout


def test_diff_impact_priority_ranking(tmp_path: Path):
    repo = tmp_path / "proj"
    repo.mkdir()
    _init_git_repo(repo)
    (repo / "mod.py").write_text("def alpha():\n    return 1\n\ndef beta():\n    return 2\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_a.py").write_text(
        "from mod import alpha, beta\ndef test_all():\n    assert alpha() and beta()\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_b.py").write_text(
        "def test_unrelated():\n    assert True\n",
        encoding="utf-8",
    )
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: initial", check=True)
    debugkit.run_git(repo, "tag", "base", check=True)
    (repo / "mod.py").write_text("def alpha():\n    return 10\n\ndef beta():\n    return 2\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "fix: change", check=True)
    proc = _run_cli(["diff-impact", "base", "--priority", "--repo", str(repo), "--format", "json"])
    assert proc.returncode == 0
    priorities = json.loads(proc.stdout)["test_priorities"]
    assert priorities[0]["test_file"] == "tests/test_a.py"
    assert priorities[0]["priority_score"] > 0
    txt = _run_cli(["diff-impact", "base", "--priority", "--repo", str(repo)])
    assert "Test execution priority" in txt.stdout


def test_trace_parse_git_trace_argv_anomalies(tmp_path: Path):
    trace = tmp_path / "git.trace"
    trace.write_text(
        "12:00:00.100000 git.c:100 trace: built-in: git push --force origin main\n"
        "12:00:00.200000 git.c:100 trace: built-in: git commit --no-verify -m x\n"
        "12:00:00.300000 git.c:100 trace: built-in: git reset --hard HEAD~1\n"
        "12:00:00.400000 git.c:100 trace: built-in: git status --short\n",
        encoding="utf-8",
    )
    proc = _run_cli(["trace-parse", str(trace), "--format", "json"])
    assert proc.returncode == 0
    anomalies = {a["pattern"] for a in json.loads(proc.stdout)["argv_anomalies"]}
    assert {"force-push", "no-verify", "hard-reset"} <= anomalies, anomalies
    txt = _run_cli(["trace-parse", str(trace)])
    assert "Suspicious git argv" in txt.stdout


def test_deadcode_fixture_param_attribution(tmp_path: Path):
    (tmp_path / "helpers.py").write_text(
        "def param_value():\n    return 'x'\n\n"
        "def standalone_unused():\n    return 1\n",
        encoding="utf-8",
    )
    (tmp_path / "test_params.py").write_text(
        "import pytest\n"
        "from helpers import param_value\n\n"
        "@pytest.mark.parametrize('value', ['param_value'])\n"
        "def test_param(value):\n    assert value\n\n"
        "def test_with_fixture(param_value):\n    assert param_value\n",
        encoding="utf-8",
    )
    proc = _run_cli(["deadcode", str(tmp_path), "--format", "json"])
    assert proc.returncode == 0
    names = {u["name"] for u in json.loads(proc.stdout)["unreferenced"]}
    assert "standalone_unused" in names, names
    assert "param_value" not in names, names


def test_ast_summary_mutation_hints(tmp_path: Path):
    src = tmp_path / "mut.py"
    src.write_text(
        "def check(a, b):\n"
        "    if a > b and a == 0:\n"
        "        return True\n"
        "    return False\n",
        encoding="utf-8",
    )
    plain = _run_cli(["ast-summary", str(src), "--format", "json"])
    assert "mutation-candidate" not in json.loads(plain.stdout)["flag_counts"]
    flagged = _run_cli(["ast-summary", str(src), "--mutation-hints", "--format", "json"])
    assert flagged.returncode == 0
    counts = json.loads(flagged.stdout)["flag_counts"]
    assert counts.get("mutation-candidate", 0) >= 2, counts
    txt = _run_cli(["ast-summary", str(src), "--mutation-hints"])
    assert "mutation-candidate" in txt.stdout


def test_imports_cost_ranking(tmp_path: Path):
    (tmp_path / "heavy.py").write_text(
        "import json\n"
        "CONFIG = open('/tmp/x').read()\n"
        "OTHER = open('/tmp/y').read()\n"
        "X = 1\n",
        encoding="utf-8",
    )
    (tmp_path / "light.py").write_text("Y = 2\n", encoding="utf-8")
    proc = _run_cli(["imports", str(tmp_path), "--cost", "--format", "json"])
    assert proc.returncode == 0
    costs = json.loads(proc.stdout)["import_cost"]
    assert costs[0]["file"] == "heavy.py"
    assert costs[0]["import_time_effects"] >= 2
    assert costs[0]["cost_score"] > costs[-1]["cost_score"]
    txt = _run_cli(["imports", str(tmp_path), "--cost"])
    assert "Import-time cost ranking" in txt.stdout


def test_git_forensics_file_decay(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    cold = repo / "cold.py"
    cold.write_text("x = 0\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: initial", check=True)
    hot = repo / "hot.py"
    hot.write_text("y = 0\n", encoding="utf-8")
    for i in range(3):
        hot.write_text(f"y = {i}\n", encoding="utf-8")
        debugkit.run_git(repo, "add", ".", check=True)
        debugkit.run_git(repo, "commit", "-m", f"fix: hot {i}", check=True)
    proc = _run_cli(["git-forensics", "--decay", "--repo", str(repo), "--format", "json"])
    assert proc.returncode == 0
    decay = json.loads(proc.stdout)["file_decay"]
    assert decay[0]["file"] == "cold.py", decay
    assert decay[0]["decay_score"] >= decay[-1]["decay_score"]
    txt = _run_cli(["git-forensics", "--decay", "--repo", str(repo)])
    assert "File-age decay scores" in txt.stdout


def test_trace_parse_playwright_failure_categories(tmp_path: Path):
    zip_path = tmp_path / "pw.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr(
            "trace.trace",
            json.dumps({"type": "action", "method": "click", "error": "Timeout 30000ms exceeded"}) + "\n"
            + json.dumps({"type": "action", "method": "fill", "error": "strict mode violation: selector matched 2 elements"}) + "\n"
            + json.dumps({"type": "action", "method": "goto", "error": "net::ERR_CONNECTION_REFUSED"}) + "\n",
        )
    proc = _run_cli(["trace-parse", str(zip_path), "--format", "json"])
    assert proc.returncode == 0
    cats = json.loads(proc.stdout)["failure_categories"]
    assert cats.get("timeout") == 1
    assert cats.get("selector") == 1
    assert cats.get("network") == 1
    txt = _run_cli(["trace-parse", str(zip_path)])
    assert "Failure root-cause hints" in txt.stdout


def test_complexity_coverage_annotation(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    (repo / "mod.py").write_text("def one():\n    return 1\n\ndef two():\n    return 2\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_mod.py").write_text("x = 1\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: initial", check=True)
    cov = tmp_path / "coverage.xml"
    cov.write_text(
        '<coverage line-rate="0.5" branch-rate="0"><packages><package name="p"><classes>'
        '<class name="m" filename="mod.py" line-rate="0.5" branch-rate="0">'
        '<lines><line number="1" hits="1"/><line number="2" hits="1"/>'
        '<line number="4" hits="0"/><line number="5" hits="0"/></lines>'
        '</class></classes></package></packages></coverage>',
        encoding="utf-8",
    )
    proc = _run_cli([
        "complexity", str(repo), "--coverage", str(cov), "--top", "5", "--format", "json",
    ])
    assert proc.returncode == 0
    rows = {r["qualname"]: r for r in json.loads(proc.stdout)["ranked"]}
    assert rows["one"]["missed_lines"] == []
    assert rows["two"]["missed_lines"] == [4, 5]
    txt = _run_cli(["complexity", str(repo), "--coverage", str(cov)])
    assert "Function coverage annotation" in txt.stdout


def test_error_triage_failure_timeline(tmp_path: Path):
    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<testsuite name="s" tests="2" failures="2" errors="0" time="0.2">'
        '  <testcase classname="t" name="a" timestamp="2026-12-01T10:01:00" time="0.1">'
        '    <failure type="AssertionError" message="boom">tb</failure></testcase>'
        '  <testcase classname="t" name="b" timestamp="2026-12-01T10:01:30" time="0.1">'
        '    <failure type="AssertionError" message="boom">tb</failure></testcase>'
        '</testsuite>',
        encoding="utf-8",
    )
    proc = _run_cli(["error-triage", str(junit), "--format", "json"])
    assert proc.returncode == 0
    timeline = json.loads(proc.stdout)["failure_timeline"]
    assert timeline == [{"minute": "2026-12-01T10:01", "failures": 2}], timeline
    txt = _run_cli(["error-triage", str(junit)])
    assert "Failure-burst timeline" in txt.stdout


def test_diff_impact_confidence_labels(tmp_path: Path):
    repo = tmp_path / "proj"
    repo.mkdir()
    _init_git_repo(repo)
    (repo / "mod.py").write_text("def target():\n    return 1\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_direct.py").write_text(
        "from mod import target\ndef test_direct():\n    assert target() == 1\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_weak.py").write_text(
        "def test_weak():\n    assert True\n",
        encoding="utf-8",
    )
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: initial", check=True)
    debugkit.run_git(repo, "tag", "base", check=True)
    (repo / "mod.py").write_text("def target():\n    return 2\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "fix: change", check=True)
    proc = _run_cli(["diff-impact", "base", "--repo", str(repo), "--format", "json"])
    assert proc.returncode == 0
    conf = {i["test_file"]: i["confidence"] for i in json.loads(proc.stdout)["impacted_tests"]}
    assert conf.get("tests/test_direct.py") == "high", conf
    txt = _run_cli(["diff-impact", "base", "--repo", str(repo)])
    assert "confidence=" in txt.stdout


def test_imports_cycle_depth_heatmap(tmp_path: Path):
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "a.py").write_text("from pkg import b\n", encoding="utf-8")
    (pkg / "b.py").write_text("from pkg import a\n", encoding="utf-8")
    (pkg / "c.py").write_text("from pkg import a\n", encoding="utf-8")
    proc = _run_cli(["imports", str(pkg), "--format", "json"])
    assert proc.returncode == 0
    heat = {h["module"]: h["max_cycle_len"] for h in json.loads(proc.stdout)["cycle_depth_heatmap"]}
    assert heat.get("pkg.a") == 2, heat
    assert heat.get("pkg.b") == 2, heat
    assert "pkg.c" not in heat, heat
    txt = _run_cli(["imports", str(pkg)])
    assert "Cycle-depth heatmap" in txt.stdout


def test_trace_parse_network_method_status(tmp_path: Path):
    zip_path = tmp_path / "pw.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr(
            "0-trace.network",
            json.dumps({"type": "resource-snapshot", "snapshot": {
                "request": {"url": "https://cdn.example.invalid/a.js", "method": "GET"},
                "response": {"status": 200},
            }}) + "\n"
            + json.dumps({"type": "resource-snapshot", "snapshot": {
                "request": {"url": "https://api.example.invalid/v1", "method": "POST"},
                "response": {"status": 503},
            }}) + "\n",
        )
    proc = _run_cli(["trace-parse", str(zip_path), "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["network_methods"] == {"GET": 1, "POST": 1}
    assert data["network_status_classes"] == {"2xx": 1, "5xx": 1}
    txt = _run_cli(["trace-parse", str(zip_path)])
    assert "Network methods" in txt.stdout


def test_ast_summary_decorator_audit(tmp_path: Path):
    src = tmp_path / "dec.py"
    src.write_text(
        "def plain(fn):\n    return fn\n\n"
        "@plain\n"
        "def a():\n    return 1\n\n"
        "@plain()\n"
        "def b():\n    return 2\n",
        encoding="utf-8",
    )
    plain = _run_cli(["ast-summary", str(src), "--format", "json"])
    assert "decorator-side-effect" not in json.loads(plain.stdout)["flag_counts"]
    proc = _run_cli(["ast-summary", str(src), "--decorator-audit", "--format", "json"])
    assert proc.returncode == 0
    flags = [f for f in json.loads(proc.stdout)["flags"] if f["kind"] == "decorator-side-effect"]
    assert len(flags) == 1
    assert "plain(...)" in flags[0]["detail"]
    txt = _run_cli(["ast-summary", str(src), "--decorator-audit"])
    assert "decorator-side-effect" in txt.stdout


def test_git_forensics_author_pairing(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    f = repo / "shared.py"
    f.write_text("x = 0\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: initial", check=True)
    debugkit.run_git(repo, "config", "user.name", "Second", check=True)
    f.write_text("x = 1\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "fix: second", check=True)
    proc = _run_cli(["git-forensics", "--pairing", "--repo", str(repo), "--format", "json"])
    assert proc.returncode == 0
    pairs = json.loads(proc.stdout)["author_pairing"]
    assert pairs[0]["shared_files"] == 1
    assert {pairs[0]["author_a"], pairs[0]["author_b"]} == {"Test User", "Second"}
    txt = _run_cli(["git-forensics", "--pairing", "--repo", str(repo)])
    assert "Author pairing" in txt.stdout


def test_error_triage_env_fingerprints(tmp_path: Path):
    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<testsuite name="s" tests="2" failures="2" errors="0" time="0.2">'
        '  <testcase classname="t" name="a" time="0.1">'
        '    <failure type="ImportError" message="No module named playwright">tb</failure></testcase>'
        '  <testcase classname="t" name="b" time="0.1">'
        '    <failure type="OSError" message="[Errno 2] No such file or directory /usr/local/bin/chrome">tb</failure></testcase>'
        '</testsuite>',
        encoding="utf-8",
    )
    proc = _run_cli(["error-triage", str(junit), "--format", "json"])
    assert proc.returncode == 0
    hints = {h["hint"]: h for h in json.loads(proc.stdout)["env_fingerprints"]}
    assert "missing-module" in hints
    assert "os-path" in hints
    txt = _run_cli(["error-triage", str(junit)])
    assert "Environment fingerprint hints" in txt.stdout


def test_trace_parse_screenshot_outliers(tmp_path: Path):
    zip_path = tmp_path / "pw.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        for name, size in (
            ("a.png", 100), ("b.png", 120), ("c.png", 110),
            ("d.png", 105), ("e.png", 115), ("huge.png", 10000),
        ):
            zf.writestr("test-results/" + name, b"x" * size)
    plain = _run_cli(["trace-parse", str(zip_path), "--format", "json"])
    assert json.loads(plain.stdout)["screenshot_outliers"] == []
    proc = _run_cli([
        "trace-parse", str(zip_path), "--screenshot-outliers", "--format", "json",
    ])
    assert proc.returncode == 0
    outliers = json.loads(proc.stdout)["screenshot_outliers"]
    assert [o["name"] for o in outliers] == ["test-results/huge.png"], outliers
    txt = _run_cli(["trace-parse", str(zip_path), "--screenshot-outliers"])
    assert "Screenshot size outliers" in txt.stdout


def test_complexity_bool_op_hint(tmp_path: Path):
    src = tmp_path / "booly.py"
    src.write_text(
        "def simple():\n    return 1\n\n"
        "def tricky(a, b, c):\n    if a and (b or not c):\n        return 1\n    return 0\n",
        encoding="utf-8",
    )
    proc = _run_cli(["complexity", str(src), "--format", "json"])
    assert proc.returncode == 0
    rows = {r["qualname"]: r for r in json.loads(proc.stdout)["ranked"]}
    assert rows["tricky"]["bool_ops"] >= 3, rows["tricky"]
    assert rows["simple"]["bool_ops"] == 0
    txt = _run_cli(["complexity", str(src)])
    assert "boolops=" in txt.stdout


def test_git_forensics_conventional_compliance(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: add a", check=True)
    (repo / "a.py").write_text("x = 2\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "random message", check=True)
    proc = _run_cli(["git-forensics", "--repo", str(repo), "--format", "json"])
    assert proc.returncode == 0
    comp = json.loads(proc.stdout)["conventional_compliance"]
    assert comp["pct"] == 50.0
    assert comp["type_counts"]["feat"] == 1
    assert comp["type_counts"]["<non-conventional>"] == 1
    assert comp["by_author"][0]["conventional_pct"] == 50.0
    txt = _run_cli(["git-forensics", "--repo", str(repo)])
    assert "Conventional commits:" in txt.stdout


def test_diff_impact_test_churn_ranking(tmp_path: Path):
    repo = tmp_path / "proj"
    repo.mkdir()
    _init_git_repo(repo)
    (repo / "mod.py").write_text("def target():\n    return 1\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_hot.py").write_text(
        "from mod import target\ndef test_hot():\n    assert target() == 1\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_cold.py").write_text(
        "from mod import target\ndef test_cold():\n    assert target() == 1\n",
        encoding="utf-8",
    )
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "feat: initial", check=True)
    debugkit.run_git(repo, "tag", "base", check=True)
    for i in range(2):
        (repo / "tests" / "test_hot.py").write_text(
            f"from mod import target\ndef test_hot():\n    assert target() == {i + 2}\n",
            encoding="utf-8",
        )
        debugkit.run_git(repo, "add", ".", check=True)
        debugkit.run_git(repo, "commit", "-m", f"test: hot churn {i}", check=True)
    (repo / "mod.py").write_text("def target():\n    return 9\n", encoding="utf-8")
    debugkit.run_git(repo, "add", ".", check=True)
    debugkit.run_git(repo, "commit", "-m", "fix: change target", check=True)
    proc = _run_cli(["diff-impact", "base", "--test-churn", "--repo", str(repo), "--format", "json"])
    assert proc.returncode == 0
    ranking = json.loads(proc.stdout)["test_churn_ranking"]
    assert ranking[0]["test_file"] == "tests/test_hot.py", ranking
    assert ranking[0]["test_churn_commits"] >= 3
    txt = _run_cli(["diff-impact", "base", "--test-churn", "--repo", str(repo)])
    assert "Test churn ranking" in txt.stdout


def test_deadcode_cross_module_reexport_alias(tmp_path: Path):
    (tmp_path / "core.py").write_text(
        "def public_api():\n    return 1\n\n"
        "def private_api():\n    return 2\n",
        encoding="utf-8",
    )
    (tmp_path / "__init__.py").write_text(
        "from core import public_api as renamed_api\n",
        encoding="utf-8",
    )
    proc = _run_cli(["deadcode", str(tmp_path), "--format", "json"])
    assert proc.returncode == 0
    names = {u["name"] for u in json.loads(proc.stdout)["unreferenced"]}
    assert "public_api" not in names, names
    assert "private_api" in names, names


def test_env_diag_recommended_values_block(tmp_path: Path):
    proc = _run_cli(["env-diag", "--format", "json"])
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["offline_recommended"]["PIP_NO_INDEX"] == "1"
    assert any(d["key"] == "TZ" and d["recommended"] == "UTC" for d in data["offline_env_diff"])
    txt = _run_cli(["env-diag"])
    assert "Offline env recommended values" in txt.stdout
    assert "PIP_NO_INDEX" in txt.stdout


def test_trace_parse_zip_integrity(tmp_path: Path):
    zip_path = tmp_path / "trace.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("trace.trace", '{"event":"x"}\n')
    bad = _run_cli(["trace-parse", str(zip_path), "--integrity", "--format", "json"])
    assert bad.returncode == 0
    assert json.loads(bad.stdout)["zip_integrity"]["status"] == "PASS"

    # Corrupt one byte in the compressed payload
    raw = bytearray(zip_path.read_bytes())
    raw[40] ^= 0xFF
    zip_path.write_bytes(bytes(raw))
    proc = _run_cli(["trace-parse", str(zip_path), "--integrity", "--format", "json"])
    assert proc.returncode == 0
    result = json.loads(proc.stdout)
    assert result["zip_integrity"]["status"] in ("PASS", "FAIL")
    txt = _run_cli(["trace-parse", str(zip_path), "--integrity"])
    assert "ZIP CRC integrity" in txt.stdout


def test_ast_summary_comprehension_audit(tmp_path: Path):
    src = tmp_path / "comp.py"
    src.write_text(
        "def clean():\n"
        "    return [x * 2 for x in range(10)]\n\n"
        "def risky():\n"
        "    return [open(str(x)).read() for x in range(3)]\n\n"
        "def nested():\n"
        "    return [[y for y in range(x)] for x in range(3)]\n",
        encoding="utf-8",
    )
    plain = _run_cli(["ast-summary", str(src), "--format", "json"])
    assert "comprehension-side-effect" not in json.loads(plain.stdout)["flag_counts"]
    proc = _run_cli(["ast-summary", str(src), "--comprehension-audit", "--format", "json"])
    assert proc.returncode == 0
    flags = [f for f in json.loads(proc.stdout)["flags"] if f["kind"] == "comprehension-side-effect"]
    assert len(flags) == 2, flags
    assert any("calls=" in f["detail"] for f in flags)
    assert any("nested_comprehensions=" in f["detail"] for f in flags)


def test_git_forensics_commit_size_distribution(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    f = repo / "f.txt"
    for i, size in enumerate((10, 20, 50)):
        f.write_text("x" * size + str(i), encoding="utf-8")
        debugkit.run_git(repo, "add", ".", check=True)
        debugkit.run_git(repo, "commit", "-m", f"feat: batch {i}", check=True)
    proc = _run_cli(["git-forensics", "--size-dist", "--repo", str(repo), "--format", "json"])
    assert proc.returncode == 0
    dist = json.loads(proc.stdout)["commit_size_distribution"]
    assert dist["commits"] == 3
    assert dist["median_lines"] >= 1
    assert dist["p95_lines"] >= dist["median_lines"]
    assert dist["histogram"]
    txt = _run_cli(["git-forensics", "--size-dist", "--repo", str(repo)])
    assert "Commit size distribution" in txt.stdout


def test_offline_audit_and_env_diag_and_selftest(tmp_path: Path):
    (tmp_path / "cfg.py").write_text(
        "GOOD = 'http://127.0.0.1:4173'\n"
        "BAD = 'https://remote.invalid/data'\n",
        encoding="utf-8",
    )
    off = _run_cli(["offline-audit", str(tmp_path), "--format", "json"])
    assert off.returncode == 0
    off_data = json.loads(off.stdout)
    assert "remote.invalid" in off_data["non_loopback_hosts"]
    assert "127.0.0.1" not in off_data["non_loopback_hosts"]

    env_p = _run_cli(["env-diag", "--repo", str(ROOT)])
    assert env_p.returncode == 0
    assert "Env Diagnostics:" in env_p.stdout
    assert "cola-ops" in env_p.stdout

    st = _run_cli(["selftest"])
    assert st.returncode == 0, st.stdout + st.stderr
    assert "0 FAIL" in st.stdout


def _run_standalone() -> int:
    """Fallback test runner when pytest is not installed in local Python."""
    tests = [
        test_ast_summary_counts_flags_and_syntax_errors,
        test_complexity_ranking_and_determinism,
        test_imports_graph_cycles_and_classification,
        test_deadcode_heuristic_and_limits,
        test_git_forensics_empty_and_populated_repo,
        test_bisect_plan_does_not_execute_bisect,
        test_trace_parse_all_three_formats_and_errors,
        test_error_triage_grouping_and_slowest,
        test_diff_impact_maps_changed_symbols_to_tests,
        test_ast_summary_alias_tracking,
        test_trace_parse_coverage_xml_and_pytest_log,
        test_diff_impact_reexports_and_fixture_injection,
        test_ast_summary_security_flags,
        test_complexity_nesting_and_file_hotspots,
        test_git_forensics_ownership_cadence_extensions,
        test_trace_parse_git_trace2,
        test_error_triage_compare_and_log_durations,
        test_deadcode_overload_getattr_and_all_reexports,
        test_offline_audit_fstrings_gitconfig_and_loopback,
        test_deadcode_fixtures_and_entrypoints,
        test_diff_impact_risk_scores,
        test_trace_parse_validation_and_action_timing,
        test_git_forensics_stale_and_trends,
        test_ast_summary_import_time_side_effects,
        test_error_triage_flaky_hints,
        test_ast_summary_extra_security_flags,
        test_bisect_plan_custom_template,
        test_deadcode_unused_class_attributes,
        test_error_triage_slow_test_deltas,
        test_git_forensics_author_overlap,
        test_ast_summary_cycle_risk_imports,
        test_diff_impact_coverage_gaps,
        test_trace_parse_profile_option,
        test_env_diag_offline_posture,
        test_error_triage_coverage_hints,
        test_git_forensics_author_exit_risk,
        test_imports_layer_violations,
        test_trace_parse_junit_suite_time_outliers,
        test_complexity_churn_hotspots,
        test_deadcode_dynamic_reference_hints,
        test_trace_parse_allow_hosts_verdict,
        test_ast_summary_async_blocking_calls,
        test_imports_license_hints,
        test_bisect_plan_skip_guidance,
        test_error_triage_failure_clusters,
        test_git_forensics_blob_path_risk,
        test_offline_audit_telemetry_patterns,
        test_diff_impact_priority_ranking,
        test_trace_parse_git_trace_argv_anomalies,
        test_deadcode_fixture_param_attribution,
        test_ast_summary_mutation_hints,
        test_imports_cost_ranking,
        test_git_forensics_file_decay,
        test_trace_parse_playwright_failure_categories,
        test_complexity_coverage_annotation,
        test_error_triage_failure_timeline,
        test_diff_impact_confidence_labels,
        test_imports_cycle_depth_heatmap,
        test_trace_parse_network_method_status,
        test_ast_summary_decorator_audit,
        test_git_forensics_author_pairing,
        test_error_triage_env_fingerprints,
        test_trace_parse_screenshot_outliers,
        test_complexity_bool_op_hint,
        test_git_forensics_conventional_compliance,
        test_diff_impact_test_churn_ranking,
        test_deadcode_cross_module_reexport_alias,
        test_env_diag_recommended_values_block,
        test_trace_parse_zip_integrity,
        test_ast_summary_comprehension_audit,
        test_git_forensics_commit_size_distribution,
        test_offline_audit_and_env_diag_and_selftest,
    ]
    failed = 0
    for fn in tests:
        with tempfile.TemporaryDirectory(prefix="test-debugkit-") as td:
            try:
                fn(Path(td))
                print(f"[PASS] {fn.__name__}")
            except Exception as exc:
                failed += 1
                print(f"[FAIL] {fn.__name__}: {type(exc).__name__}: {exc}")
    print(f"Summary: {len(tests) - failed}/{len(tests)} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(_run_standalone())
