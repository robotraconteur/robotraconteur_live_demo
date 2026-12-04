#!/bin/sh
# Build the rr-v86-kernel JupyterLite extension and the JupyterLite site in podman.
# Output: build/lite (static site). The sandbox assets from build/web are copied to build/lite/sandbox.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
IMAGE=localhost/rrsandbox-lite-build

podman build -t "$IMAGE" -f "$ROOT/jupyterlite/Containerfile.build" "$ROOT/jupyterlite"

podman run --rm -v "$ROOT":/work -w /work \
    -e YARN_CACHE_FOLDER=/work/build/yarn-cache -e npm_config_cache=/work/build/npm-cache \
    -e HOME=/work/build/home -e UV_THREADPOOL_SIZE=2 \
    "$IMAGE" sh -c '
    set -e
    mkdir -p /work/build/home
    cd /work/jupyterlite/rr-v86-kernel
    cp /work/web/rrsandbox/bridge.js src/bridge.js
    jlpm install
    jlpm build
    EXT_DIR=$(python3 -c "import sys; print(sys.prefix)")/share/jupyter/labextensions/rr-v86-kernel
    mkdir -p "$EXT_DIR"
    cp -r labextension/* "$EXT_DIR/"
    cd /work/jupyterlite
    rm -rf /work/build/lite .jupyterlite.doit.db
    jupyter lite build --output-dir /work/build/lite
'
rm -rf "$ROOT/build/lite/sandbox"
cp -r "$ROOT/build/web" "$ROOT/build/lite/sandbox"
cp "$ROOT/LICENSE" "$ROOT/THIRD_PARTY_NOTICES.md" "$ROOT/build/lite/"

# The site root opens the tutorial. JupyterLite's root page would redirect to the plain lab view; keep the page (the
# apps read its config block) and replace only its redirect script.
python3 - "$ROOT/build/lite/index.html" <<'PYEOF'
import sys
path = sys.argv[1]
html = open(path).read()
old = "await import('./config-utils.js');"
assert html.count(old) == 1, "JupyterLite root page changed; update the tutorial redirect in build_lite.sh"
new = "window.location.replace('./lab/index.html?path=reynard_the_robot.ipynb');"
open(path, "w").write(html.replace(old, new))
PYEOF
echo "JupyterLite site built in $ROOT/build/lite"
