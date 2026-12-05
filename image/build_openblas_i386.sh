#!/bin/sh
# Build OpenBLAS for the v86 CPU (Pentium 4 class: SSE3, no SSSE3/SSE4/AVX). Alpine's i386 OpenBLAS contains
# SSSE3 instructions (palignr) in generic routines such as dlaswp, which crash with SIGILL under v86.
# Runs in docker.io/i386/alpine; output: /out/libopenblas-v86.so
set -e
VER=0.3.30
apk add --no-cache build-base gfortran perl linux-headers curl binutils >/dev/null
mkdir -p /build/openblas /out
cd /build/openblas
[ -f OpenBLAS-$VER.tar.gz ] || curl -sSL -o OpenBLAS-$VER.tar.gz \
    https://github.com/OpenMathLib/OpenBLAS/releases/download/v$VER/OpenBLAS-$VER.tar.gz
rm -rf OpenBLAS-$VER && tar xzf OpenBLAS-$VER.tar.gz && cd OpenBLAS-$VER
export CFLAGS="-O2 -march=pentium4 -mtune=generic -msse3 -mno-ssse3"
export FFLAGS="$CFLAGS"
# -j2: higher parallelism races on the shared static archive ("unexpected character in S-record file")
make -j2 TARGET=PRESCOTT BINARY=32 DYNAMIC_ARCH=0 USE_OPENMP=0 USE_THREAD=0 NUM_THREADS=1 NO_AFFINITY=1 \
    COMMON_OPT="$CFLAGS" FCOMMON_OPT="$FFLAGS" libs netlib shared >/build/openblas/make.log 2>&1 || { tail -40 /build/openblas/make.log; exit 1; }
cp libopenblas_prescott*-r$VER.so /out/libopenblas-v86.so 2>/dev/null || cp libopenblas*-r$VER.so /out/libopenblas-v86.so
strip --strip-unneeded /out/libopenblas-v86.so 2>/dev/null || true
ls -la /out
