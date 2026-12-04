#!/bin/sh
# Build everything (all steps run in podman). Output: build/lite (static JupyterLite site) and build/web.
set -e
cd "$(dirname "$0")"
[ -n "$(ls ../build/wheels/*.whl 2>/dev/null)" ] || ./build_rr_wheel.sh
[ -f ../build/openblas/libopenblas-v86.so ] || ./build_openblas.sh
./build_ur5e_scene.sh
./assemble_web.sh
./build_image.sh
./build_state.sh
PROFILE=ur5e ./build_state.sh
./assemble_web.sh
./build_lite.sh
