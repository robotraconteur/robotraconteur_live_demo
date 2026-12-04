#!/bin/sh
# Boot the guest in v86 under node (podman), warm it up and save a compressed snapshot:
# build/web/images/rrsandbox-state.bin.zst
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
MEM=${MEM:-512}
podman run --rm -v "$ROOT":/work -w /work -e SHOW_SERIAL="$SHOW_SERIAL" -e DEBUG_PROBE="$DEBUG_PROBE" docker.io/library/node:22-alpine sh -c "
    set -e
    apk add --no-cache zstd >/dev/null
    rm -f build/web/images/rrsandbox-state.bin build/web/images/rrsandbox-state.bin.zst
    node tools/build_state.mjs build/web $MEM
    zstd -q -19 -T2 --rm build/web/images/rrsandbox-state.bin -o build/web/images/rrsandbox-state.bin.zst
    ls -la build/web/images/
"
