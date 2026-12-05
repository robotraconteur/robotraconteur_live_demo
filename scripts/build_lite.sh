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

# The site root is the menu (jupyterlite/home/): Reynard or UR5e, demo page or JupyterLab. JupyterLab reads the root
# page's config block, so keep that block in the menu page.
rm -rf "$ROOT/build/lite/home"
mkdir -p "$ROOT/build/lite/home"
cp -r "$ROOT/jupyterlite/home/home.css" "$ROOT/jupyterlite/home/screenshots" "$ROOT/build/lite/home/"
python3 - "$ROOT/build/lite/index.html" "$ROOT/jupyterlite/home/index.html" <<'PYEOF'
import re, sys
lite_path, menu_path = sys.argv[1:]
lite = open(lite_path).read()
m = re.search(r'<script id="jupyter-config-data".*?</script>', lite, re.S)
assert m, "JupyterLite root page changed; update the root page step in build_lite.sh"
menu = open(menu_path).read()
assert menu.count("<head>\n") == 1
open(lite_path, "w").write(menu.replace("<head>\n", "<head>\n" + m.group(0) + "\n"))
PYEOF
echo "JupyterLite site built in $ROOT/build/lite"
