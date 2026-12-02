#!/bin/sh
# 不刷機方案 B：在線替換兩個 APK（需要 root 能 remount /system）
#   ./patch_on_device.sh 192.168.22.197:5555
#
# 前置：先跑 build_firmware.sh 生成 .build/robot-core.patched.apk 等
#       adb 可用、/system/xbin/su 可用
set -e
cd "$(dirname "$0")"
D=${1:-192.168.22.197:5555}
APKDIR=apk
SU=/system/xbin/su

[ -f "$APKDIR/robot-core.apk" ] || { echo "找不到 $APKDIR/robot-core.apk（跑 ./build_firmware.sh 或手工放入）"; exit 1; }

echo "==> 0/5 檢查"
adb -s "$D" get-state >/dev/null 2>&1 || { echo "adb 連不上 $D"; exit 1; }
adb -s "$D" shell "echo id | $SU" 2>/dev/null | grep -q 'uid=0' || { echo "沒有 root"; exit 1; }

echo "==> 1/5 備份原 APK 到 /sdcard"
adb -s "$D" shell 'mkdir -p /sdcard/fw-backup && cp /system/app/robot-core.apk /sdcard/fw-backup/ && cp /system/app/robot-services.apk /sdcard/fw-backup/ && ls -la /sdcard/fw-backup'

echo "==> 2/5 推送補丁 APK"
adb -s "$D" push "$APKDIR/robot-core.apk" /data/local/tmp/robot-core.apk >/dev/null
adb -s "$D" push "$APKDIR/robot-services.apk" /data/local/tmp/robot-services.apk >/dev/null

echo "==> 3/5 remount /system 並覆蓋"
cat > /tmp/fwapply.sh <<'EOF'
PATH=/system/bin:/system/xbin
mount -o rw,remount /system || { echo "REMOUNT_FAILED"; exit 3; }
cp /data/local/tmp/robot-core.apk     /system/app/robot-core.apk
cp /data/local/tmp/robot-services.apk /system/app/robot-services.apk
chmod 644 /system/app/robot-core.apk /system/app/robot-services.apk
chown root:root /system/app/robot-core.apk /system/app/robot-services.apk
rm -f /system/app/robot-core.odex /system/app/robot-services.odex
rm -f /data/dalvik-cache/*robot-core* /data/dalvik-cache/*robot-services*
sync
mount -o ro,remount /system
echo APPLIED
EOF
adb -s "$D" push /tmp/fwapply.sh /data/local/tmp/fwapply.sh >/dev/null
OUT=$(adb -s "$D" shell "echo \"$SU '/system/bin/sh /data/local/tmp/fwapply.sh'\" | $SU" 2>&1 || true)
echo "$OUT"
case "$OUT" in
  *REMOUNT_FAILED*) echo "!! /system 不能 remount（root 沒有 CAP_SYS_ADMIN）→ 改用方案 A 或線刷"; exit 3 ;;
  *APPLIED*) echo "==> 4/5 已寫入，重啟生效" ;;
  *) echo "!! 未知結果，未重啟"; exit 4 ;;
esac

adb -s "$D" reboot
echo "==> 5/5 重啟中，1 分鐘後用下面命令確認："
echo "   adb -s $D shell 'dumpsys window windows | grep -c \"com.efrobot.robot.core\"'   # 0 = BanDialog 沒了"
