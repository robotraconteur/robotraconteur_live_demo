#!/bin/sh
# Build a small GNU Octave for the v86 guest (Alpine Linux i386): command line only, no GUI, no graphics toolkits
# and no optional libraries. Alpine's octave package needs Qt, mesa/LLVM and ~650 MB in all; this one is ~60 MB.
# Runs inside docker.io/i386/alpine; see scripts/build_octave.sh. Output: /out/octave.tar.gz (installs to /opt/octave)
set -e
JOBS=${JOBS:-10}
OCTAVE_VERSION=${OCTAVE_VERSION:-11.3.0}

apk add --no-cache build-base gfortran linux-headers curl xz perl file openblas-dev pcre2-dev zlib-dev >/dev/null

cd /build
if [ ! -d "octave-$OCTAVE_VERSION" ]; then
    curl -fsSL -o "octave-$OCTAVE_VERSION.tar.xz" "https://ftpmirror.gnu.org/octave/octave-$OCTAVE_VERSION.tar.xz"
    tar xf "octave-$OCTAVE_VERSION.tar.xz"
fi
mkdir -p build-$OCTAVE_VERSION
cd build-$OCTAVE_VERSION
# Code for the v86 CPU (Pentium 4 with SSE3, no SSSE3)
export CFLAGS="-O2 -march=pentium4 -mtune=generic -msse3 -mno-ssse3"
export CXXFLAGS="$CFLAGS" FFLAGS="$CFLAGS"
if [ ! -f Makefile ]; then
    ../octave-$OCTAVE_VERSION/configure --prefix=/opt/octave --disable-docs --disable-java --disable-readline \
        --without-qt --without-opengl --without-fltk --without-x --without-magick --without-hdf5 --without-curl \
        --without-fftw3 --without-fftw3f --without-glpk --without-qhull_r --without-arpack --without-qrupdate \
        --without-amd --without-camd --without-colamd --without-ccolamd --without-cholmod --without-cxsparse \
        --without-klu --without-umfpack --without-spqr --without-suitesparseconfig --without-sundials_ida \
        --without-sundials_nvecserial --without-sundials_sunlinsolklu --without-portaudio --without-sndfile \
        --without-fontconfig --without-freetype --without-bz2 --without-libgraphicsmagick \
        --with-blas="-lopenblas" --with-lapack="-lopenblas" >configure.log 2>&1 || { tail -40 configure.log; exit 1; }
fi
make -j"$JOBS" >make.log 2>&1 || { tail -60 make.log; exit 1; }
rm -rf /opt/octave
make install >install.log 2>&1 || { tail -40 install.log; exit 1; }
# Not needed in the sandbox
rm -rf /opt/octave/share/info /opt/octave/share/man /opt/octave/share/doc /opt/octave/share/applications \
    /opt/octave/share/icons /opt/octave/share/metainfo /opt/octave/share/octave/*/etc/tests \
    /opt/octave/share/octave/*/imagelib
find /opt/octave -name "*.a" -delete
find /opt/octave/lib /opt/octave/libexec /opt/octave/bin -type f \( -name "*.so*" -o -name "*.oct" -o -perm -u+x \) \
    -exec sh -c 'file "$1" | grep -q ELF && strip --strip-unneeded "$1"' _ {} \; 2>/dev/null || true
/opt/octave/bin/octave-cli --no-gui --quiet --norc --eval "x = [1 2; 3 4] \\ [1; 2]; disp(x'); disp(version())"
du -sh /opt/octave
tar czf /out/octave.tar.gz -C / opt/octave
