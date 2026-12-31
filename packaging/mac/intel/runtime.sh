#!/bin/sh
# Offline builder. Only the build host needs command-line tools and the source archives.
set -eu
sources=$(cd "${1:?directory with release tarballs}" && pwd)
work=${2:?new build directory}
mkdir -p "$work"
cd "$work"
root=$PWD
case "$root" in *" "*) echo "Use a build directory without spaces." >&2; exit 1;; esac
export PATH=/usr/bin:/bin:/usr/sbin:/sbin MACOSX_DEPLOYMENT_TARGET=12.0
verify() {
    printf '%s  %s\n' "$1" "$sources/$2" | shasum -a 256 -c -
}
verify b5796915dc45ff745cfb4e990a7e7c93d6f546328a102ce31448d69ebc37575c Python-3.12.16.tar.xz
verify 809c73022dfbda5dc7c6c6908cb838d59cbbace61c02f4e6b5cbf0b3c456ca03 openssl_3.5.10.orig.tar.gz
tar xf "$sources/openssl_3.5.10.orig.tar.gz"
tar xf "$sources/Python-3.12.16.tar.xz"
jobs=${JOBS:-10}
(
    cd openssl-3.5.10
    /usr/bin/perl ./Configure darwin64-x86_64-cc no-shared no-tests no-docs no-asm no-apps no-module \
        --prefix=/ssl --openssldir=/etc/ssl -Os -mmacosx-version-min=12.0
    make -j"$jobs" build_sw
    make install_dev DESTDIR="$root"
    lipo -verify_arch x86_64 "$root/ssl/lib/libcrypto.a"
)
cd Python-3.12.16
# Run configure under the target architecture so its probes and the build interpreter agree.
export SDKROOT="$(xcrun --sdk macosx --show-sdk-path)"
export PATH="$(dirname "$(xcrun --find clang)"):$PATH"
export CC="clang -arch x86_64 -isysroot $SDKROOT" CXX="clang++ -arch x86_64 -isysroot $SDKROOT"
export CFLAGS="-Os -g0 -ffile-prefix-map=$root=." LDFLAGS="-arch x86_64 -Wl,-headerpad_max_install_names"
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
arch -x86_64 /bin/sh ./configure --enable-shared --without-ensurepip --disable-test-modules \
    --with-openssl="$root/ssl" --prefix=/opt/tusgpt/python
make -j"$jobs"
# Newer SDKs ship liblzma.tbd without the public header.
if [ ! -e "$(cat pybuilddir.txt)/_lzma.cpython-312-darwin.so" ]; then
    xz=${XZ_INCLUDE:-/opt/homebrew/opt/xz/include}
    test -f "$xz/lzma.h"
    clang -arch x86_64 -mmacosx-version-min=12.0 -Os -bundle -undefined dynamic_lookup \
        -I. -IInclude -IInclude/internal -I"$xz" -DPy_BUILD_CORE_MODULE Modules/_lzmamodule.c \
        -llzma -o "$(cat pybuilddir.txt)/_lzma.cpython-312-darwin.so"
fi
DYLD_LIBRARY_PATH="$PWD" ./python.exe -IBS -c 'import ssl, ctypes, sqlite3, zlib, hashlib, bz2, lzma; print(ssl.OPENSSL_VERSION)'
