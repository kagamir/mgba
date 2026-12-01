#!/usr/bin/env bash
set -euo pipefail

app=${1:?Pass the path to the deployed mGBA.app}
contents="$app/Contents"
frameworks="$contents/Frameworks"
common=libbrotlicommon.1.dylib
decoder="$frameworks/libbrotlidec.1.dylib"

# macdeployqt copies the Brotli decoder but misses its @rpath dependency.
brotli=$(brew --prefix brotli)
cp -L "$brotli/lib/$common" "$frameworks/$common"
chmod u+w "$frameworks/$common"
install_name_tool -id "@rpath/$common" "$frameworks/$common"
install_name_tool -change "@rpath/$common" "@loader_path/$common" "$decoder"

# Homebrew's libzip and the main executable can carry build-machine search paths.
for binary in "$contents/MacOS/mGBA" "$frameworks/libzip.5.dylib" "$frameworks/$common"; do
  rpaths=$(otool -arch arm64 -l "$binary" | awk '
    $1 == "cmd" { inspect = ($2 == "LC_RPATH") }
    inspect && $1 == "path" {
      sub(/^[[:space:]]*path /, "")
      sub(/ \(offset [0-9]+\)$/, "")
      print
    }')
  while IFS= read -r rpath; do
    case "$rpath" in
      /opt/homebrew/*|/usr/local/*|/Users/*) install_name_tool -delete_rpath "$rpath" "$binary" ;;
    esac
  done <<< "$rpaths"
done

# The bundled Homebrew arm64 libraries use macOS 15 APIs.
plist="$contents/Info.plist"
/usr/libexec/PlistBuddy -c 'Set :LSMinimumSystemVersion 15.0' "$plist" 2>/dev/null ||
  /usr/libexec/PlistBuddy -c 'Add :LSMinimumSystemVersion string 15.0' "$plist"

for binary in "$frameworks/$common" "$decoder" "$frameworks/libzip.5.dylib"; do
  codesign --force --sign - --timestamp=none "$binary"
done
codesign --force --sign - --timestamp=none "$app"
codesign --verify --deep --strict "$app"
