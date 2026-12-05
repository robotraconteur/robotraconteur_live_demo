#!/bin/sh
# Build the Robot Raconteur modules for the other example languages, for Alpine Linux i386 (the v86 guest):
#   Octave: RobotRaconteurOct.oct and its .m API   (robotraconteur_octave)  -> /out/octave/
#   Lua:    robotraconteur.so for Lua 5.4           (robotraconteur_lua)     -> /out/lua/
# Both embed a static, position-independent Robot Raconteur core built here first. The Octave module is built
# against the small Octave of scripts/build_octave.sh (/octave/octave.tar.gz, installed to /opt/octave).
# Runs inside docker.io/i386/alpine; see scripts/build_lang_modules.sh for the podman invocation.
set -e
JOBS=${JOBS:-10}
LANGS=${LANGS:-"octave lua"}

apk add --no-cache build-base cmake samurai linux-headers git boost-dev boost1.84-static openssl-dev \
    openssl-libs-static zlib-dev zlib-static dbus-dev libusb-dev bluez-dev swig lua5.4 lua5.4-dev >/dev/null

# Robot Raconteur core: static, PIC, no hardware transports (same settings as the Python wheel)
RR_BUILD=/build/rr_core
if [ ! -f "$RR_BUILD/install/lib/cmake/RobotRaconteur/RobotRaconteurCoreTargets.cmake" ]; then
    cmake -S /src/robotraconteur -B "$RR_BUILD" -G Ninja \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DBUILD_SHARED_LIBS=OFF \
        -DBUILD_GEN=OFF -DBUILD_TESTING=OFF -DBUILD_PYTHON3=OFF -DBUILD_PYTHON=OFF -DBUILD_JAVA=OFF -DBUILD_NET=OFF \
        -DBUILD_DOCUMENTATION=OFF -DBoost_USE_STATIC_LIBS=ON -DROBOTRACONTEUR_NO_HARDWARE_TRANSPORT=ON \
        -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON -DCMAKE_INSTALL_PREFIX="$RR_BUILD/install"
    cmake --build "$RR_BUILD" -j "$JOBS" --target RobotRaconteurCore
    cmake --install "$RR_BUILD"
fi

for lang in $LANGS; do
case $lang in
octave)
    apk add --no-cache libgfortran libgomp openblas pcre2 >/dev/null
    rm -rf /opt/octave && tar xzf /octave/octave.tar.gz -C /
    export PATH=/opt/octave/bin:$PATH
    cmake -S /src/robotraconteur_octave -B /build/octave -G Ninja -DCMAKE_BUILD_TYPE=Release \
        -DBoost_USE_STATIC_LIBS=ON -DRR_SOURCE_DIR=/src/robotraconteur -DRR_BUILD_DIR="$RR_BUILD"
    cmake --build /build/octave -j "$JOBS"
    rm -rf /out/octave && mkdir -p /out/octave
    cp -r /build/octave/out/Octave/. /out/octave/
    strip --strip-unneeded /out/octave/RobotRaconteurOct.oct
    # Smoke test: load the module
    octave-cli --no-gui --quiet --norc --eval "addpath('/out/octave'); disp(RobotRaconteur.GetRegisteredServiceTypes()); disp('octave module ok')"
    ;;
lua)
    COMPAT=/build/lua-compat-5.3
    . /src/robotraconteur_lua/scripts/pins.sh
    if [ ! -d "$COMPAT/.git" ]; then
        git clone -q "$COMPAT53_REPO" "$COMPAT"
    fi
    git -C "$COMPAT" checkout -q "$COMPAT53_COMMIT"
    # Build from a patched copy (image/patches/robotraconteur_lua-*.patch)
    rm -rf /build/src/robotraconteur_lua && mkdir -p /build/src && cp -r /src/robotraconteur_lua /build/src/
    for p in /image/patches/robotraconteur_lua-*.patch; do patch -d /build/src/robotraconteur_lua -p1 < "$p"; done
    cmake -S /build/src/robotraconteur_lua -B /build/lua -G Ninja -DCMAKE_BUILD_TYPE=Release \
        -DRRLUA_LUA_FLAVOR=lua54 -DRRLUA_LUA_INCLUDE_DIR=/usr/include/lua5.4 -DRRLUA_COMPAT53_DIR="$COMPAT" \
        -DRRLUA_BUILD_TESTS=OFF -DBoost_USE_STATIC_LIBS=ON -DCMAKE_PREFIX_PATH="$RR_BUILD/install"
    cmake --build /build/lua -j "$JOBS" --target robotraconteur
    rm -rf /out/lua && mkdir -p /out/lua
    cp /build/lua/lua_modules/robotraconteur.so /out/lua/
    strip --strip-unneeded /out/lua/robotraconteur.so
    LUA_CPATH="/out/lua/?.so" lua5.4 -e 'local rr = require("robotraconteur"); print("lua module ok", rr)'
    ;;
esac
done
ls -la /out/*
