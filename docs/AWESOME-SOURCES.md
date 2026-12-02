# Awesome Sources for Offline E2E, Codebase Debugging & Chrome Automation

A curated, citable catalog of tools, specifications, documentation, and reference lists powering offline Playwright/pytest testing, Python codebase forensics, Git Cola automation, and airgapped delivery.

> Every entry includes **Name**, **URL**, **one-line why**, and **License** (where published/known).

---

## Contents

- [Playwright, pytest, Puppeteer & Browser Testing](#playwright-pytest-puppeteer--browser-testing)
- [Chrome for Testing & Chrome DevTools Protocol](#chrome-for-testing--chrome-devtools-protocol)
- [Python AST, Static Analysis & Debugging Tools](#python-ast-static-analysis--debugging-tools)
- [Git Forensics & Repository Archaeology](#git-forensics--repository-archaeology)
- [Git Cola & Git GUI Automation](#git-cola--git-gui-automation)
- [OOXML / XLSX & Portable Packaging Specs](#ooxml--xlsx--portable-packaging-specs)
- [Offline, Airgap & Deterministic Testing](#offline-airgap--deterministic-testing)
- [Awesome Lists & Engineering Standards](#awesome-lists--engineering-standards)

---

## Playwright, pytest, Puppeteer & Browser Testing

| Name | URL | Why | License |
| --- | --- | --- | --- |
| **Playwright for Python** | https://playwright.dev/python/docs/intro | Primary browser automation engine with auto-waiting, route interception, and CDP attach. | Apache-2.0 |
| **pytest-playwright** | https://pypi.org/project/pytest-playwright/ | Official pytest plugin providing `browser`, `context`, `page`, and trace/video CLI flags. | Apache-2.0 |
| **pytest** | https://docs.pytest.org/en/stable/ | Core test runner driving markers, strict config, fixtures, and JUnit XML output. | MIT |
| **pytest JUnit XML Output Docs** | https://docs.pytest.org/en/stable/how-to/output.html#creating-junitxml-format-files | Documents `--junitxml=artifacts/junit.xml` consumed by `e2e_audit.py` and `debugkit.py`. | MIT |
| **pytest-html** | https://pypi.org/project/pytest-html/ | Generates `--self-contained-html` single-file reports readable offline with zero CDN calls. | MPL-2.0 |
| **pytest-cov** | https://pypi.org/project/pytest-cov/ | Integrates `coverage.py` branch/line reporting (`coverage.xml`) into pytest runs. | MIT |
| **pytest-xdist** | https://pypi.org/project/pytest-xdist/ | Parallelizes offline suites across local workers (`-n auto --dist=loadscope`). | MIT |
| **pytest-timeout** | https://pypi.org/project/pytest-timeout/ | Kills hung pages or deadlocked browser waits cleanly after `--timeout=60`. | MIT |
| **pytest-randomly** | https://pypi.org/project/pytest-randomly/ | Randomizes test order with a reproducible seed to catch hidden state coupling. | MIT |
| **Puppeteer** | https://pptr.dev/ | Node-first CDP automation alternative when auditing Node-heavy frontend repositories. | Apache-2.0 |
| **pyppeteer** | https://github.com/pyppeteer/pyppeteer | Unofficial Python port of Puppeteer for teams maintaining legacy Python CDP scripts. | MIT |
| **pytest-puppeteer** | https://pypi.org/project/pytest-puppeteer/ | Community pytest fixtures for launching or connecting Puppeteer in Python suites. | MIT |
| **allure-pytest** | https://pypi.org/project/allure-pytest/ | Structured step/attachment adapter for rich offline test artifact archiving. | Apache-2.0 |
| **Playwright Trace Viewer** | https://playwright.dev/python/docs/trace-viewer | Fully offline local GUI (`playwright show-trace trace.zip`) for DOM, network, and console forensics. | Apache-2.0 |
| **pytest-rerunfailures** | https://pypi.org/project/pytest-rerunfailures/ | Isolates genuine regressions from timing flakes during offline root-cause triage. | MPL-2.0 |
| **pytest-mock** | https://pytest-mock.readthedocs.io/ | Thin `mocker` fixture wrapping `unittest.mock` for isolating external boundaries in offline tests. | MIT |

---

## Chrome for Testing & Chrome DevTools Protocol

| Name | URL | Why | License |
| --- | --- | --- | --- |
| **Chrome for Testing Downloads** | https://googlechromelabs.github.io/chrome-for-testing/ | Official versioned Chrome binaries built specifically for reproducible E2E automation. | BSD-3-Clause / Google Chrome Terms |
| **Chrome for Testing Announcement** | https://developer.chrome.com/blog/chrome-for-testing | Explains CfT guarantees: no auto-updates, pinned revisions, and matching `chromedriver`. | CC-BY-4.0 |
| **Chrome for Testing JSON Endpoints** | https://github.com/GoogleChromeLabs/chrome-for-testing | Machine-readable `known-good-versions.json` for connected-host staging pipelines. | Apache-2.0 |
| **Chrome DevTools Protocol (CDP)** | https://chromedevtools.github.io/devtools-protocol/ | Canonical protocol reference for `--remote-debugging-port=9222` inspection and tracing. | BSD-3-Clause |
| **Chromium Command Line Switches** | https://peter.sh/experiments/chromium-command-line-switches/ | Comprehensive reference for flags like `--host-resolver-rules` and `--disable-background-networking`. | Public Reference |
| **W3C WebDriver BiDi** | https://w3c.github.io/webdriver-bidi/ | Emerging bidirectional browser automation standard complementing CDP. | W3C Software/Document License |
| **Chromium NetLog Viewer & net-export** | https://www.chromium.org/developers/design-documents/network-stack/netlog/ | Captures and inspects Chrome DNS/socket/route events offline to verify zero-WAN isolation. | BSD-3-Clause |
| **Perfetto Trace Viewer (Chrome Tracing)** | https://perfetto.dev/docs/quickstart/chrome-tracing | Analyzes Chromium/Playwright `trace.json` CPU, rendering, and network timelines offline. | Apache-2.0 |
| **Chrome Trace Event Format Spec** | https://docs.google.com/document/d/1CvAClvFfyA5R-PhYUmn5OOQtYMH4h6I0nSsKchNAySU | Canonical JSON Event Format specification behind Chromium `about://tracing` timelines. | Public Design Doc |
| **Chrome DevTools Console API** | https://developer.chrome.com/docs/devtools/console/api | Reference for console methods and runtime errors monitored by `conftest.py::browser_health`. | CC-BY-4.0 |
| **W3C ARIA Authoring Practices (APG)** | https://www.w3.org/WAI/ARIA/apg/ | Canonical ARIA landmark and role reference for auditing `artifacts/accessibility.txt`. | W3C Document License |

---

## Python AST, Static Analysis & Debugging Tools

| Name | URL | Why | License |
| --- | --- | --- | --- |
| **Python `ast` (Abstract Syntax Trees)** | https://docs.python.org/3/library/ast.html | Zero-dependency stdlib AST parser for import graphs, call sites, and complexity checks offline. | PSF-2.0 |
| **Python `inspect` Module** | https://docs.python.org/3/library/inspect.html | Stdlib live object, signature, and source-line introspection during debugging. | PSF-2.0 |
| **Python `pdb` Debugger** | https://docs.python.org/3/library/pdb.html | Built-in interactive post-mortem and breakpoint debugger (`pytest --pdb`). | PSF-2.0 |
| **Python `faulthandler` & `trace`** | https://docs.python.org/3/library/faulthandler.html | Stdlib crash traceback dumper for C-extension hangs or deadlocked test workers. | PSF-2.0 |
| **Python `compileall` & `py_compile`** | https://docs.python.org/3/library/compileall.html | Fast offline syntax verification across an entire unfamiliar Python repository. | PSF-2.0 |
| **Ruff** | https://docs.astral.sh/ruff/ | Single-binary Python linter and formatter with zero runtime network dependencies. | MIT |
| **mypy** | https://mypy-lang.org/ | Static type checker for catching interface mismatches before running slow E2E suites. | MIT |
| **Bandit** | https://bandit.readthedocs.io/ | AST-based security scanner for common Python vulnerability patterns offline. | Apache-2.0 |
| **Radon** | https://radon.readthedocs.io/ | Computes cyclomatic complexity, maintainability index, and Halstead metrics on Python files. | MIT |
| **Vulture** | https://github.com/jendrikseipp/vulture | Finds dead code, unused imports, and unreferenced functions via Python AST analysis. | MIT |
| **Coverage.py** | https://coverage.readthedocs.io/ | Core line/branch measurement engine behind `--cov` and `artifacts/coverage.xml`. | Apache-2.0 |
| **Import Linter (Grimp)** | https://import-linter.readthedocs.io/ | Enforces architectural module boundaries using static Python import graphs. | BSD-2-Clause |
| **tree-sitter** | https://tree-sitter.github.io/tree-sitter/ | Incremental polyglot parser for analyzing JS/TS/HTML/CSS alongside Python offline. | MIT |
| **py-tree-sitter** | https://github.com/tree-sitter/py-tree-sitter | Python bindings for `tree-sitter` enabling multi-language CST queries in pure Python scripts. | MIT |
| **Astroid** | https://pylint.readthedocs.io/projects/astroid/en/latest/ | Inference-augmented Python AST library used for deeper symbol and type resolution. | LGPL-2.1 |
| **Lizard** | https://github.com/terryyin/lizard | Zero-dependency cyclomatic complexity, NLOC, and parameter-count analyzer across Python/JS/C. | MIT |
| **PyCG** | https://github.com/vitsalis/PyCG | Practical static call-graph generator for Python repositories without executing untrusted code. | Apache-2.0 |
| **Semgrep** | https://semgrep.dev/docs/ | Lightweight offline rule-based AST pattern scanner for custom bug and security invariants. | LGPL-2.1 |
| **py-spy** | https://github.com/benfred/py-spy | Sampling profiler that attaches to hung Python test processes without restarting or editing code. | MIT |
| **Memray** | https://bloomberg.github.io/memray/ | High-resolution Python memory profiler for diagnosing leaks in long-running E2E suites. | Apache-2.0 |
| **Python `dis` Bytecode Disassembler** | https://docs.python.org/3/library/dis.html | Stdlib bytecode inspector for debugging subtle closure, import, and evaluation bugs offline. | PSF-2.0 |
| **Python `cProfile` & `pstats`** | https://docs.python.org/3/library/profile.html | Built-in deterministic profiler for pinpointing slow Python helpers in offline suites. | PSF-2.0 |
| **Python `tracemalloc`** | https://docs.python.org/3/library/tracemalloc.html | Stdlib allocation tracer for identifying test-suite memory growth with zero extra packages. | PSF-2.0 |
| **Python `modulefinder`** | https://docs.python.org/3/library/modulefinder.html | Stdlib import-dependency scanner for auditing what modules an offline script actually loads. | PSF-2.0 |
| **Python `bdb` Debugger Framework** | https://docs.python.org/3/library/bdb.html | Stdlib debugger base supporting custom line/call tracers in airgapped VMs. | PSF-2.0 |
| **Python `importlib` Stdlib Docs** | https://docs.python.org/3/library/importlib.html | Stdlib module-resolution API (`importlib.util.find_spec`) for offline dependency mapping. | PSF-2.0 |
| **Python `difflib` Stdlib Docs** | https://docs.python.org/3/library/difflib.html | Built-in unified diff and sequence matcher for deterministic snapshot/text comparison. | PSF-2.0 |
| **Python `sqlite3` Stdlib Docs** | https://docs.python.org/3/library/sqlite3.html | Zero-server embedded database for local test-artifact indexing and offline fixture seeding. | PSF-2.0 |
| **Tach** | https://github.com/gauge-sh/tach | Fast dependency and module-boundary analyzer enforcing clean Python package layers offline. | MIT |
| **Pylint** | https://pylint.readthedocs.io/ | Deep AST and control-flow static analyzer catching dead variables, bad signatures, and code smells. | GPL-2.0 |
| **ipdb** | https://github.com/gotcha/ipdb | IPython-powered interactive debugger (`pytest --pdbcls=IPython.terminal.debugger:Pdb`) for triage. | BSD-3-Clause |
| **pudb** | https://documen.tician.de/pudb/ | Full-screen console visual Python debugger that works over plain SSH with zero GUI. | MIT |
| **scc (Sloc, Cloc and Code)** | https://github.com/boyter/scc | Single-binary offline LOC, comment, and complexity estimator across unfamiliar repositories. | MIT |
| **Pydantic** | https://docs.pydantic.dev/ | Static type-checked runtime config validation and JSON Schema export for structured manifests. | MIT |
| **LibCST** | https://libcst.readthedocs.io/ | Concrete Syntax Tree parser preserving formatting/comments for AST-safe Python refactoring. | MIT |
| **code2flow** | https://github.com/scottrogowski/code2flow | Generates DOT/JSON call graphs across Python and JavaScript repositories offline. | MIT |
| **NetworkX** | https://networkx.org/documentation/stable/ | Pure-Python graph engine for analyzing call graphs, import DAGs, and change blast radius. | BSD-3-Clause |
| **pyflakes** | https://github.com/PyCQA/pyflakes | Minimalist pure-wheel AST checker catching undefined names and unused imports rapidly. | MIT |
| **flake8** | https://flake8.pycqa.org/ | Pure-wheel Python linter combining `pycodestyle`, `pyflakes`, and `mccabe` complexity checks. | MIT |
| **pyan3** | https://github.com/Technologicat/pyan | Static Python call-graph generator producing Graphviz DOT diagrams without running code. | GPL-2.0 |
| **Graphviz** | https://graphviz.org/ | Offline graph layout engine (`dot`) rendering DOT call graphs and dependency maps to SVG/PNG. | EPL-1.0 |
| **pydot** | https://github.com/pydot/pydot | Pure-Python Graphviz DOT interface for exporting AST/import graphs from analysis scripts. | MIT |

---

## Git Forensics & Repository Archaeology

| Name | URL | Why | License |
| --- | --- | --- | --- |
| **Git `git-bisect` Documentation** | https://git-scm.com/docs/git-bisect | Binary-search commit history (`git bisect run pytest`) to isolate breaking changes fast. | GPL-2.0 |
| **Git `git-diff` Documentation** | https://git-scm.com/docs/git-diff | Drives changed-file impact mapping (`--name-only --diff-filter=ACMRTUXB`). | GPL-2.0 |
| **Git `git-log` Documentation** | https://git-scm.com/docs/git-log | Powers commit archaeology, churn analysis, `-S`/`-G` pickaxe searches, and author timelines. | GPL-2.0 |
| **Git `git-blame` Documentation** | https://git-scm.com/docs/git-blame | Line-by-line provenance tracking with `-w -M -C` move/copy detection. | GPL-2.0 |
| **Git `git-fsck` Documentation** | https://git-scm.com/docs/git-fsck | Verifies object database integrity on newly transferred or suspect offline repositories. | GPL-2.0 |
| **GitPython** | https://gitpython.readthedocs.io/ | Programmatic Python interface to git objects when stdlib `subprocess` needs higher-level APIs. | BSD-3-Clause |
| **PyDriller** | https://pydriller.readthedocs.io/ | Python framework for mining git commits, diffs, complexity deltas, and bug-fix churn. | Apache-2.0 |
| **Gitleaks** | https://github.com/gitleaks/gitleaks | Single-binary secret scanner to ensure test fixtures and artifacts contain zero credentials. | MIT |
| **git-filter-repo** | https://github.com/newren/git-filter-repo | Fast, safe git history analyzer and rewriting tool for inspecting or stripping oversized blobs. | MIT |
| **pre-commit** | https://pre-commit.com/ | Local-only cached git hook framework for enforcing offline formatting and smoke gates pre-push. | MIT |
| **Git of Theseus** | https://github.com/erikbern/git-of-theseus | Software archaeology tool plotting codebase survival curves and commit half-life from `.git`. | Apache-2.0 |
| **Pro Git — Git Internals** | https://git-scm.com/book/en/v2/Git-Internals-Plumbing-and-Porcelain | Authoritative reference on git blobs, trees, packfiles, and `.git` plumbing layout. | CC-BY-NC-SA-3.0 |
| **Git `git-rev-parse` Plumbing** | https://git-scm.com/docs/git-rev-parse | Resolves `.git` paths (`--git-path cola-ops`), repo roots, and revision ranges in scripts. | GPL-2.0 |
| **pygit2** | https://www.pygit2.org/ | C/`libgit2` Python bindings for high-speed offline repository object, tree, and diff inspection. | GPL-2.0-with-linking-exception |

---

## Git Cola & Git GUI Automation

| Name | URL | Why | License |
| --- | --- | --- | --- |
| **Git Cola Homepage** | https://git-cola.github.io/ | Sleek, Python/PyQt-based Git GUI whose `guitool.*` menu acts as a local automation launch pad. | GPL-2.0 |
| **Git Cola Custom GUI Actions** | https://git-cola.github.io/share/doc/git-cola/html/git-cola.html#custom-gui-actions | Authoritative specification for `cmd`, `needsfile`, `argprompt`, `revprompt`, and injected env vars. | GPL-2.0 |
| **Git Cola v1.9.4 Custom Reference** | https://git-cola.readthedocs.io/en/v1.9.4/custom.html | Detailed examples of custom `guitool` entries, submenus, and shortcut bindings. | GPL-2.0 |
| **git-cola/git-cola Repository** | https://github.com/git-cola/git-cola | Upstream source code (see `cola/cmds.py::RunConfigAction.do`) verifying `sh -c` launch and `DIRNAME` env-injection behavior. | GPL-2.0 |
| **Git `include.path` Config Spec** | https://git-scm.com/docs/git-config#_includes | Enables clean, modular inclusion of `cola-e2e.gitconfig` without mutating user `.gitconfig` directly. | GPL-2.0 |
| **Git `git-gui` (`guitool.*`) Spec** | https://git-scm.com/docs/git-gui | Upstream `guitool.*` configuration contract inherited by Git Cola custom menu actions. | GPL-2.0 |

---

## OOXML / XLSX & Portable Packaging Specs

| Name | URL | Why | License |
| --- | --- | --- | --- |
| **ECMA-376 OOXML Standard** | https://ecma-international.org/publications-and-standards/standards/ecma-376/ | Official open specification for SpreadsheetML `.xlsx` ZIP/XML internals used by `build_xlsx.py`. | Royalty-Free Open Standard |
| **Microsoft Open Spec: MS-XLSX** | https://learn.microsoft.com/en-us/openspecs/office_standards/ms-xlsx/ | Microsoft's companion extensions and worksheet XML reference for `.xlsx` compatibility. | Open Specifications Notice |
| **Python `zipfile` Stdlib Docs** | https://docs.python.org/3/library/zipfile.html | Zero-dependency ZIP archive reader/writer powering both `build_xlsx.py` and `pipeline.py` bundles. | PSF-2.0 |
| **Python `xml.etree.ElementTree`** | https://docs.python.org/3/library/xml.etree.elementtree.html | Stdlib XML parser used by `e2e_audit.py` for JUnit XML and `test_repo_scan.py` for `sitemap.xml`. | PSF-2.0 |
| **openpyxl Documentation** | https://openpyxl.readthedocs.io/ | Reference Python `.xlsx` library (for connected hosts, contrasted with this kit's pure-stdlib writer). | MIT |
| **XlsxWriter** | https://xlsxwriter.readthedocs.io/ | Pure-Python feature-rich `.xlsx` generator when formatting beyond stdlib `build_xlsx.py` is required. | BSD-2-Clause |
| **python-calamine** | https://github.com/dimastbk/python-calamine | Fast Rust-backed `.xlsx`/`.ods` reader for ingesting large offline spreadsheet config workbooks. | MIT |

---

## Offline, Airgap & Deterministic Testing

| Name | URL | Why | License |
| --- | --- | --- | --- |
| **pip Installing from Local Packages** | https://pip.pypa.io/en/stable/topics/local-project-installs/ | Canonical `--no-index --find-links=/opt/wheels` pattern for airgapped Python environments. | MIT |
| **PEP 427 — The Wheel Binary Package Format** | https://peps.python.org/pep-0427/ | Defines `.whl` deterministic binary packaging for zero-compile offline installs. | Public Domain / PSF |
| **Reproducible Builds Project** | https://reproducible-builds.org/docs/ | Best practices for deterministic timestamps (`TZ=UTC`), `PYTHONHASHSEED=0`, and checksums. | CC-BY-SA-4.0 / GPL-3.0 |
| **Playwright Docker Images** | https://playwright.dev/python/docs/docker | Official container dependency baselines for headless Chromium / Chrome system libraries. | Apache-2.0 |
| **Docker `save` & `load` CLI** | https://docs.docker.com/reference/cli/docker/image/save/ | Exports and loads offline E2E container images as `.tar` archives for airgapped runners. | Apache-2.0 |
| **Beautiful Soup 4 + lxml** | https://www.crummy.com/software/BeautifulSoup/bs4/doc/ | Offline HTML/DOM inspection utilities included in `requirements.txt` for static page parsing. | MIT |
| **Hypothesis** | https://hypothesis.readthedocs.io/ | Property-based testing for pytest that deterministically shrinks failing input edge cases offline. | MPL-2.0 |
| **pytest-benchmark** | https://pytest-benchmark.readthedocs.io/ | Micro-benchmark plugin for tracking timing regressions across offline commits with JSON export. | BSD-2-Clause |
| **diff-cover** | https://diff-cover.readthedocs.io/ | Inspects `coverage.xml` against `git diff` to highlight untested lines in changed code. | Apache-2.0 |
| **Zeal Offline Docset Browser** | https://zealdocs.org/ | Airgap-friendly offline docset viewer for consulting Python, Playwright, and HTTP docs with zero WAN. | GPL-3.0 |
| **pip-audit** | https://pypi.org/project/pip-audit/ | Audits Python wheels against a pre-staged vulnerability DB snapshot prior to airgap transfer. | Apache-2.0 |
| **CycloneDX Python** | https://cyclonedx-python-library.readthedocs.io/ | Generates offline SBOMs (JSON/XML) for staged wheel inventories prior to airgap transfer. | Apache-2.0 |
| **Syft** | https://github.com/anchore/syft | Single-binary SBOM generator for offline container images, wheel directories, and Linux rootfs. | Apache-2.0 |
| **pip-licenses** | https://github.com/raimon49/pip-licenses | Exports deterministic license compliance tables for all wheels installed in an airgapped venv. | MIT |
| **pip-tools** | https://pip-tools.readthedocs.io/ | Compiles pinned `requirements.txt` lockfiles (`pip-compile --generate-hashes`) before staging wheels. | BSD-3-Clause |
| **tox** | https://tox.wiki/ | Reproducible isolated Python test matrix runner compatible with local offline wheelhouses. | MIT |

---

## Awesome Lists & Engineering Standards

| Name | URL | Why | License |
| --- | --- | --- | --- |
| **sindresorhus/awesome** | https://github.com/sindresorhus/awesome | Canonical curation standard and style manifesto for Awesome-style GitHub repositories. | CC0-1.0 |
| **vinta/awesome-python** | https://github.com/vinta/awesome-python | Broadest curated directory of Python testing, debugging, and static-analysis libraries. | CC0-1.0 |
| **mxschmitt/awesome-playwright** | https://github.com/mxschmitt/awesome-playwright | Community catalog of Playwright plugins, reporters, CI patterns, and debugging guides. | CC0-1.0 |
| **Keep a Changelog (v1.1.0)** | https://keepachangelog.com/en/1.1.0/ | Format followed by `CHANGELOG.md` for human-readable release history. | MIT |
| **Semantic Versioning (v2.0.0)** | https://semver.org/spec/v2.0.0.html | Versioning contract used for kit releases and migration bundle manifests. | CC-BY-3.0 |
| **Conventional Commits (v1.0.0)** | https://www.conventionalcommits.org/en/v1.0.0/ | Commit message standard (`feat:`, `fix:`, `docs:`, `test:`) enforced in `CONTRIBUTING.md`. | CC-BY-3.0 |
| **JSON Schema Specification** | https://json-schema.org/specification | Open schema contract for validating `repo-structure.json`, `e2e-audit.json`, and `manifest.json`. | Academic / BSD-style |
| **SARIF Specification (v2.1.0)** | https://docs.oasis-open.org/sarif/sarif/v2.1.0/sarif-v2.1.0.html | OASIS standard JSON schema for portable static-analysis, lint, and triage reports. | OASIS Open Standard |
