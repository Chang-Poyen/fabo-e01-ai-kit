# 小胖 Agent 框架（遠端 WSL + 機器人身體）

**身體在機器人、大腦在 5050 那台 WSL。** 機器人的 App 只保留一個「後端」按鈕：
連上就走 Agent（記憶/檔案/技能/聯網），連不上或沒配置就退回原本的本地對話。

```
┌─────────────── 機器人 (192.168.22.x) ─────────────────┐
│ com.dsh.ai  App                                        │
│   ├ 語音/文字對話（原有 UI 保留）                        │
│   ├ [後端] 按鈕 → 連接/斷開 Agent                       │
│   ├ UDP 8004 廣播發現後端位址（IP 每天漂）               │
│   └ 技能執行器：串口 /dev/ttyS1 + SKILL 廣播            │
└───────────────┬───────────────────────────────────────┘
                │ POST /agent/chat（位址由發現得到，不寫死）
                ▼
┌───────── WSL (CIALLO0721, RTX 5050) ─────────┐
│ ~/agent/agent_server.py :8002                │
│   ├ DeepSeek 工具循環（11 個 tool）           │
│   ├ 記憶：messages（對話）/ profile（檔案）    │
│   ├ 動作日誌：events                          │
│   ├ 動作 → 隨響應回給 App，由 App 本地落地     │
│   ├ 聯網 → 本機 :8001 search                  │
│   ├ UDP 8004 應答發現                         │
│   └ GET /agent/profile、GET /health           │
└──────────────────────────────────────────────┘
```

> 動作**不經過任何 Mac / adb 橋**：agent 只把動作 JSON 塞進 `actions[]`，App 收到就用
> 串口（`/dev/ttyS1`）或本地 `SKILL` 廣播執行。所以 WSL 掛了不影響動作，Mac 完全不參與。

## 工具（function calling）

| tool | 作用 |
|---|---|
| `robot_walk` | 前/後/左/右/停。**说了距离就填 `distance_m`（米）、说了角度就填 `angle_deg`（度）**，下位机按毫米/度闭环停车；只有「随便走一下」才用 `ms` 计时（speed 20–200） |
| `robot_head` | 轉頭 / 點頭 / 搖頭 |
| `robot_wing` | 舉起 / 放下 / 揮手 |
| `robot_led` | 燈帶 0–100 |
| `robot_dock` | 回充電樁（紅外引導） |
| `robot_undock` | 離開充電樁（停充電解鎖 + 退出樁面） |
| `robot_shutdown` | 晚安：回充電樁 → 充上電 → 關機（說「晚安/關機/睡了」觸發） |
| `robot_face` | 切表情（neutral/happy/sad/angry/…） |
| `get_time` | 當前時間/日期/星期。優先信 App 上報的設備時間，**時鐘沒對時（差 >1 天）就退回後端時間** |
| `get_battery` | 電量 / 是否充電 / 電池溫度（App 上報） |
| `get_location` | 位置：設備經緯度 → 設備城市 → 公網 IP → 默認城市 |
| `get_weather` | 天氣（現在 + 今天 + 明天）。**固定數據源，不走搜索**；沒給城市就自動定位 |
| `web_search` | 聯網搜索（新聞/價格/賽事；天氣和設備狀態不許用它） |
| `remember` / `recall` | 記住用戶信息 / 查檔案與最近動作 |

模型被要求**先調工具再回話**（不是只在文字裡說「我做了」），所以動作一定真的下發。
`robot_probe`（讀 105 項狀態）已隨 adb 橋一起刪掉 —— 狀態採集在 App 本地
（`am broadcast -a com.dsh.ai.PROBE`），後端沒有回讀通道。

## 設備狀態上報（App → 後端）

App 每次 `POST /agent/chat` 都多帶一個 `device` 欄位，agent 存最近一份給上面四個工具用：

```json
{"time": "1970-01-02 10:54:35", "epoch": 96875, "tz": "Asia/Shanghai", "uptime_s": 9281,
 "battery": 100, "battery_src": "mcu", "battery_mv": 28203, "battery_state": 3,
 "battery_raw": 153, "battery_temp": 30, "charging": true, "city": "上海"}
```

- 時間：`SimpleDateFormat` + 時區；**這台機器人沒對時（開機是 1970）**，agent 會比對 epoch，
  差超過一天就改用後端時間並在結果裡註明，用戶問「幾點」不會被 1970 帶偏。
- 電量：**取 MCU 的值**（`getBatteryLevel/Voltage/State`）。Android 的
  `/sys/class/power_supply/battery/` 是空殼（`present=0`、`voltage_now=0`、`capacity` 恆 100），
  只做兜底，`battery_src` 會標 `sysfs-stub`。
  `get_battery` 會一併返回電壓和充電狀態；若出現「100% + 正常充電 + 電壓 < 28.8V」，
  會附一句 `note` 提醒百分比偏樂觀、以電壓為準（8 串磷酸鐵鋰充滿約 29.2V）。
- 位置：`LocationManager` 只有 `passive`/`fused`，拿不到 fix，所以基本走「城市 → 公網 IP」。
  城市在 App 設置裡填（也可以 `adb broadcast ... --es city 上海`）。

## 天氣數據源

`weather.py`，按順序降級：

| 順序 | 源 | 條件 | 說明 |
|---|---|---|---|
| 1 | 和風天氣 QWeather | `config.json` 裡有 `weather_key` | 國內最穩、全中文、帶 3/7 天預報 |
| 2 | Open-Meteo | 默認，免 key | WMO code 自己翻中文，按經緯度查 |
| 3 | wttr.in | 兜底 | `?format=j1` |

定位順序：**設備經緯度 → 設備城市（地理編碼）→ 公網 IP（ip-api，緩存 30 分鐘）→ 默認城市**。
中國天氣網（weather.com.cn）的公開 JSON 從這個網絡全是 403/404，所以沒有拿它做主源；
要官網數據就申請和風 key 填進 `weather_key`，代碼會自動切換。

```sh
cd backend/agent && python3 weather.py            # 自動定位，打印一句話
python3 weather.py 上海 --json                     # 指定城市，看結構
```

## 界面由後端下發

每輪 `/agent/chat` 回應都帶一個 `ui` 欄位，App 只負責渲染：

```json
{
  "reply": "心情超棒，见到你更开心啦～",
  "actions": [{"skill": "robot_face", "args": {"mood": "happy"}, "ok": true}],
  "ui": {
    "face": "happy",          // 表情：neutral|happy|sad|angry|surprised|thinking|love|sleepy
    "status": "说话中…",       // 頂部狀態文字
    "bubble": "心情超棒…",     // 氣泡文案（可獨立於 reply，用於 TTS 之外的顯示）
    "sources": ["example.com"],// 聯網搜索來源（可選，小字顯示）
    "accent": "#101018"        // 可選：整屏背景色
  }
}
```

- 模型每輪先用 `robot_face` 工具選表情（打招呼→happy、道歉/壞消息→sad、被冒犯→angry、
  驚訝→surprised、思考→thinking、被誇→love、安靜/累→sleepy），所以表情是**根據對話內容動態變的**。
- 也可以不經過對話、直接推界面（調試/外部系統用）：

```sh
adb shell "am broadcast -f 0x20 -a com.dsh.ai.UI --es json '{\"face\":\"happy\",\"status\":\"嗨\"}'"
```

實測：

```
AGENT ui {"bubble":"心情超棒，见到你更开心啦～","status":"说话中…","face":"happy","sources":[]}
UI face=happy
```

## 走多远才准（前进一米 = 真的约 1 m）

`robot_walk` 的 JSON 会同时带三样东西：

```json
{"move": {"dir": "forward", "speed": 200, "dist": 1000, "ms": 5000}}
```

| 字段 | 走哪条路 | 说明 |
|---|---|---|
| `dist` | **MCU 定距指令 265/266** | 单位 mm，下位机自己按里程闭环走到位、自己停。**最准**，但需要 App 打过 `distance-angle` 补丁 |
| `turn` | **MCU 定角指令 263/264** | 单位度，原地转身 |
| `ms` | App 计时 → 257/260 | 老 App 只认这个；按 `mm ÷ (speed × mm_s_per_speed)` 算出来兜底 |

换算逻辑在 `agent_server.py`：

```python
MM_S_PER_SPEED = 1.0     # 每 1 档速度 = 多少 mm/s（默认 1:1，见下）
TRACK_MM = 447.0         # 轮距，算转身角速度用
WALK_MS_CAP = 12000      # App auto-stop 上限：1.3.13 补丁包已放宽到 12000（老版 1.3.11 是 5000）
```

- 距离超过 `WALK_MS_CAP × speed` 能覆盖的里程时，会自动把 `speed` 提到 200（App 的速度上限），
  让计时兜底也尽量走够；再长就靠 `dist`（MCU 侧无时间限制）。
- 单条最大 10 m（后端 `WALK_MM_MAX` 与 App `parse()` 的上限一致）。
- 「走十米」这类模型拆成两次的调用会去重，不会连发两帧互相覆盖。

### 1) 装上 App 补丁（让 dist 真正生效）

```sh
cd ../../app-ai-chat
patch -p1 < docs/patches/distance-angle-1.3.12.patch
sh build.sh
adb -s 192.168.22.166:5555 install -r deepseekai.apk
# 或者直接用现成的：adb install -r deepseekai-1.3.13-distangle.apk
# 回滚包：deepseekai-1.3.11-manualdock.apk
```

这个包（1.3.13-distangle）一共修了三件事，缺一不可：

1. **`ms` 计时被上一个动作掐断**：模型一次发好几个 `robot_walk` 时，每个都排了一个 `stop`，
   最早的（1 秒）会把长动作掐掉 —— 现在新动作进来先 `cancelPendingStop()`，以最后一个为准。
2. **心跳**：下位机收不到刷新约 2 秒就自己停。现在计时走动、定距、定角都按原厂做法每 500 ms 补发同一帧
   （`newTask=0`），并且心跳自带「到期自停」保险。
3. **定距/定角帧长度**：265/266/263/264 的 payload 必须是 12 字节，之前多发了 4 字节，MCU 直接忽略。

4. **头像位图回收竞态把主线程崩了**（`Canvas: trying to use a recycled bitmap` @ `AvatarView.onDraw`）：
   解码线程里直接 `recycle()` 旧图，而 `onDraw` 可能正拿着同一张图画 → 每轮换表情都可能踩中。
   现在回收动作丢回主线程串行执行，`onDraw` 也加了 `isRecycled()` 兜底；顺带加崩溃自愈
   （崩溃 2.5 秒后 AlarmManager 把界面拉回来，启动 20 秒内不重启，防重启风暴）。
5. **本地模式兜底没有前后左右**：`RobotMove.guess()` 只认翅膀/头/灯/回桩，模型漏吐 JSON 时说「后退」什么都不做。
   现在补了前进/后退/左转/右转 + 距离/角度的中文数字解析（「走三米」「后退三十厘米」「左转90度」）。

实测（里程来自 MCU 的 0x0502）：1000 mm → 1011 mm（+1.1%）、后退 300 mm → -302.7 mm（-0.9%）、90° → 89.0°。

### 2) 标定（可选，但建议跑一次）

```sh
python3 calibrate_walk.py --dist 300 --speed 150
#   → 发 dist=300，直接从串口读 0x0502 里程帧，打印「指令 300mm / 实走 xxx mm / 误差 x%」

python3 calibrate_walk.py --speed 150 --ms 3000 --measured-cm 45
#   → 用米尺量实走距离，算 mm_s_per_speed，写 agent/calib.json
```

`calib.json` 存在时后端启动自动读，`/health` 之外不用重启（每次 `walk_json()` 用模块级常量，
改完方便起见还是重跑一下 agent 最稳）。没有 `calib.json` 时按 1 档 = 1 mm/s 估算，
依据是实测记录「3 s @ speed 150 走了 40–60 cm」（`docs/robot-app-dock-logic.md:245`）。

### 3) 验证

```sh
curl -X POST http://127.0.0.1:8002/agent/chat -H 'Content-Type: application/json' \
  -d '{"session":"robot1","text":"往前走一米"}'
# → actions[].json = {"move":{"dir":"forward","speed":200,"dist":1000,"ms":5000}}
```

## 啟動 / 部署

```sh
cd backend/agent
cp config.example.json config.json     # 填 deepseek_key
./deploy_agent.sh                      # scp 到 WSL 並重啟（健康檢查）
```

WSL 端（已部署）：`~/agent/agent_server.py`，`nohup python3 agent_server.py`，日誌 `~/agent/agent.log`。
**不需要再起任何 Mac 側服務** —— 動作由 App 本地執行，聯網搜索也在 WSL 本機。

機器人端：不用填地址 —— App 啟動/連不上時會 UDP 8004 廣播自己找（見
[`../README.md`](../README.md#地址不固定udp-8004-自动发现)）。要手動指定才用：
`http://192.168.22.x:8002/agent/chat`（或 adb 廣播，見下）。

## 接口

```sh
# 對話：動作打在 actions[].json 裡，由 App 自己執行（後端不碰機器人）
curl -X POST http://127.0.0.1:8002/agent/chat -H 'Content-Type: application/json' \
  -d '{"session":"robot1","text":"向前走半米"}'
# → {"reply":"好嘞，前进半米，到了～",
#    "actions":[{"skill":"robot_face","args":{"mood":"happy"},"ok":true},
#               {"skill":"robot_walk","args":{"dir":"forward","distance_m":0.5},"ok":true,
#                "json":{"move":{"dir":"forward","speed":150,"dist":500,"ms":3333}}}]}

# 檔案 / 記憶
curl 'http://127.0.0.1:8002/agent/profile?session=robot1'
curl -X POST http://127.0.0.1:8002/agent/remember -d '{"session":"robot1","key":"名字","value":"小明"}'
curl http://127.0.0.1:8002/health
```

## 機器人端配置（免點屏幕）

通常不用配：App 啟動時自己發現（見 [`../README.md`](../README.md#地址不固定udp-8004-自动发现)）。
要強制指定才用廣播：

```sh
adb -s 192.168.22.203:5555 shell "am broadcast -f 0x20 -a com.dsh.ai.DEBUG_CONFIG \
  --es agent http://192.168.22.x:8002/agent/chat"
```

之後屏幕上就會出現「已连接后端 ✓」，App 的「后端」按鈕變綠；再點一次斷開、回到本地模式。

## 實測

```
App : AGENT action robot_walk ok=true
App : AGENT reply 好嘞，我往前挪了一小步～
App : SKILL wheel forward speed=40 ms=800 → MOVE exec ... ok=true
Agent: POST /agent/chat 200（3.7s，含工具循環）
Bridge: POST /skill 200
```

記憶：

```
"我叫小明，记住我的名字" → remember(名字=小明)
"我叫什么名字？"        → recall → "你叫小明呀，我记住啦！"
```

## 注意

- **機器人在內網直連 WSL**（`:8002` agent / `:8000` 語音 / `:8010` 形象 / `:8001` 搜索），
  **Mac 不參與任何一環**：既沒有 8002/8010 隧道，也沒有 adb 技能橋（`skill_bridge.py` 已刪）。
  WSL 重啟後跑 `./deploy_agent.sh`，形象包 / 背景包見 `../avatar/README.md`。
- WSL 的 IP 每天漂，App 靠 UDP 8004 自動發現；**不要在 App 或文檔裡寫死地址**。
- Agent 回覆帶 `actions[]`，每條都有 `json`，App 收到就用本地串口/SKILL 執行；
  agent 只負責決策和記帳，不碰機器人。
- WSL 上沒有 fastapi/uvicorn 的默認環境，所以 agent 用**純標準庫**寫，零依賴。
