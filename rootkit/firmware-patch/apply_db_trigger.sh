#!/bin/sh
# 不刷機方案：在資料庫上加觸發器，讓 robot_version.legality 永遠是 0
#   ./apply_db_trigger.sh 192.168.22.197:5555
#
# 需要：adb 可連、設備有 root（/system/xbin/su）、同目錄能找到 asuid
#   asuid 在 ai/tools/vendor-db-repair/（自行編譯：build-uidrun.sh；或在 AI_DIR 指定）
set -e
cd "$(dirname "$0")"
D=${1:-192.168.22.197:5555}
PKG=com.efrobot.robot.services
DB=/data/data/$PKG/databases/efrobot.db
AI_DIR=${AI_DIR:-../ai/tools/vendor-db-repair}
ASUID=${ASUID:-/data/local/tmp/asuid}
SQL1="CREATE TRIGGER IF NOT EXISTS keep_legal AFTER UPDATE ON robot_version BEGIN UPDATE robot_version SET legality = 0 WHERE _id = NEW._id; END;"
SQL2="UPDATE robot_version SET legality = 0;"

[ -x "$AI_DIR/asuid" ] || { echo "找不到 $AI_DIR/asuid（先跑 $AI_DIR/build-uidrun.sh）"; exit 1; }
adb -s "$D" push "$AI_DIR/asuid" "$ASUID" >/dev/null
adb -s "$D" shell "chmod 755 $ASUID"

# 用 app uid 執行 sqlite。設備沒有 sqlite3 二進制時，退回「先拉庫→本機改→推回」
if adb -s "$D" shell "[ -x /system/xbin/sqlite3 ] || [ -x /system/bin/sqlite3 ]" 2>/dev/null; then
  echo "==> 設備有 sqlite3，直接寫觸發器"
  cat > /tmp/dbtrig.sh <<EOF
PATH=/system/bin:/system/xbin
sqlite3 $DB "$SQL1"
sqlite3 $DB "$SQL2"
sqlite3 $DB "SELECT legality FROM robot_version;"
EOF
  adb -s "$D" push /tmp/dbtrig.sh /data/local/tmp/dbtrig.sh >/dev/null
  adb -s "$D" shell "echo \"$ASUID '/system/bin/sh /data/local/tmp/dbtrig.sh'\" | /system/xbin/su"
else
  echo "==> 設備沒有 sqlite3，改用「拉庫→本機加觸發器→推回」"
  cat > /tmp/dbpull.sh <<EOF
PATH=/system/bin
mkdir -p /data/data/$PKG/files; chmod 755 /data/data/$PKG/files
cp $DB /data/data/$PKG/files/trig.db
chmod 644 /data/data/$PKG/files/trig.db
EOF
  adb -s "$D" push /tmp/dbpull.sh /data/local/tmp/dbpull.sh >/dev/null
  adb -s "$D" shell "am force-stop $PKG" >/dev/null 2>&1 || true
  adb -s "$D" shell "echo \"$ASUID '/system/bin/sh /data/local/tmp/dbpull.sh'\" | /system/xbin/su" >/dev/null
  rm -rf .dbwork && mkdir -p .dbwork
  adb -s "$D" pull /data/data/$PKG/files/trig.db .dbwork/efrobot.db >/dev/null
  python3 - <<'PY'
import sqlite3
con = sqlite3.connect('.dbwork/efrobot.db')
con.execute("""CREATE TRIGGER IF NOT EXISTS keep_legal AFTER UPDATE ON robot_version
BEGIN UPDATE robot_version SET legality = 0 WHERE _id = NEW._id; END;""")
con.execute("UPDATE robot_version SET legality = 0")
con.commit()
print("legality =", con.execute("SELECT legality FROM robot_version").fetchone()[0])
con.close()
PY
  adb -s "$D" push .dbwork/efrobot.db /data/local/tmp/trig.db >/dev/null
  adb -s "$D" shell 'chmod 644 /data/local/tmp/trig.db'
  cat > /tmp/dbpush.sh <<EOF
PATH=/system/bin
cd /data/data/$PKG/databases
rm -f efrobot.db-journal
cp /data/local/tmp/trig.db efrobot.db
chmod 660 efrobot.db
rm -f /data/data/$PKG/files/trig.db
EOF
  adb -s "$D" push /tmp/dbpush.sh /data/local/tmp/dbpush.sh >/dev/null
  adb -s "$D" shell "echo \"$ASUID '/system/bin/sh /data/local/tmp/dbpush.sh'\" | /system/xbin/su"
  adb -s "$D" shell "am start -n $PKG/.MainActivity" >/dev/null 2>&1 || true
fi

echo
echo "==> 完成。等 30 秒後看窗口："
sleep 5
adb -s "$D" shell 'dumpsys window windows | grep -cE "package=com.efrobot.robot.core"' || true
echo "（0 表示 BanDialog 已經沒了；若還有，把固件補丁刷上去）"
