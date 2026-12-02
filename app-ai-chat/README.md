# AI 对话系统（独立版 + 联网搜索）

自绘全屏 UI + DeepSeek 对话 + 语音 + **联网搜索**，**不依赖厂商 robot SDK**
（不加载 `com.efrobot.library`）。

> 已在 Fabo-E01（Android 4.4.2 / API 19，`192.168.22.197:5555`）上装机验证：
> 中文提问 → 改寫關鍵詞 → 搜索 → 帶資料回答 → 語音播報，全流程可用。

## 它是什么

- 自己的界面：**视觉小说式**（立绘居中 + 底部台词框），替换原厂“大脸”。
- 对话：DeepSeek `deepseek-chat`，保留上下文；TLS 1.2 + 内置 DigiCert Global Root G2。
- 语音：
  - 识别：广播 `SPEECH_START` → 收 `PUSH_RECOGNITION_RESULTS`
  - 合成：广播 `ACTION_TTS`（`data={"content":"..."}`）
  - 唤醒：监听 `WAKE_UP_SPEECH`（拍头时由系统发出）
  - **只用系统广播，不用厂商 SDK**
- 说话：按住头（头键 2）或点台词框开始录，松开 / 再点一下停；拍头（头键 1）只会触发摸头动画。
- 输入兜底：右上角 ☰ 里随时可以打字，不依赖语音。

## 视觉小说界面（2026-12-02 改版）

![用户说话](screenshots/vn-user.png)
![小胖回话](screenshots/vn-reply.png)

布局就三块，**没有聊天记录列表**：

| 位置 | 内容 |
|---|---|
| 底层 | 主机下发的背景（可爱科技风·蓝色，`ui.bg`），等比铺满 |
| 中间 | 鲸鱼娘立绘（云端形象包，按**画面内容**而不是画布缩放，居中、底边被台词框压住） |
| 底部 | 台词框：左「说话人」+ 右「状态字」（聆听中 / 后端处理中 / 说话中 / 下载进度） |
| 台词 | **当前这一句**。用户说话时显示「我」+ 用户原话；回复开始时换成「小胖」+ 回复（逐字吐出） |
| 右上 ☰ | 下拉菜单：输入框+发送 / 语音 / 后端 / 联网 / 设置 / 退出 |

主屏上**没有标题栏**——顶部原本那行状态字会挡住立绘头顶，已经删掉，状态挪到台词框右上角。

几个实现要点：

- **台词框一屏只留一句**。`LineView` 只在真的写到字时才挂进台词框（`setText` 里 attach），
  所以“后端处理中”的占位不会把用户刚说的那句顶掉 —— 用户那行会一直留到回复开始吐字。
- **点一下台词框 = 说话**（开始/停止聆听），主屏就不需要常驻麦克风按钮了。
  菜单开着的时候点台词框＝先收菜单；**长按台词框 = 设置**。
- 系统提示（已连接后端 ✓、切联网模式、下载进度）走 `addNotice`，灰色小字，不占用“谁在说话”。
- 立绘是 `AvatarView`（纯 Canvas）：呼吸 + 随机眨眼 + 切表情 0.1s 淡入；
  没有形象包时退回自绘眼睛（居中）。
- **取景按内容边界算**：`pack.json` 里带 `bounds`（烘焙时算的全部帧并集），`AvatarView` 用它做基准，
  `zoom` 相对内容高度算，呼吸绕“脚底中点”缩放；没有 `bounds` 的旧包才现场扫 alpha。
  想调大小只改 `avatar.setZoom()`（1.05 = 现在这个构图）。
- **头顶永远不会被切**：放大到超过屏幕时，`onDraw` 会把画面往下推，宁可让下半身出画面
  （反正被台词框挡着），也不裁头。
- ⚠️ 之前“头和左右都在画面外”是**烘焙取景太紧**造成的（`zoom 0.30` 出图时就切了），
  现在烘焙取景 `0.17 / dx -55` 保证四边不切，见 `../backend/avatar/README.md`。
- 台词框是半透明的（`0xA00A1222`），背景和立绘会透出来；想更透改这一个值。
- 背景 `BackgroundView`：`RGB_565` 解码省一半内存，等比放大居中裁切。
- 两个包共用 `AvatarSync` 的下载 / sha256 / 解压 / `.ok` 缓存，`kind` 区分形象和背景。

![下拉菜单](screenshots/vn-menu.png)

## 头键：1 = 摸头，2 = 按下说话（2026-12-02）

原厂 SDK 的头键状态是有语义的（反编译 `com.efrobot.library.RobotState`）：

| 值 | 常量 | 原厂含义 |
|---|---|---|
| `0` | `HEADKEY_STATE_UP` | 抬起 |
| `1` | `HEADKEY_STATE_AWAKEN` | 唤醒（拍头） |
| `2` | `HEADKEY_STATE_STOP` | 急停 |
| `-10000` | `UNKNOWN` | 无效 |

之前代码把 `1` 和 `2` 都当"按下说话"，所以拍头（1）会直接开麦。现在分开：

- **`1` = 摸头**：只放一遍摸头动画（`onHeadPat`），**不开麦**，日志 `HEAD pat state=1`，
  台词框右上角显示「嘿嘿…」1.2 秒。
- **`2` = 开麦**：按住录、松开停，和以前一样；不放摸头动画。
- 也就是说：头被摸到（1）和头被按下说话（2）是两件事，互不干扰。
- 点台词框 / 菜单「语音」仍然可以开始 / 停止聆听。

摸头动画不是程序糊的位移，是**用模型自己的角度参数烘焙出来的 6 帧**（`bake/render.js pat`）：
`ParamAngleZ` 歪头 `[0,7,11,8,3,0]`、`ParamAngleY` 低头 `[0,3,6,4,2,0]`，配「开心兴奋」的眯眼笑，
10 fps 播 0.6 秒。帧随形象包下发（1.1.0 起多了 `pat/` 目录和 `pack.json` 的 `pat` 段）。

![摸头](screenshots/pat.png)

调试（不用真拍）：`adb shell "am broadcast -f 0x20 -a com.dsh.ai.PAT"`，日志里出 `HEAD pat state=-1`；
实测这条路径**不再产生任何 PTT / ASR 记录**（`PTT bytes` 0 次、`ASR HTTP` 0 次）。

顺手修的：头键轮询原来会在 `onPause`/`onResume` 之间起出**两条线程**（日志里每条状态都打两遍），
现在线程用 `headThread == self` 判身份，旧的会自己退出。

> 还没动的一处：`2` 在原厂是**急停**，现在仍然当"按下说话"。要不要把它改成真·急停
> （停录音 + 停动作 + 回待机）？改了以后"按头说话"这条就没了，得点台词框说话。

## 语音唤醒「小胖小胖」（1.3-wake 新增，2026-12-02）

不用拍头、不用点屏幕，直接说 **「小胖小胖」**（或一句说完「小胖小胖，往前走」）就能对话。

```
AudioRecord 16k/mono 常开 → 能量 VAD 切句 → whisper 转写（复用现有 ASR 地址）
   → 文本归一化后匹配唤醒词 → 命中：状态「我在」+ 收下一句命令 → 进原有对话流水线
```

- **不依赖厂商语音服务**，复用 App 已配置的 ASR（现在指向 `http://192.168.22.132:8000`）。
- 唤醒词只是「文本里包含」：`小胖小胖` / `小胖，小胖。` / `小胖小胖！` 都算；
  前缀最多 4 个字（「嘿小胖小胖」也认），后面跟的话直接当命令。
- **自己说话时不听**：TTS 播放（`muted`）、思考中、PTT 录音、App 不在前台 → 自动让出麦克风，播完 600 ms 后恢复。
- **和拍头说话不冲突**：拍头（键 2）开始 PTT 前会先关唤醒的 AudioRecord，PTT 结束后自动恢复。
- 设置里可以关掉，也可以改唤醒词（长按标题 → 设置 → 「语音唤醒」+ 输入框）。
- 参数（`WakeWord.java`）：句尾静音 600 ms、唤醒句最长 3 s、命令句尾静音 1000 ms、
  唤醒后 5 s 没开口就放弃；20 ms 帧、200 ms 预卷防吃字；噪声底自适应。
- 单线程状态机 + ASR 结果队列：只有采集线程改状态，ASR 判决通过队列回到采集线程应用。

调试广播：

```sh
D=192.168.22.166:5555
# 模拟「小胖小胖 + 你好」一句话（走完整对话）
adb -s $D shell "am broadcast -f 0x20 -a com.dsh.ai.WAKE --es say '你好'"
# 把一段 wav 当唤醒句喂进识别（不占麦克风）
adb -s $D shell "am broadcast -f 0x20 -a com.dsh.ai.WAKE --es file /sdcard/wake16.wav"
# 在机器人喇叭上放一段 wav（测「喇叭→麦克风」这条真实链路）
adb -s $D shell "am broadcast -f 0x20 -a com.dsh.ai.WAKE --es play /sdcard/wake16.wav"
# 开关唤醒
adb -s $D shell "am broadcast -f 0x20 -a com.dsh.ai.WAKE --es on false"
adb -s $D shell "grep 'WAKE' /sdcard/ai.log | tail -20"
```

实测日志（`/sdcard/ai.log`）：

```
WAKE on phrase='小胖小胖' asr=http://192.168.22.132:8000/v1/audio/transcriptions
WAKE mic open
WAKE onset rms=617 noise=236
WAKE seg 1280ms gen=1
WAKE hear 1280ms '小胖小胖' gen=1 HIT tail=''      ← 从开口到判定约 1.9 s
WAKE trigger tail=''
WAKE cmd seg 3140ms
WAKE cmd bytes=35200
ASR: 向前走两步
```

> 延迟 = 句尾静音 0.6 s + ASR 0.4 s（Whisper small / 5050），所以一句「小胖小胖」约 **1.5~2 s** 有反应。
> 想更快：把唤醒词的静音阈值降到 0.35 s，或者以后换本地关键词引擎（Porcupine 之类）。

## 联网搜索（1.1-websearch 新增）

底部多了一个按钮，三档循环：

| 按钮 | 行为 |
|---|---|
| `联网·自动`（默认） | 只在“需要实时信息”时才搜：今天/最新/天气/股价/汇率/新闻/几号…或一般问句 |
| `联网·开` | 每句都先搜（演示用，延迟 +2~4 秒） |
| `联网·关` | 完全不搜，只用模型自身知识 |

一轮对话的流程：

```
用户问题 ──▶ 判断要不要搜 ──▶ DeepSeek 改寫成搜索关键词（如「上海今天天气怎么样」→「上海 今天 天气」）
                                   │
                                   ▼
                        GET /v1/search?q=...&n=5&deep=1
                                   │  搜索服务返回标题/摘要/正文（前 3 篇抓正文）
                                   ▼
        把【联网搜索资料】作为本次 user 消息的附件 → DeepSeek 回答（≤60 字，适合念）
                                   │
                                   ▼
        气泡：答案 + 灰色「来源：tianqi.com · weather.com.cn」，TTS 只念答案
```

设计上的取舍：

- **先搜再答（RAG）**，不吃 Function Calling：模型不支持工具也不影响，鏈路可預測。
- 搜索服務**不可用時自動退回普通回答**，只寫日誌、不報錯；不會編造“剛剛查到”。
- 回答仍然截斷到 60 字並去掉編號/鏈接，保證語音好聽；來源只在屏幕上顯示。
- 搜索地址可配置，默認 `http://192.168.22.88:8001/v1/search`（長按頂部標題 → 設置裡改）。

搜索服務本身在 `../backend/search/`，啟動：`cd ../backend/search && ./start_search.sh`。

![联网搜索回答](screenshots/websearch-answer.png)

> 實機截圖：答案 + 灰色來源（`tianqi.com · weather.com.cn · sh.cma.gov.cn`），
> 來源不會被念出來。另一張：`screenshots/websearch-sources.png`。

## Agent：直接控制下位機走動（2026-12-01 新增）

模型不再只會說話，還會「動手」：當用戶要它前進/後退/左轉/右轉/停，模型在回覆最後附一行 JSON，
App 解析後透過廠商 SDK（`/system/app/robot-test-sdk.apk` → `RobotManager.getWheelInstance()`）
驅動下位機，並在 `ms` 後自動停。

```
用戶：「向前走一小步」
模型：「好的，向前走一小步。」
       {"move":{"dir":"forward","speed":60,"ms":600}}
  ↓ App 解析（json 從顯示/朗讀中剝離）
WheelManager.moveFront(60) ── 600ms 後 WheelManager.stop()
```

| 欄位 | 取值 | 說明 |
|---|---|---|
| `dir` | `forward` / `back` / `left` / `right` / `stop` | 對應 SDK `moveFront/moveBack/moveLeft/moveRight/stop` |
| `speed` | 20 ~ 150（App 夾到 20~200） | 實際由 SDK 映射到 0~400 的輪速檔位 |
| `ms` | 300 ~ 5000（默認 1000） | 到時自動 `stop()`，防止失控 |

實作重點：

- `RobotMove.java`：反射加載 SDK、解析 JSON、執行、`stop()`，並暴露 `wheelState()` 自檢。
- `MainActivity`：system prompt 加入 JSON 約定（只在用戶提到移動時輸出，最多一個）；
  回覆先剝離 JSON 再截斷 60 字 → 顯示/語音都不會念出 JSON；每輪開始先 `stop()` 兜底。
- 實機驗證（`/sdcard/ai.log`）：

```
MOVE cmd forward speed=40 ms=2000
reply 12 chars online=false > 好的，我慢慢向前走两秒。
WHEEL before L=0(dir 0) R=0(dir 0)
MOVE exec forward speed=40 ms=2000 ok=true
WHEEL during L=1(dir 2) R=1(dir 2)          ← dir 2 = forward，指令真的到底層
MOVE auto-stop; WHEEL after L=7(dir 2) R=7(dir 2)
```

> 語音同樣可用：拍頭說話「往前一點」→ ASR → 同一條 `turnBody` → 動作。
> 安全：速度/時長都有上下限、每輪先停、`stop` 指令可隨時喊停；SDK 返回異常只記日誌不動。

## Agent 動作（輪子 + 頭 + 翅膀）

模型在回覆最後附一行 JSON，App 解析後**直接寫串口 `/dev/ttyS1`**（botnav 幀協議，
繞過未激活的廠商服務；SDK 只做兜底）：

| 動作 | JSON | 串口幀 |
|---|---|---|
| 走動 | `{"move":{"dir":"forward|back|left|right|stop","speed":80,"ms":1000}}` | TARGET=3077, DIR=257/260/258/259/261 |

> **v1.2-fbfix（2026-12-02）**：修正前後顛倒。`forward` 就是協議 257（車頭前進）、`back` 是 260，
> 不再做任何對調；串口 / `rawWheels` / SDK 三條路徑方向一致。日誌新增
> `MOVE serial dir=257 speed=80`，可直接看到實際寫進 `/dev/ttyS1` 的方向碼。
> 離樁改為顯式 `DIR_BACK`（260，倒車出樁），與修復前實際行為相同。

| 頭 | `{"act":{"part":"head","dir":"left|right|center|nod|shake","angle":120,"ms":800}}` | DIR=268（body=`[speed, angle]`，120 居中）、269 停 |
| 翅膀 | `{"act":{"part":"wing","dir":"up|down|wave","ms":1200}}` | DIR=270（body=`[Lspeed,Langle,Rspeed,Rangle]`）、271 停 |

- 「挥手/动手/招手/打招呼」→ `wing wave`（上下兩輪擺動）
- 「点头/摇头」→ `head nod/shake`；「向右转头」→ `head right`
- 模型偶爾漏輸出 JSON → App 用關鍵詞兜底（`RobotMove.guess`），保證動作仍會發生
- 安全：speed 20~200、ms 300~5000、到時全停（輪/頭/翅）、每輪對話前先 `stop()`

實機日誌：

```
MOVE cmd wing wave speed=30 ms=1200
reply 14 chars > 你好呀！我来挥挥翅膀打招呼～
MOVE exec wing wave speed=30 ms=1200 ok=true
MOVE auto-stop; WHEEL after L=0(dir 0) R=0(dir 0)

MOVE cmd head nod speed=60 ms=800 angle=120
MOVE exec head nod speed=60 ms=800 angle=120 ok=true

MOVE fallback-guess head right speed=60 ms=800     ← 模型漏了 JSON，兜底接手
MOVE exec head right speed=60 ms=800 ok=true
```

> 為什麼走串口：刷機後廠商雲端已停，`com.efrobot.robot.core` 未激活，SDK 的
> `moveFront()` 會靜默丟棄（`ok=true` 但輪子不動）。`/dev/ttyS1` 是 `crwxrwxrwx`，
> App 無需 root 即可直接給 MCU 發幀，輪子/頭/翅膀都走這條路。

## 界面由後端下發

Agent 模式（後端連上）時，**表情 / 狀態 / 氣泡文案 / 來源 / 背景色**全部由後端 `ui` 欄位決定：

```json
{"ui":{"face":"happy","status":"说话中…","bubble":"…","sources":["a.com"],"accent":"#101018"}}
```

- 表情 8 種：`neutral / happy / sad / angry / surprised / thinking / love / sleepy`
  （眼珠顏色、嘴型、眉毛、眼皮都由 `face` 參數渲染）
- 也可直接推（不經過對話）：`am broadcast -f 0x20 -a com.dsh.ai.UI --es json '{"face":"sad"}'`
- 本地模式仍用原本固定的表情/氣泡邏輯

### 雲端形象包（鲸鱼娘立绘，2026-12-01 新增）

`ui` 里再多一个 `avatar`，App 就自己去下載立繪、校驗、緩存、上屏：

```json
{"ui":{"face":"happy",
  "avatar":{"id":"deepseek_chan","ver":"1.0.0",
    "url":"http://192.168.22.132:8010/avatars/deepseek_chan/1.0.0.zip",
    "sha256":"0259692b…","size":5786639},
  "bg":{"id":"blue_tech","ver":"1.0.0",
    "url":"http://192.168.22.132:8010/avatars/blue_tech/1.0.0.zip",
    "sha256":"6761ae41…","size":236517}}}
```

> 机器人现在在內網**直连 WSL**（`192.168.22.132`），不再经 Mac 中转；
> `Agent 后端地址` 填 `http://192.168.22.132:8002/agent/chat`。

- `AvatarSync.java`：下載到 `.part` → `sha256` 校驗 → 解壓到 `.tmp` → 改名 → 寫 `.ok`；
  失敗只記 `AVATAR fail`，界面退回眼睛模式（不黑屏）。
- `AvatarView.java`：純 Canvas 播放 `pack.json` + `faces/*.png`，呼吸 + 隨機眨眼 +
  切表情淡入；立繪鋪在聊天層底下、錨右下，眼睛模式自動 `GONE`。
- 快取目錄：`/sdcard/Android/data/com.dsh.ai/files/avatar/<id>/<ver>/`。
- 为什么不是真 Live2D：`moc3` 只能由 Live2D 官方 Core 渲染（专有许可，API 19 上还要
  塞 SDK + GL 管线），所以这一版由 WSL 把模型烘焙成表情立绘下发。
  模型来源、许可、烘焙和发布流程见 [`../../avatar/README.md`](../../avatar/README.md)。

## Agent 後端（大腦在 5050 那台 WSL）

App 保留原有對話 UI，底部多一個 **「后端」** 按鈕：

- 灰色「后端」= 本地模式（直連 DeepSeek + 聯網搜索 + 回覆附 JSON 執行動作）
- 綠色「后端✓」= 已連 Agent（記憶/檔案/技能由後端工具循環執行）

設置裡新增 **Agent 後端地址**，例如 `http://192.168.22.88:8002/agent/chat`；
留空就純本地。也可以用廣播免點屏配置：

```sh
adb shell "am broadcast -f 0x20 -a com.dsh.ai.DEBUG_CONFIG --es agent http://192.168.22.88:8002/agent/chat"
```

架構、工具清單、記憶接口見 [`../../agent/README.md`](../../agent/README.md)。

## 外骨骼盤點與技能通道

`/dev/ttyS1` 串口直驅 + `com.dsh.ai.SKILL` 廣播，讓任何腳本/Agent 都能直接調動作：

```sh
adb shell "am broadcast -f 0x20 -a com.dsh.ai.SKILL --es json '{"act":{"part":"wing","dir":"wave"}}'"
adb shell "am broadcast -f 0x20 -a com.dsh.ai.PROBE"     # 105 項狀態
```

完整盤點（可控執行器 / 105 項實測傳感器 / 串口協議 / 待開發接口）見
[`../../exoskeleton/INVENTORY.md`](../../exoskeleton/INVENTORY.md)，
命令列工具 [`../../exoskeleton/exo.sh`](../../exoskeleton/exo.sh)，
Agent 用的 function schema 在 [`../../exoskeleton/capabilities.json`](../../exoskeleton/capabilities.json)。

## 自启方案（重点）

三层保障，解决“自启难”：

1. **BOOT_COMPLETED**：`BootReceiver` 开机启动 `KioskService` 并拉起主界面。
2. **HOME 候选**：`MainActivity` 声明了 `category.HOME`，可被设为默认桌面；
   脚本会尝试 `pm disable com.efrobot.launcher`，让本 App 成为唯一桌面。
3. **KioskService 抢前台**：前台服务每 2 秒检查，发现 `MainActivity` 不在前台就
   `startActivity(REORDER_TO_FRONT)` 拉回来——原厂脸即使自启，也会在 2 秒内被盖掉。
   （系统 4.4 允许后台启动 Activity；返回键被吞掉，只能长按标题 →「退出应用」。）

> 換簽名重裝後，「選擇桌面」對話框會再彈一次：選「AI 對話系統」+「始終」。

## 編譯

手動工具鏈，不依賴 Gradle（`aapt` + `javac` + `d8` + `zipalign` + `apksigner`）：

```sh
./build.sh            # 產出 deepseekai.apk（v1 JAR 簽名，API 19）
./build.sh --clean    # 清乾淨再編
```

依賴：JDK 8+、Android SDK `build-tools`（默認取最新）、`platforms/android-36/android.jar`。
可用 `BUILD_TOOLS=... ANDROID_JAR=...` 覆蓋。簽名密鑰 `dsh.key`（首次自動生成，
`KSPASS=dsh123456`，可用 `KS=/path/to.key KSPASS=... ALIAS=...` 換）。舊包自動備份為
`deepseekai.orig.apk`。

## 安裝 / 升級

```sh
# 首次（或換了簽名密鑰）——會清掉 App 設置，需要重新配 Key
adb uninstall com.dsh.ai
adb install deepseekai.apk
adb shell am start -n com.dsh.ai/.MainActivity

# 之後升級（同簽名，保留設置）
adb install -r deepseekai.apk
```

也可以用 `./install.sh 192.168.22.197:5555 sk-你的key`（會順便寫 `/sdcard/deepseek_key.txt`）。

首次開機若彈出“选择桌面”，選「AI 對話系統」並勾選“始終”。
長按頂部標題 → 設置 API Key / ASR、TTS 地址 / 搜索服務地址 / 退出應用。

### adb 遠程配置（不用碰屏幕）

```sh
D=192.168.22.197:5555
# 配置（-f 0x20 必須：否則裝完第一次廣播會被當成 stopped package 丟掉）
adb -s $D shell "am broadcast -f 0x20 -a com.dsh.ai.DEBUG_CONFIG \
  --es key sk-xxx \
  --es search http://192.168.22.88:8001/v1/search \
  --es web auto"
# 直接發一句話（等同打字發送）
adb -s $D shell "am broadcast -f 0x20 -a com.dsh.ai.DEBUG_TEXT --es text '上海今天天气怎么样'"
# 看日誌（不需要 root）
adb -s $D shell cat /sdcard/ai.log
```

> `--es text` 後面如果有多個單詞/中文帶空格，記得整條命令包在一層引號裡
> （`adb shell "am broadcast ... --es text 'a b c'"`），否則遠端 shell 會拆開。

## 語音的边界

这台机器没有标准 `RecognitionService`/TTS 引擎（`tts_default_synth=null`），
唯一可用的语音引擎就是 `cn.efrobot.speech`。所以本 App **不依赖它的 SDK，但复用了
它的系统广播接口**；如果彻底不用厂商组件，需要接云端 ASR/TTS（讯飞/百度/OpenAI
等，需要额外 key），这部分接口可以再加。当前 ASR/TTS 走内网 `192.168.22.88:8000`
（`voice-server`）。

## 廠商崩潰 toast 已修掉（2026-12-01）

屏幕上那個 **「很抱歉,程序出现异常,即将退出」** 不是本 App 彈的，是廠商
`com.efrobot.robot.services` 的 `CrashHandler`：

- 它的資料庫 `efrobot.db` 停在 `user_version=8`（代碼要求 18），每次 `onUpgrade` 都撞
  `duplicate column name: voiceprint` → 事務回滾 → `SocketService` 崩潰 → 進程重啟 → 再崩，
  **每 2 秒一次**，每次彈一下 toast。
- 修法不是改 APK（/system 重簽風險大），而是修資料庫：把舊庫改名 → 讓 App 用
  `onCreate` 重建 v18（20 張表）→ 再把舊數據按共同列合併回去。
- 已在設備上完成並重啟驗證：崩潰日誌停在 132 條不再增長、廠商進程穩定存活、
  toast 窗口數 0、`user_version=18`。

工具和完整說明在 [`tools/vendor-db-repair/`](tools/vendor-db-repair/README.md)：

```sh
cd tools/vendor-db-repair
./build-uidrun.sh                        # 編譯 ARM 靜態 setuid 工具（不需要 NDK）
./repair.sh 192.168.22.197:5555          # 體檢 + 修復（已修好會直接跳過）
```

> 為什麼要 `uidrun`：這台機器的 root 只有 `CAP_SETUID/CAP_SETGID`，沒有
> `CAP_DAC_OVERRIDE`，讀不了 `/data/data/<pkg>`；`setuid(10060)` 之後才能讀寫 app 自己的資料。
> `dalvikvm/app_process` 在這台 ROM 上起不來，所以 `uidrun` 是純彙編 + 靜態連結。

舊的崩潰日誌被旋轉到 `/sdcard/efrobot/crash_old_*`（幾萬個文件，`ls` 會卡），確認穩定後可刪：
`adb shell 'rm -rf /sdcard/efrobot/crash_old_*'`

## 文件

| 文件 | 说明 |
|---|---|
| `deepseekai.apk` | 独立版 APK（1.1-websearch） |
| `deepseekai.orig.apk` | 加联网搜索之前的原包，可回滾 |
| `build.sh` | 手动打包（aapt/javac/d8/zipalign/apksigner） |
| `src/com/dsh/ai/MainActivity.java` | UI + DeepSeek + 语音广播 + 联网流程 |
| `src/com/dsh/ai/WebSearch.java` | 搜索客戶端：調服務、拼參考資料、來源、改寫兜底 |
| `src/com/dsh/ai/RobotMove.java` | Agent 動作控制：SDK 反射、JSON 解析、自動停 |
| `src/com/dsh/ai/KioskService.java` | 抢前台服务 |
| `src/com/dsh/ai/BootReceiver.java` | 开机自启 |
| `install.sh` | 安装/配置脚本 |
| `tools/vendor-db-repair/` | 廠商 crash toast（資料庫崩潰循環）修復工具 |
