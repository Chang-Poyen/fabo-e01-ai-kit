#!/bin/sh
# 在 Mac 上啟動 skill bridge(:8003)，用 adb 直接調機器人（可重複執行）。
#
# 2026-12-02 起：機器人在內網裡**直連 WSL**（192.168.22.132:8002 agent / :8010 形象包），
# 不再需要 Mac 上的 8002 / 8010 隧道；這個腳本只剩 adb 技能通道。
set -e
cd "$(dirname "$0")"
export PATH="$HOME/Documents/Program_debug/platform-tools:$PATH"

pkill -f skill_bridge.py 2>/dev/null || true
sleep 1
nohup python3 skill_bridge.py > bridge.log 2>&1 &
echo "bridge pid $!"

sleep 2
printf "bridge : "; curl -s -m 5 http://127.0.0.1:8003/health || true; echo
printf "WSL agent : "; curl -s -m 5 http://192.168.22.132:8002/health || true; echo
printf "WSL assets: "; curl -s -m 5 http://192.168.22.132:8010/health || true; echo
