# Low-footprint offline E2E image. Build/run locally or on any small VM later.
# Uses system-lib Python + staged wheels; NO browser download at build time.
FROM python:3.12-slim-bookworm

ENV PIP_NO_INDEX=1 \
    PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers \
    PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/opt/chrome-for-testing/chrome-linux64/chrome \
    PW_TEST_HTML_REPORT_OPEN=never \
    TZ=UTC LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONHASHSEED=0 NO_COLOR=1

WORKDIR /e2e
COPY requirements.txt /e2e/
COPY wheels/ /opt/wheels/
RUN python -m pip install --no-index --find-links=/opt/wheels -r requirements.txt

# Chrome for Testing must be supplied via build context (chrome-linux64/).
COPY chrome-linux64/ /opt/chrome-for-testing/chrome-linux64/
RUN chmod +x /opt/chrome-for-testing/chrome-linux64/chrome

COPY . /e2e
RUN python -m pytest --collect-only -q >/dev/null

CMD ["python", "-m", "pytest", "-q", "--no-cov", "--base-url=http://127.0.0.1:4173"]
