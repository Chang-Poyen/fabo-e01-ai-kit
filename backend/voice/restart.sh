#!/bin/bash
# 在伺服器（WSL）上重啟語音服務：ASR(faster-whisper CUDA) + TTS(Piper) + dania(GPT-SoVITS)
# 注意：WSL 重啟後 tmux session 全部消失，兩個服務都要拉起來；
#       只跑 8000 的話 App 選 dania 音色會拿到 502。
cd "$HOME/voice" || exit 1
SP=$(./venv/bin/python -c "import site;print(site.getsitepackages()[0])")
tmux kill-session -t voice 2>/dev/null
tmux new -d -s voice "export LD_LIBRARY_PATH=$SP/nvidia/cublas/lib:$SP/nvidia/cudnn/lib; \
export HF_ENDPOINT=https://hf-mirror.com; \
export WHISPER_DEVICE=cuda; export WHISPER_COMPUTE=float16; export WHISPER_MODEL=small; \
./venv/bin/uvicorn server:app --host 0.0.0.0 --port 8000 >> server.log 2>&1"
# dania / GPT-SoVITS（9880），必須走 run_dania.py 的 torchaudio.load 補丁
"$HOME/voice/start_dania.sh" >/dev/null 2>&1 &
sleep 18
curl -s -m 5 http://127.0.0.1:8000/health; echo
sleep 22
if ss -ltn 2>/dev/null | grep -q ':9880'; then echo 'dania9880 LISTEN'; else echo 'dania9880 not up yet — tail ~/voice/dania.log'; fi
