#!/bin/sh
# Build the robotraconteur-mini-training-sim-assets wheel and sdist (podman) -> build/assets_wheel/dist
# The package sources are in packaging/assets_wheel; this stages them with the UR5e panel (web/ur5e), cell.json, the
# cell scene and the three.js files. Builds the scene first (scripts/build_ur5e_scene.sh) if it is missing.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
DL=$ROOT/build/downloads
OUT=$ROOT/build/assets_wheel
SCENE=$ROOT/build/ur5e_scene/ur5e_scene.glb
THREE=$DL/tesseract_visualization_threejs/tesseract_visualization_threejs/resources/static/vendor/three

if [ ! -f "$SCENE" ] || [ ! -d "$THREE" ]; then
    "$ROOT/scripts/build_ur5e_scene.sh"
fi

rm -rf "$OUT"
STAGE=$OUT/src
PKG=$STAGE/robotraconteur_mini_training_sim_assets
WEB=$PKG/web
mkdir -p "$STAGE" "$OUT/dist"
cp -r "$ROOT/packaging/assets_wheel/." "$STAGE/"
mkdir -p "$WEB" "$STAGE/LICENSES"
cp "$ROOT/web/ur5e/index.html" "$ROOT/web/ur5e/ur5e_panel.js" "$ROOT/web/ur5e/tesseract_viewer.js" \
    "$ROOT/web/ur5e/transport.js" "$ROOT/web/ur5e/ur5e.css" "$ROOT/guest/ur5e/cell.json" "$SCENE" "$WEB/"
# Only the three.js modules the panel imports
for f in LICENSE build/three.module.js examples/jsm/controls/OrbitControls.js examples/jsm/loaders/GLTFLoader.js \
        examples/jsm/utils/BufferGeometryUtils.js; do
    mkdir -p "$WEB/vendor/three/$(dirname "$f")"
    cp "$THREE/$f" "$WEB/vendor/three/$f"
done
cp "$ROOT/LICENSE" "$STAGE/LICENSE"
cp "$THREE/LICENSE" "$STAGE/LICENSES/three.js-MIT.txt"
cp "$DL/tesseract_visualization_threejs/LICENSE" "$STAGE/LICENSES/tesseract_visualization_threejs-Apache-2.0.txt"
cp "$DL/ur_description/LICENSE" "$STAGE/LICENSES/Universal_Robots_ROS2_Description-BSD-3-Clause.txt"

podman run --rm -v "$STAGE":/src:ro -v "$OUT/dist":/dist -v "$ROOT/build/pip-cache":/pip-cache \
    -e PIP_CACHE_DIR=/pip-cache docker.io/library/python:3.12-slim sh -c '
    set -e
    pip install -q --root-user-action=ignore build
    cp -r /src /tmp/src
    python -m build -q -o /dist /tmp/src
'
ls -la "$OUT/dist"
