#!/bin/sh
# Build a small command-line GNU Octave for the v86 guest in podman. Output: build/octave/octave.tar.gz (/opt/octave)
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$ROOT/build/octave_build" "$ROOT/build/octave"
podman run --rm --platform linux/386 -e JOBS="${JOBS:-10}" -v "$ROOT/image":/image:ro \
    -v "$ROOT/build/octave_build":/build -v "$ROOT/build/octave":/out \
    docker.io/i386/alpine:3.24 sh /image/build_octave_i386.sh
