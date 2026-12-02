# Convenience Makefile for connected staging hosts and local dev workstations.
# Note: Inside the strict airgapped VM, `make` is NOT required; run Python/pytest directly.

PYTHON ?= python3
VENV ?= /opt/e2e-venv
VENV_PY ?= $(VENV)/bin/python
WHEELS ?= /opt/wheels
BASE_REF ?= HEAD~1
BASE_URL ?= http://127.0.0.1:4173
CDP_URL ?= http://127.0.0.1:9222

export PIP_NO_INDEX := 1
export PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD := 1
export PW_TEST_HTML_REPORT_OPEN := never
export TZ := UTC
export LANG := C.UTF-8
export LC_ALL := C.UTF-8
export PYTHONHASHSEED := 0
export NO_COLOR := 1

.PHONY: help wheels install-offline collect smoke repo-scan changes audit ast-check debugkit-ast debugkit-forensics gen-cola-config cdp-probe open-report bundle clean-artifacts

help:
	@echo "Offline E2E Playwright Kit targets (Python-only inside strict VMs):"
	@echo "  make wheels           - Connected host: download wheels to $(WHEELS)"
	@echo "  make install-offline  - Airgapped VM: create $(VENV) and install from $(WHEELS)"
	@echo "  make collect          - Verify pytest test discovery offline"
	@echo "  make smoke            - Run fast smoke E2E checks"
	@echo "  make repo-scan        - Run repo structure, route inventory, a11y, zero-WAN scans"
	@echo "  make changes          - Run changed-code impact tests against $(BASE_REF)"
	@echo "  make audit            - Run full tools/e2e_audit.py pipeline"
	@echo "  make ast-check        - Pure-stdlib Python syntax + compileall check"
	@echo "  make debugkit-ast     - Run tools/debugkit.py ast-summary & complexity (when present)"
	@echo "  make debugkit-forensics - Run tools/debugkit.py git-forensics & diff-impact (when present)"
	@echo "  make gen-cola-config  - Regenerate & verify cola-tools.gitconfig (when present)"
	@echo "  make cdp-probe        - Probe offline Chrome for Testing CDP at $(CDP_URL)"
	@echo "  make open-report      - Open artifacts/report.html in Chrome for Testing"
	@echo "  make bundle           - Rebuild SETUP.xlsx and mega-guide/dist/bundle.zip"
	@echo "  make clean-artifacts  - Remove local artifacts/ output directory"

wheels:
	$(PYTHON) -m pip download --dest $(WHEELS) -r requirements.txt

install-offline:
	$(PYTHON) -m venv $(VENV)
	$(VENV_PY) -m pip install --no-index --find-links=$(WHEELS) -r requirements.txt

collect:
	$(PYTHON) -m pytest --collect-only -q

smoke:
	$(PYTHON) -m pytest -q --no-cov -k smoke --base-url=$(BASE_URL)

repo-scan:
	$(PYTHON) -m pytest -q -m repo --no-cov --base-url=$(BASE_URL)

changes:
	E2E_BASE_REF=$(BASE_REF) $(PYTHON) -m pytest -q -m changes --no-cov --base-url=$(BASE_URL)

audit:
	$(PYTHON) tools/e2e_audit.py --base $(BASE_REF) --base-url $(BASE_URL)

ast-check:
	$(PYTHON) -m compileall -q .

debugkit-ast:
	$(PYTHON) tools/debugkit.py ast-summary .
	$(PYTHON) tools/debugkit.py complexity . --top 15

debugkit-forensics:
	$(PYTHON) tools/debugkit.py git-forensics .
	$(PYTHON) tools/debugkit.py diff-impact --base $(BASE_REF)

gen-cola-config:
	$(PYTHON) tools/gen_cola_config.py --json

cdp-probe:
	$(PYTHON) tools/cola_bridge.py cdp-probe

open-report:
	$(PYTHON) tools/cola_bridge.py open-report

bundle:
	$(PYTHON) mega-guide/tools/build_xlsx.py
	$(PYTHON) mega-guide/tools/pipeline.py

clean-artifacts:
	$(PYTHON) -c "import shutil, pathlib; p = pathlib.Path('artifacts'); shutil.rmtree(p, ignore_errors=True)"
