#!/bin/sh
# Run the other-language examples (Octave, Lua, ...) natively in an i386 Alpine container against the Reynard
# service, through guest/rr_lang_runner.py. Needs build/wheels, build/lang_modules and build/octave.
# Usage: scripts/run_lang_native_test.sh [lang ...]
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
podman run --rm --platform linux/386 -v "$ROOT":/work:ro -e PYTHONUNBUFFERED=1 docker.io/i386/alpine:3.24 sh -c '
    set -e
    apk add -q python3 py3-numpy py3-pip py3-aiohttp py3-requests py3-blinker libstdc++ lua5.4 \
        libgfortran libgomp openblas pcre2 nodejs racket >/dev/null
    pip install -q --break-system-packages --no-cache-dir /work/build/wheels/*.whl
    pip install -q --break-system-packages --no-cache-dir --no-deps reynard-the-robot==0.4.0 drekar-launch-process
    pip install -q --break-system-packages --no-cache-dir python-socketio importlib-resources
    sh /work/image/install_lang_runtimes.sh /work/build
    python3 /work/tests/lang_native_test.py "$@"
' sh "$@"
