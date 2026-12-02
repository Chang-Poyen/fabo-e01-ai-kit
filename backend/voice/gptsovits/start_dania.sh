#!/bin/bash
# 啟動 GPT-SoVITS API（dania 音色），端口 9880
# 注意：必須走 run_dania.py（它把 torchaudio.load 換成 soundfile），
#       直接跑 api_v2.py 會在 torchaudio 2.11 上因缺 torchcodec 報 400。
cd "$HOME/voice/GPT-SoVITS-main" || exit 1
tmux kill-session -t dania 2>/dev/null
tmux new -d -s dania "cd $HOME/voice/GPT-SoVITS-main && $HOME/voice/gptvenv/bin/python run_dania.py -a 0.0.0.0 -p 9880 -c $HOME/voice/configs/dania.yaml >> $HOME/voice/dania.log 2>&1"
sleep 20
tail -6 "$HOME/voice/dania.log"
