# 機器人對話 App：前後移動邏輯調查

- 對象 App：`com.dsh.ai`「AI 對話系統」**1.2-fbfix**（源碼 `app-ai-chat/`，APK `deepseekai.apk`）
- 實機：`192.168.22.166:5555`（Fabo-E01 / Android 4.4.2），`lastUpdateTime=2026-12-02 11:08`（1.2-fbfix 已裝機）
- 狀態：**前後方向已修正**（1.1-websearch 的 `INVERT_FB` 已刪除），見 §11 修復記錄
- 對照對象：原廠對話 App `cn.efrobot.speech`（反編譯在 `re/out/speech/`）
- 調查方式：源碼走查 + 反編譯對拍 + 實機 `ai.log` 取樣（未驅動車體）

---

## 0. 結論速覽

| 問題 | 結論 |
|---|---|
| 前後移動走哪條路 | **只有一條**：`模型 JSON / SKILL 廣播 → RobotMove.exec → 寫 /dev/ttyS1（TARGET=3077）→ MCU`，SDK 只是兜底 |
| 方向怎麼定的 | ~~`INVERT_FB` 把 forward↔260 對調~~ → **已修正：forward=257、back=260，與協議一致**（1.2-fbfix） |
| 對調在哪一層 | 已刪除。舊版只在 `serialWheel()` 反轉、兜底不反 → 串口一失敗就反著走；**現在三條路徑方向一致** |
| 走多遠 | 沒有閉環、沒有里程：只發 **一幀**，`ms` 到了在 **主執行緒** 上 `stop()` |
| 原廠怎麼做 | 每 **500 ms** 重發同一幀（`new=0` 心跳），長動作另有 265/266 定距閉環 |
| 遙測能不能證明方向 | **不能**。`getLeft/RightWheelDirection` 在日誌裡前進/後退都出現過 0 和 2，數據滯後、不可靠 |
| 文檔與代碼 | 舊版不一致（文檔寫 257 前，代碼發 260）；**1.2-fbfix 起已對齊** |

---

## 1. 代碼地圖

| 檔案 | 作用 | 關鍵行 |
|---|---|---|
| `app-ai-chat/src/com/dsh/ai/MainActivity.java` | 對話 UI、ASR/TTS、動作編排、廣播入口 | `turnBody` 1263、`executeCmd` 1353、`runAgentActions` 1400、`handleSkill` 1443、system prompt 1666、`pendingMove` 1693 |
| `app-ai-chat/src/com/dsh/ai/RobotMove.java` | 動作執行器：JSON 解析、方向映射、串口幀、SDK 兜底、狀態讀取 | `DIR_FORWARD/DIR_BACK` 91、`serialWheel` 94、`exec` 352、`execNav` 395、`stop` 501、`guess` 526、`parse` 570 |
| `agent/agent_server.py` | 後端大腦，`robot_walk` 工具生成 `{"move":{...}}` | 111 |
| `exoskeleton/exo.sh` | adb 技能通道（繞過對話） | 30 |
| `re/out/robot-core/.../task/WheelTask.java` | 原廠協議真值：257 前 / 260 後 / 261 停 | 15–25、396 |

動作通道只有一條：agent 把 `actions[].json` 隨回覆下發，App 用 `RobotMove` 落串口。
2026-12-04 起 Mac 的 `agent/skill_bridge.py`（:8003 → adb）已刪除，不再有第二條路。

---

## 2. 三條入口，一條執行鏈

```
① 語音 / 打字（本地模式）
   turnBody(text) ──► deepseek() ──► 模型回覆含 {"move":{"dir":"forward",...}}
                                        │ RobotMove.parse()   ← JSON 從文字裡剝離
                                        ▼
② Agent 後端（agentOn）
   POST /agent/chat ──► 後端工具循環 robot_walk ──► {"actions":[{"json":{...}}]}
                                        │ runAgentActions() ──► RobotMove.parse()
                                        ▼
③ SKILL 廣播（腳本 / 外骨骼 / 調試）
   am broadcast -a com.dsh.ai.SKILL --es json '{"move":{"dir":"back",...}}'
                                        │ handleSkill() ──► RobotMove.parse()
                                        ▼
                              executeCmd(Cmd)            MainActivity:1353
                                        │
                                        ▼
                              RobotMove.exec(Cmd)        RobotMove:353
                                        │
                        ┌───────────────┴────────────────┐
                        ▼                                ▼
              serialWheel(dir, speed)            rawWheels()/moveFront()
              /dev/ttyS1 幀 TARGET=3077          SDK 反射兜底（方向不反轉）
                        │
                        ▼
                 MCU（下位機）執行動作
```

三條入口最終都調 `executeCmd()`，所以**前後移動的語義只有一處**：`RobotMove.exec()` 的 `dirCode`。

> 後端的 `keyword_fixup()`（`agent_server.py` 319）還有一層「模型沒調工具就用關鍵詞補」的兜底，
> 但它生成的 action **不帶 `json`**，App 的 `runAgentActions()` 會跳過 → 實際不生效（見 §7.7）。

---

## 3. 逐層拆解：一句「往前走」

### 3.1 本地模式：模型負責出 JSON

`MainActivity.java` 1666 行把「動作協議」寫進 system prompt：

```
轮子走动：{"move":{"dir":"forward|back|left|right|stop","speed":80,"ms":1000}}
速度 20~150（默认 60），时长 300~5000ms
```

回覆解析在 1690：

```java
RobotMove.Cmd mv = RobotMove.parse(content, cleaned);
if (mv != null) { content = cleaned.toString(); pendingMove = mv; }
```

`parse()`（RobotMove:570）用正則 `\{"(move|act)":\{[^}]*\}\}` 抓 JSON，抓不到就原樣顯示；
抓到就**從文字裡刪掉**（不顯示、不朗讀），並夾參數：

```java
c.speed = Math.max(20, Math.min(200, c.speed));   // 模型說 20~150，實際放寬到 200
c.ms    = Math.max(300, Math.min(5000, c.ms));
```

> 注意：`RobotMove.guess()`（526，模型漏 JSON 時的關鍵詞兜底）**只覆蓋翅膀/頭/燈/回樁/關機，完全沒有前進後退**。
> 也就是說模型一旦漏輸出 JSON，「往前走」就只會說話不會動。

### 3.2 執行：先檢查、再下發、再定時停

`executeCmd()`（1353）的順序：

1. `blockReason()`：只有 **面罩打開（mask=2）** 會回一句警告，**但仍然照發**；
2. `ensureMovable()`：`getSettingWheelsState` 為 false 就自動打開（原廠那個「允許移動」開關）；
3. `diag()`：打 30 多個傳感器狀態到日誌；
4. `robotMove.exec(mv)`；
5. `ui.postDelayed(stop, mv.ms)` —— **到時自動停（輪/頭/翅全停）**；
6. `nav` 類型**不做自動停**（回充/離樁交給原廠導航）。

### 3.3 方向映射與串口幀

`RobotMove.exec()` 353：

```java
int dirCode = "forward".equals(c.dir) ? W_FWD     // 257
            : "back".equals(c.dir)    ? W_BACK    // 260
            : "left".equals(c.dir)    ? W_LEFT    // 258
            : "right".equals(c.dir)   ? W_RIGHT   // 259
            : -1;
boolean ok = serialWheel(dirCode, c.speed);       // 串口優先
```

`serialWheel()` 95：

```java
dir = fb(dir);                                     // ★ 這裡把 257/260 對調
byte[] body = (dir == W_STOP) ? new byte[0]
        : new byte[]{ (byte)(speed>>8), (byte)speed, 1 };   // 速度(2B, BE) + new flag
serial.write(frame(T_WHEEL, dir, body, 6));
```

幀由 `frame()` 59 組裝（與原廠 `SerialPortWriter` 同構）：

```
FD | LEN_HI LEN_LO | TARGET(2B) DIR(2B) BODY(6B, 補0) | CHECK | F8
CHECK = (LEN_HI + LEN_LO + ΣPAYLOAD) & 0xFF
轉義：FD→FE 7D，F8→FE 78，FE→FE 7E
```

速度 60 時實際位元組（本地腳本對拍過，與原廠 `WheelTask` 同長度同校驗）：

| 語義 | 幀 | 長度 |
|---|---|---|
| App forward（**1.2-fbfix 起 = 257**） | `FD 00 0F 0C 05 01 01 00 3C 01 00 00 00 5E F8` | 15 B |
| App back（**1.2-fbfix 起 = 260**） | `FD 00 0F 0C 05 01 04 00 3C 01 00 00 00 61 F8` | 15 B |
| ~~App forward（1.1 舊版經 `fb()` → 260）~~ | ~~`…01 04 00 3C 01…62 F8`~~ | 15 B |
| ~~App back（1.1 舊版經 `fb()` → 257）~~ | ~~`…01 01 00 3C 01…5F F8`~~ | 15 B |
| 原廠前進（257） | `FD 00 0F 0C 05 01 01 00 3C 01 00 00 00 5E F8` | 15 B |
| 原廠後退（260） | `FD 00 0F 0C 05 01 04 00 3C 01 00 00 00 61 F8` | 15 B |

> App 的 `new=1` 與原廠首幀一致（`WheelTask.putData` 末尾 `if (isNewTask) putByte(1,1)`），
> 差別只在 **DIR**：App 的「前進」= 原廠的「後退」。

---

## 4. 已修正：`INVERT_FB` 这层「補償」（保留分析）

> **2026-12-02 已刪除。** 實測確認舊版說「往前走」會倒退，正文保留原始分析，修復見 §11。

```java
/** 前後方向寫死：實測這台的「前進」對應協議的 W_BACK(260)，「後退」對應 W_FWD(257)。 */
private static final boolean INVERT_FB = true;

private static int fb(int dir) {
    if (!INVERT_FB) return dir;
    if (dir == W_FWD) return W_BACK;
    if (dir == W_BACK) return W_FWD;
    return dir;
}
```

### 4.1 它覆蓋了什麼

`serialWheel()` 的**所有**調用點：

| 調用點 | 語義 | 實際發出的 DIR |
|---|---|---|
| `exec()` 輪子前後 | forward / back | 260 / 257 |
| `exec()` 停止 | stop | 261（不受影響） |
| `execNav()` 離樁 `serialWheel(W_FWD, 150)` | 註釋寫「語義前進＝離開樁面」 | **260** |
| `stop()` | stop | 261 |

### 4.2 它沒覆蓋什麼（真正的隱患）

| 路徑 | 代碼 | 方向 |
|---|---|---|
| 串口寫失敗 → `rawWheels()` | 343，`forward → rawWheels(2,2)`、`back → rawWheels(0,0)` | **沒有反轉**（2=正轉=協議前進） |
| `rawWheels` 也失敗 → SDK | 372，`moveFront()/moveBack()` | **沒有反轉**（257/260） |
| 原廠 `robot-core` / 導航 / 語音 | `WheelTask` | 協議原義（257 前） |

**後果**：只要 `/dev/ttyS1` 打不開或寫入拋異常（權限、被別的程序佔用、SELinux），
`exec()` 會靜默切到兜底，**前後立刻反過來**，而日誌裡還是 `ok=true`。

### 4.3 這個假設本身的證據衝突

| 來源 | 說法 |
|---|---|
| `RobotMove.java` 註釋（12-01 19:12） | 實測「前進」對應 260 |
| `INVENTORY.md` §4（12-01 19:13，自動生成） | 「驗證過的幀：**前進** `FD 00 0F 0C 05 **01 01** 00 96 01 …`」= 257 |
| `ai/README.md` 舊日誌 | `MOVE exec forward … WHEEL during L=1(dir 2)`（dir 2 = 正轉 = 協議前進） |
| 實機 `ai.log`（今天） | forward 與 back **都**出現過 dir 0 和 dir 2 |

也就是說，「這台車到底哪個碼是往前」目前**沒有任何一份持久、可重放的物理判據**，
只有一句註釋。這是最該先釘死的事（見 §8 驗證方案）。

### 4.4 還有兩個方向相關的坑

- **左/右沒有補償**。如果這台車是「兩個驅動輪極性都反了」，那麼原地轉向也應該是反的；
  如果只是「車體前後定義不同」，那左/右同樣會反。現在代碼只反前後，左/右保持原樣——
  要嘛其中一組是錯的，要嘛這台車的問題不是極性而是別的（接線/固件版本/機型混裝）。
- **`guess()` 沒有前後兜底**，模型漏 JSON 就完全不會動（與 README「保證動作仍會發生」不符）。

---

## 5. 時序與安全機制

| 機制 | 實現 | 評價 |
|---|---|---|
| 每輪先停 | `turnBody()` 1265 `robotMove.stop()` | ✅ 語音一來就先剎車 |
| 速度夾限 | `parse()` 20–200 | ✅ 但有 200 的上限，室內偏快 |
| 時長夾限 | `parse()` 300–5000 ms | ✅ |
| 到時自動停 | `ui.postDelayed(stop, ms)`（1353） | ⚠️ **主執行緒**：TTS/立繪/打字機卡住時 stop 會遲到；且**舊計時器不會取消**——先發 3 s 前進、1 s 後再發 2 s 左移，第 3 秒會被舊計時器提前剎停 |
| 心跳續行 | **沒有** | 原廠每 500 ms 重發（`new=0`）；長動作若 MCU 有超時，可能被截斷（待驗證） |
| 面罩打開 | `blockReason()` 只警告 | ⚠️ 日誌可見 `mask=2` 仍然下發 |
| 在樁上 | 不做檢查 | ⚠️ MCU 自己鎖輪（今天日誌 `pile=1` 時 `WHEEL during L=0`，確實沒動） |
| 托盤打開 / 導航中 | 不檢查 | 原廠會拒絕（`BaseScene` 1252），本 App 照發 |
| SKILL 去重 | `handleSkill()` 1446：同 JSON 2 s 內忽略 | ⚠️ 連說兩次「往前走」只執行一次 |
| 直寫串口 | `FileOutputStream("/dev/ttyS1")` 常駐 | ⚠️ 與 `robot-core` 同時下發時無仲裁（導航/原廠任務可能打架） |

### 今日 `ai.log` 取樣

```
28853 WHEEL before L=0(dir 0) R=0(dir 0)
28876 MOVE exec wheel forward speed=60 ms=2000 ok=true
29335 WHEEL during L=10(dir 0) R=8(dir 0)
30928 MOVE auto-stop; WHEEL after L=9(dir 0) R=8(dir 0)

32853 MOVE exec wheel back speed=200 ms=3000 ok=true
33308 WHEEL during L=12(dir 0) R=10(dir 0)

50082 MOVE exec wheel back speed=200 ms=4000 ok=true     ← DIAG 顯示 pile=1（在樁上）
50552 WHEEL during L=0(dir 0) R=0(dir 0)                 ← 輪子被 MCU 鎖住，沒動
```

> `dir` 的取值域：`0=后转 1=停止 2=正转`（`WheelTask.getWheelDirection`）。
> 同一個 `forward` 在日誌裡既有 `dir 0` 也有 `dir 2`，**所以不能拿它當方向判據**，
> 只能拿它當「有沒有轉」的粗指標。

---

## 6. 原廠對話 App（`cn.efrobot.speech`）的同一件事

| 場景 | 路徑 | 做法 |
|---|---|---|
| 語音「向前/往前 **N 米**」 | `BaseScene.toExecuteExerciseAction` 1251 → `ExerciseAction` 37 → `FileUtils.getActionFile("action/action_0_0")` 替換 `front_distance` / `back_distance` → `GroupManager.execute` → `WheelTask` **265/266** | 定距閉環：靠 1291 速度歸零 + 1282 里程判定到位；首幀 `new=1`，之後 500 ms `new=0` 心跳 |
| 語音「前進/後退」（不帶距離） | 走原廠雲端業務指令集（`BusinessTextReplyConstants`），**雲端已停服** | 現在基本不可用 |
| 空鼠/遙控 19/20 | `FrameWorkSDKHelper.emptyMouseControlWheel` 325/335 → `moveFrontObstacleAvoidance(speed, 0)` | 每 500 ms 補發（`mHandler.sendMessageDelayed`） |
| 心跳 | `TaskManager.executeTaskList` 140/147 → `setIsNewTask(false)` + 500 ms handler | MCU 端要求「持續收到同一任務」 |
| 前置檢查 | `BaseScene` 1252–1275：托盤開 / 在樁上 / 電量極低 / 輪子開關關 → 拒絕 | 一整套互鎖 |

對照之下，本 App 的方案是「**開環 + 定時器**」：一幀、一個 stop 計時器、沒有閉環也沒有心跳。
好處是簡單、繞開已停服的廠商服務；代價是上面那些坑。

---

## 7. 問題清單（按嚴重度）

1. **【已修】兜底方向與主通道相反**：舊版串口一失敗就前後反轉且日誌仍 `ok=true`；1.2-fbfix 起三條路徑統一為 257/260。
2. **【已修】方向假設硬編碼**：`INVERT_FB` 已刪除；但仍是「協議原義」寫死，換一台接線不同的車仍可能反，建議加 `SELFTEST` 自檢廣播。
3. **【中】無心跳**：長動作（`ms` 2000–5000）是否會被 MCU 超時截斷，沒有驗證過；原廠是 500 ms 續行。
4. **【中】自動停計時器不取消**：新指令會吃上一次的定時器，動作被提前剎停。
5. **【中】`stop` 跑在主執行緒**：UI 卡頓 → 停車延遲。
6. **【中】面罩/托盤/導航/在樁只做提示不做互鎖**（面罩打開仍下發，與原廠行為相反）。
7. **【低】兩層關鍵詞兜底都不含前後**：App 的 `guess()` 沒有前輪指令；後端 `agent_server.py`
   `KEYWORD_ACTIONS`（303）也只有回樁/關機/離樁/揮手/點頭/搖頭，而且它 `call_skill()` 走的是已停用的
   Mac 橋，返回的 action **不帶 `json` 欄位**，App 的 `runAgentActions()` 會直接跳過 → 這條兜底是死路。
8. **【低】SKILL 2 秒去重**：重複指令被吞。
9. **【低】文檔與代碼不一致**：`ai/README.md` 149/179 行、`INVENTORY.md` 12/209 行仍寫 257 前進。
10. **【低】`exo.sh` 默認 `ROBOT=192.168.22.197:5555`**，現機是 `.166`。

---

## 8. 60 秒驗證方案（先釘死「哪個碼是往前」）

```sh
D=192.168.22.166:5555

# 0) 確認狀態：不在樁、面罩合上、輪子開關 ON
adb -s $D shell "am broadcast -f 0x20 -a com.dsh.ai.PROBE" >/dev/null; sleep 2
adb -s $D shell "sed -n '/PROBE-BEGIN/,/PROBE-END/p' /sdcard/ai.log" | grep -E "Mask|Setting|Pile|BatteryState"

# 1) 地面貼一條膠帶做基準，人站側面看
# 2) 前進 1 秒
adb -s $D shell "am broadcast -f 0x20 -a com.dsh.ai.SKILL --es json '{\"move\":{\"dir\":\"forward\",\"speed\":60,\"ms\":1000}}'"
# 3) 等 6 秒，後退 1 秒
adb -s $D shell "am broadcast -f 0x20 -a com.dsh.ai.SKILL --es json '{\"move\":{\"dir\":\"back\",\"speed\":60,\"ms\":1000}}'"

# 4) 看日誌
adb -s $D shell "grep -E 'SKILL|MOVE exec|WHEEL|auto-stop' /sdcard/ai.log | tail -20"
```

判據：**車頭（面罩那一側）朝膠帶外側走 = forward 正確**。
若反了 → 改 `RobotMove.DIR_FORWARD / DIR_BACK` 兩個常量（1.2-fbfix 起只有這一處定義方向）。

心跳驗證（可選，注意留 1.5 m）：

```sh
# 3 秒前進，1.5 s / 2.5 s 各採一次輪速；若 1.5 s 內就歸零，說明需要 500 ms 心跳
adb -s $D shell "am broadcast -f 0x20 -a com.dsh.ai.SKILL --es json '{\"move\":{\"dir\":\"forward\",\"speed\":40,\"ms\":3000}}'"
for i in 1 2 3 4 5; do sleep 0.5; adb -s $D shell "am broadcast -f 0x20 -a com.dsh.ai.PROBE" >/dev/null; done
adb -s $D shell "grep -E 'RightWheelSpeed' /sdcard/ai.log | tail -6"
```

兜底驗證：把 `/dev/ttyS1` 改名模擬失敗，觀察是否切到 `rawWheels` 且方向仍與串口一致（1.2-fbfix 已對齊）。

---

## 9. 建議改法

```java
// 1) 方向只在一處定義（1.2-fbfix 已落地）
private static final int DIR_FORWARD = W_FWD;   // 257 車頭前進
private static final int DIR_BACK    = W_BACK;  // 260 後退

// 2) serialWheel 不再做方向變換（fb() 已刪除）
private boolean serialWheel(int dir, int speed) { /* 原樣下發 + 日誌 dir */ }

// 3) 兜底與主通道一致：forward→rawWheels(2,2)（正轉）、back→rawWheels(0,0)（反轉）
```

另外建議：

- **心跳**：`exec` 成功後每 500 ms 重發同一幀（`new=0`），`stop` 時取消；或直接改用 265/266 定距做閉環。
- **可取消的停止計時器**：每次動作遞增 `moveSeq`，`postDelayed` 的 runnable 校驗 `seq` 再停；
  `stop` 改到 `ScheduledExecutorService`，不佔主執行緒。
- **互鎖**：`blockReason()` 補上托盤、在樁、導航中、輪子開關；真需要動時再走 `ensureMovable()`/離樁流程。
- **`guess()`** 補 `向前/前进/往前/走` → forward（`向前`、`往前走`），`后退/退后/往后/退` → back。
- **自檢廣播**：新增 `com.dsh.ai.SELFTEST`，0.5 s 前進 → 停 → 0.5 s 後退，讓安裝的人一眼確認方向。
- **文檔**：把 `ai/README.md`、`INVENTORY.md` 的 DIR 表改成實際值（或標明「本機反轉」）。

---

## 10. 附錄：速查

| 項 | 值 |
|---|---|
| 串口 | `/dev/ttyS1`，115200，權限 `crwxrwxrwx`（App 無需 root） |
| TARGET | 3077（輪/頭/翅/避障） |
| DIR | 257 前 · 258 左 · 259 右 · 260 後 · 261 停 · 272 急停 · 262 差速 · 263/264 定角 · 265/266 定距 · 268 頭 · 269 頭停 · 270 翅 · 271 翅停 |
| 速度域 | 協議 0–400；App 夾 20–200（prompt 建議 20–150） |
| 時長 | 300–5000 ms，默認 1000 |
| 輪向遙測 | `0=后转 1=停止 2=正转`（僅粗指標，滯後） |
| 廣播 | `com.dsh.ai.SKILL` / `PROBE` / `UI` / `PAT` / `DEBUG_CONFIG` |

---

## 11. 修復記錄（2026-12-02 11:08，v1.2-fbfix）

實測確認「說往前走，車往後退」後，改了三處：

| 位置 | 改動 |
|---|---|
| `RobotMove.java` 84–108 | 刪除 `INVERT_FB` / `fb()`，串口按語義原樣下發；新增 `MOVE serial dir=… speed=…` 日誌（可直接驗幀） |
| `RobotMove.java` 91–92 | 新增 `DIR_FORWARD = W_FWD(257)`、`DIR_BACK = W_BACK(260)`，方向只在這兩行定義 |
| `RobotMove.java` 405–406 | 離樁 `serialWheel(W_FWD)` → `serialWheel(DIR_BACK)`：舊版靠反轉才發出 260（倒車出樁），刪掉反轉後必須顯式寫 260，行為與修復前一致 |

> **2026-12-02 12:35 更正（v1.3.4-undockfix）**：上面這條「行為與修復前一致」是錯的。
> 舊版寫 `W_FWD` 的本意就是**前進**，是 `INVERT_FB` 把它變成了 260；刪掉反轉後應該恢復成 257，
> 當時卻把 bug 的結果（後退）當成規格保留。實測使用者回饋「離樁應該往前，結果往後」。
> 現已改回 `serialWheel(DIR_FORWARD, 150)`，並把方向/時長提成 `UNDOCK_SPEED` / `UNDOCK_MS` 常量。
> 詳見 `docs/robot-app-dock-logic.md` §10。
| `AndroidManifest.xml` | `versionCode 2 → 3`，`1.1-websearch → 1.2-fbfix`（便於確認裝機版本） |

未動：左/右（258/259）保持原樣；`stop`（261）、頭/翅/燈不受影響。

### 裝機驗證（`192.168.22.166`）

```
$ adb install -r deepseekai.apk   → Success, versionName=1.2-fbfix
96459 SKILL wheel forward speed=40 ms=400
96516 MOVE serial dir=257 speed=40          ← forward = 257（協議前進）
96985 MOVE auto-stop; WHEEL after L=5(dir 2) R=5(dir 2)   ← 輪向 2 = 正轉
     23 SKILL wheel back speed=40 ms=400
     98 MOVE serial dir=260 speed=40          ← back = 260（協議後退）
    534 MOVE auto-stop; WHEEL after L=7(dir 0) R=8(dir 0)  ← 輪向 0 = 后转
```

日誌裡的 `MOVE serial dir=` 就是實際寫進 `/dev/ttyS1` 的方向碼，不再需要猜。

### 還沒做的

- 500 ms 心跳續行（長動作是否被 MCU 超時截斷，未驗證）
- 可取消的停止計時器（新指令被舊計時器提前剎停）
- `guess()` / 後端 keyword 兜底補前後
- `com.dsh.ai.SELFTEST` 自檢廣播（換車/換機時一鍵驗方向）
