#!/bin/sh
# Use a matching Python 3.12 interpreter and an architecture-specific work tree.
set -eu
cd "$(dirname "$0")/../.."
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
export MAC_ARCH=${MAC_ARCH:-$(uname -m)}
case "$MAC_ARCH" in
    arm64) py=.venv/bin/python; prefix=/opt/homebrew ;;
    x86_64) py=.venv-intel/bin/python; prefix=/usr/local ;;
    *) echo "MAC_ARCH must be arm64 or x86_64" >&2; exit 2 ;;
esac
py=${MAC_PYTHON:-$py}
export MAC_BUILD_DIR=${MAC_BUILD_DIR:-$PWD/.work/mac-$MAC_ARCH}
export MAC_LIBOMP=${MAC_LIBOMP:-$prefix/opt/libomp/lib/libomp.dylib}
export MAC_ICON_OUTPUT="$MAC_BUILD_DIR/icons"
export PYINSTALLER_CONFIG_DIR="$MAC_BUILD_DIR/pyinstaller"
if [ ! -x "$py" ]; then echo "Set MAC_PYTHON to a $MAC_ARCH Python 3.12 interpreter." >&2; exit 2; fi
"$py" -IB -c 'import os,platform,sys
if sys.version_info[:2] != (3,12) or platform.machine()!=os.environ["MAC_ARCH"]:
    sys.exit("Python 3.12 and target architecture must match.")'
/usr/bin/lipo "$MAC_LIBOMP" -verify_arch "$MAC_ARCH"
mkdir -p "$MAC_BUILD_DIR"
"$py" -IB packaging/mac/runtime.py "$@"
"$py" -IB packaging/mac/licenses.py
"$py" -IB -m PyInstaller -y --distpath "$MAC_BUILD_DIR/bundle" --workpath "$MAC_BUILD_DIR/build" packaging/mac/Decide.spec
app="$MAC_BUILD_DIR/bundle/TUSGPT-Decide.app"
/usr/bin/codesign --verify --deep --strict "$app"
/usr/bin/lipo "$app/Contents/MacOS/TUSGPT-Decide" -verify_arch "$MAC_ARCH"
test "$(/usr/bin/plutil -extract CFBundleShortVersionString raw -o - "$app/Contents/Info.plist")" = 1.2.3
# Catch missing MLX libraries before archiving. The probe also supports CPU-only hosts.
if [ "$MAC_ARCH" = arm64 ]; then
    "$app/Contents/MacOS/TUSGPT-Decide" --check-metal
fi
test -x "$app/Contents/Frameworks/runtime/llama-server"
test -s "$app/Contents/Resources/DecideAqua.icns"
test -s "$app/Contents/Resources/Assets.car"
zip="$MAC_BUILD_DIR/TUSGPT-Decide-macOS-$MAC_ARCH.zip"
/usr/bin/ditto -c -k --norsrc --keepParent "$app" "$zip"
/usr/bin/shasum -a 256 "$zip"
