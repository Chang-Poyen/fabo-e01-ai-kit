#!/bin/sh
# Build the CamProbe APK with only Android SDK build-tools + JDK (no Gradle).
set -e
SDK="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
BT="$SDK/build-tools/36.1.0"
JAR="$SDK/platforms/android-36/android.jar"
cd "$(dirname "$0")"

rm -rf build && mkdir -p build/classes build/dex

javac -nowarn -source 8 -target 8 -bootclasspath "$JAR" \
      -d build/classes src/com/dsh/camprobe/MainActivity.java

"$BT/d8" --min-api 15 --lib "$JAR" --output build/dex \
      build/classes/com/dsh/camprobe/*.class

"$BT/aapt" package -f -M AndroidManifest.xml -S res -I "$JAR" -F build/base.apk

cp build/base.apk build/app.apk
(cd build && cp dex/classes.dex . && zip -q app.apk classes.dex)

"$BT/zipalign" -f 4 build/app.apk build/aligned.apk

KS="$(pwd)/debug.keystore"
if [ ! -f "$KS" ]; then
  keytool -genkeypair -v -keystore "$KS" -storepass android \
          -alias androiddebugkey -keypass android -keyalg RSA -keysize 2048 \
          -validity 10000 -dname "CN=CamProbe, O=DSH, C=CN" >/dev/null 2>&1
fi

"$BT/apksigner" sign --ks "$KS" --ks-pass pass:android \
      --key-pass pass:android --ks-key-alias androiddebugkey \
      --min-sdk-version 15 --out build/camprobe.apk build/aligned.apk

ls -l build/camprobe.apk
