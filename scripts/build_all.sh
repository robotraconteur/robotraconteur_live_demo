#!/bin/sh
# Build everything (all steps run in podman). Output: build/lite (static JupyterLite site) and build/web.
set -e
cd "$(dirname "$0")"
[ -n "$(ls ../build/wheels/*.whl 2>/dev/null)" ] || ./build_rr_wheel.sh
[ -f ../build/openblas/libopenblas-v86.so ] || ./build_openblas.sh
# Other example languages: small Octave, then the Robot Raconteur clients for Octave, Lua, TypeScript and Racket
[ -f ../build/octave/octave.tar.gz ] || ./build_octave.sh
[ -f ../build/lang_modules/octave/RobotRaconteurOct.oct ] && [ -f ../build/lang_modules/lua/robotraconteur.so ] || \
    LANGS="octave lua" ./build_lang_modules.sh
LANGS="typescript racket" ./build_lang_modules.sh
./build_ur5e_scene.sh
./assemble_web.sh
./build_image.sh
./build_state.sh
PROFILE=ur5e ./build_state.sh
./assemble_web.sh
./build_lite.sh
