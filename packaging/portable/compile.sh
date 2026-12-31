#!/bin/sh
set -eu
cd "$(dirname "$0")"
: "${BUILD:?point BUILD at the external package cache}"
mkdir -p "$BUILD"
export ZIG_GLOBAL_CACHE_DIR="$BUILD/zig-global" ZIG_LOCAL_CACHE_DIR="$BUILD/zig-local"
ZIG=${ZIG:-$BUILD/tools/ziglang/zig}
if command -v llvm-rc >/dev/null 2>&1; then llvm-rc /fo "$BUILD/icon.res" windows.rc; else "$ZIG" rc /fo "$BUILD/icon.res" windows.rc; fi
"$ZIG" cc -target x86_64-windows-gnu -municode -Wl,--subsystem,windows -Os -s -fno-ident -o "$BUILD/TUSGPT-Decide.exe" windows.c "$BUILD/icon.res" -luser32 -lkernel32
