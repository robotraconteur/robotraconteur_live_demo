#!/bin/sh
# Run a Playwright test inside podman. The test serves the site on the container's own loopback; no ports are
# published to the host. Usage: scripts/run_tests.sh [test file] [browser]
# HEADED=1 runs the browser with a window on a virtual X display (xvfb-run): headless Firefox has no WebGL, which the
# UR5e page needs.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
TEST=${1:-tests/test_standalone.py}
BROWSER=${2:-chromium}
IMAGE=localhost/rrsandbox-test
if ! podman image exists "$IMAGE"; then
    podman build -t "$IMAGE" -f "$ROOT/tests/Containerfile" "$ROOT/tests" >/dev/null
fi
podman run --rm --init --ipc=host -v "$ROOT":/work -w /work -e PYTHONUNBUFFERED=1 -e PAGE_QUERY="$PAGE_QUERY" -e SUBPATH="$SUBPATH" -e ONLY="$ONLY" -e SKIP="$SKIP" -e HEADED="$HEADED" ${SITE_DIR:+-e SITE_DIR="$SITE_DIR"} "$IMAGE" ${HEADED:+xvfb-run -a -s "-screen 0 1920x1080x24"} python3 "$TEST" "$BROWSER" $EXTRA_ARGS
