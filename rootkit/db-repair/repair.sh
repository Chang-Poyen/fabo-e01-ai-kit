#!/bin/sh
# 修復廠商 App com.efrobot.robot.services 的資料庫崩潰循環（會彈「很抱歉,程序出现异常,即将退出」）
#
#   ./repair.sh 192.168.22.197:5555
#
# 前置：設備要有 root（/system/xbin/su 可用）、adb 可連；同目錄有編譯好的 uidrun
# 副作用：把舊庫改名為 efrobot.db.old（留在設備上），新庫按 v18 重建並合併舊數據
set -e
cd "$(dirname "$0")"

D=${1:-192.168.22.197:5555}
PKG=com.efrobot.robot.services
SU=/system/xbin/su
TMP=/data/local/tmp/vdb
DB=/data/data/$PKG/databases/efrobot.db

[ -f uidrun ] || ./build-uidrun.sh

echo "==> 0/6 檢查設備"
adb -s "$D" get-state >/dev/null 2>&1 || { echo "adb 連不上 $D"; exit 1; }
ROOT_OK=$(adb -s "$D" shell "echo id | $SU" 2>/dev/null | grep -c 'uid=0' || true)
[ "$ROOT_OK" = "1" ] || { echo "沒有 root（$SU）"; exit 1; }

echo "==> 1/6 推送工具"
adb -s "$D" shell "mkdir -p $TMP" >/dev/null
adb -s "$D" push uidrun "$TMP/uidrun" >/dev/null
adb -s "$D" shell "chmod 755 $TMP/uidrun"

# --- 小工具：以 app uid 執行設備上的腳本 ---
as_app() {
  adb -s "$D" shell "echo \"$TMP/uidrun \\\"/system/bin/sh $TMP/$1\\\"\" | $SU"
}

echo "==> 2/6 取出現有資料庫"
cat > /tmp/vdb_pull.sh <<'EOS'
PATH=/system/bin
mkdir -p /data/data/com.efrobot.robot.services/files
chmod 755 /data/data/com.efrobot.robot.services/files
cp /data/data/com.efrobot.robot.services/databases/efrobot.db     /data/data/com.efrobot.robot.services/files/pull.db 2>/dev/null || true
cp /data/data/com.efrobot.robot.services/databases/efrobot.db-journal /data/data/com.efrobot.robot.services/files/pull.journal 2>/dev/null || true
chmod 644 /data/data/com.efrobot.robot.services/files/pull.db 2>/dev/null || true
chmod 644 /data/data/com.efrobot.robot.services/files/pull.journal 2>/dev/null || true
ls -la /data/data/com.efrobot.robot.services/databases
EOS
adb -s "$D" push /tmp/vdb_pull.sh "$TMP/pull.sh" >/dev/null
as_app pull.sh || true

rm -rf work && mkdir -p work
adb -s "$D" pull /data/data/$PKG/files/pull.db work/old.db >/dev/null 2>&1 || { echo "拉不到資料庫"; exit 1; }
VER=$(python3 - <<'EOF'
import sqlite3
print(sqlite3.connect('work/old.db').execute('PRAGMA user_version').fetchone()[0])
EOF
)
echo "    user_version=${VER} (代碼要求 18)"
if [ "$VER" -ge 18 ] 2>/dev/null; then
  echo "    已經是 18，不需要修復。"
  exit 0
fi

echo "==> 3/6 備份舊庫（設備內 + /sdcard）"
cat > /tmp/vdb_rotate.sh <<'EOS'
PATH=/system/bin
cd /data/data/com.efrobot.robot.services/databases
mv efrobot.db efrobot.db.old
rm -f efrobot.db-journal efrobot.db-wal efrobot.db-shm
chmod 644 efrobot.db.old
ls -la
EOS
adb -s "$D" push /tmp/vdb_rotate.sh "$TMP/rotate.sh" >/dev/null
adb -s "$D" shell "am force-stop $PKG" || true
as_app rotate.sh || true
adb -s "$D" shell "cp /data/data/$PKG/databases/efrobot.db.old /sdcard/efrobot.db.broken-$(date +%Y%m%d).bak" 2>/dev/null || true

echo "==> 4/6 讓 App 重建 v18 資料庫"
adb -s "$D" shell "am start -n $PKG/.MainActivity" >/dev/null 2>&1 || true
sleep 12

cat > /tmp/vdb_push.sh <<'EOS'
PATH=/system/bin
cp /data/data/com.efrobot.robot.services/databases/efrobot.db /data/data/com.efrobot.robot.services/files/fresh.db
chmod 644 /data/data/com.efrobot.robot.services/files/fresh.db
ls -la /data/data/com.efrobot.robot.services/databases
EOS
adb -s "$D" push /tmp/vdb_push.sh "$TMP/push.sh" >/dev/null
as_app push.sh
adb -s "$D" pull /data/data/$PKG/files/fresh.db work/new.db >/dev/null 2>&1 || { echo "重建失敗：拿不到新庫"; exit 1; }

echo "==> 5/6 合併舊數據"
python3 merge_db.py work/new.db work/old.db

echo "==> 6/6 推回設備並重啟 App"
adb -s "$D" push work/new.db "$TMP/merged.db" >/dev/null
adb -s "$D" shell "chmod 644 $TMP/merged.db"
cat > /tmp/vdb_install.sh <<'EOS'
PATH=/system/bin
cd /data/data/com.efrobot.robot.services/databases
rm -f efrobot.db-journal efrobot.db-wal efrobot.db-shm
cp /data/local/tmp/vdb/merged.db efrobot.db
chmod 660 efrobot.db
rm -f /data/data/com.efrobot.robot.services/files/pull.db \
      /data/data/com.efrobot.robot.services/files/pull.journal \
      /data/data/com.efrobot.robot.services/files/fresh.db
ls -la
EOS
adb -s "$D" push /tmp/vdb_install.sh "$TMP/install.sh" >/dev/null
adb -s "$D" shell "am force-stop $PKG" || true
as_app install.sh
adb -s "$D" shell "am start -n $PKG/.MainActivity" >/dev/null 2>&1 || true
sleep 10

echo
echo "==> 結果"
echo -n "   崩潰日誌數："
adb -s "$D" shell 'ls /sdcard/efrobot/crash 2>/dev/null | wc -l'
echo -n "   廠商進程：  "
adb -s "$D" shell "dumpsys activity processes | grep -c 'PERS.*robot.services/u0a60'"
echo "   30 秒後再看一次崩潰日誌數，若沒增長就正常了。"
