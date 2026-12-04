#!/bin/sh
# 把 agent 部署到 WSL 並重啟（在 Mac 上跑）
#   ./deploy_agent.sh
#   SSH_HOST=192.168.22.190 ./deploy_agent.sh      # 走局域网，比 frp 快很多
set -e
cd "$(dirname "$0")"
SSH_PORT=${SSH_PORT:-12333}
SSH_USER=${SSH_USER:-poyen}
SSH_HOST=${SSH_HOST:-frp-toe.com}
SSH="ssh -p $SSH_PORT -o BatchMode=yes -o StrictHostKeyChecking=accept-new $SSH_USER@$SSH_HOST"
SCP="scp -P $SSH_PORT -o BatchMode=yes -o StrictHostKeyChecking=accept-new"

[ -f config.json ] || { echo "先 cp config.example.json config.json 并填 deepseek_key"; exit 1; }

$SSH 'mkdir -p ~/agent'
# weather.py 是 agent 的天气/定位模块，必须一起带 —— 漏了 agent 会 import 失败起不来
$SCP agent_server.py weather.py config.json "$SSH_USER@$SSH_HOST:~/agent/" >/dev/null
# 走路标定结果（有就一起带上，没有就用 1 档 = 1 mm/s 的默认值）
[ -f calib.json ] && $SCP calib.json "$SSH_USER@$SSH_HOST:~/agent/" >/dev/null

# 重启：WSL 上现在由 systemd 用户服务托管（bot2@agent），优先用它；
# 没有 systemd 的老环境退回 setsid nohup（注意先杀干净，否则端口被占新进程起不来）。
$SSH 'bash -s' <<'REMOTE'
cd ~/agent || exit 1
if systemctl --user list-unit-files 2>/dev/null | grep -q '^bot2@\.service'; then
  systemctl --user restart bot2@agent
  sleep 2
  echo "systemd=$(systemctl --user is-active bot2@agent)"
else
  pkill -f "python3 agent_server.py" 2>/dev/null || true
  sleep 1
  setsid nohup python3 agent_server.py > agent.log 2>&1 < /dev/null &
  sleep 2
  pgrep -f "python3 agent_server.py" > agent.pid || true
  echo "pid=$(cat agent.pid 2>/dev/null)"
fi
echo "code=$(md5sum agent_server.py weather.py | cut -c1-8 | tr '\n' ' ')"
curl -s -m 5 localhost:8002/health; echo
REMOTE
