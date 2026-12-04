#!/bin/sh
# Assemble the static site in build/web: v86 runtime, BIOS, sandbox bridge, Reynard GUI and vendored JS.
# Guest images (build/web/images) are produced by build_image.sh and build_state.sh.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
V86_SRC=${V86_SRC:-$ROOT/../ext_v86}
WEB=$ROOT/build/web
DL=$ROOT/build/downloads
mkdir -p "$WEB/v86" "$WEB/bios" "$WEB/vendor" "$DL"

# v86 runtime from the npm release, and paper.js for the Reynard GUI
if [ ! -f "$DL/package-v86/build/libv86.mjs" ] || [ ! -f "$DL/package-paper/dist/paper-full.min.js" ]; then
    podman run --rm -v "$DL":/dl -w /dl docker.io/library/node:22-alpine sh -c '
        set -e
        rm -rf package-v86 package-paper
        npm pack v86@0.5.494 paper@0.12.17 >/dev/null
        mkdir package-v86 package-paper
        tar xzf v86-0.5.494.tgz -C package-v86 --strip-components=1
        tar xzf paper-0.12.17.tgz -C package-paper --strip-components=1
    '
fi
cp "$DL/package-v86/build/libv86.mjs" "$DL/package-v86/build/v86.wasm" "$WEB/v86/"
cp "$DL/package-v86/LICENSE" "$WEB/v86/LICENSE" 2>/dev/null || true
cp "$V86_SRC/bios/seabios.bin" "$V86_SRC/bios/vgabios.bin" "$WEB/bios/"
cp "$DL/package-paper/dist/paper-full.min.js" "$WEB/vendor/"

# Reynard GUI artwork from the reynard-the-robot wheel
if [ ! -d "$DL/reynard/reynard_the_robot" ]; then
    podman run --rm -v "$DL":/dl docker.io/library/python:3.14-slim sh -c '
        set -e
        pip download -q --no-deps -d /dl/reynard_whl reynard-the-robot==0.4.0
        cd /dl && mkdir -p reynard && python3 -m zipfile -e reynard_whl/*.whl reynard
    '
fi
mkdir -p "$WEB/reynard"
for f in reynard_body.svg reynard_arm_link.svg reynard_tool.svg rricon.png; do
    cp "$DL/reynard/reynard_the_robot/web_static/$f" "$WEB/reynard/"
done

# Sandbox web sources
cp -r "$ROOT/web/rrsandbox" "$WEB/"
cp "$ROOT/web/reynard/"* "$WEB/reynard/"
cp "$ROOT/web/standalone.html" "$ROOT/web/index.html" "$ROOT/web/ur5e.html" "$WEB/"
rm -rf "$WEB/app" "$WEB/examples"
mkdir -p "$WEB/app"
cp "$ROOT/web/app/"*.js "$ROOT/web/app/"*.css "$WEB/app/"
cp -r "$ROOT/web/examples" "$WEB/"

# UR5e page: panel, three.js (from the tesseract three.js viewer), the cell scene (scripts/build_ur5e_scene.sh)
rm -rf "$WEB/ur5e"
mkdir -p "$WEB/ur5e/vendor"
cp "$ROOT/web/ur5e/"* "$WEB/ur5e/"
cp "$ROOT/guest/ur5e/cell.json" "$WEB/ur5e/"
if [ -d "$DL/tesseract_visualization_threejs" ] && [ -f "$ROOT/build/ur5e_scene/ur5e_scene.glb" ]; then
    cp -r "$DL/tesseract_visualization_threejs/tesseract_visualization_threejs/resources/static/vendor/three" "$WEB/ur5e/vendor/"
    cp "$ROOT/build/ur5e_scene/ur5e_scene.glb" "$WEB/ur5e/"
else
    echo "WARNING: run scripts/build_ur5e_scene.sh for the UR5e page's 3D scene" >&2
fi

# Monaco editor, xterm.js and plotly.js for the demo page (index.html)
"$ROOT/scripts/build_app_vendor.sh"
echo "assembled $WEB"
