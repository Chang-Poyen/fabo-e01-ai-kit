# botnav — DeepSeek 規劃 × Fabo E01 直接動作控制

用自然語言下目標 → DeepSeek 回 JSON 動作計畫 → 校驗 → 直接寫 `/dev/ttyS1` 驅動輪子。
不依賴原廠導航/手機 App，也不需要改機器人上的任何東西（有 adb 就夠）。

```
你 → botnav ──(OpenAI 相容 /chat/completions)──> DeepSeek
        │  ← {"say": "...", "steps":[...]}
        └──(adb shell busybox printf)──> /dev/ttyS1 ── MCU ──> 輪子 / 頭 / 翅 / 燈帶
```

## 1. 前置

| 需求 | 說明 |
|---|---|
| Python 3.9+ | 只用標準庫，無第三方依賴 |
| `adb` | 能 `adb connect <robot-ip>:5555` 且 `adb shell` 可用 |
| DeepSeek key | 環境變數 `DEEPSEEK_API_KEY`，或工作區 `.apikey`（預設會找） |
| 機器人狀態 | 蓋子（面罩）關、托盤歸位、不在充電樁上、不在建圖/導航中 |

## 2. 三種模式

```bash
cd robot/botnav

# ① 只規劃（不碰機器人、不送幀）
python3 -m botnav "先向前一小段，再左轉45度" --plan-only --no-check

# ② 預設：dry-run，照樣算幀與計時，但不寫串口
python3 -m botnav "往展廳方向走 3 步" --no-check

# ③ 真的動（會二次確認；--yes 可跳過）
python3 -m botnav "向前 1 秒，再左轉 90 度" --live
```

其他指令：

```bash
python3 -m botnav --state                    # 讀蓋子狀態 / 電量 / 是否充電
python3 -m botnav --repl --live              # 連續對話，一步一步走
python3 -m botnav "..." --frames             # 印出每一步的十六進位幀
python3 -m botnav "..." --script-out p.sh    # 產出設備端腳本（時間精度更好）
python3 -m botnav "..." --max-speed 100      # 更保守的速度上限
```

`--script-out` 產生的腳本用法：

```bash
adb push p.sh /data/local/tmp/plan.sh
adb shell sh /data/local/tmp/plan.sh
```

## 3. JSON 契約（模型必須遵守）

```json
{
  "say": "先慢速前進，再原地左轉約 45 度，最後停輪",
  "steps": [
    {"action": "forward",     "speed": 110, "duration_ms": 1000},
    {"action": "turn_left",   "speed": 90,  "angle_deg": 45},
    {"action": "head",        "angle": 120, "speed": 60},
    {"action": "led",         "brightness": 70},
    {"action": "stop"}
  ]
}
```

| action | 參數 | 固件映射 (target/dir) |
|---|---|---|
| `forward` / `back` / `left` / `right` | `speed` 0..170, `duration_ms` | 3077 / 257、260、258、259 |
| `turn_left` / `turn_right` | `speed` 0..120, `angle_deg` 1..90 | 3077 / 263、264 |
| `arc` | `left_speed`、`right_speed`、`duration_ms` | 3077 / 262（左/右輪正轉） |
| `head` | `angle` 0..240（120=中）, `speed` 0..100 | 3077 / 268 |
| `wings` | `angle` 0..110 | 3077 / 270 |
| `led` | `brightness` 0..255 | 3073 / 1538 |
| `stop` / `estop` | — | 3077 / 261、272 |

固件真實上限是輪速 400、轉向角度 360；這裡刻意收窄（170 / 90°），要放寬得改 `safety.HARD`。

## 4. 安全設計

- **預設不驅動**：沒加 `--live` 一律 dry-run。
- **白名單 + 上限**：`safety.validate()` 只接受上表動作；速度、角度、單步時長、步數、總時長全部夾緊（`safety.HARD` 是不可調高的硬頂）。
- **續行心跳**：運動中每 250 ms 重發同一動作（`new_task=0`），避免 MCU 逾時停車；最後一定補 `stop`。
- **三段保險**：`try/finally` 必停、Ctrl-C → `abort` + `stop`、心跳送失敗立刻停止。
- **前置檢查**：`--state` / 自動探測會提示「蓋子開著（core 會 stopWheel）」「正在充電」「電量低」。
- **不插隊**：不要在機器人建圖、導航、SOS、跳舞中執行；原廠 `robot-core` 仍在跑，會在某些事件（開蓋、開托盤、SOS）主動停輪。

## 5. 已知限制

1. **開環**：沒有里程/姿態回饋，`duration_ms` 與實際位移的關係要靠實測標定（建議先 `--max-speed 80` 量 1 秒走多遠）。
2. 定角度轉向（263/264）由 MCU 閉環，比較準；直行只靠時間，會受地面與電量影響。
3. 沒有障礙物自動停：本控制器不會幫你設避障參數（那要另外發 `3077/1537`）。需要時可加：
   `proto.safe_control(28, 0, 513)` 先送，再發運動指令。
4. 與原廠 App 同時操作會互相打架（同一條串口），一次只留一個控制者。

## 6. 後續可加（按需要）

- **閉環**：用 `logcat` 抓 `RobotControlService` 的 1291/1282 日誌做速度/里程回饋，或寫一個小 APK 走官方 AIDL（`RobotManager.getWheelInstance()`），拿到 `OnWheelStateChangeListener`。
- **地圖點導航**：把「建圖 + 地點」流程做成工具（3080 建圖、3081 取位姿、3079 導航），讓 LLM 選「地點名」而不是拼時間。
- **語音/TTS**：3073 蜂鳴器、`cn.efrobot.speech` 的 TTS 廣播（`com.efrobot.speech.voice.ACTION_TTS`）。
- **視覺回饋**：`robot-services` 已有雙目避障 JNI，可外掛成「看到人就停」。
