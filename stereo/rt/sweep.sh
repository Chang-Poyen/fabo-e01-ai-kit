#!/bin/sh
# sweep.sh — P1 验收：棋盘 1/2/3m 扫一遍，比 PnP 参考距离 vs 立体视差距离
#
#   bash ~/stereo/rt/sweep.sh
#
# 采集 24 对（1.2s 间隔，约 29 秒）：
#   1m 停 8s  →  2m 停 8s  →  3m 停 8s
# 按 PnP 距离自动分桶，不需要精确卡时间。
set -e
DEV=${DEV:-192.168.22.116:5555}
DIR=${DIR:-$HOME/stereo/sweep}
HERE=$(cd "$(dirname "$0")" && pwd)

echo "=== 检查机器人 ==="
STATE=$(adb devices | awk -v d="$DEV" '$1==d {print $2}')
if [ "$STATE" != "device" ]; then
    echo "机器人不在线（当前: ${STATE:-无}）。先执行："
    echo "  adb connect $DEV"
    echo "  若 offline：通过 root shell 重启 adbd（见 stereo/rt/README.md）"
    exit 1
fi
echo "  $DEV 在线"

echo
echo "=== 10 秒后开始采集 24 对（约 29 秒）==="
echo "  举着棋盘：1m 停 15s → 2m 停 15s（3m 请用墙面法，见 README）"
echo "  板子完整、别让手挡角、别太斜"
i=10
while [ $i -gt 0 ]; do printf "  %d..." $i; sleep 1; i=$((i-1)); done
echo

# 清掉上次中断遗留的采集进程（否则 manifest 会报 Device or resource busy）
adb -s "$DEV" shell 'for p in $(ps | grep cap_pairs | grep -v grep | awk "{print \$2}"); do kill -9 $p; done' 2>/dev/null || true
sleep 1
adb -s "$DEV" shell "rm -rf /sdcard/stereo/sweep"
adb -s "$DEV" shell "mkdir -p /sdcard/stereo/sweep"
adb -s "$DEV" shell "/data/local/tmp/cap_pairs /sdcard/stereo/sweep 30 1500 640 480 jpg"
rm -rf "$DIR"
echo "=== 拉回 WSL（JPEG 约 2-5 秒）==="
adb -s "$DEV" pull /sdcard/stereo/sweep "$DIR" 2>&1 | tail -2

echo
echo "=== 分桶对比 ==="
cd "$HERE"
../venv/bin/python check_sweep.py --dir "$DIR" --calib "$HOME/stereo/calib.yaml"
