#!/bin/sh
# Bundle the third-party libraries of the live demo page (Monaco editor, xterm.js) with esbuild, in podman.
# Output: build/web/vendor/app/ (vendor.js, vendor.css, editor.worker.js, chunks, fonts) and vendor/plotly.min.js
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=$ROOT/build/web/vendor
WORK=$ROOT/build/app-vendor
mkdir -p "$WORK" "$OUT"
cp "$ROOT/web/app/vendor/package.json" "$ROOT/web/app/vendor/vendor_entry.js" "$WORK/"
[ -f "$ROOT/web/app/vendor/package-lock.json" ] && cp "$ROOT/web/app/vendor/package-lock.json" "$WORK/"
podman run --rm -v "$WORK":/w -w /w -e npm_config_cache=/w/.npm-cache docker.io/library/node:22-alpine sh -c '
    set -e
    if [ -f package-lock.json ]; then npm ci --no-audit --no-fund; else npm install --no-audit --no-fund; fi
    rm -rf dist
    npx esbuild vendor_entry.js --bundle --format=esm --splitting --minify --outdir=dist \
        --entry-names=vendor --chunk-names=chunks/[name]-[hash] --asset-names=assets/[name]-[hash] \
        --loader:.ttf=file --log-level=warning
    npx esbuild node_modules/monaco-editor/esm/vs/editor/editor.worker.start.js --bundle --format=esm --minify \
        --outfile=dist/editor.worker.js --log-level=warning
'
# Keep the lock file in the source tree for reproducible builds
[ -f "$ROOT/web/app/vendor/package-lock.json" ] || cp "$WORK/package-lock.json" "$ROOT/web/app/vendor/"
rm -rf "$OUT/app"
cp -r "$WORK/dist" "$OUT/app"
cp "$WORK/node_modules/plotly.js-dist-min/plotly.min.js" "$OUT/"
du -sh "$OUT/app" "$OUT/plotly.min.js"
