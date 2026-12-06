#!/bin/sh
# Build the Robot Raconteur clients of the other example languages for the v86 guest (Alpine i386) in podman.
# Output: build/lang_modules/{octave,lua,node,racket}/. LANGS="lua typescript" builds only some of them.
#   octave, lua: native modules, built in an i386 Alpine container (image/build_lang_modules_i386.sh)
#   typescript:  the npm packages robotraconteur and robotraconteur-node (pure JavaScript)
#   racket:      the robotraconteur collection from RR_RACKET_SRC (compiled when the guest image is built)
# The Octave module needs build/octave/octave.tar.gz (scripts/build_octave.sh).
# Sources (default: next to this repository): RR_SRC, RR_OCTAVE_SRC, RR_LUA_SRC
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
RR_SRC=${RR_SRC:-$ROOT/../robotraconteur}
RR_OCTAVE_SRC=${RR_OCTAVE_SRC:-$ROOT/../robotraconteur_octave}
RR_LUA_SRC=${RR_LUA_SRC:-$ROOT/../robotraconteur_lua}
RR_RACKET_SRC=${RR_RACKET_SRC:-$ROOT/../robotraconteur_racket}
LANGS=${LANGS:-octave lua typescript racket}
# Pinned npm versions of the TypeScript client
RR_TS_VERSION=${RR_TS_VERSION:-0.1.2}
RR_TS_NODE_VERSION=${RR_TS_NODE_VERSION:-0.1.2}
OUT=$ROOT/build/lang_modules

case " $LANGS " in *" typescript "*)
    rm -rf "$OUT/node" && mkdir -p "$OUT/node" "$ROOT/build/npm-cache"
    podman run --rm -v "$OUT/node":/w -v "$ROOT/build/npm-cache":/npm-cache -e npm_config_cache=/npm-cache -w /w \
        docker.io/library/node:22-alpine sh -c "
        npm init -y >/dev/null && npm install --no-audit --no-fund --omit=dev \
            robotraconteur@$RR_TS_VERSION robotraconteur-node@$RR_TS_NODE_VERSION"
    ;;
esac
case " $LANGS " in *" racket "*)
    rm -rf "$OUT/racket" && mkdir -p "$OUT/racket"
    cp -r "$RR_RACKET_SRC/robotraconteur" "$OUT/racket/"
    cp "$RR_RACKET_SRC/LICENSE" "$OUT/racket/robotraconteur/"
    ;;
esac
NATIVE=""
for l in $LANGS; do case $l in octave|lua) NATIVE="$NATIVE $l";; esac; done
[ -n "$NATIVE" ] || exit 0
mkdir -p "$ROOT/build/lang_modules" "$ROOT/build/lang_modules_build"
podman run --rm --platform linux/386 -e JOBS="${JOBS:-10}" -e LANGS="$NATIVE" \
    -v "$RR_SRC":/src/robotraconteur:ro \
    -v "$RR_OCTAVE_SRC":/src/robotraconteur_octave:ro \
    -v "$RR_LUA_SRC":/src/robotraconteur_lua:ro \
    -v "$ROOT/image":/image:ro \
    -v "$ROOT/build/octave":/octave:ro \
    -v "$ROOT/build/lang_modules_build":/build \
    -v "$ROOT/build/lang_modules":/out \
    docker.io/i386/alpine:3.24 sh /image/build_lang_modules_i386.sh
