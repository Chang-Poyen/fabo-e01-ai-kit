# 語音喚醒「小胖小胖」（v1.3-wake）

> 2026-12-02。先查了原有語音鏈路，再加的喚醒。
> 代碼：`app-ai-chat/src/com/dsh/ai/WakeWord.java`（新增）+ `MainActivity.java`（接入）。

---

## 1. 先查：原有語音邏輯長什麼樣

| 項 | 現狀（改造前） |
|---|---|
| 觸發方式 | **只有 PTT**：拍頭（頭鍵 2，`HEADKEY_STATE_STOP`）或點台詞框開始/停止錄音 |
| 錄音 | `startPtt()`：`AudioRecord` 16 kHz mono PCM16，按住期間持續錄，最長 15 s，>0.3 s 才送 ASR |
| 斷句 | **沒有 VAD**，全靠人手鬆開；`finishSpeaking()` 卻把状态写成「聆听中… 请说话」，名不副實 |
| ASR | `POST {asrUrl}/v1/audio/transcriptions`（multipart、`model=whisper-1`、`language=zh`），默認 `http://192.168.22.88:8000`，實際配置指向 `192.168.22.132:8000`（WSL faster-whisper small/cuda） |
| TTS | `POST {ttsUrl}/v1/audio/speech`（kokoro/piper），播放時 `muted=true` |
| 喚醒廣播 | README 寫「監聽 `WAKE_UP_SPEECH`」，**代碼裡沒有**；只有 `SKILL / PROBE / UI / PAT / DEBUG_TEXT / DEBUG_CONFIG` 五個廣播 |
| 廠商喚醒 | `cn.efrobot.speech` 裡是訊飛 AIUI 的本地喚醒（`XiXi_Common_CN.v6.voclib`），進程在跑，但識別/業務走廠商雲端（已停）；它不向外廣播喚醒事件（唯一一次 `WAKE_UP_SPEECH` 是退出 App 時發的） |
| 麥克風佔用 | 與廠商語音 App 並存時 PTT 實測正常（日誌有 `PTT bytes` + 成功 ASR） |

結論：**沒有任何常開監聽**，所以喚醒只能自己加。

---

## 2. 新實現

```
┌─────────────── 采集线程（唯一改状态机的线程） ───────────────┐
│ AudioRecord 16k/mono ──20ms 帧──► 能量 VAD                     │
│   IDLE ─开口─► WAKE_SEG ─静音600ms/最长3s─► 送 ASR（后台线程） │
│                                   └─► 立刻转 CMD_SEG 收命令     │
│   CMD_SEG ─静音1s/最长8s/5s没开口─► pendingCmd                 │
│   WAIT   ◄── ASR 判决经队列回到本线程 applyVerdict ──► 派发     │
└───────────────────────────────────────────────────────────────┘
        │ HIT tail 非空                        │ HIT tail 空 + 命令
        ▼                                       ▼
   onWake(tail) → 直接当命令               onCommand(pcm) → submit()
```

- **只復用現有 ASR**：`Transcriber` 接口包住 `MainActivity.asr()`，不新增服務、不換模型。
- **隊列解耦**：ASR 結果 `Verdict(gen, text, tail)` 放 `LinkedBlockingQueue`，由采集线程 `applyVerdict()` 應用；
  上一輪的判決用 `gen` 作廢，避免把正在錄的命令句子打斷。
- **讓麥克風**：`Busy.busyNow()` = `pttOn || thinking || muted || !visible`，任一成立就關 AudioRecord；
  PTT 開始前 `pauseNow()` 同步釋放（2.5 s 後自動恢復），TTS 結束 `resume()` 再等 600 ms。
- **防吃字**：保留 200 ms 預卷；喚醒詞被切兩半時（<900 ms 且 miss）把音頻 carry 到下一段拼接重試。

## 3. 參數

| 參數 | 值 | 說明 |
|---|---|---|
| 採樣 | 16 kHz / mono / PCM16 | 與 PTT、ASR 一致 |
| 幀長 | 20 ms（320 樣本） | |
| 噪聲底 | 自適應 EMA | 語音門限 `max(noise*2.2, 380)` |
| 開口判定 | 連續 3 幀 | |
| 喚醒句尾靜音 | 600 ms | 太短會把「小胖/小胖」切成兩段 |
| 喚醒句上限 | 3 s | |
| 命令句尾靜音 | 1000 ms | |
| 命令句上限 | 8 s；5 s 沒開口放棄 | |
| 判決超時 | 6 s | ASR 失敗/超時回到 IDLE |
| 喚醒詞 | 默認 `小胖小胖`（可改） | 歸一化去標點空白；允許前綴 ≤4 字；重複的喚醒詞會被剝掉 |

## 4. 交互

| 場景 | 行為 |
|---|---|
| 「小胖小胖」 | 台詞框出「我在」，然後收下一句命令 |
| 「小胖小胖，往前走兩步」 | 一句話直接執行（tail = 「往前走兩步」） |
| 喚醒後 5 s 沒說話 | 自動回到待機 |
| 播放 TTS / 思考中 / PTT 中 | 不聽（避免自激） |
| 設置裡關掉 | `WAKE off`，麥克風完全不開 |

廣播（調試/腳本）：

```sh
D=192.168.22.166:5555
am broadcast -f 0x20 -a com.dsh.ai.WAKE --es on false      # 關
am broadcast -f 0x20 -a com.dsh.ai.WAKE --es say '你好'     # 模擬「小胖小胖+你好」
am broadcast -f 0x20 -a com.dsh.ai.WAKE --es file /sdcard/wake16.wav   # 餵 wav 測識別
am broadcast -f 0x20 -a com.dsh.ai.WAKE --es play /sdcard/wake16.wav   # 喇叭回授測試
```

## 5. 實測記錄（192.168.22.166）

```
WAKE on phrase='小胖小胖' asr=http://192.168.22.132:8000/v1/audio/transcriptions
WAKE mic open
WAKE onset rms=617 noise=236
WAKE seg 1280ms gen=1
WAKE hear 1280ms '小胖小胖' gen=1 HIT tail=''
WAKE trigger tail=''
```

- 文件直灌（`--es file`）：`小胖小胖` → HIT；`小胖小胖，你好` → HIT tail='你好' → 完整一輪對話。
- 喇叭回授（`--es play`）：能觸發，但揚聲器→麥克風的回授會讓 VAD 把句子切碎、Whisper 也會幻聽，
  這是測試手段的限制，不是真人說話的典型情況（PTT 實測人聲 ASR 一直正常）。
- 延遲：喚醒詞 1.2 s + 句尾靜音 0.6 s + ASR 0.4 s ≈ **2 s** 出「我在」。

## 6. 已知問題 / 待辦

1. **延遲 ~2 s**：句尾靜音是大頭。可降到 350–450 ms（配合 carry），或換本地關鍵詞引擎（Porcupine/自訓小模型）做到 <300 ms。
2. **每說一句話都發一次 ASR**：房間裡有人說話也會上傳到內網 ASR；在意隱私可以把音頻只在「疑似喚醒詞」時發（例如先做便宜的拼音/能量模板）。
3. **幻聽**：Whisper 對短促噪音會輸出「Fabo」「孙笑川」這類詞；目前靠「必須包含喚醒詞」擋掉，但喚醒後命令段仍可能送出垃圾，`submit()` 只在 ASR 空時提示「沒聽清」。
4. **自激風險**：靠 `muted` 遮罩 TTS，若以後接外部喇叭/音量很大，建議加 AEC 或至少把 600 ms 餘音拉長。
5. **廠商語音 App**：`cn.efrobot.speech` 的 AIUI 本地喚醒仍在跑，理論上它聽到「小胖」也會醒並搶前台；本 App 是 HOME + KioskService 2 s 拉回，暫未見衝突，但值得觀察。
6. **未接硬體鍵**：頭鍵 2 仍是 PTT；如果要做「按鍵打斷喚醒/停止」，加在 `onHeadKey` 即可。
