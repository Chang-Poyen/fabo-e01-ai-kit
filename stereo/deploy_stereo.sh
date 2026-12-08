#!/bin/sh
# 把 stereo 项目同步到 WSL 并跑合成自检。
#   ./deploy_stereo.sh
# 可覆盖：SSH_HOST / SSH_PORT
set -e
cd "$(dirname "$0")"
HOST="${SSH_HOST:-poyen@frp-toe.com}"
PORT="${SSH_PORT:-12333}"
SSH="ssh -p $PORT $HOST"

echo "==> 1/3 同步文件"
$SSH "mkdir -p ~/stereo/capture ~/stereo/tools ~/stereo/pairs"
scp -P "$PORT" capture/cap_pairs.c capture/build.sh "$HOST:stereo/capture/"
scp -P "$PORT" tools/calibrate.py tools/verify_depth.py tools/board.py tools/board_A4_9x6_25mm.pdf "$HOST:stereo/tools/"

echo "==> 2/3 venv + 依赖"
$SSH "cd ~/stereo && { [ -x venv/bin/python ] || python3 -m venv venv; } && ./venv/bin/pip -q install 'opencv-python-headless==4.10.0.84' numpy"

echo "==> 3/4 编译采集器（WSL 有 NDK 才编）"
$SSH "cd ~/stereo/capture && if [ -d \$HOME/android-ndk-r25c ]; then ANDROID_NDK_HOME=\$HOME/android-ndk-r25c ./build.sh; else echo 'NDK 未安装（~/android-ndk-r25c），跳过编译'; fi"

echo "==> 4/4 合成自检"
$SSH "cd ~/stereo/tools && ../venv/bin/python calibrate.py --selftest" | tail -4
