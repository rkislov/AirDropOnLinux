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
for lib in aidl api provider shared; do
    curl -fsSL "https://repo.maven.apache.org/maven2/dev/rikka/shizuku/$lib/13.1.5/$lib-13.1.5.aar" -o "$tmp/$lib.aar"
done
(cd "$tmp" && shasum -a 256 -c -) < android/shizuku.sha256
for lib in aidl api provider shared; do
    unzip -p "$tmp/$lib.aar" classes.jar > "$tmp/$lib.jar"
done
javac -encoding UTF-8 -source 8 -target 8 -bootclasspath "$platform:$tools/core-lambda-stubs.jar" \
    -cp "$tmp/*" -d "$tmp/classes" android/src/*.java
"$tools/d8" --min-api 31 --lib "$platform" --output "$tmp" "$tmp"/classes/ru/altlinux/phonewake/*.class "$tmp"/*.jar
"$tools/aapt2" link -A android/assets -I "$platform" --manifest android/AndroidManifest.xml -o "$tmp/base.apk"
(cd "$tmp" && zip -q -0 base.apk classes.dex)
"$tools/zipalign" -f 4 "$tmp/base.apk" "$tmp/aligned.apk"
out=dist/PhoneLink-Modem-0.6.0-alt0.4.apk
"$tools/apksigner" sign --ks "$PHONE_LINK_KEYSTORE" --out "$out" "$tmp/aligned.apk"
"$tools/apksigner" verify --verbose "$out"
