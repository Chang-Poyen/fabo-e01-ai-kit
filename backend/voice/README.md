# 內網語音伺服器（ASR + TTS）

機器人只負責錄音/播放，識別與合成都跑在內網伺服器上。**不依賴廠商 SDK，也不在機器人本機跑模型。**

## 已部署（poyen@192.168.22.132 / WSL2）

| 項 | 值 |
|---|---|
| 主機 | WSL2 `CIALLO0721`，16 核 / 15GB / RTX 5050 8GB（已直通 CUDA） |
| 目錄 | `~/voice` |
| 進程 | tmux session `voice`，`uvicorn` 監聽 `0.0.0.0:8000` |
| ASR | faster-whisper **small / cuda / float16**（8GB 顯存可換 medium/large-v3） |
| TTS | Piper **zh_CN-huayan-medium**（63MB，離線）；**dania** = GPT-SoVITS `v2ProPlus`（另起 9880，克隆音色）；日語走 edge-tts `ja-JP-NanamiNeural` |
| 介面 | OpenAI 兼容：`/v1/audio/transcriptions`、`/v1/audio/speech`、`/health` |

重啟：`ssh -p 12333 poyen@frp-toe.com '~/voice/restart.sh'`

### 已驗證

```
GET  /health  -> {"ok":true,"asr":"small/cuda/float16","tts":"zh_CN-huayan-medium.onnx"}
POST /v1/audio/speech  "你好，我是你的机器人助手，今天天气不错。"  -> 165KB wav，0.34s
POST /v1/audio/transcriptions  -> "你好,我是你的机器人助手今天天气,不错。"  3.36s
```

## 為什麼直連 192.168.22.132:8000 不通

WSL2 預設 **NAT**：WSL 的 IP（172.20.x.x）在 LAN 上不可見，Windows 防火牆也預設擋入站。
SSH 能通是因為走了 frp 反向隧道（`frp-toe.com:12333`）。

三種打通方式（任選一）：

1. **Windows 防火牆放行 8000**（最乾淨，推薦）
   在 192.168.22.132 上用**管理員** PowerShell 執行：
   ```powershell
   netsh advfirewall firewall add rule name="dsh-voice-8000" dir=in action=allow protocol=TCP localport=8000
   ```
   轉發進程 `voice-relay2.ps1`（0.0.0.0:8000 → WSL）已在跑；放行後機器人直接用
   `http://192.168.22.132:8000`。

2. **Mac SSH 隧道**（臨時，計算仍在伺服器）
   ```sh
   ssh -N -L 0.0.0.0:8000:localhost:8000 -p 12333 poyen@frp-toe.com
   ```
   機器人用 `http://<Mac 在機器人網段的 IP>:8000`。

3. **frp 再加一條 TCP 隧道**（在 natfrp 面板把 8000 映射出去）。

## 機器人端

`app-ai-chat/deepseekai.apk`（`com.dsh.ai`）：

- 錄音：AudioRecord 16k/mono/PCM16，能量 VAD 自動斷句（預設靜音 900ms 收句）
- ASR：`POST {asr}/v1/audio/transcriptions`（multipart，model=whisper-1，language=zh）
- TTS：`POST {tts}/v1/audio/speech`（`{"model":"piper","voice":"zf_xiaoxiao","input":"..."}`，實際用 Piper 音色）
- 播放：MediaPlayer；播完自動繼續聽（連續對話）
- 設置：長按頂部標題，可改 DeepSeek Key、ASR/TTS 地址、音色

## 換模型 / 換音色

```sh
# 更大更準（8GB 顯存建議 medium；large-v3 需量化）
WHISPER_MODEL=medium ~/voice/restart.sh
# Piper 其他中文音色：把 onnx + onnx.json 放到 ~/voice/models/，改 PIPER_MODEL
```

## 重啟（WSL 重啟後必看）

`tmux` session **不跨重啟**：WSL/Windows 一重啟，`voice`（8000）和 `dania`（9880）都會消失。
`~/voice/restart.sh` 現在兩個都會拉起來；只拉 8000 的話，App 選 `dania` 音色會直接收到
`502 {"detail":"dania tts failed: ..."}`（機器人不出聲，但 ASR 照樣 200）。

dania 必須用 `run_dania.py` 啟動，不能直接跑 `api_v2.py`：

```sh
# ✅
~/voice/start_dania.sh          # 內部：gptvenv/bin/python run_dania.py -a 0.0.0.0 -p 9880 -c ~/voice/configs/dania.yaml
# ❌ 直接 api_v2.py 會 400
#   TorchCodec is required for load_with_torchcodec
```

原因是 gptvenv 裡 `torchaudio 2.11`（配 `torch 2.14.1+cu130`）的 `torchaudio.load()` 需要
`torchcodec`，而機器上沒裝 ffmpeg 共享庫。`run_dania.py` 用 `soundfile` 覆蓋 `torchaudio.load`，
只支援 WAV（參考音頻與 App 上傳的都是 WAV，夠用）。

排查三步：

```sh
tmux ls                                     # 有沒有 dania / voice 兩個 session
curl -s localhost:8000/health               # 只有 voice 活著時這裡照樣 ok
curl -s -o /dev/null -w '%{http_code}\n' localhost:9880/   # dania 掛了會是 000
tail -20 ~/voice/dania.log                  # 400/500 的原因都在這
```


## 檔案

| 檔案 | 說明 |
|---|---|
| `server.py` | FastAPI：ASR + TTS（自行解 WAV，繞過 PyAV 版本坑） |
| `restart.sh` | 伺服器端重啟腳本（含 LD_LIBRARY_PATH / CUDA 環境） |
| `silence.wav` | 啟動自檢用 |
