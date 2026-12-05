#!/bin/sh
# Run the UR5e simulation service natively (x86_64, PyPI Robot Raconteur) in podman and test it with clients.
# Much faster than the emulator for checking guest/ur5e_sandbox.py changes.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$ROOT/build/pip-cache"
podman run --rm -v "$ROOT":/work:ro -v "$ROOT/build/pip-cache":/pip-cache -e PIP_CACHE_DIR=/pip-cache \
    -e PYTHONUNBUFFERED=1 docker.io/library/python:3.12-slim sh -c '
    set -e
    pip install -q --root-user-action=ignore robotraconteur robotraconteurcompanion robotraconteur-abstract-robot \
        general-robotics-toolbox scipy pillow pyyaml ipython 2>&1 | grep -v notice || true
    python3 /work/tests/ur5e_native_test.py
'
