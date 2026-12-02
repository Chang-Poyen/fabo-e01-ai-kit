#!/bin/sh
# 把 agent 部署到 5050 那台 WSL 並重啟（在 Mac 上跑）
#   ./deploy_agent.sh
set -e
cd "$(dirname "$0")"
SSH="ssh -p ${SSH_PORT:-12333} -o BatchMode=yes ${SSH_USER:-poyen}@${SSH_HOST:-frp-toe.com}"
SCP="scp -P ${SSH_PORT:-12333} -o BatchMode=yes"

[ -f config.json ] || { echo "先 cp config.example.json config.json 並填 deepseek_key"; exit 1; }

$SSH 'mkdir -p ~/agent'
$SCP agent_server.py config.json "${SSH_USER:-poyen}@${SSH_HOST:-frp-toe.com}:~/agent/" >/dev/null
# 走路标定结果（有就一起带上，没有就用 1 档 = 1 mm/s 的默认值）
[ -f calib.json ] && $SCP calib.json "${SSH_USER:-poyen}@${SSH_HOST:-frp-toe.com}:~/agent/" >/dev/null

# 重启：按进程名杀（agent.pid 可能是旧进程号，kill 不动 → 端口被占 → 新进程 bind 失败），
# 并且 setsid + 三路重定向，避免 ssh 通道被后台进程占住不返回。
$SSH 'bash -s' <<'REMOTE'
cd ~/agent || exit 1
pkill -f "python3 agent_server.py" 2>/dev/null || true
sleep 1
setsid nohup python3 agent_server.py > agent.log 2>&1 < /dev/null &
sleep 2
pgrep -f "python3 agent_server.py" > agent.pid || true
echo "pid=$(cat agent.pid 2>/dev/null)  code=$(md5sum agent_server.py | cut -c1-8)"
curl -s -m 5 localhost:8002/health; echo
REMOTE
