#!/bin/sh
# Build the v86 guest root filesystem with podman and convert it to the v86 9p format.
# Output: build/web/images/rrsandbox-fs.json and build/web/images/rrsandbox-rootfs-flat/
# Requires: build/wheels/*.whl (scripts/build_rr_wheel.sh) and the v86 source in ../ext_v86 (for its tools).
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
V86_SRC=${V86_SRC:-$ROOT/../ext_v86}
CTX=$ROOT/build/image_ctx
OUT=$ROOT/build/web/images
IMAGE_NAME=localhost/rrsandbox-v86-guest
CONTAINER_NAME=rrsandbox-v86-guest-export

rm -rf "$CTX"
mkdir -p "$CTX" "$OUT"
cp -r "$ROOT/build/wheels" "$CTX/wheels"
cp -r "$ROOT/build/openblas" "$CTX/openblas"
cp -r "$ROOT/guest" "$CTX/guest"
# Other example languages (scripts/build_octave.sh, scripts/build_lang_modules.sh); parts that were not built are
# left out of the image
mkdir -p "$CTX/lang/octave" "$CTX/lang/lang_modules"
[ -f "$ROOT/build/octave/octave.tar.gz" ] && cp "$ROOT/build/octave/octave.tar.gz" "$CTX/lang/octave/"
[ -d "$ROOT/build/lang_modules" ] && cp -r "$ROOT/build/lang_modules/." "$CTX/lang/lang_modules/"
cp "$ROOT/image/install_lang_runtimes.sh" "$ROOT/image/node_prestart.mjs" "$CTX/lang/"
cp "$ROOT/image/pack_lang_images.sh" "$CTX/"

podman build --platform linux/386 --jobs 1 -t "$IMAGE_NAME" -f "$ROOT/image/Containerfile" "$CTX"

podman rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true
podman create --platform linux/386 --name "$CONTAINER_NAME" "$IMAGE_NAME" >/dev/null
rm -f "$ROOT/build/rootfs.tar"
podman export "$CONTAINER_NAME" -o "$ROOT/build/rootfs.tar"
podman rm "$CONTAINER_NAME" >/dev/null

# Convert to the v86 9p filesystem: a JSON index plus files named by sha256 (zstd compressed)
# Files are content addressed, so existing ones are reused (copy-to-sha256 skips them); unused ones are pruned below
podman run --rm -v "$ROOT/build":/build -v "$V86_SRC/tools":/v86tools:ro docker.io/library/python:3.14-slim sh -c '
    set -e
    tar -f /build/rootfs.tar --delete ".dockerenv" 2>/dev/null || true
    tar -f /build/rootfs.tar --delete "run/.containerenv" 2>/dev/null || true
    python3 /v86tools/fs2json.py --zstd --out /build/web/images/rrsandbox-fs.json /build/rootfs.tar
    mkdir -p /build/web/images/rrsandbox-rootfs-flat
    python3 /v86tools/copy-to-sha256.py --zstd /build/rootfs.tar /build/web/images/rrsandbox-rootfs-flat | grep -v "^Exists" | tail -3
    python3 - <<PYEOF
import json, os, re
d = "/build/web/images/rrsandbox-rootfs-flat"
used = set()
def walk(o):
    if isinstance(o, dict):
        for x in o.values(): walk(x)
    elif isinstance(o, list):
        for x in o: walk(x)
    elif isinstance(o, str) and re.fullmatch("[0-9a-f]{8,64}([.]bin([.]zst)?)?", o):
        used.add(o.split(".")[0])
walk(json.load(open("/build/web/images/rrsandbox-fs.json")))
removed = 0
assert used, "no file references found in the index"
for f in os.listdir(d):
    if f.split(".")[0] not in used:
        os.remove(os.path.join(d, f)); removed += 1
print("pruned", removed, "unused files")
PYEOF
'
du -sh "$OUT/rrsandbox-rootfs-flat" "$OUT/rrsandbox-fs.json"
