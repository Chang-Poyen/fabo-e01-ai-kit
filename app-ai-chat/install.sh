#!/bin/sh
# usage: ./install.sh [adb_target] [sk-xxxx] [search_url]
set -e
D=${1:-192.168.22.148:5555}
KEY=$2
SEARCH=${3:-http://192.168.22.88:8001/v1/search}
cd "$(dirname "$0")"
adb connect "$D" >/dev/null 2>&1 || true
adb -s "$D" install -r deepseekai.apk
if [ -n "$KEY" ]; then
  printf '%s' "$KEY" > /tmp/ai_key.txt
  adb -s "$D" push /tmp/ai_key.txt /sdcard/deepseek_key.txt
fi
# 可选：禁用厂商桌面，让本 App 成为唯一 HOME（需要 root）
adb -s "$D" shell 'echo "pm disable com.efrobot.launcher" | /system/xbin/su' 2>/dev/null || true
# 聯網搜索服務地址（App 內長按標題也能改）
adb -s "$D" shell "am broadcast -f 0x20 -a com.dsh.ai.DEBUG_CONFIG --es search '$SEARCH'" >/dev/null 2>&1 || true
adb -s "$D" shell am start -n com.dsh.ai/.MainActivity
echo "installed. log: /sdcard/ai.log"
