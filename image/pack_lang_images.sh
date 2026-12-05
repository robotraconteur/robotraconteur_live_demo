#!/bin/sh
# Pack the language runtimes into uncompressed squashfs images, mounted at boot by guest/init.d/rr-langfs.
#
# Why: the root filesystem is v86's 9p with cache=none (cache=loose cannot exec), so every process start re-reads
# its executable and libraries through 9p, about 8 MB/s plus ~7 ms per small file in the emulator: octave-cli took
# 18 s to start, every time. A loop-mounted squashfs is read through the block layer, whose page cache keeps what was
# read (it is also saved in the snapshot), so a second start reads from memory (Octave: 18 s -> 6 s).
# The images are not compressed: the 9p files are already zstd compressed for download, and squashfs decompression
# would cost emulated CPU time. One image per language, so the page only downloads the ones that are used.
#
# Each image replaces a directory (mounted over it); single executables are moved into that directory and linked.
set -e
OUT=/opt/lang-images
mkdir -p $OUT
: > $OUT/mounts

pack() {  # pack <name> <directory>
    [ -d "$2" ] || return 0
    mksquashfs "$2" "$OUT/$1.sqfs" -noI -noD -noF -noX -no-xattrs -all-root -noappend -quiet
    rm -rf "$2" && mkdir -p "$2"
    echo "$1.sqfs $2" >> $OUT/mounts
    echo "packed $2 into $OUT/$1.sqfs ($(du -m "$OUT/$1.sqfs" | cut -f1) MB)"
}

move_exe() {  # move_exe <executable> <directory>: moves it into the directory and links it back
    [ -f "$1" ] && [ ! -L "$1" ] || return 0
    mkdir -p "$2/bin" && mv "$1" "$2/bin/" && ln -s "$2/bin/$(basename "$1")" "$1"
}

if [ -d /opt/octave ]; then
    pack octave /opt/octave
fi
if [ -d /opt/rrsandbox/node ]; then
    move_exe /usr/bin/node /opt/rrsandbox/node
    pack node /opt/rrsandbox/node
fi
if [ -d /usr/share/racket ]; then
    move_exe /usr/bin/racket /usr/share/racket
    rm -f /usr/lib/racket/gracket  # the GUI executable (35 MB), not used
    pack racket /usr/share/racket
fi
cat $OUT/mounts
