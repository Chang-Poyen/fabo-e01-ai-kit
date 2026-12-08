#!/bin/sh
# 把「有人来了就打招呼」的视觉服务部署到 WSL，并确保 systemd 服务在跑。
# 用法：  ./deploy_vision.sh
# 可覆盖： HOST=poyen@frp-toe.com  SSH_PORT=12333
set -e
cd "$(dirname "$0")"

HOST="${HOST:-poyen@frp-toe.com}"
SSH_PORT="${SSH_PORT:-12333}"
DIR="\$HOME/vision"
SSH="ssh -p $SSH_PORT $HOST"

echo "==> 1/4 同步源码 + 依赖"
$SSH "mkdir -p $DIR/models"
scp -P "$SSH_PORT" presence_server.py bench.py requirements.txt "$HOST:vision/"
$SSH "cd $DIR && { [ -x venv/bin/python ] || python3 -m venv venv; } && ./venv/bin/pip -q install -r requirements.txt"

echo "==> 2/4 模型（没有才下，GitHub 直连不行走 gh-proxy）"
$SSH "cd $DIR && [ -s models/yunet.onnx ] || curl -sL --max-time 90 -o models/yunet.onnx 'https://gh-proxy.com/https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx'; ls -l models/yunet.onnx"

echo "==> 3/4 service.sh 增加 vision 分支（幂等）"
$SSH 'python3 -' <<'PY'
import os
p = os.path.expanduser("~/.local/lib/bot2/service.sh")
s = open(p).read()
if "  vision)" in s:
    print("service.sh 已有 vision")
else:
    frag = '  vision)\n    cd "$HOME/vision"\n    exec ./venv/bin/python presence_server.py ;;\n'
    marker = "  *) echo \"Unknown Bot2 service: $1\" >&2; exit 2 ;;"
    assert marker in s, "找不到 service.sh 的兜底分支"
    s = s.replace(marker, frag + marker, 1)
    open(p, "w").write(s)
    print("service.sh 已加入 vision")
PY

echo "==> 4/4 重启服务并自检"
$SSH "systemctl --user daemon-reload; systemctl --user enable --now bot2@vision >/dev/null 2>&1 || true; systemctl --user restart bot2@vision; sleep 2; systemctl --user is-active bot2@vision; curl -s --max-time 3 http://127.0.0.1:8005/health; echo"
