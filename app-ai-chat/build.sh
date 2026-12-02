#!/bin/sh
# 打包 com.dsh.ai「AI 對話系統」── 手動工具鏈：aapt + javac + d8 + zipalign + apksigner
# 目標：Fabo-E01 機器人，Android 4.4.2 / API 19（只認 v1 JAR 簽名）
#
#   ./build.sh              # 產出 deepseekai.apk
#   ./build.sh --clean      # 清掉中間文件再編
#
# 可用環境變量覆蓋：ANDROID_HOME / BUILD_TOOLS / KS / KSPASS / ALIAS
set -e
cd "$(dirname "$0")"

SDK=${ANDROID_HOME:-$HOME/Library/Android/sdk}
BT=${BUILD_TOOLS:-$(ls -d "$SDK"/build-tools/* 2>/dev/null | sort -V | tail -1)}
ACL=${ANDROID_JAR:-$SDK/platforms/android-36/android.jar}
KS=${KS:-dsh.key}
KSPASS=${KSPASS:-dsh123456}
ALIAS=${ALIAS:-rc}

[ -x "$BT/aapt" ] || { echo "找不到 aapt：$BT"; exit 1; }
[ -f "$ACL" ] || { echo "找不到 android.jar：$ACL"; exit 1; }
command -v javac >/dev/null || { echo "找不到 javac（需要 JDK 8+）"; exit 1; }

if [ "$1" = "--clean" ]; then
  rm -rf classes dex gen unsigned.apk aligned.apk deepseekai.apk
fi

# 保留原廠編譯的舊包，方便回滾
[ -f deepseekai.apk ] && [ ! -f deepseekai.orig.apk ] && cp deepseekai.apk deepseekai.orig.apk

rm -rf classes dex gen unsigned.apk aligned.apk
mkdir -p classes dex gen

echo "==> 1/5 資源 + manifest (aapt)"
"$BT/aapt" package -f \
  -M AndroidManifest.xml \
  -S res \
  -I "$ACL" \
  -J gen \
  -F unsigned.apk

echo "==> 2/5 編譯 Java (javac, target 8)"
javac -nowarn -source 8 -target 8 \
  -bootclasspath "$ACL" -classpath "$ACL" \
  -d classes \
  $(find src gen -name '*.java' | sort) 2>&1 | grep -v "^warning:" || true
[ -f classes/com/dsh/ai/MainActivity.class ] || { echo "編譯失敗"; exit 1; }

echo "==> 3/5 dex (d8, min-api 19)"
"$BT/d8" --min-api 19 --lib "$ACL" --output dex $(find classes -name '*.class' | sort)

echo "==> 4/5 打包 + 對齊"
cp dex/classes.dex classes.dex
"$BT/aapt" add unsigned.apk classes.dex
rm -f classes.dex
"$BT/zipalign" -f 4 unsigned.apk aligned.apk

echo "==> 5/5 簽名 (v1 only)"
if [ ! -f "$KS" ]; then
  echo "    生成新的簽名密鑰 $KS（CN=$ALIAS）"
  keytool -genkeypair -keystore "$KS" -alias "$ALIAS" -keyalg RSA -keysize 2048 \
    -validity 10000 -storepass "$KSPASS" -keypass "$KSPASS" -dname "CN=$ALIAS" >/dev/null 2>&1
fi
"$BT/apksigner" sign --ks "$KS" --ks-pass "pass:$KSPASS" --key-pass "pass:$KSPASS" \
  --ks-key-alias "$ALIAS" --min-sdk-version 19 \
  --v1-signing-enabled true --v2-signing-enabled false --v3-signing-enabled false \
  --out deepseekai.apk aligned.apk
"$BT/apksigner" verify --min-sdk-version 19 --print-certs deepseekai.apk

rm -f aligned.apk
echo
echo "OK  $(pwd)/deepseekai.apk  $(wc -c < deepseekai.apk) bytes"
echo "安裝： adb -s 192.168.22.197:5555 install -r deepseekai.apk"
echo "（換簽名後首次需先 uninstall，見 README）"
