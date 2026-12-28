#!/bin/bash
# Build with JDK 17, Android SDK 36, zip, and the caller's own signing key.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${ANDROID_HOME:?Set ANDROID_HOME}"
: "${PHONE_LINK_KEYSTORE:?Set PHONE_LINK_KEYSTORE to a signing keystore}"
tools="$ANDROID_HOME/build-tools/36.0.0"
platform="$ANDROID_HOME/platforms/android-36/android.jar"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/classes" "$tmp/assets" dist
zxing=${ZXING_JAR:-$tmp/core.jar}
if [[ ! -f "$zxing" ]]; then
    curl -fsSL https://repo.maven.apache.org/maven2/com/google/zxing/core/3.5.3/core-3.5.3.jar -o "$zxing"
fi
echo "8d8064c1636fdaef7189dd9055c7d59950a8940a12f2293956446ec3c109fd82  $zxing" | shasum -a 256 -c -
cp LICENSE "$tmp/assets/ZXing-LICENSE.txt"
echo 'ZXing Core 3.5.3, Copyright ZXing authors, Apache License 2.0' > "$tmp/assets/NOTICE"
javac -classpath "$zxing" -encoding UTF-8 -source 8 -target 8 -bootclasspath "$platform:$tools/core-lambda-stubs.jar" \
    -d "$tmp/classes" android/src/*.java
"$tools/d8" --min-api 31 --lib "$platform" --output "$tmp" "$tmp"/classes/ru/altlinux/phonewake/*.class "$zxing"
"$tools/aapt2" compile --dir android/res -o "$tmp/res.zip"
"$tools/aapt2" link "$tmp/res.zip" -A "$tmp/assets" -I "$platform" --manifest android/AndroidManifest.xml -o "$tmp/base.apk"
(cd "$tmp" && zip -q -0 base.apk classes.dex)
"$tools/zipalign" -f 4 "$tmp/base.apk" "$tmp/aligned.apk"
out=dist/Svyazka-0.10.0.apk
"$tools/apksigner" sign --ks "$PHONE_LINK_KEYSTORE" --out "$out" "$tmp/aligned.apk"
"$tools/apksigner" verify --verbose "$out"
