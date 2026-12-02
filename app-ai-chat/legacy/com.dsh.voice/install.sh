#!/bin/sh
# usage: ./install.sh [sk-xxxx]
set -e
D=${ADB_TARGET:-192.168.22.148:5555}
cd "$(dirname "$0")"
adb connect "$D" >/dev/null 2>&1 || true
adb -s "$D" install -r deepseekvoice.apk
if [ -n "$1" ]; then
  printf '%s' "$1" > /tmp/ds_key.txt
  adb -s "$D" push /tmp/ds_key.txt /sdcard/deepseek_key.txt
  echo "key written to /sdcard/deepseek_key.txt"
fi
adb -s "$D" shell am start -n com.dsh.voice/.MainActivity
echo "started com.dsh.voice/.MainActivity (log: /sdcard/dsvoice.log)"
