#!/usr/bin/env bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
export PIP_NO_INDEX=1
export PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
export PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers
export TZ=UTC
export LANG=C.UTF-8
export LC_ALL=C.UTF-8
python3 -m venv /opt/e2e-venv
/opt/e2e-venv/bin/python -m pip install --no-index --find-links=/opt/wheels --upgrade pip setuptools wheel
/opt/e2e-venv/bin/python -m pip install --no-index --find-links=/opt/wheels -r /opt/e2e/requirements.txt
test -x /usr/bin/google-chrome
/usr/bin/google-chrome --version
/opt/e2e-venv/bin/python -m playwright --version
/opt/e2e-venv/bin/python -m pytest --collect-only -q
/opt/e2e-venv/bin/python /opt/e2e/tools/e2e_audit.py --base HEAD~1 --base-url http://127.0.0.1:4173
