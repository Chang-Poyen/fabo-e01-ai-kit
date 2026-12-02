# AI 對話 App：回充電樁（回充）邏輯調查

- 對象 App：`com.dsh.ai`「AI 對話系統」（源碼 `app-ai-chat/`）
- 實機：`192.168.22.166:5555`（Fabo-E01 / Android 4.4.2）
- 調查時間：2026-12-02 11:36–11:58
- 症狀：**叫它回充電樁，車不動；但充電樁閃了一下**
- 結論：**回充任務確實下發了，也被下位機應答了，但下位機在「接駁」階段直接判失敗（result 6 ＝ 距離充電樁太近），車輪一步沒動；樁閃極可能是 App 另外那條 `connect_charging_pile`（充電樁上電／手動接駁）造成的（見 §3 末尾的待確認項）。**
- 現狀：已裝機 `1.3.6-piletest`——失敗碼可見（-13 太近 / -15 電極未升起）、按原廠順序做前置檢查、離樁改前進、多了 `outpile` / `pileup` 兩個除錯指令。
- **最終卡點：充電樁接駁處的電極沒有彈出（-15），屬硬體，App 端無解**，見 §11。

---

## 0. 結論速覽

| 問題 | 結論 |
|---|---|
| 回充走哪條路 | `{"move":{"dir":"dock"}}` → `RobotMove.exec` → `execNav` → 原廠 `NavigationManager.goToChargingWithoutMap()` |
| 為什麼走 without-map | 這台車 **沒有地圖**：`getMapState=0`（`MAP_STATE_UN_BUILD`）、`hasMap()=false`、`getBuildMapState=0` |
| 任務下發成功了嗎 | 成功了。下位機回 1280 應答，`getNavigationState()` 0→3（= `NAVIGATION_STATE_CONNECT_CHARGING_PILE`，即「充電樁（不依賴地圖）」） |
| 車為什麼不動 | 下位機 `navigationState=5`（接駁）→ `navigationResult=6` → App 收到失敗回調 **-13「距離充電樁太近」**，約 2.4 s 後任務結束，輪速全程 L=0 R=0 |
| 樁為什麼閃 | 極可能是舊版 `execNav` 在導航之後**無條件**補的一發 `connectChargingPile()`，協議幀是 `TARGET=3079 / DIR=1540`，原廠註釋寫的是「**充電樁上電（手動接駁）**」——樁被上電就會亮／閃 |
| 為什麼使用者完全看不到原因 | 舊版沒註冊 `OnNavigationStateChangeListener`，失敗回調直接丟掉；`MOVE exec nav ... ok=true` 的 `ok` 只代表「反射調用沒拋異常」，不代表任務跑起來了 |
| 原廠會不會這樣 | 不會。原廠 `CoreService.goToChargingWithoutMap` 有一整套互鎖（充電中／托盤／綁定／現有任務／`robotLocation==0` 只上電不導航），本 App 一個都沒有 |

---

## 1. 回充的完整鏈路

```
① 語音「回充電樁」
   WakeWord → ASR → agent 後端 robot_dock 工具
        └─► {"actions":[{"json":{"move":{"dir":"dock"}}}]}
② SKILL 廣播（調試／腳本）
   am broadcast -a com.dsh.ai.SKILL --es json '{"move":{"dir":"dock"}}'
        │
        ▼
   MainActivity.executeCmd()            MainActivity:1489
        │  log DIAG / ensureMovable()
        ▼
   RobotMove.exec(c)  →  kind=="nav"  →  execNav(c)      RobotMove:395
        │
        ▼
   execNav("dock")                                        RobotMove:411（舊版）
        ├─ hasMap()==false  →  nav.goToChargingWithoutMap()
        └─ nav.connectChargingPile()          ← ★ 無條件、緊跟在後
        │
        ▼
   RobotManager.execute(TASK_NAVIGATION=3079, json)
        │  AIDL → com.efrobot.robot.services → 串口
        ▼
   下位機（導航板）：
        1537 + payload 2  =  開始導航「充電樁（不依賴地圖）」
        1540              =  充電樁上電（手動接駁）
        │
        ├─ 應答 1280 → robot.core 把 NavigationState 置 3 → App 讀到 nav=3
        └─ 接駁階段結果 1281：state=5, result=6
                              └─► publish(ROBOT_NAVIGATION_FAIL_INDEX, -13)
                                   └─► SDK 回調 onNavigationFail(-13)
                                        └─► 舊版：直接丟掉，什麼都不記
```

關鍵代碼位置：

| 檔案 | 位置 | 作用 |
|---|---|---|
| `ai/src/com/dsh/ai/RobotMove.java` | 395–421（舊版） | `execNav`：dock / undock 兩條分支 |
| 同上 | 411–419 | dock 分支：`goToChargingWithoutMap()` 後**無條件** `connectChargingPile()` |
| `re/out/robot-core/.../task/NavigationTask.java` | 1537 / 1540 | 幀方向碼：`charging` / `connect_charging_pile` |
| `re/out/robot-core/.../services/RobotControlService.java` | 4466–4510 | 1280 應答 → `setNavigationState(3)`（payload==2） |
| 同上 | 5037–5046 | `navigationState==5 && navigationResult==6` → 「距離充電樁太近」→ **-13** |
| `re/out/services/.../CoreService.java` | 552–620 | 原廠回充的前置條件與順序 |

---

## 2. 實測：車為什麼不動

### 2.1 舊版（1.3-wake）當場日誌

```
95368 TTS ok 16460 bytes
95371 AGENT exec nav dock speed=60 ms=1000
95374 MOVE warn: 面罩是打開的（待機姿態）（仍下發指令）
95408 DIAG ... pile=0 ... hasMap=false navState=0
95444 MOVE exec nav dock speed=60 ms=1000 ok=true
95447 NAV started (nav=0 pile=0)，不做自動停
97472 NAV+2s pile=0 nav=3 L=0/0 R=0/0     ← 任務已被下位機應答
99479 NAV+4s pile=0 nav=0 L=0/0 R=0/0     ← 2 秒後就結束了
...直到 +20s 都是 nav=0、輪速 0
```

`nav=3` 不是「隨便一個數字」：robot.core 在收到 1280 應答、且 `lastNavigationTask` 的 payload 第 5 字節 == 2 時，才會 `setNavigationState(3)`，日誌裡對應「充電樁（不依賴地圖）」。**所以幀確實到了下位機、任務確實起來了。**

### 2.2 加了回調以後：真因浮出水面

把 `1.3.1-dockfix` 裝上去、用同一條命令重跑，`OnNavigationStateChangeListener` 抓到：

```
53473 MOVE dock pre: loc=-10000 pile=0 nav=0 batt=64/0 mask=2 tray=-10000 bindPile=14489147 hasMap=false
53480 MOVE dock: goToChargingWithoutMap 已下發（hasMap=false）
53567 MOVE NAV cb onNavigationStart | nav=3
55925 MOVE NAV cb FAIL -13 (未知) | nav=0
56613 MOVE dock end: nav 回到 0 且未充電 → 任務被取消/失敗
```

**失敗碼 `-13`。** 對照 `RobotControlService` 的接駁分支：

```java
} else if (navigationResult == 6) {          // navigationState == 5 「接駁充電樁」
    Log.d(TAG, "距离充电桩太近，导航失败");
    mRobotStateTalker.publish(RobotState.ROBOT_NAVIGATION_FAIL_INDEX, -13, true);
    ...
}
```

即：**下位機進入了「接駁」階段，然後判定「距離充電樁太近」，直接放棄，一個輪子都沒轉。**

所以不是「App 沒發命令」、不是「串口沒通」、也不是「SDK 沒連上」（`conn=true`、`serial=true`、任務 ACK 都正常），
而是**下位機拒絕執行**，而舊版 App 把這個拒絕理由整個吞掉了。

### 2.3 這一台的狀態快照（PROBE）

```
getMapState=0                 # 沒建過地圖
getBuildMapState=0
getRobotLocation=-10000       # 不在樁上（UNKNOWN）
getHasConnectedPile=0
getBatteryState=0             # 沒在充電
getBindChargingPile=14489147  # 樁已綁定
getMaskState=2                # 面罩打開（待機姿態）
getNavigationState=0
```

→ 走「無地圖回充」是**對的**（和原廠判斷一致），問題只出在下位機的接駁距離判定。

---

## 3. 「充電樁閃一下」是哪條命令

`execNav` 舊版的 dock 分支最後一行：

```java
try { navClass.getMethod("connectChargingPile").invoke(nav); } catch (Throwable ignored) { }
```

對應協議（`re/out/robot-core/.../task/NavigationTask.java`）：

```java
public void connectChargingPile() {
    setDirection(1540);
    createDataArray(DATA_PACKET_RESERVE.length + 4);   // 無 payload
    builder.append("导航  充电桩上电(手动接驳) ");
}
```

- `TARGET = 3079`（導航板），`DIR = 1540`
- 語義就是「**把充電樁上電，等人手動接駁**」
- 這條命令**沒有任何前置判斷**：不管車在哪、有沒有在導航、任務成不成功，每次回充都發
- 樁一上電就會亮／閃一下 → 使用者看到的那一下

**注意**：舊版把這條放在回充任務**之後 1 ms** 發出。原廠從來不會在導航中發它——原廠只在「`robotLocation == 0`（自認在樁上、但沒通電）」時才發，而且是**替代**導航，不是追加。

> 待確認的一點：下位機進入「接駁」階段時，樁也可能自己亮。若在 1.3.1/1.3.2（**不發** `connect_charging_pile`）的測試中樁仍然閃，那閃的來源就是接駁階段的樁上電，而不是這條命令。兩種情況都指向同一件事：樁被上電了，但車沒動。

---

## 4. 原廠是怎麼做的（本 App 缺的互鎖）

`re/out/services/.../CoreService.java:552-620`：

```java
// 1) 正在充電 → 直接拒絕（"您在逗我吗？正在充电"）
int batteryState = getBatteryState();
if (batteryState != 0 && batteryState != -10000) { exitSpeechNavigation(...); return; }

// 2) 托盤打開 → 拒絕
if (getRobotLocation() != 0 && getTrayState() == 1) { exitSpeechNavigation("请您将托盘关闭…"); return; }

// 3) 沒綁定充電樁 → 拒絕；查不到 → 2 秒後重試
String s = isBindChargingPile();      // UN_BINDING / UN_OBTAIN / BINDING
...

// 4) 已有導航任務 → 先 stop；出樁中(4) → stop 後延時
int navigationState = getNavigationState();
if (navigationState != 0) { ... navigationInstance.stop(); ... }

// 5) 自認在樁上 → 只上電，不導航
if (getRobotLocation() == 0) { connectChargingPile(); return; }

// 6) 正常回充 → 帶 listener
navigationInstance.goToChargingWithoutMap(listener);
```

本 App 舊版：**1~5 全缺**，第 6 步還把 `connectChargingPile()` 追加在後面。

另外原廠對「無地圖回充」还有一句保底提示（`CoreService` 迷路分支）：

> 「請遙控我到充電樁一米附近，進行啟動接駁。否則在執行導航任務會不准的」

也就是說：**無地圖回充本來就要求人和樁的距離在 1 m 左右**，太遠它找不到、太近它接駁不了。

---

## 5. 已做的修復（`1.3.3-dockfix`，已裝機）

改動只在 `RobotMove.java`，`MainActivity` 未動。

| # | 改動 | 解決什麼 |
|---|---|---|
| 1 | `execNav` 的 dock 分支拆成 `dock()`，**刪掉無條件的 `connectChargingPile()`** | 不再「任務一起就給樁上電」；樁只在該上電時上電 |
| 2 | 補齊原廠前置：充電中 / 托盤 / 未綁定 / 已有導航任務（含 nav=4 先停再等） | 不會再把註定失敗的任務發下去 |
| 3 | `robotLocation == 0` → 只發 `connect_charging_pile`，日誌寫明 | 和原廠一致；也解釋「只閃一下不動」 |
| 4 | 反射建 `OnNavigationStateChangeListener`，`onNavigationFail` 寫進日誌 | **失敗原因不再被吞**，-13 這類碼直接可見 |
| 5 | `dockTrace()` 一行打出 loc/pile/nav/batt/mask/tray/bindPile/hasMap/輪速 | 事後可復盤 |
| 6 | `dockWatch()`：500 ms 採樣、狀態變化才記、自動給結論 | 2 秒就失敗的任務不會再被 2 秒輪詢漏掉 |
| 7 | 失敗 `-13` → **先往前退 3 s @150、再回充一次；還不行就往後 3 s、再回充一次**（最多兩次） | 給接駁留起步距離；兩個方向都試，免得賭錯朝向 |
| 8 | 兩次都還 `-13` → 給樁上電 + 日誌提示「請推到電極上／往外拉 1 m」 | 至少讓人和日誌都知道下一步該幹嘛 |

新增日誌樣例：

```
MOVE dock pre: loc=-10000 pile=0 nav=0 batt=64/0 mask=2 tray=-10000 bindPile=14489147 hasMap=false L=0/0 R=0/0
MOVE dock: goToChargingWithoutMap 已下發（hasMap=false）
MOVE NAV cb onNavigationStart | ...
MOVE NAV cb FAIL -13 (距離充電樁太近（接駁沒有起步距離）) | ...
MOVE dock end: 導航失敗 -13（…）
MOVE dock: 離樁太近，退 3000ms/speed150 再回一次
MOVE serial dir=260 speed=150
MOVE dock retry: ...
```

---

## 6. 實測結果與下一步

### 6.1 已經跑過的

| 版本 | 樁上電 | 導航 | 結果 |
|---|---|---|---|
| 1.3-wake（舊） | 每次都發 | 起來、ACK | 2–4 s 後靜默結束，輪速 0，無任何原因記錄 |
| 1.3.1-dockfix | 不發 | 起來、ACK | `FAIL -13`（距離充電樁太近），輪速 0 |
| 1.3.2-dockfix | 不發 | 起來、ACK → 退 3 s @150（輪速 22/20，真的動了）→ 重試 | 重試仍 `FAIL -13`，輪速 0 |
| 1.3.3-dockfix | 不發 | 起來、ACK → 往前 3 s @150（輪速 21/21）→ 重試 `-13` → 往後 3 s → 再試 `-13` | 兩個方向 0.5 m 級別的位移都沒改變結果 |

結論：**「太近」不是「退半步」能解決的距離問題**——
- 如果閾值是 1 m 級別，3 s @150 大約只走了 40–60 cm，還不夠；
- 如果兩個方向都退過還報同一個碼，也要懷疑不是距離，而是「接駁階段一進去就判死」（例如姿態／電極／樁的應答狀態）。

實測補充：使用者確認**機器人屁股朝著樁**，所以 1.3.2 的「後退」其實是往樁上頂，這也解釋了那一輪為什麼毫無變化。

### 6.2 已知與未知

**已知**（使用者 12:17 確認）：

- 機器人**屁股朝樁**，車頭（面罩側）背著樁 → 1.3.2 那一輪「後退」是往樁上頂，所以完全沒變化，合理。
- 樁有沒有在 1.3.1/1.3.2/1.3.3 這三輪（**不發** `connect_charging_pile`）裡閃，使用者沒注意 → 閃的來源還差最後一個確認。

**未知（決定下一步）**：

1. **「太近」的閾值到底多大**：3 s @150 大約 40–60 cm（輪速 ~21，實際線速度沒標定過）。若閾值是 1 m 級，需要退 6–8 s 或直接用人拉到 1.5 m。
2. **朝向是否影響接駁**：E01 的接駁電極／紅外在車頭還是車尾，直接決定「屁股朝樁」時板子能不能完成接駁。若是車頭接駁，屁股朝樁時板子永遠算不出可行軌跡——那 `-13` 只是它給出的最接近的錯誤碼。
3. **待機姿態（`mask=2`）是否參與**：四次失敗全部是 `mask=2`；原廠在 `goToChargingForceSecondPart` 裡只要 `getMaskState() != 0` 就會 `isNeedStopNavigation = true` 並在面罩變化時 `pauseNavigation()`。也就是說原廠會因為面罩打開而暫停導航——本機一直停在待機姿態，這條線值得單獨排除。

### 6.3 建議的兩個判定實驗（都是分鐘級）

**實驗 A：把它擺正、拉開到 1.5 m**

1. 人把機器人轉到**車頭朝樁**，往後拉約 1.5 m；
2. 再說一次「回充電樁」，或：
   ```sh
   D=192.168.22.166:5555
   adb -s $D shell "am broadcast -f 0x20 -a com.dsh.ai.SKILL --es json '{\"move\":{\"dir\":\"dock\"}}'"
   adb -s $D shell "tail -30 /sdcard/ai.log"
   ```
3. 判據：輪速出現非 0 → `NAV cb onNavigationSuccess` → `batt=*/3` → `dock end: 已充電，回充成功`。
   - 若成功 → 純粹是距離＋朝向問題，App 端到此為止；
   - 若還是 `-13` → 進實驗 B。

**實驗 B：排除待機姿態**

讓機器人合上面罩（離開待機姿態、`mask=0`）後再回充一次。若 `mask=0` 下能走、`mask=2` 下必 `-13`，那就是姿態互鎖，App 應該在回充前先收面罩（原廠就是這麼做的）。

---

## 7. 失敗碼對照表（`navigationState==5` 接駁階段）

| result | 失敗碼 | 含義 |
|---|---|---|
| 1 | -8 | 距離充電樁太遠 |
| 2 | -9 | 取不到攝像頭數據 |
| 3 | -10 | 內部通信異常 |
| 4 | -11 | 與充電樁通信失敗 |
| 5 | -12 | 與充電樁接駁超時 |
| **6** | **-13** | **距離充電樁太近（本次就是這個）** |
| 7 | -14 | 超聲波定位失敗 |
| 8 | — | 接駁成功 |

其他常用碼：`-1` 起點不合法、`-2` 目標點不合法、`-5` 沒有地圖、`-15` 電極未升起、`-18` 過門失敗、`-200` 無法規劃路徑、`-201` 取不到充電樁狀態、`-202` 超聲波未標定、`-203` 無可行區域、`-204` 未連接、`-205` 設置充電樁狀態失敗、`-206` 離充電樁太近。

---

## 8. 速查

| 項 | 值 |
|---|---|
| 回充廣播 | `am broadcast -f 0x20 -a com.dsh.ai.SKILL --es json '{"move":{"dir":"dock"}}'` |
| 離樁 | 同上 `{"move":{"dir":"undock"}}` |
| 狀態全量 | `am broadcast -f 0x20 -a com.dsh.ai.PROBE` |
| 導航 TARGET | 3079（輪子 3077） |
| 導航 DIR | 1537 開始 / 1538 暫停·繼續·停止 / 1540 樁上電 / 1028 查樁 / 248 出樁 |
| 導航狀態 | 0 閒置 / 1 普通 / 2 充電樁 / 3 充電樁(無地圖) / 4 出樁 |
| 安裝 | `adb -s 192.168.22.166:5555 install -r deepseekai.apk`（同簽名 `CN=rc`，可直接覆蓋） |
| 回滾 | `app-ai-chat/deepseekai.apk`（= 1.3-wake 原包） |

---

## 9. 一句話

**它不是「不聽話」，是「下位機不讓它回」**——機器人停在樁的「太近」區間裡，接駁階段直接返回 `result 6 / -13`，車輪一步沒動；而你看到的樁閃，是 App 在任務失敗後又補發的那條「充電樁上電（手動接駁）」。現在這條命令已經被拿掉，失敗原因也已經能打進日誌了。

---

## 10. 離樁方向修正（`1.3.4-undockfix`，2026-12-02 12:35）

### 10.1 問題

使用者實測：**「離開充電樁的時候，本來應該向前，結果它向後了。」**

舊代碼（`RobotMove.execNav` undock 分支）：

```java
// 2) 倒車退出樁面（樁在車頭方向，離樁＝後退 260；停充電後輪子鎖解除）
serialWheel(DIR_BACK, 150);
```

### 10.2 這是怎麼來的（一條被繼承下來的 bug）

| 版本 | 代碼 | 實際發出的 DIR | 車子行為 |
|---|---|---|---|
| 1.1 | `serialWheel(W_FWD, 150)` + `INVERT_FB=true` | `fb(257)=260` | 後退（歪打正著？） |
| 1.2-fbfix | 刪掉 `INVERT_FB`，改成 `serialWheel(DIR_BACK)` | 260 | 後退（**把 bug 的結果當成規格保留**） |
| 1.3.4 | `serialWheel(DIR_FORWARD)` | **257** | 前進 |

1.2 那次修復的註釋寫「舊版靠反轉才發出 260（倒車出樁），刪掉反轉後必須顯式寫 260，行為與修復前一致」——
問題就出在「與修復前一致」：修復前的 260 是 `INVERT_FB` 這個 bug 造成的，原始意圖是 `W_FWD`（前進）。
所以這裡其實一直缺一次「方向對不對」的驗證，只是被「保持一致」掩蓋了。

### 10.3 現在的代碼

```java
private static final int UNDOCK_SPEED = 150;
private static final int UNDOCK_MS = 2500;

// 2) 前進退出樁面（倒退上樁 → 離樁＝前進 257；停充電後輪子鎖解除）
serialWheel(DIR_FORWARD, UNDOCK_SPEED);
sleep(UNDOCK_MS);
serialWheel(W_STOP, 0);
// 3) 還在樁上就再往前一點（最多補一次）
if (i("getHasConnectedPile") == 1) { serialWheel(DIR_FORWARD, UNDOCK_SPEED); sleep(1500); serialWheel(W_STOP, 0); }
```

### 10.4 實機驗證（12:39，機器人當時在樁上、batt 62 / charging）

```
MOVE undock: disconnect
MOVE undock before: pile=1 nav=0 L=0/0 R=0/0
MOVE undock: 前進 dir=257 speed=150 ms=2500
MOVE serial dir=257 speed=150
MOVE serial dir=261 speed=0
MOVE undock: 仍在樁上，再前進 1500ms
MOVE serial dir=257 speed=150
MOVE serial dir=261 speed=0
MOVE undock after: pile=1 nav=0 L=20/2 R=20/2
```

- 幀方向 `dir=257` ✔（舊版是 260）
- 輪向遙測 `dir 2`＝正轉 ✔
- `getBatteryState` 3（充電中）→ 0（停止）✔
- `getLeftWheelState` -2 → 0（輪鎖解除）✔

### 10.5 還沒解決的：離樁後的原廠狀態旗標

`undock` 走的是**串口直驅**，不經過導航板，所以導航板不知道車已經離開樁：

| 旗標 | 離樁後 | 影響 |
|---|---|---|
| `getHasConnectedPile` | 仍是 1（本 App 早就註明「不可信」） | 影響不大 |
| `getRobotLocation` | 仍是 0（= 在樁上） | **會讓 §5 的 `dock()` 走「只上電不導航」分支 → 又變成「樁閃一下、車不動」** |

也就是說：**串口直驅離樁之後再叫它回充，很可能復現你最早看到的那個症狀。**
徹底的解法是離樁走原廠 `outChargingPile()`（DIR 248，導航板自己出樁並把 `robotLocation` 更新成 1→2），
串口前進只作為兜底。這一步還沒做——需要先確認這台的 `outChargingPile` 在無地圖情況下會不會動。

---

## 11. 原廠 `outChargingPile` 能否取代串口離樁？（2026-12-02 13:05 實測）

### 11.1 測試方法

`1.3.5-outpiletest` 新增兩個除錯指令（`RobotMove.parse` + `execNav`）：

```sh
# 走原廠出樁導航 DIR 248
am broadcast -f 0x20 -a com.dsh.ai.SKILL --es json '{"move":{"dir":"outpile"}}'
# 只給樁上電（connect_charging_pile / DIR 1540）
am broadcast -f 0x20 -a com.dsh.ai.SKILL --es json '{"move":{"dir":"pileup"}}'
```

### 11.2 結果：導航板收下了，但沒有動

```
MOVE outpile pre: loc=0 pile=1 nav=0 batt=62/0 ...
MOVE NAV cb onNavigationStart | nav=4        ← 板子接受（4 = OUT_CHARGING_PILE）
MOVE outpile watch +0s nav=4 | L=0/0 R=0/0
MOVE NAV cb onNavigationSuccess | nav=0      ← 3 秒後就報「成功」
MOVE outpile end: 板子接管過任務 | loc=0 pile=1
```

- `nav` 0→4→0，**車輪全程 L=0 R=0**，一步沒走；
- `getRobotLocation` 仍然是 0，**沒有更新到 1/2**（robot.core 只有 `navigationState==6 && result==1`
  那條「出充電樁成功」才會置 2，而這條走的是 state 4）。
- 結論：**`outChargingPile()` 不能用來當離樁主通道**——它在「不是真的在樁上」時是空操作，
  而且不會修正 `robotLocation`。1.3.4 的「串口前進 257」仍然是比較可靠的做法。

### 11.3 意外收穫：`-13` 之後冒出了 `-15`

離樁、機器人真的離開樁面之後（`robotLocation` 自己變成了 **-1**），再回充，失敗碼換了：

```
MOVE dock pre: loc=-1 pile=1 nav=0 batt=62/0 mask=2 hasMap=false
MOVE dock: goToChargingWithoutMap 已下發
MOVE NAV cb onNavigationStart | nav=3
MOVE NAV cb FAIL -15 (電極未升起) | nav=0
MOVE dock end: 導航失敗 -15（電極未升起）
```

`-15` 來自 `navigationState==1`（導航規劃）`navigationResult==5`：

```java
if (navigationResult == 5) {
    Log.d(TAG, "充电桩电极未抬起");
    publish(RobotState.ROBOT_NAVIGATION_FAIL_INDEX, -15, true);
```

原廠服務層的說法更直白（`NavigationService.java:2756`）：

> 「充電樁電極未抬起，請幫小胖一下下，不然小胖無法回充電樁噢」

失敗碼表也寫著：「主人，請檢查充電樁接駁處的電極是否彈出。」

**也就是說：充電樁接駁處的電極沒有彈出，導航板在規劃階段就直接拒絕，這不是 App 能修的。**

### 11.4 已排除：不是「樁沒上電」

測試前先發了一發 `connect_charging_pile`（樁上電）：

```
MOVE pileup pre: loc=-1 pile=1 nav=0 batt=62/0 ...
MOVE pileup: connect_charging_pile 已下發（樁上電，看電極會不會彈出）
```

再回充，**仍然是 `-15`**。所以「上電」不會讓電極彈出，這條路走不通。

### 11.5 目前的三段失敗碼，對應三種狀態

| 車的位置 | `robotLocation` | 失敗碼 | 含義 |
|---|---|---|---|
| 貼在樁的接駁區內 | 0 | **-13** | 距離充電樁太近，接駁沒有起步距離 |
| 離開樁面、正常距離 | -1 | **-15** | 充電樁接駁處電極未彈出 |
| （尚未出現） | — | — | 電極正常時應能走到 state 5 接駁 |

兩者都指向同一件事：**這台樁的接駁電極是死的**。只要它不彈出，任何軟體路徑都回不去。

### 11.6 需要人做的事

1. 看一眼充電樁接駁口那個彈片／電極：是不是卡住、掉了、或者被壓住沒彈起來；
2. 樁的供電是否正常（樁自身有沒有電）；
3. 電極正常彈出後，再跑一次：
   ```sh
   adb -s 192.168.22.166:5555 shell "am broadcast -f 0x20 -a com.dsh.ai.SKILL --es json '{\"move\":{\"dir\":\"dock\"}}'"
   ```
   期望日誌：`NAV cb onNavigationStart` → 輪速非 0 → `onNavigationSuccess` → `batt=*/3`。

---

## 12. 「卡嗒」聲與高頻取樣（2026-12-02 13:12）

使用者回饋：**跑 `{"dir":"dock"}` 的時候會聽到「卡嗒」一聲**（不是離樁、也不是樁上電那一步）。

### 12.1 加了 150 ms 高頻取樣 `snoop`

```sh
am broadcast -f 0x20 -a com.dsh.ai.SKILL --es json '{"move":{"dir":"snoop"}}'   # 取樣 15 s
```

`snoopTrace()` 每 150 ms 讀一次 `loc / pile / nav / batt / pileV / pileE / pileF / 輪速`，
**只有變化才寫日誌**。

### 12.2 一次完整回充的取樣結果

```
MOVE snoop +18ms   loc=-1 pile=1 nav=0 batt=0/61 pileV=0 pileE=0 pileF=-10000 L=0/0 R=0/0
MOVE dock: goToChargingWithoutMap 已下發（hasMap=false）
MOVE snoop +1943ms loc=-1 pile=1 nav=3 batt=0/61 pileV=0 pileE=0 pileF=-10000 L=0/0 R=0/0
MOVE NAV cb onNavigationStart | nav=3
MOVE snoop +6757ms loc=-1 pile=1 nav=0 batt=0/61 pileV=0 pileE=0 pileF=-10000 L=0/0 R=0/0
MOVE NAV cb FAIL -15 (電極未升起) | nav=0
MOVE snoop end      loc=-1 pile=1 nav=0 batt=0/61 pileV=0 pileE=0 pileF=-10000 L=0/0 R=0/0
```

- 從 `nav=3` 到 `-15` 大約 **4.8 秒**，這段時間正是「卡嗒」出現的窗口；
- **樁側電壓 / 電流 / 頻率全程 0**，輪速全程 0；
- SDK 的 105 個 getter 裡**沒有任何一個能讀「電極狀態」**（`PROBE_GETTERS` 全域搜過），
  所以電極有沒有彈出來，只能靠人眼看。

### 12.3 目前的判斷

「卡嗒」＝板子在 4.8 秒窗口內驅動了某個機械件（樁的電極電機，或機器人的充電接觸器）。
但 `-15`（`navigationState=1 / result=5`「充電樁電極未抬起」）說明它讀回來的狀態仍然是「沒抬起」。
兩種可能：

1. **電極被驅動但沒到位**（卡住、彈簧壞、限位開關不閉合）→ 硬件；
2. **檢查時序問題**：板子在電極彈出之前就做了檢查 → 可以試「先觸發一次、再回充」。

第 2 種可以馬上驗：連續兩次回充，第二次在第一次「卡嗒」之後立刻發。若第二次能過 `-15`，
就是時序；否則就是硬件。

### 12.4 除錯指令一覽（`1.3.7-snoop`）

| 指令 | 作用 |
|---|---|
| `{"move":{"dir":"dock"}}` | 正常回充（含前置檢查、回調、看門狗） |
| `{"move":{"dir":"undock"}}` | 離樁：停充電 + 串口**前進 257** |
| `{"move":{"dir":"outpile"}}` | 只發原廠 `outChargingPile()`（DIR 248），測板子會不會自己出樁 |
| `{"move":{"dir":"pileup"}}` | 只發 `connectChargingPile()`（DIR 1540，樁上電） |
| `{"move":{"dir":"snoop"}}` | 150 ms 高頻取樣 15 s，抓瞬態 |

---

## 13. 連續兩次回充 + 失敗會說話（`1.3.8-dockreport`，13:20）

### 13.1 排除「時序」假設

連續發兩次 `{"dir":"dock"}`（間隔 9 s）：

```
第 1 次：dock pre 86312 → nav=3 → FAIL -15 (90976)     約 4.5 s
第 2 次：dock pre 97918 → nav=3 → FAIL -15 (2453)      約 4.9 s
```

兩次都是「起來 → 4.5~4.9 秒後 -15」，失敗碼和時長完全一致。
**不是「第一次沒彈出、第二次就好」的一次性時序問題。**

### 13.2 App 不再裝死

舊行為：使用者說「回充電樁」，App 回「好的我這就回去」，然後車一動不動、什麼都不說。
現在 `RobotMove` 多了 `DockReporter` 回調，`MainActivity` 收到後直接在界面說出來：

```java
RobotMove.setDockReporter(new RobotMove.DockReporter() {
    public void onDockFailed(final int code, final String text) {
        log("REPORT dock fail " + code + " " + text);
        ui.post(new Runnable() { public void run() {
            addBubble("回充电桩失败：" + text, false);
            setStatus("回充失败：" + text);
        }});
    }
});
```

實測日誌：

```
MOVE NAV cb FAIL -15 (電極未升起) | ...
MOVE dock end: 導航失敗 -15（電極未升起） | ...
REPORT dock fail -15 電極未升起
```

界面上會出現「**回充电桩失败：電極未升起**」的氣泡 + 狀態列提示。

### 13.3 到此為止的結論

| 層 | 狀態 |
|---|---|
| App 下發 | ✅ 正常（1537 / payload 2） |
| 導航板應答 | ✅ 正常（1280 → nav=3） |
| 任務執行 | ❌ 板子在 4.5 s 後回 `navigationState=1 / result=5` |
| 原因 | 充電樁接駁處電極未抬起（-15）；貼太近時則是 -13 |
| App 能做 | 已經把原因顯示出來、把前置條件補齊、把離樁方向改正 |
| App 不能做 | 電極是樁上的機械件，SDK 沒有讀寫接口（105 個 getter 裡沒有） |

**下一步只能靠人**：看樁的接駁電極是否卡住／彈簧失效／限位開關沒閉合。

---

## 14. 「電極要壓上去才有用」假設（2026-12-02 13:35，待驗證）

使用者提出：**「機器人到達樁、頂上電極才有用」**——我認為這個假設很可能成立，而且能解釋為什麼 `-15` 一直過不去：

1. `-15` 是在 `navigationState==1`（導航規劃）階段報的，也就是**出發之前**就檢查「電極是否抬起」；
2. 如果這個電極本來就是「機器人壓上去才被頂起來」的機械件，那麼出發前它**必然**處於「未抬起」；
3. 於是形成死鎖：**要壓上去才抬起 → 要抬起才允許壓上去**。

原廠其實留了後門，`NavigationTask.connectChargingPile()` 的註釋就寫著：

> 導航  充電樁上電(**手動接駁**)

也就是「人把機器人推到位之後再給樁上電」這條路。

### 14.1 為此新增的 `creep`（手動接駁）

```sh
am broadcast -f 0x20 -a com.dsh.ai.SKILL --es json '{"move":{"dir":"creep"}}'
```

- 低速 **45** 前進，每 300 ms 檢查一次 `getBatteryState()`；
- **一充上電（==3）立刻停**；
- 最多 3 秒（約 10–15 cm），可以反覆按，人盯著隨時能叫停。

### 14.2 驗證方式

- **A（零風險）**：人直接把它推上樁壓住電極，看 `getBatteryState` 是否變成 3；
- **B（半自動）**：對準之後連發幾次 `creep`，看是否在某一段充上電。

若 A 成立 → 這台樁就是「手動接駁」型，導航回充在硬件上不可能成功，App 應該把 `-15` 的處理改成
「提示人 + 低速接駁」，而不是繼續傻等導航板。

---

## 15. 「复用原厂流程 + 直接改 robotLocation」可行性（2026-12-02 13:50）

### 15.1 复用原厂充电流程：可行，但救不了 -15

原厂留了现成的广播入口（`CoreService.java:71` / `:1056`）：

```java
public static final String ACTION_GO_TO_CHARGING = "com.efrobot.action.GO_TO_CHARGING";
...
if (CoreService.ACTION_GO_TO_CHARGING.equals(action)) { goToChargingForce(null, false); return; }
```

實測：

```sh
adb shell am broadcast -a com.efrobot.action.GO_TO_CHARGING
```

用我們 App 的 `snoop`（150 ms 取樣）當狀態探針，抓到：

```
snoop +1960ms nav=3   ← 原廠流程自己起了「充電樁（不依賴地圖）」任務
snoop +6367ms nav=0   ← 4.4 秒後結束
```

**結論：原廠流程走的和我們是同一條任務、同一個結果。**
`-15` 是導航板在 `navigationState=1`（規劃）階段回的 `result=5`，發生在 App 之下，
換誰來發都一樣。複用原廠流程的唯一好處是它會自己用原廠 TTS 說
「充電樁電極未抬起，請幫小胖一下下」——但那句話我們現在也會用氣泡說出來。

### 15.2 直接改 `getRobotLocation`：能改，但沒用

技術上：

```java
IStatus st = RobotState.getInstance(context);   // public static
st.setRobotLocation(-1);                        // public，IStatus 上的方法
```

但這裡有三個坑：

| 坑 | 說明 |
|---|---|
| 進程隔離 | `RobotState` 是**每個進程一份**的本地緩存。我們改的是 `com.dsh.ai` 這份；真正做決策的 `com.efrobot.robot.core` / `robot.services` 有它自己的實例，改不到 |
| 會被覆蓋 | robot.core 每次推 `ROBOT_STATE_INDEX_LOCATION`，我們這份就被寫回去 |
| 改的不是原因 | 導航板根本不看這個欄位；它看的是 MCU 上報的「在樁位」狀態位 |

**所以「直接改參數」只能騙過我們自己的分支判斷，屬於自欺欺人，不能算修復。**

### 15.3 正確做法：不信任滯後欄位（`1.3.10-locguard`，已裝機）

問題的真身是：**串口離樁不經過導航板 → `robotLocation` 會停留在 0（= 在樁上）好幾分鐘**，
於是下一次回充會命中「自認在樁上 → 只上電不導航」那條分支 → 又變成「樁閃一下、車不動」。

修法不是改欄位，而是**用我們自己知道的事實否決它**：

```java
private volatile boolean undockedRecently = false;

// 離樁成功後
undockedRecently = true;

// 回充時
int loc = i("getRobotLocation");
if (loc == 0 && undockedRecently) {
    log0("dock: robotLocation=0 但我們剛離樁 → 當作滯後值，忽略（照常導航）");
    loc = -1;
}
// 真的充上電（batt==3）才恢復信任
```

這樣「離樁 → 回充」這條最常見的連招就不會再被臟值帶偏，
而且不需要偽造任何系統狀態。

---

## 16. 結論：這台樁是「手動接駁」型（2026-12-02 12:51 實測確認）

### 16.1 三組對照實驗

| 條件 | 指令 | `getBatteryState` | 結果 |
|---|---|---|---|
| 人壓上樁、樁未通電 | （只觀察） | 0 | 不充 |
| 人壓上樁、樁通電 | `{"dir":"pileup"}`（= `connect_charging_pile`） | **3** | **開始充電** |
| 已充電中再叫回充 | `{"dir":"dock"}` | 3 | `dock skip: 正在充電`，不重發 |

實測日誌（12:51）：

```
PROBE getBatteryLevel=59  getBatteryState=0  getRobotLocation=-1     ← 壓住了但沒通電
（發 connect_charging_pile）
PROBE getBatteryLevel=59  getBatteryState=3  getRobotLocation=0      ← 充上了
```

12:55 再發一次 `dock`：

```
MOVE dock pre: loc=0 pile=1 nav=0 batt=60/3 ...
MOVE dock skip: 正在充電 batt=3
```

### 16.2 為什麼導航回充永遠不可能成功

```
出發前：板子檢查「充電樁電極是否抬起」 → 未抬起 → -15，不讓走
到位後：機器人壓上去，電極才抬起（實測：壓住 + 上電 = 充電）
```

**死鎖**：要壓上去才抬起 → 要抬起才允許壓上去。

貼在接駁區裡時則是另一個碼 `-13`（距離充電樁太近，接駁沒有起步距離），同樣不讓動。
兩個碼都不會在「電極正常」的前提下出現——換句話說，**這台樁根本沒有自動接駁能力**，
它要的是：人把機器人推上去 → 樁上電 → 充電。

### 16.3 App 最終行為（`1.3.11-manualdock`，已裝機）

| 情況 | 行為 |
|---|---|
| 已在充電（batt=3） | 直接跳過，不重複發命令 |
| `robotLocation==0` 且非剛離樁 | 走原廠「只上電不導航」分支（人已推到位時一條命令就充上） |
| 剛離樁 120 s 內 | 忽略滯後的 `robotLocation==0`，照常導航 |
| 導航失敗 -13 | 前後各退一次重試；仍失敗 → 給樁上電 + 提示人推 |
| 導航失敗 -15（及其他） | **給樁上電** + 氣泡提示「充電樁已通電，把我推到樁上壓住就能充」 |

也就是說：**自動回充試一次 → 失敗就轉「手動接駁」，並且把該做的事說出來。**

### 16.4 建議的人工流程

1. 說「回充電樁」（App 會嘗試一次，然後把樁通電並提示你）；
2. 把機器人推到充電樁上、壓實；
3. 它開始充電（`batt=*/3`，面板會顯示充電中）。

如果將來要恢復「全自動回充」，需要換一台帶**電動接駁電極**的樁（或修好這台的電極機構），
否則軟體層再怎麼改都過不了 `-15` 這關。
