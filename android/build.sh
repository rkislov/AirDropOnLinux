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
mkdir -p "$tmp/classes" dist
javac -encoding UTF-8 -source 8 -target 8 -bootclasspath "$platform:$tools/core-lambda-stubs.jar" \
    -d "$tmp/classes" android/src/*.java
"$tools/d8" --min-api 31 --lib "$platform" --output "$tmp" "$tmp"/classes/ru/altlinux/phonewake/*.class
"$tools/aapt2" compile --dir android/res -o "$tmp/res.zip"
"$tools/aapt2" link "$tmp/res.zip" -I "$platform" --manifest android/AndroidManifest.xml -o "$tmp/base.apk"
(cd "$tmp" && zip -q -0 base.apk classes.dex)
"$tools/zipalign" -f 4 "$tmp/base.apk" "$tmp/aligned.apk"
out=dist/Svyazka-0.7.6.apk
"$tools/apksigner" sign --ks "$PHONE_LINK_KEYSTORE" --out "$out" "$tmp/aligned.apk"
"$tools/apksigner" verify --verbose "$out"
