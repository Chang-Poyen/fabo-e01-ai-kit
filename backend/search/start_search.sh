#!/bin/sh
# 背景啟動聯網搜索服務
#   ./start_search.sh          啟動（默認 8001）
#   PORT=8010 ./start_search.sh
#   ./start_search.sh stop     停止
set -e
cd "$(dirname "$0")"
PORT=${PORT:-8001}
PIDF=websearch.pid

if [ "$1" = "stop" ]; then
  if [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then
    kill "$(cat "$PIDF")"; rm -f "$PIDF"; echo "stopped"
  else
    echo "not running"; rm -f "$PIDF"
  fi
  exit 0
fi

if [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then
  echo "already running: pid $(cat "$PIDF")  http://0.0.0.0:$PORT"
  exit 0
fi

PORT=$PORT nohup python3 search_server.py >> websearch.log 2>&1 &
echo $! > "$PIDF"
sleep 1
printf "health: "
curl -s -m 3 "http://127.0.0.1:$PORT/health" || echo "（未響應，看 websearch.log）"
echo
echo "pid $(cat "$PIDF")  log $(pwd)/websearch.log"
