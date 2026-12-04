#!/bin/sh
# Run a Playwright test inside podman. The test serves the site on the container's own loopback; no ports are
# published to the host. Usage: scripts/run_tests.sh [test file] [browser]
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
TEST=${1:-tests/test_standalone.py}
BROWSER=${2:-chromium}
PW_IMAGE=${PW_IMAGE:-mcr.microsoft.com/playwright/python:v1.64.0-noble}
podman run --rm --ipc=host -v "$ROOT":/work -w /work -e PYTHONUNBUFFERED=1 "$PW_IMAGE" \
    python3 "$TEST" "$BROWSER"
