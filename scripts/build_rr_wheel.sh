#!/bin/sh
# Build the Robot Raconteur i386 Alpine wheel in podman. Output: build/wheels/
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
RR_SRC=${RR_SRC:-$ROOT/../robotraconteur}
mkdir -p "$ROOT/build/wheels" "$ROOT/build/rr_alpine_i386"
podman run --rm --platform linux/386 -e JOBS="${JOBS:-10}" \
    -v "$RR_SRC":/src/robotraconteur:ro \
    -v "$ROOT/image":/image:ro \
    -v "$ROOT/build/rr_alpine_i386":/build/rr_alpine_i386 \
    -v "$ROOT/build/wheels":/out \
    docker.io/i386/alpine:3.24 sh /image/build_rr_alpine_i386.sh
