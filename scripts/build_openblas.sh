#!/bin/sh
# Build OpenBLAS for the v86 guest CPU in podman. Output: build/openblas/libopenblas-v86.so
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$ROOT/build/openblas_build" "$ROOT/build/openblas"
podman run --rm --platform linux/386 -v "$ROOT/image":/image:ro -v "$ROOT/build/openblas_build":/build/openblas \
    -v "$ROOT/build/openblas":/out docker.io/i386/alpine:3.24 sh /image/build_openblas_i386.sh
