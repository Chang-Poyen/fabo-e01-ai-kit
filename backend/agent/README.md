# 小胖 Agent 框架（遠端 WSL + 機器人身體）

**身體在機器人、大腦在 5050 那台 WSL。** 機器人的 App 只保留一個「後端」按鈕：
連上就走 Agent（記憶/檔案/技能/聯網），連不上或沒配置就退回原本的本地對話。

```
┌─────────────── 機器人 (192.168.22.197) ───────────────┐
│ com.dsh.ai  App                                        │
│   ├ 語音/文字對話（原有 UI 保留）                        │
│   ├ [後端] 按鈕 → 連接/斷開 Agent                       │
│   └ 技能執行器：串口 /dev/ttyS1 + SKILL 廣播            │
└───────────────┬───────────────────────────────────────┘
                │ POST /agent/chat   (http://192.168.22.132:8002)
                ▼
┌───────── Mac (adb 技能通道) ─────────┐
│ ssh -L 0.0.0.0:8002 → WSL:8002      │   ← start_bridge.sh 起
│ skill_bridge.py :8003 → adb → 機器人 │
└─────────┬───────────────────────────┘
          ▼
┌───────── WSL (CIALLO0721, RTX 5050) ─────────┐
│ ~/agent/agent_server.py :8002                │
│   ├ DeepSeek 工具循環（9 個 tool）            │
│   ├ 記憶：messages（對話）/ profile（檔案）    │
│   ├ 動作日誌：events                          │
│   ├ 技能 → Mac:8003 → adb → 機器人           │
│   ├ 聯網 → Mac:8001 search                    │
│   └ GET /agent/profile、GET /health           │
└──────────────────────────────────────────────┘
```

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
| `robot_probe` | 讀 105 項狀態 |
| `web_search` | 聯網搜索（走 Mac:8001） |
| `remember` / `recall` | 記住用戶信息 / 查檔案與最近動作 |

模型被要求**先調工具再回話**（不是只在文字裡說「我做了」），所以動作一定真的下發。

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
./start_bridge.sh                      # Mac：adb 技能通道 :8003（隧道已去掉）
```

WSL 端（已部署）：`~/agent/agent_server.py`，`nohup python3 agent_server.py`，日誌 `~/agent/agent.log`。

機器人端：長按標題 → 設置 → 填 `Agent 后端地址`：
`http://192.168.22.132:8002/agent/chat`（或直接用 adb 廣播配置，見下）。

## 接口

```sh
# 對話（動作會由後端執行）
curl -X POST http://127.0.0.1:8002/agent/chat -H 'Content-Type: application/json' \
  -d '{"session":"robot1","text":"向前走一小步"}'
# → {"reply":"好嘞，我往前挪了一小步～","actions":[{"skill":"robot_walk","ok":true}],"elapsed_ms":3707}

# 檔案 / 記憶
curl 'http://127.0.0.1:8002/agent/profile?session=robot1'
curl -X POST http://127.0.0.1:8002/agent/remember -d '{"session":"robot1","key":"名字","value":"小明"}'
curl http://127.0.0.1:8002/health
```

## 機器人端配置（免點屏幕）

```sh
adb -s 192.168.22.197:5555 shell "am broadcast -f 0x20 -a com.dsh.ai.DEBUG_CONFIG \
  --es agent http://192.168.22.132:8002/agent/chat"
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

- **2026-12-02 起機器人在內網直連 WSL**（`http://192.168.22.132:8002/agent/chat`，形象包 :8010），
  Mac 上的 8002 / 8010 隧道已去掉，`./start_bridge.sh` 只剩 adb 技能通道（:8003）；
  WSL 重啟後跑 `./deploy_agent.sh`，形象包 / 背景包見 `../avatar/README.md`。
- 機器人靠 `192.168.22.88` 找 Mac；Mac 的 IP 變了就改 App 設置裡的后端地址。
- Agent 回覆是純文字（技能已由後端執行），App 不會重複執行動作；本地模式仍保留原來的「回覆附 JSON」機制，兩套並存。
- WSL 上沒有 fastapi/uvicorn 的默認環境，所以 agent 用**純標準庫**寫，零依賴。
