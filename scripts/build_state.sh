#!/bin/sh
# Boot the guest in v86 under node (podman), warm it up and save a compressed snapshot:
# build/web/images/rrsandbox-state.bin.zst (PROFILE=reynard, default) or
# build/web/images/rrsandbox-ur5e-state.bin.zst (PROFILE=ur5e, the UR5e page)
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
MEM=${MEM:-512}
PROFILE=${PROFILE:-reynard}
if [ "$PROFILE" = ur5e ]; then STATE=rrsandbox-ur5e-state.bin; else STATE=rrsandbox-state.bin; fi
podman run --rm -v "$ROOT":/work -w /work -e SHOW_SERIAL="$SHOW_SERIAL" -e DEBUG_PROBE="$DEBUG_PROBE" docker.io/library/node:22-alpine sh -c "
    set -e
    apk add --no-cache zstd >/dev/null
    rm -f build/web/images/$STATE build/web/images/$STATE.zst
    node tools/build_state.mjs build/web $MEM $PROFILE
    zstd -q -19 -T2 --rm build/web/images/$STATE -o build/web/images/$STATE.zst
    ls -la build/web/images/
"
