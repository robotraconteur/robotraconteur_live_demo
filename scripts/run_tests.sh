#!/bin/sh
# Run a Playwright test inside podman. The test serves the site on the container's own loopback; no ports are
# published to the host. Usage: scripts/run_tests.sh [test file] [browser]
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
TEST=${1:-tests/test_standalone.py}
BROWSER=${2:-chromium}
IMAGE=localhost/rrsandbox-test
if ! podman image exists "$IMAGE"; then
    podman build -t "$IMAGE" -f "$ROOT/tests/Containerfile" "$ROOT/tests" >/dev/null
fi
podman run --rm --ipc=host -v "$ROOT":/work -w /work -e PYTHONUNBUFFERED=1 -e PAGE_QUERY="$PAGE_QUERY" -e SUBPATH="$SUBPATH" -e ONLY="$ONLY" ${SITE_DIR:+-e SITE_DIR="$SITE_DIR"} "$IMAGE" python3 "$TEST" "$BROWSER" $EXTRA_ARGS
