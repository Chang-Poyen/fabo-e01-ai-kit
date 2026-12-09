# 內網語音伺服器（ASR + TTS）

機器人只負責錄音/播放，識別與合成都跑在內網伺服器上。**不依賴廠商 SDK，也不在機器人本機跑模型。**

## 已部署（poyen@192.168.22.132 / WSL2）

| 項 | 值 |
|---|---|
| 主機 | WSL2 `CIALLO0721`，16 核 / 15GB / RTX 5050 8GB（已直通 CUDA） |
| 目錄 | `~/voice` |
| 進程 | systemd user service `bot2@voice`，`uvicorn` 監聽 `0.0.0.0:8000` |
| ASR | faster-whisper **large-v3-turbo / cuda / int8_float16**（約 0.6GB 顯存，beam=5），中/英/日自動識別；模型在 `~/voice/models/whisper-large-v3-turbo`，参數走 `~/.config/bot2/services.env` |
| TTS | **Kokoro-82M**（本地 CPU，中/英/日，約 0.25 倍實時，預設）；兜底 edge-tts（在線）；再兜底 Piper `zh_CN-huayan-medium`（離線，只有中文）；**奶龍 `nailong`** = GPT-SoVITS `v2ProPlus` 微調（9880，中/英/日/韓/粵）；`dania` 克隆音色同一個 9880 實例，按需切權重 |
| 介面 | OpenAI 兼容：`/v1/audio/transcriptions`、`/v1/audio/speech`、`/v1/audio/voices`、`/health` |

重啟：`ssh -p 12333 poyen@frp-toe.com 'systemctl --user restart bot2@voice'`

### 已驗證

```
GET  /health  -> {"ok":true,"asr":"/home/poyen/voice/models/whisper-large-v3-turbo/cuda/int8_float16","engine":"kokoro",
                  "kokoro":{"loaded":["zh","en","ja"], ...}}
POST /v1/audio/speech  "你好，我是小胖，今天天气不错。"        -> 23KB mp3，0.9s（zf_xiaoxiao）
POST /v1/audio/speech  "Good morning. I am your robot."      -> 18KB mp3，0.7s（af_heart）
POST /v1/audio/speech  "おはようございます。今日はいい天気。"  -> 24KB mp3，1.0s（jf_alpha）
POST /v1/audio/speech  "我用DeepSeek模型，WiFi很快。"          -> 48KB mp3，1.8s（中英切兩把嗓子）
POST /v1/audio/transcriptions  中文 "你好我是小胖今天天气怎么样?"  -> language=zh  p=0.996
POST /v1/audio/transcriptions  英文 "Hello, I am your robot..."     -> language=en  p=0.994（客户端仍传 zh 也会自动切）
POST /v1/audio/transcriptions  日文 "こんにちは、私はあなたの..."    -> language=ja  p=0.988
```

## 奶龍音色（GPT-SoVITS 微調）

來源：[pengyichen2026/NaiLong-Voice-Clone](https://github.com/pengyichen2026/NaiLong-Voice-Clone)（MIT 代碼，權重在
[HuggingFace](https://huggingface.co/pengyichen/NaiLong-Voice-Clone) / [hf-mirror](https://hf-mirror.com/pengyichen/NaiLong-Voice-Clone)）。

| 項 | 路徑 |
|---|---|
| GPT 權重 | `~/voice/models/nailong/NaiLong-e16.ckpt`（作者 `app.py` 預設那一組） |
| SoVITS 權重 | `~/voice/models/nailong/NaiLong_e14_s504.pth` |
| 參考音頻 / 提示詞 | `~/voice/models/nailong/reference.wav` / `啊，我才不要这样，好害羞啊。` |

**同一個 9880 實例**同時只掛一套權重：請求 `voice=nailong` 時服務器先調
`/set_gpt_weights` + `/set_sovits_weights` 換過去，`voice=dania.clone` 再換回 dania。
切一次 3~5s，切完之後同一音色的請求就是正常的 ~1s；`/health` 的 `gptsovits.current` 能看到當前掛的是誰。

`text_lang` 對奶龍用 `auto`，所以中英日混說也能直接念。想換別的 epoch 組合，改 `NAILONG_GPT` /
`NAILONG_SOVITS` 環境變量再重啟 `bot2@voice` 即可（HuggingFace 上有 e2~e30 和 s72~s720 可選）。

> 模型權重 MIT，**聲音本身仍屬奶龍版權方**：自用可以，別商用/二次分發。

## ASR 語言（中/英/日）

Whisper 本身就是多語言模型，之前只是被 `language=zh` 鎖死了。現在：

- `language` 傳 `auto`（默認）/ 空 → 自動檢測；也可傳 `zh` / `en` / `ja` 強制指定。
- **舊 App 寫死 `language=zh` 也能聽外語**：服務端先 detect，聽到英文/日文且足夠確定就按外語轉寫。
  短句（<1.5s）要求概率 ≥0.85（避免「嗯」被認成日語），長句 ≥0.6 即可。
- 中文熱詞（孫笑川、小胖、Fabo…）和同音糾錯只在判定為中文時啟用，不會污染英文/日文。
- 返回體帶 `language` / `detected` / `language_probability` / `requested`，方便排查。

```sh
curl -s -F file=@a.wav -F language=auto localhost:8000/v1/audio/transcriptions
# {"text":"Open the door, please.","language":"en","language_probability":0.994,...}
```

## 音色怎麼選（App 設置裡的「音色」欄 / `voice` 字段）

| voice 值 | 結果 |
|---|---|
| 空 / `auto` / `dania`（舊版 App 的默認值） | 按文字自動切中/英/日，正常音色（**默認**） |
| `zf_xiaoxiao` / `zf_xiaobei` / `af_heart` / `jf_alpha` … | 指定 Kokoro 音色（前綴 z=中文、a/b=英文、j=日文） |
| `zh` / `en` / `ja` | 整段強制用該語言音色 |
| `edge` | 微軟在線音色（更自然，但吃外網；偶爾會卡十幾秒） |
| `piper` / `huayan` | 純離線 Piper（中文，機械音） |
| `nailong` | **奶龍**（GPT-SoVITS 微調，中/英/日/韓/粵，見下節） |
| `dania.clone` / `gptsovits` | GPT-SoVITS 克隆音色（需要 9880 活著） |

**一條回复只用一把嗓子**：整段按主體語言選音色，句中夾的英文/日文詞會用 espeak IPA
塞進同一個音色去念（「我用 DeepSeek 模型」聽起來還是同一個人，只是帶點口音）。
想回到「每種語言各用母語嗓」的舊行為，`voice` 填 `mix`。

已緩存的 Kokoro 音色（`HF_HUB_OFFLINE=1`，只能用緩存裡的）：`zf_xiaoxiao`、`zf_xiaobei`、
`zf_xiaoni`、`zf_xiaoyi`、`af_heart`、`af_bella`、`am_michael`、`jf_alpha`、`jf_gongitsune`、`jm_kumo`。
要加新音色（每個約 500KB）：

```sh
cd ~/voice
HF_ENDPOINT=https://hf-mirror.com ./venv/bin/python -c "
from huggingface_hub import hf_hub_download
print(hf_hub_download('hexgrad/Kokoro-82M', 'voices/zf_xiaoyi.pt'))"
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
- TTS：`POST {tts}/v1/audio/speech`（`{"model":"kokoro","voice":"auto","input":"..."}`）
- 播放：MediaPlayer；播完自動繼續聽（連續對話）
- 設置：長按頂部標題，可改 DeepSeek Key、ASR/TTS 地址、音色

## 換模型 / 換音色

```sh
# 換 Kokoro 音色（改 env 後重啟）
KOKORO_VOICE_ZH=zf_xiaobei KOKORO_VOICE_EN=af_bella KOKORO_VOICE_JA=jf_alpha \
  systemctl --user restart bot2@voice

# 想用回微軟在線音色（外網好時最自然）
TTS_ENGINE=edge systemctl --user restart bot2@voice
# 或請求時帶 voice=edge，不用重啟

# 完全離線（只有中文）
TTS_ENGINE=piper systemctl --user restart bot2@voice

# ASR 換模型（改 services.env 後重啟；顯存夠可換 float16）
#   echo "WHISPER_MODEL=small" >> ~/.config/bot2/services.env
#   systemctl --user restart bot2@voice

# 舊版 dania 克隆音色（默認關；用前把 DANIA_ENABLED 設 1）
DANIA_ENABLED=1 systemctl --user restart bot2@voice
```

環境變量寫在 `~/.config/bot2/services.env`（systemd `EnvironmentFile`），例如：

```
DANIA_ENABLED=1
```

## 重啟（WSL 重啟後必看）

`bot2@voice` 是 systemd user service（`Restart=on-failure`）；WSL/Windows 一重啟，
`bot2@dania`（9880）和 `bot2@voice`（8000）都會沒了，正常情況下 systemd 會自己拉起來。

```sh
systemctl --user status bot2@voice bot2@dania
systemctl --user restart bot2@voice        # 改完 server.py / env 後
```

首次啟動 Kokoro 會預熱中/英/日三把嗓子（在後台線程跑，不擋 `/health`），
`journalctl --user -u bot2@voice -f` 看到 `[tts] kokoro ready lang=...` 就是好了。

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
systemctl --user status bot2@voice           # 8000 活著嗎
curl -s localhost:8000/health                # 看 kokoro.loaded 有沒有 zh/en/ja
curl -s -o /dev/null -w '%{http_code}\n' localhost:9880/   # dania 掛了會是 000
tail -20 ~/voice/dania.log                   # 400/500 的原因都在這
```

## 檔案

| 檔案 | 說明 |
|---|---|
| `server.py` | FastAPI：ASR + TTS（自行解 WAV，繞過 PyAV 版本坑；Kokoro/edge/Piper 三級路由） |
| `restart.sh` | 舊的 tmux 啟動腳本（現在以 systemd `bot2@voice` 為主） |
| `silence.wav` | 啟動自檢用 |
