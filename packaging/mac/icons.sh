#!/bin/sh
# Compile the native macOS icon without modifying the shared artwork.
set -eu
cd "$(dirname "$0")/../.."
export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer
export LC_ALL=C
source_png="$PWD/packaging/mac/DecideIcon.png"
output="${MAC_ICON_OUTPUT:-$PWD/.work/mac-assets}"
if [ ! -s "$source_png" ]; then
    printf 'Missing icon artwork: %s\n' "$source_png" >&2
    exit 1
fi
# Use the exact catalog exported for this artwork when Xcode's icon services are unavailable.
if [ "${MAC_REBUILD_ICONS:-0}" != 1 ] && (cd packaging/mac && /usr/bin/shasum -a 256 -c compiled/SHA256SUMS); then
    mkdir -p "$output"
    cp packaging/mac/compiled/DecideAqua.icns packaging/mac/compiled/Assets.car "$output/"
    exit 0
fi
scale=$(/usr/bin/sips -g format -g pixelWidth -g pixelHeight "$source_png" | /usr/bin/awk '
    $1=="format:" {fmt=$2}
    $1=="pixelWidth:" {w=$2}
    $1=="pixelHeight:" {h=$2}
    END {
        if (fmt!="png" || w<=0 || w!=h) {
            print "DecideIcon.png must be a square PNG" > "/dev/stderr"
            exit 1
        }
        printf "%.17g", 1024 / w
    }')
mkdir -p "$output"
stage=$(/usr/bin/mktemp -d "$output/.icon-XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
icon="$stage/DecideAqua.icon"
mkdir -p "$icon/Assets" "$stage/native"
cp "$source_png" "$icon/Assets/TUSGPT.png"
cat > "$icon/icon.json" <<JSON
{
  "fill" : { "solid" : "extended-srgb:1.00000,1.00000,1.00000,1.00000" },
  "groups" : [
    {
      "layers" : [
        {
          "image-name" : "TUSGPT.png",
          "name" : "TUSGPT-Decide",
          "glass" : false,
          "position" : { "scale" : $scale, "translation-in-points" : [ 0, 0 ] }
        }
      ],
      "name" : "TUSGPT-Decide",
      "specular" : false,
      "translucency" : { "enabled" : false, "value" : 0.5 }
    }
  ],
  "supported-platforms" : { "squares" : [ "macOS" ] }
}
JSON
/usr/bin/xcrun actool --output-format human-readable-text --warnings --errors --notices \
    --compile "$stage/native" --platform macosx --target-device mac \
    --minimum-deployment-target 26.0 --app-icon DecideAqua \
    --output-partial-info-plist "$stage/part.plist" "$icon"
test "$(/usr/bin/plutil -extract CFBundleIconName raw -o - "$stage/part.plist")" = DecideAqua
test -s "$stage/native/DecideAqua.icns"
test -s "$stage/native/Assets.car"
mv -f "$stage/native/DecideAqua.icns" "$output/DecideAqua.icns"
mv -f "$stage/native/Assets.car" "$output/Assets.car"
