#!/bin/sh
# 從原廠 update.zip 生成「去掉系統完整性校驗」的 update-patched.zip
#
#   ./build_firmware.sh                      # 預設讀 ../update.zip
#   SRC=... OUT=... ./build_firmware.sh
#
# 做的事：
#   1. 從 update.zip 取出 robot-core.apk / robot-services.apk
#   2. 打兩處 dex 補丁（見 README）：
#        robot-core: RobotState.readVersionLegalityFormDB  → 永遠回 0
#                    RobotControlService 的 BanDialog 條件 → 永遠跳過
#        robot-services: RobotState.readVersionLegalityFormDB → 永遠回 0
#   3. 保持原 META-INF 簽名塊與 sharedUserId（不能重簽，core 是 android.uid.system）
#   4. 重建 update.zip（其餘 1720 個文件原樣搬運）
#   5. 用本機密鑰做 SignApk 相容的 v1 簽名
set -e
cd "$(dirname "$0")"
SRC=${SRC:-../update.zip}
OUT=${OUT:-update-patched.zip}
WORK=.build
KS=${KS:-dsh.key}
KSPASS=${KSPASS:-dsh123456}
ALIAS=${ALIAS:-rc}

[ -f "$SRC" ] || { echo "找不到 $SRC"; exit 1; }
command -v python3 >/dev/null || { echo "需要 python3"; exit 1; }

rm -rf "$WORK" && mkdir -p "$WORK"

echo "==> 1/5 從固件取出 APK"
unzip -o -q "$SRC" system/app/robot-core.apk system/app/robot-services.apk -d "$WORK/src"
mkdir -p "$WORK/core" "$WORK/svc"
unzip -o -q "$WORK/src/system/app/robot-core.apk" classes.dex -d "$WORK/core"
unzip -o -q "$WORK/src/system/app/robot-services.apk" classes.dex -d "$WORK/svc"

echo "==> 2/5 dex 補丁"
python3 patch_dex.py "$WORK/core/classes.dex" "$WORK/core/classes.patched.dex" \
   0x1ea966:32661700 \
   0x1fcb3e:3200b900
python3 patch_dex.py "$WORK/svc/classes.dex" "$WORK/svc/classes.patched.dex" \
   0x27a6da:32661700

echo "==> 3/5 重建 APK（保留原簽名塊）"
python3 - "$WORK" <<'PY'
import sys, zipfile
work = sys.argv[1]
for pkg, dex in (("robot-core", "core"), ("robot-services", "svc")):
    src = f"{work}/src/system/app/{pkg}.apk"
    dst = f"{work}/{pkg}.patched.apk"
    data = open(f"{work}/{dex}/classes.patched.dex", "rb").read()
    zin, zout = zipfile.ZipFile(src), zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED)
    for info in zin.infolist():
        blob = data if info.filename == "classes.dex" else zin.read(info.filename)
        zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
        zi.compress_type = zipfile.ZIP_DEFLATED
        zi.external_attr = info.external_attr
        zout.writestr(zi, blob)
    zout.close(); zin.close()
    print(f"    {dst}")
PY

echo "==> 4/5 重建 update.zip"
python3 - "$SRC" "$OUT" "$WORK" <<'PY'
import sys, zipfile, os
src, dst, work = sys.argv[1], sys.argv[2], sys.argv[3]
repl = {
    "system/app/robot-core.apk": f"{work}/robot-core.patched.apk",
    "system/app/robot-services.apk": f"{work}/robot-services.patched.apk",
}
sig = {"META-INF/MANIFEST.MF", "META-INF/CERT.SF", "META-INF/CERT.RSA"}
zin = zipfile.ZipFile(src)
with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zout:
    n = 0
    for info in zin.infolist():
        if info.filename in sig:
            continue
        blob = open(repl[info.filename], "rb").read() if info.filename in repl \
               else zin.read(info.filename)
        zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
        zi.compress_type = zipfile.ZIP_DEFLATED
        zi.external_attr = info.external_attr
        zout.writestr(zi, blob)
        n += 1
print(f"    {n} entries -> {dst} ({os.path.getsize(dst)} bytes)")
PY

echo "==> 5/5 簽名（v1 / JAR，SHA1）"
if [ ! -f "$KS" ]; then
  keytool -genkeypair -keystore "$KS" -alias "$ALIAS" -keyalg RSA -keysize 2048 \
    -validity 10000 -storepass "$KSPASS" -keypass "$KSPASS" -dname "CN=$ALIAS" >/dev/null 2>&1
fi
jarsigner -keystore "$KS" -storepass "$KSPASS" -keypass "$KSPASS" \
  -sigalg SHA1withRSA -digestalg SHA1 "$OUT" "$ALIAS" >/dev/null
jarsigner -verify "$OUT" | tail -2

echo
echo "OK  $(pwd)/$OUT"
echo "注意：原廠 recovery 只認廠商私鑰，本包用本機密鑰簽名 → 能否直接刷取決於刷機工具是否校驗簽名，見 README。"
