#!/bin/sh
# Build the Robot Raconteur Python 3 wheel for Alpine Linux i386 (the v86 guest architecture).
# Runs inside docker.io/i386/alpine; see scripts/build_rr_wheel.sh for the podman invocation.
# Expects the Robot Raconteur source at /src/robotraconteur and writes the wheel to /out.
set -e

apk add --no-cache build-base cmake samurai linux-headers swig python3-dev py3-numpy py3-numpy-dev py3-setuptools py3-wheel \
    py3-pip boost-dev boost1.84-static openssl-dev openssl-libs-static zlib-dev zlib-static dbus-dev libusb-dev bluez-dev >/dev/null

BUILD_DIR=/build/rr_alpine_i386
mkdir -p "$BUILD_DIR" /out
cd "$BUILD_DIR"

# Static Boost keeps the guest image small (no boost shared libraries needed at runtime).
# USB, Bluetooth and DBus hardware transports are not useful in the browser sandbox.
cmake -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_GEN=OFF -DBUILD_TESTING=OFF -DBUILD_PYTHON3=ON -DBUILD_PYTHON3_WHEEL=ON \
    -DBUILD_JAVA=OFF -DBUILD_NET=OFF -DBUILD_DOCUMENTATION=OFF \
    -DBoost_USE_STATIC_LIBS=ON \
    -DROBOTRACONTEUR_NO_HARDWARE_TRANSPORT=ON \
    -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON \
    -DPYTHON3_EXECUTABLE=/usr/bin/python3 \
    /src/robotraconteur

cmake --build . -- -j"${JOBS:-10}"

find . -name "*.whl" -newer CMakeCache.txt -exec cp {} /out/ \;
ls -la /out
