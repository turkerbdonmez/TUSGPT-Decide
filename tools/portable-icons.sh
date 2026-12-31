#!/bin/sh
# Export the signed Mac icon artwork into bundled Qt and native desktop resources.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d "${TMPDIR:-/tmp}/tusgpt-icon.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
if [ "$#" -gt 0 ]; then
    iconutil -c iconset "$1" -o "$tmp/Decide.iconset"
    cp "$tmp/Decide.iconset/icon_128x128@2x.png" "$tmp/icon.png"
else
    cp assets/icon.png "$tmp/icon.png"
fi
test "$(magick identify -format '%wx%h' "$tmp/icon.png")" = 256x256
magick "$tmp/icon.png" -strip -define icon:auto-resize=256,128,96,64,48,40,32,24,20,16 "$tmp/icon.ico"
mkdir -p assets/linux/hicolor
for n in 16 22 24 32 48 64 96 128 256; do
    d="assets/linux/hicolor/${n}x${n}/apps"
    mkdir -p "$d"
    if [ "$n" -eq 256 ]; then
        cp "$tmp/icon.png" "$d/tusgpt-decide.png"
    else
        magick "$tmp/icon.png" -resize "${n}x${n}" -strip -define png:exclude-chunks=date,time "$d/tusgpt-decide.png"
    fi
done
cp "$tmp/icon.png" assets/icon.png
cp "$tmp/icon.ico" assets/icon.ico
