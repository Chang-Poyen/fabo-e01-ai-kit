# Fabo E01（`update.zip`）逆向報告 — 電機 / 蓋子 / 傳感器 系統邏輯

- 分析對象：`update.zip`（917 MB，SignApk 簽名的全量 OTA）
- 目標機型：`Evolver/fabo/fabo:4.4.2/KVT49L/20250921`，Allwinner **sun9i**（`kylin` 板），ARMv7
- 廠商：EF Robot「小胖」系列，30 個 `com.efrobot.*` 套件 + `cn.efrobot.speech`
- 方法：`unzip` 抽 `system/` → `jadx 1.5.1` 反編譯 APK → 交叉比對 `framework.odex / android.policy.odex / services.odex` 的字串與 `init.sun9i.rc`
- 產物：`re/raw/`（原始抽取）、`re/out/`（反編譯源碼）、`re/tools/efrobot_proto.py`（協議收發工具）

---

## 0. 摘要（先看這段）

| 問題 | 結論 |
|---|---|
| 電機怎麼控 | 走 **`/dev/ttyS1` 115200** 自訂二進位幀（`FD … F8`，轉義 + 校驗和），不是標準 Modbus。輪 / 頭 / 翅膀各自有指令碼、速度、角度範圍 |
| 「蓋子」是什麼 | 是 **面罩（mask）**：蓋住機器人臉部螢幕的翻蓋。**不是**電機驅動，而是 **GPIO 按鍵 + `/sys/class/input/inputN/mask_value`** 檢測，硬體層在 `android.policy.odex` 裡被改成廣播 |
| 開 / 關蓋行為差在哪 | 開蓋＝停止運動、燈帶熄滅、終止導航、關閉語音辨識、語音 App 退到後台、進「開蓋模式」（商務版彈**密碼鎖屏**）；關蓋＝回淺睡眠 / 待機、任務中止提示、上報使用時長 |
| 還有第二個「蓋」 | **托盤（tray）**：載物用（≤1 kg）。開托盤＝MCU 主動停止任務、清空任務組、停輪、燈帶 0，且**禁止導航 / 回充** |
| 傳感器 | 16 路超聲波（位圖選探頭）、多路紅外（位圖）、防跌落 3 路、碰撞/過流、輪子懸空、電機電流×4、電池、空氣品質（PM2.5 / 溫濕度 / 異味）、充電樁、投影儀、頭部按鍵、SOS、電源鍵 |
| 協定可重放嗎 | 可以。`re/tools/efrobot_proto.py` 能直接產生可 `printf > /dev/ttyS1` 的位元組流（已用反編譯邏輯對拍） |
| **靠什麼導航** | **不是 WiFi、也不是視覺定位**：主體是 MCU 上的「12 路超聲波聲納 + 輪式里程 + IMU」佔用柵格 SLAM + DWA 規劃；雙目相機只做避障/過門/對樁，WiFi RSSI 只是測試 App。詳見 §14 |

---

## 1. 固件構成

`META-INF/com/google/android/updater-script`：整包 `format system` → 解 `recovery/` + `system/` → 大量 `symlink`（busybox / toolbox / mksh）。`pre-device=fabo`，`post-build=…20250921`。內含 `boot.img`（kernel 3.4.39 + ramdisk）、`boot0_nand.fex`、`env.fex`、`boot-resource.fex`（開機 logo / 動畫）。

重點套件（`system/app`）：

| APK | 作用 |
|---|---|
| `robot-core.apk` | **MCU 通訊核心**（`com.efrobot.robot.core.services.RobotControlService`）+ `com.efrobot.library` SDK |
| `robot-services.apk` | 常駐服務：邏輯仲裁、導航、雲端上報、藍牙/遠端 |
| `robot-speech.apk` | 語音大腦、場景機（ScenesManager）、**開蓋模式場景**、鎖屏密碼 |
| `robot-launcher.apk` | 桌面 / 投影 UI、面罩廣播接收 |
| `robot-test-lower-computer.apk` | **下位機（MCU）指令測試台**，協定常數最完整 |
| `robot-bodycheck.apk` / `robot-factorytools.apk` | 整機自檢 / 工廠老化測試（含行走測試） |
| `robot-test-doordetection.apk`、`libvisionGetDoor.so`、`libfindComDoor.so` | 視覺「門」偵測（地圖門，跟蓋子無關） |

`/system/lib` 另有大量 `libvision*`（避障、相機標定、門偵測）、`libmapOptimize-lib.so`、`libGpioControl.so`（`robot-core` 內建）。

---

## 2. MCU 串口協議

### 2.1 物理層

`com/efrobot/robot/core/utils/CompatibleUtils.java`

```java
case 19: serialPort = manager.openSerialPort("/dev/ttyS1", 115200);   // 主控 MCU
case 22: serialPort = manager.openSerialPort("/dev/ttyS3", 115200);
// 投影儀則相反：19 用 ttyS3，22 用 ttyS1
```

`init.sun9i.rc` 也印證：`chmod 777 /dev/ttyS1 /dev/ttyS3 /dev/ttyS4`（ttyS2 給藍牙，660 bluetooth）。

### 2.2 幀格式（`SerialPortWriter.processData` / `SerialPortReader.notifyListener`）

```
FD | LEN_HI LEN_LO | PAYLOAD … | CHECK | F8
```

| 欄位 | 規則 |
|---|---|
| `LEN` | `len(PAYLOAD) + 5`，等於整幀長度（收端用它做長度校驗） |
| `PAYLOAD` | `TARGET(2B, BE) + DIRECTION(2B, BE) + BODY(N)`，`BODY` 未寫滿補 `0x00` |
| `CHECK` | `(LEN_HI + LEN_LO + ΣPAYLOAD) & 0xFF` |
| 轉義 | `FD→FE 7D`、`F8→FE 78`、`FE→FE 7E`（PAYLOAD、LEN、CHECK 都轉義，只有幀頭 `FD`、幀尾 `F8` 不轉義） |
| 收端 | 長度不符→丟棄並印 `data length error`；校驗錯→`data check error` |

> Java 端 `createDataArray(DATA_PACKET_RESERVE.length + N)`，N 是「BODY 宣告長度」；`DATA_PACKET_RESERVE` 就是 4 位元組標頭。所以查詢類指令（`+4`）實際上會帶 **4 個 0x00 的填充**。

### 2.3 TARGET 一覽（`RobotControlService.onReceiveData` 的分派）

| TARGET | 用途 |
|---|---|
| 3073 `0x0C01` | 控制：燈帶、蜂鳴器、關機、重啟、休眠、托盤狀態、SOS、編號、無線投屏、攝像頭參數、開機原因 |
| 3074 `0x0C02` | 電池 / 充電狀態上報 |
| 3075 `0x0C03` | 空氣品質、超聲波、充電樁 |
| 3076 `0x0C04` | 紅外 |
| 3077 `0x0C05` | **運動（輪/頭/翅膀）+ 電機遙測**（也接受 3333） |
| 3078 `0x0C06` | 下位機固件升級（1793 開始 / 1794 資料 / 1795 結束） |
| 3079 `0x0C07` | 導航 |
| 3080 `0x0C08` | 地圖 |
| 3081 `0x0C09` | 局部資訊 |
| 3082 `0x0C0A` | 定位 |
| 3083 `0x0C0B` | 診斷 |
| 3084 `0x0C0C` | 日誌 |
| 3086 `0x0C0E` | 配置（對時、日誌節點） |

---

## 3. 電機控制

### 3.1 輪子（`WheelTask`，TARGET 3077）

| DIR | 名稱 | BODY | 備註 |
|---|---|---|---|
| 257 | 前進 | `speed:2` `new:1` | speed **0–400**，預設 200 |
| 258 / 259 / 260 | 左移 / 右移 / 後退 | 同上 | |
| 261 | 停止 | — | |
| 272 | **緊急停止** | — | 不經避障設定 |
| 263 / 264 | 左轉 / 右轉（定角度） | `speed:2` `angle:2` `new:1` | angle 0–360 |
| 265 / 266 | 前進 / 後退（定距離） | `speed:2` `dist:2` `new:1` | 閉環：`isFixedDistanceClosedLoop`，靠 1291 回報的速度歸零+里程 1282 判定到位 |
| 262 | 自定義左右輪 | `Lspeed:2 Ldir:1 Rspeed:2 Rdir:1 new:1` | **dir：0=反轉 1=停止 2=正轉** |
| 1537 | 避障參數 | `ir:1 ultType:1 ult:2`（camera 參數只寫日誌、**沒有發**） | 見 §7 |
| 1027 | 查自檢資訊 | — | |
| 1030 | 標定參數回饋 | `type:1` | |
| 1539 | 里程回傳開關 | `is_back:1` | |

`new`（`isNewTask`）：`1` = 新任務；`0` = 「heart」心跳續行（long 動作每 ~? 重發同一幀、不重啟任務）。見 `WheelTask.setIsNewTask()` / `parseJson` 的 `type=heart`。

### 3.2 頭部（`HeadTask`，TARGET 3077）

| DIR | 名稱 | BODY | 範圍 |
|---|---|---|---|
| 268 | 運動 | `speed:1` `angle:1` | speed **0–100**（預設 60）、angle **0–240**（預設 120，`moveToLeft`→0、`moveToRight`→240） |
| 269 | 停止 | — | |
| 1025 | 查角度 | — | 回報 index 10 |

### 3.3 翅膀（`WingTask`，TARGET 3077）

| DIR | 名稱 | BODY | 範圍 |
|---|---|---|---|
| 270 | 運動 | `Lspeed:1 Langle:1 Rspeed:1 Rangle:1` | speed 0–100（預設 30）、angle **0–110**（預設 30） |
| 271 | 停止 | — | |
| 1026 | 查角度 | — | 回報 index 13 / 14 |

### 3.4 主動 / 被動模式（很重要）

`RobotControlService.java:3508-3640`，從 1291 回報的狀態位解出：

- 輪：`data[19]` 的 bit1-2：`00`=?, `01`=主動(馬達出力/鎖位)、`10`=被動(可手動推)、`11`=錯誤
- 頭：`data[19]` 的 bit5-6，同上
- 翅膀：`data[20]` bit0-1（左）、bit2-3（右），同上

對應狀態 index：26/27（輪）、28（頭）、29/30（翅）。被動模式就是「馬達斷力、可以手動擺頭/擺翅」——休眠、搬運、關機前常用。

### 3.5 電機狀態 / 故障 / 遙測（TARGET 3077）

| DIR | 內容 |
|---|---|
| 1283 | **狀態位圖**（`data[4]`）：bit0 保留、`>>1`=左輪、`>>2`=右輪、`>>3`=頭、`>>4`=左翅、`>>5`=右翅、`>>6`=左輪懸空、`>>7`=右輪懸空 → index 18/19/15/16/17/106/107 |
| 1284 | **故障位圖**（`data[4]`）：`&1`=左輪、`&2`=右輪、`&4`=頭+左右雙翅 → 設 **-1**；`&8`/`&16`/`&32`/`&64`/`&128` = 左輪/右輪/頭/左翅/右翅 → 設 **-2**（寫進同樣的 index） |
| 1288 | 遙測：`[4]`左輪方向 `[5]`左輪速度 `[6]`右輪方向 `[7]`右輪速度 `[8]`頭角 `[9]`左翅角 `[10]`右翅角 `[11:12]`左輪電流 `[13:14]`右輪電流 `[15:16]`頭電流 `[17:18]`翅電流 `[19]`運動狀態位 `[20]`錯誤位 |
| 1291 | 週期運動回報：`[4]`左輪方向 `[5]`左輪速度 `[6]`右輪方向 `[7]`右輪速度 `[8]`頭角 `[9]`左翅 `[10]`右翅 `[11-18]`四路電流 `[19]][20]`主動被動位 |
| 1289 | **輪過流**：`1`=過流（立即清任務、停導航、停輪）／`0`=正常／`2`=解除 |
| 1282 | 里程回饋：`[4:7]` 左輪里程、`[8:11]` 右輪里程（4B BE） |
| 1281 | **撞到東西**：清任務、`publish(104,0)`、重設輪避障為全關 |
| 1286 | 輪子標定回饋（12 B） |

### 3.6 其他控制（TARGET 3073，`ControlTask`）

| DIR | 功能 | BODY |
|---|---|---|
| 1538 | 燈帶亮度 | `brightness:1` |
| 1539 | 蜂鳴器音量 | `volume:1` |
| 1540 / 1542 | 關機 / 重啟 | `delay:1`（秒） |
| 1547 | 休眠 | `delay:1`、`wake_min:2` |
| 1548 / 1036 | 無線投屏開關 / 查詢 | `state:1` |
| 1030 / 1031 | 查托盤狀態 / 查 SOS 狀態 | — |
| 1541 / 1029 | 設定 / 讀取機器編號（ASCII） | |
| 1028 | 讀攝像頭參數 | |
| 1290 | 回應開機原因 | `0` |

關機/重啟流程（1540/1542/1547）：MSH 先比對 `shutDownPad`，再 `startActivity(ACTION_REQUEST_SHUTDOWN)` 並帶 `KEY_IS_SHUTDOWN`；休眠還會關投影、關淨化器、`persist.sys.nobootmusic=1`。

---

## 4. 蓋子（面罩）— 完整鏈路

> 注意：這台機的「蓋子」= **面罩**，蓋住臉部螢幕。它**不是**由 MCU 電機驅動，而是機械翻蓋 + GPIO 檢測。托盤（§5）才是載物的另一套。

### 4.1 硬體 → framework

`/system/usr/keylayout/sunxi-keyboard.kl`：

```
key 249   MASK_OPEN
key 250   MASK_CLOSE
key 251   HEADTOUCH        # 拍頭
key 252   MASK_ONPROGRESS  # 2018-03-21 新增「過渡位置」
```

- 內核 `sunxi-keyboard`（GPIO keys）上報 249/250/252 → InputReader 依 `.kl` 轉成自訂 KeyCode。
- `android.policy.odex`（PhoneWindowManager 被改過）字串可證：
  `KEYCODE_MASK_OPEN/CLOSE/ONPROGRESS`、`send KEYCODE_MASK_ONPROGRESS broadcast`、
  `discard KEYCODE_POWER when MASK_CLOSE is true`、`MASK_CLOSE_TIME`、`MASK_FILE`、`/mask_value`、
  `KEYCODE_MASK init mask value doesn't exist!` / `error value 85`。
- 行為：讀 `/sys/class/input/inputN/mask_value` 取得初始狀態（`KEYCODE_MASK` 初始化），之後送廣播
  `android.intent.action.MASK_CHANGED`，extras：`KEYCODE_MASK_OPEN` / `KEYCODE_MASK_CLOSE` / `KEYCODE_MASK_ONPROGRESS`。
- **蓋子關閉時會丟棄電源鍵**（防止蓋著時誤關機）。

### 4.2 狀態語意（兩個座標系，很容易搞混）

| 來源 | 值 | 意義 |
|---|---|---|
| `/sys/class/input/inputN/mask_value`（E01） | `1` | **蓋子關閉** |
| | `0` | **蓋子打開** |
| `RobotMaskManager.getSwitch()`（E01S，新硬體 service `robot_mask`） | `3` / `1` | 開 / 關 |
| `RobotState.getMaskState()`（framework 廣播轉出來的 index **1**） | `0` / `1` / `2` | 關閉 / 過渡 / 開啟 |

`RobotDifferenceManager.getInitMaskStatusByMode()`（speech）：

```java
if (PlatformUtil.whetherE01S()) { ... robotMaskManager.getSwitch() ... }
else if (PlatformUtil.whetherE01()) {
    for (int count = 0; count < 20; count++) {
        File file = new File("/sys/class/input/input" + count + "/mask_value");
        ... 讀第一筆存在的 ...
    }
}
```

`RobotControlService.RobotStateBroadcast`（`RobotControlService.java:6178`）把廣播翻成 index 1，再
`sendBroadcastAsUser("com.efrobot.robot.action.MASK", mask_state)`；**例外**：前景是
`com.efrobot.robot_test` 或 `com.softwinner.dragonfire` 時不轉發（測試模式）。

### 4.3 開蓋（mask open）時各層行為

**robot-core（通訊層）**：只更新狀態 + 廣播。

**robot-speech（場景層）** —— `IdleScene.onEnter()`（`scene/openlid/util/IdleScene.java`），進入「開蓋模式」：

```java
getOutputManager().stopSpeak();                 // 停止 TTS
getFrameWorkSDKHelper().stopWheel();            // 停輪
getSpeechRecognitionApplication().exitNight();
getFrameWorkSDKHelper().exitSpeechModel();
getFrameWorkSDKHelper().setLightBeltBrightness(0);   // 燈帶熄滅
getFrameWorkSDKHelper().reset();
if (getFrameWorkSDKHelper().whetherNavigation())
    getFrameWorkSDKHelper().stopNavigation("开盖停止导航");
getInputEventManager().closeSpeechRecognition(true); // 關語音辨識
```

外加（`ScenesManager` / `MainActivity`）：

- 開機時若蓋子是開的：**先彈密碼鎖屏**（`openLockScreen()`），再進 `HomeIdleScene`/`BusinessIdleScene`
- `MainActivity.changeFocus()`：`maskState==1||2` 且有焦點 → `moveTaskToBack(true)`，把語音 App 藏到後台
- 開蓋 + 正在跳舞 → `DanceScene` 收 MASK 事件直接 `exitModel(BusinessIdleScene.class, 27)`（取消跳舞）
- 影片/繪本/私教場景各自處理 MASK 事件（多數是「暫停並退出」）
- 投影相關：`ProjectionUtil.closeVideo()` 若「關投影熄屏時面罩非關閉狀態」會**重新打開影片**；反之
  `FrameWorkSDKHelper` 記錄「面罩關閉時開投影、播放 1 分鐘無操作即自動鎖定機器人（遠端遙控模式），
  語音控制與拍頭操作失效，關投影後鎖定解除」
- 開蓋狀態下 **`ScreenLockerDialog.dismiss()` 直接 return**：`"开盖状态不可以消失密码"`（密碼鎖不能被關掉）

**robot-launcher**：`RobotStateReceiver` 收 `com.efrobot.robot.action.MASK`，若廣播延遲 > 2 s 會 TTS 抱怨
「哎呀 商用版Launcher关闭面罩广播发送已经超时N秒了」，並記錄 `面罩关闭/过渡位置/开启`。

### 4.4 閉蓋（mask close）時

- speech：`ScenesManager` 判斷「蓋是關著的」，已授權 → 進 `BusinessShallowSleepScene` / `HomeShallowSleepScene`（淺睡眠）；未授權 → 進 `HomeIdleScene` + 夜間模式提示
- `CoreService`（robot-services）：`maskCloseTime` 記錄，下次 `maskState==2` 時算「一次開蓋用了幾分鐘」並上報雲端
  `hardwareReport(this, "mask", robotNumber, useStr)`；同時若導航中且 `newState==0` → 播「本次任務中止」
- 蓋子關閉 → 允許電源鍵、允許投影鎖定流程

### 4.5 商務版「開蓋模式」的密碼鎖（`ScreenLockerDialog`）

- 全螢幕 `TYPE_SYSTEM_OVERLAY(2003)`、`setCancelable(false)`
- 解鎖手勢藏在左上/右上兩個按鈕：`DeblockUtil(2)` → 必須按 **左 → 右** 才會彈出密碼輸入框
- 密碼來源：`content://com.efrobot.settings.common/robotpassword`（`pws_flag='System'` 那筆）
- 錯誤 30 s 冷卻（`errorSurplusTime = 30000`），4 位數
- 進入條件：`maskStatus == "0"`（開蓋）。HomeIdleScene/BusinessIdleScene 依 `@RobotVersion({0,2})` / `{1}` 區分版本

---

## 5. 托盤（tray）— 第二個「蓋」

- 狀態 index **2**：`TRAY_STATE_CLOSE=0`、`TRAY_STATE_OPEN=1`
- MCU 上報：TARGET 3073 DIR **1284**，`data[4]` = 0/1
- 查詢：TARGET 3073 DIR **1030**，回 `data[4]`
- **MCU 上報「開」時 robot-core 直接介入**（`RobotControlService.java:2378`）：

```java
if (trayState == 1) {
    mTaskManager.clearTaskGroup();          // 清空任務組
    mTaskManager.clearHeartTask();          // 清心跳任務
    new ControlTask().setLightBeltBrightness(0);  // 燈帶熄滅
    executeStopTask();                      // 停輪
}
publish(2, trayState, changed);
```

- 功能層懲罰/限制：
  - `FrameWorkSDKHelper.whetherTrayOpen()` → 導航前檢查：「托盤已經打開，無法執行導航任務」
  - 回充：`CoreService.goToChargingWithoutMap()` / `goToChargingForce()` → 「請您將托盤關閉，否則…回不去啦」
  - 家庭影院：`"托盘已打开。不可以进入家庭影院模式"`
  - `RobotControlService` 導航回包：「托盤打開，需要過門，拒絕導航」/「托盤打開，規劃路徑失敗」
  - 語音安撫：「我隻能拿1公斤以下的物品哦」「本次任务结束」
- 雲端上報：`CollectUtil.report(this, "ROBOT_TRAY", "OPEN"/"CLOSE")` + 開合時長
  `hardwareReport(..., "tray", ...)`
- 藍牙/遠端：`BluetoothService` / `SocketService` 在 tray==1 時限制運動指令

> 沒有找到任何「開/關托盤」「開/關面罩」的電機指令（3073 的 DIR 表裡也沒有）。兩者都是**手動機構 + 感測上報**。

---

## 6. 傳感器

### 6.1 超聲波：16 探頭位圖

`WheelTask.setSafeControl(ir, ultType, ultMask, camera)` 的 `ultMask` 是 **2 bytes**，
**bit(N-1) = 第 N 號探頭**。日誌中的組合可以直接對照：

| 場景 | ultMask | 開啟探頭 |
|---|---|---|
| 雙輪前進（同速） | `513` = `0x0201` | 1, 10 |
| 前進但左慢（=右轉） | `1539` = `0x0603` | 1, 2, 10, 11 |
| 前進但右慢（=左轉） | `897` = `0x0381` | 1, 8, 9, 10 |
| 後退（同速） | `16` = `0x0010` | 5 |
| 後退左慢 | `24` = `0x0018` | 4, 5 |
| 後退右慢 | `48` = `0x0030` | 5, 6 |
| 左輪前進 | `897` | 1, 8, 9, 10 |
| 右輪前進 | `1539` | 1, 2, 10, 11 |

超聲波資料回報：TARGET 3075 DIR **1538 / 1025 / 1282**（1282 是「佔用者」打包格式：
`[4]`=探頭數，之後每個探頭 8 bytes，AP 端壓成 4 bytes/探頭轉發給佔用 App）。
另有「原始超聲波」`ROBOT_DATA_INDEX_GET_ORIGINAL_ULTRASONIC = 169`、佔用狀態 170。

### 6.2 紅外：位圖

`WheelTask` 的 `ir` 是 1 byte，**bit N = 第 N 號紅外**：

| 值 | 位 | 意義 |
|---|---|---|
| `28` = `0b00011100` | bit2/3/4 | 前方三路（前左/前中/前右） |
| `64` = `0b01000000` | bit6 | 單側一路（左輪後退/右輪前進時用） |
| `0` | — | 全關（後退時通常全關紅外，只留超聲波） |

紅外資料：TARGET 3076 DIR 1025 / 1281（障礙回報）/ 1282（標籤）；
閾值設定 1539、查詢 1026、初始化 1537、障礙饋參 1538、標籤設定 1540。

### 6.3 防跌落 & 碰撞 & 懸空

| 狀態 | index | 來源 |
|---|---|---|
| 防跌落 左/中/右 | 154 / 155 / 156 | `registerAntiDropChangeListener`（值：1 選中、0 未選中、2 錯誤） |
| 輪子懸空 左/右 | 106 / 107 | TARGET 3077 DIR 1283 bit6/bit7 |
| 撞到障礙 | 104（`HAS_OBSTACLE`） | DIR 1281，值 0 |
| 輪過流 | 140（`WHEEL_INDEX_ELECTRICITY`） | DIR 1289，1=過流 |

> **DIR 1281（3077）的實際動作**（`executeResetTask()`，`RobotControlService.java:1237`）：
> 停掉翅膀/頭/燈帶/輪子的任務組 → 頭若不在 120° 就 **speed=80 回中** → 燈帶亮度歸 0 →
> **雙翅收合到 0°（speed=80）** → 輪停 → 避障參數全關（`setSafeControl(0,0,0,0)`）→ `publish(104,0)`。
> 也就是「被擋住/撞到 → 收翅、頭回正、停輪、關避障」的保護姿態。

### 6.4 電池 / 充電 / 充電樁

| 項目 | index | 說明 |
|---|---|---|
| 電量 % | 3 / 4 | `BATTERY_STATUS_ELECTRIC` / `LEVEL` |
| 充電狀態 | 5 | 0 未充、1 線充、2 涓流、3 正常、4 浮充、5 完成（`BATTERY_STATE_*`） |
| 電壓 | — | `getBatteryVoltage()`（`core_config.xml` 曾見 27426 ≈ 27.4 V） |
| 綁定充電樁 | 119 | `GET_BIND_CHARGING_PILE`，`10000` = 未綁定 |
| 充電樁狀態 | — | TARGET 3075 DIR 1284：`[5]`state `[6]`limit `[7:8]`voltage `[9:10]`electric |
| 是否在樁上 | 111 | `HAD_CONNECTED_PILE` |

自動回充門檻：`robot-services` 從 DB `hardware_control.auto_charge` 讀（預設 20%），
`CoreService.autoGotoChargeBatteryLevel`。UUID 事件：電量 index 4 變化時若 `navigationState==2` 直接停導航；
充電中（chargingState!=0）會關淨化器（`PurifierTask.close()`）。

### 6.5 空氣品質（TARGET 3075 DIR 1281）

`[4]` 溫度（原始 ADC，經 `getRealTemp()` 13 段折線表校正）、`[5]` 濕度、`[6:9]` PM2.5（4B）、
`[10:13]` 保留、`[14:15]` 異味。錯誤碼：`255` / `-1` / `0xFFFF` / >1000 → `RobotState.ERROR(-100000)`。
→ index 6 / 7 / 8 / 9。

### 6.6 其他輸入

| 事件 | index | 說明 |
|---|---|---|
| 拍頭（頭部按鍵） | 0 | `HEADKEY_STATE_UP=0`（抬起）、`AWAKEN=1`（喚醒）、`STOP=2`（停止）。MCU DIR 1283。值 1/2 時**清空任務組、停心跳、停輪、關避障、關淨化器** |
| 電源鍵 | 120 | DIR 1289（3073），`0` = 按下 → 清任務、停輪、關淨化器 |
| SOS 按鍵 | 100 | DIR 1285，`0` = 按下 → 清任務、停輪、關淨化器 |
| 頭部角度 | 10 | DIR 1025 / 1291 |
| 翅膀角度 | 13 / 14 | DIR 1026 / 1291 |
| 輪速 / 方向 | 33 / 34、31 / 32 | DIR 1291 |
| 馬達電流 | 115 / 116 / 117 / 118 | DIR 1288 / 1291，2 bytes 大端 |
| 投影儀狀態 | 11 | DIR 1281（3073）；另有 `ProjectorTask` 走 ttyS3 |
| 淨化器 | 12 / 101 / 105 / 121 | 狀態、工時、風速、關機原因 |
| 地圖 / 導航 | 206 / 304 / 307 / 310 | 位置、迷路、語音提示、建圖狀態 |
| 車輪校準回饋 | 159 | DIR 1286 |
| 電機驅動器版本 / SN | 124 / 125 | 出廠資訊 |
| 超聲波版本 / SN、手臂 SN、頸部版本 | 222/223/123/220/221/223 | 出廠資訊 |

---

## 7. 避障策略（`robotSafeCheck`，`RobotControlService.java:606-760`）

關鍵：**避障參數是「每條運動指令」先發一幀 1537 設定**，不是全域常開。

```
若正在建圖(buildMapState==2) 或 導航中(navigationState!=0) → 不介入（交給導航模組）
若來源是 NavigationTask(1537 開始導航)            → 先把避障全關 (0,0,0,0)
若來源是 cn.efrobot.speech / com.efrobot.robot.test.safe，且 WheelTask.obstacleAvoidance ∈ {2,3}：
    前進(257/265)      → setSafeControl(28, 0, 513, 1)   紅外2/3/4 + 超聲波1,10
    後退(260/266)      → (0, 0, 16, 0)                   超聲波5
    自定義(262)        → 依左右輪方向/速度差 選 20 種組合（見上表）
    條件成立時還會 Thread.sleep(300) 等 MCU 套用
```

`obstacleAvoidance` 等級（`ROBOT_STATE_WHEEL_ULTRASONIC_OBSTACLE_AVOIDANCE_*`）：
`0` 無、`1` 非語音、`2` 語音、`3` 全部。

> 注意 `setSafeControl` 的 `camera` 參數**只寫日誌不進幀**（`WheelTask.setSafeControl` 只 put 了 3 個欄位），
> 想用攝像頭避障得改 MCU 側或補欄位。

---

## 8. 導航 / 充電 / 休眠

TARGET 3079：

| DIR | 功能 |
|---|---|
| 1537 | 開始導航（`NAVIGATION_START`） |
| 3841 / 3842 / 3843 | 暫停 / 繼續 / 停止 |
| 3844 / 3845 | 回充（有地圖 / 無地圖） |
| 3846 | 過門（無地圖） |
| 248 | 出充電樁（`NAVIGATION_OUT_CHARGING_PILE`） |
| 1027 | 標記地圖門 |
| 1543 / 1544 | 門資訊 / 門數量 |
| 1538 / 1539 | 導航控制 / 刪除門 |
| 1540 / 1541 | 連接充電樁 / DWA 控制 |
| 3847 | 停止找樁 |
| 1028 | 查充電樁安全性 |

導航回包 1280（開始：`data[9]` 類型 1=普通 2=充電樁 3=過門 4=DWA 測試）、
1281（結果：成功 / 取消 / 規劃失敗 -1 起點 -2 終點 -3 路徑…）、1284（暫停/繼續）、1285（狀態）。

失敗原因碼（`RobotState`）：`-18` 過不了門、`-200` 無法規劃、`-201` 拿不到樁狀態、`-202` 超聲波標定失敗。

充電樁（TARGET 3075 / `ChargingPileTask`）：`1540` 上樁、`1541` 搜尋、`1542` 設 ID、`1544` 連接設定、
`1545` 燈光、`4081/4082` 連接/斷開、`4083-4087` 燈光開關、`4085` 停止搜尋。

休眠：`ControlTask.sleep(delay, endMin)`（DIR 1547）→ 關投影、關淨化器、`persist.sys.nobootmusic=1`；
蓋子關閉 + 授權 → `BusinessShallowSleepScene`；`IdleScene` 內「開蓋下長按頭 3 秒」→ 3 秒倒數後轉 `HomeShallowSleepScene(reason=51)`。

---

## 9. 「門」≠ 蓋子

`libvisionGetDoor.so` / `libfindComDoor.so` / `robot-test-doordetection.apk` 處理的是**房子裡的門**，
用於導航過門與地圖標門（`NAVIGATION_MARK_DOOR=1027`、`NAVIGATION_MAP_DOOR_INFORMATION=1543`）。
`ROBOT_STATE_INDEX_TRAY=2`、`MASK=1` 才是機器人自己的蓋子。兩者容易被中文「開門/開蓋」混淆。

---

## 10. 工廠 / 測試入口（可直接 `am start`）

| 元件 | 用途 |
|---|---|
| `com.efrobot.factorytools/.MainActivity` | 工廠工具（含老化：`WalkingTestActivity` 120h/300h 行走測試、低電量 15% 停止） |
| `com.efrobot.robot_test/.OverallTestActivity`、`.BinocularVisionActivity` | 整機 / 雙目測試 |
| `com.efrobot.robot_test_procedure/.MainActivity` | 測試流程 |
| `com.efrobot.servicetest/.MainActivity` | 服務測試 |
| `com.efrobot.cam.calibration/.HomeActivity` | 相機標定 |
| `com.efrobot.robot.test.safe` | 安全測試（本包被 `robotSafeCheck` 特許設定避障） |
| `com.softwinner.dragonfire` | Allwinner 硬體測試殼（面罩廣播會被它攔） |

---

## 11. 驗證方式（有 root 就能直接玩）

```sh
# 1) 蓋子狀態（E01：0=開 1=關）
adb shell 'for i in $(seq 0 19); do [ -e /sys/class/input/input$i/mask_value ] && echo input$i=$(cat /sys/class/input/input$i/mask_value); done'

# 2) 看狀態事件流
adb logcat -s RobotControlService | grep -E "面罩状态|托盘|1279|1284"

# 3) 看語音層判定
adb logcat | grep -E "进入开盖|开盖停止导航|托盘已经打开|密码"

# 4) 產生並送出指令幀（例：頭部回中 speed=60 angle=120）
python3 re/tools/efrobot_proto.py head.move speed=60 angle=120
#   -> busybox printf '\xFD\x00\x0F...' > /dev/ttyS1
```

`re/tools/efrobot_proto.py` 已內建指令表、`build()`、`parse()`（可解析嗅探到的幀）：

```sh
python3 re/tools/efrobot_proto.py --list
python3 re/tools/efrobot_proto.py wheel.front speed=150
python3 re/tools/efrobot_proto.py --parse "FD000F0C05010C3C000000000069F8"
```

已對拍範例（與反編譯邏輯一致）：

| 動作 | 幀 |
|---|---|
| 頭部 0°、速度 60 | `FD 00 0F 0C 05 01 0C 3C 00 00 00 00 00 69 F8` |
| 雙輪前進 speed=200 | `FD 00 0F 0C 05 01 01 00 C8 01 00 00 00 EB F8` |
| 查托盤狀態 | `FD 00 0D 0C 01 04 06 00 00 00 00 24 F8` |
| 避障 紅外28+超聲波513 | `FD 00 11 0C 05 06 01 1C 00 02 01 00 00 00 00 48 F8` |

---

## 12. 代碼索引（反編譯位置）

| 主題 | 檔案:行 |
|---|---|
| 幀封裝 / 拆解 | `re/out/robot-core/.../task/SerialPortWriter.java:60`、`SerialPortReader.java:100` |
| 串口選擇 | `.../utils/CompatibleUtils.java:63`（ttyS1/ttyS3） |
| 輪子指令 | `.../task/WheelTask.java` |
| 頭部 / 翅膀 | `.../task/HeadTask.java`、`WingTask.java` |
| 控制 / 托盤查詢 | `.../task/ControlTask.java:25` |
| 電池 | `RobotControlService.java:2541` |
| 空氣 / 超聲波 / 充電樁 | `RobotControlService.java:2735` |
| 紅外 | `RobotControlService.java:2913` |
| 運動 / 遙測 / 故障 | `RobotControlService.java:2945-3720` |
| 托盤/頭鍵/SOS/電源鍵 | `RobotControlService.java:2347-2412` |
| 面罩廣播 | `RobotControlService.java:6178` |
| 避障策略 | `RobotControlService.java:606-760` |
| 蓋子狀態讀取 | `re/out/speech/.../utils/RobotDifferenceManager.java:20` |
| 開蓋模式場景 | `re/out/speech/.../scene/openlid/util/IdleScene.java:100` |
| 鎖屏密碼 | `.../scene/openlid/view/ScreenLockerDialog.java:240`、`PasswordManager.java` |
| 托盤禁令文案 | `.../utils/FrameWorkSDKHelper.java:1217,1526,1613` |
| 托盤上報 | `re/out/services/.../services/CoreService.java:302` |
| 鍵盤映射 | `re/raw/system/usr/keylayout/sunxi-keyboard.kl` |
| 面罩 framework 補丁 | `re/raw/system/framework/android.policy.odex`（字串） |

---

## 13. 未解 / 待實機確認

1. `/sys/class/input/inputN/mask_value` 的實際值域（`0/1` 已確認於 App 邏輯；framework 提到 `85` 這個「error value」，
   疑似另一版硬體或 ADC 語意），需實機讀值確認。
2. `mask_value` 由哪個驅動節點產生（`sunxi-keyboard` 擴充或獨立 GPIO misc 驅動）——本包 kernel 已壓縮，
   字串沒撈到 `mask_value`，需解壓 zImage 或看 `/sys` 實機。
3. 面罩是否真的純手動（無電機）：3073/3077 都沒有對應指令；但 `MASK_ONPROGRESS` 的存在暗示有中間位置，
   若是電動翻蓋，控制電路可能在 MCU 韌體內部（Linux 側只收狀態）。
4. `WHEEL_MOVE_EX` 定距的 `distance` 單位（cm？編碼器脈衝？）需實測，`1027` 自檢回包結構也未完全展開。
5. `robot-speech` 的 `BusinessIdleScene.handleEvents()` 被 jadx 判定為 `Method dump skipped`，
   未完全反編譯（1310 條指令），如需逐鍵行為可用 `jadx --show-bad-code` 或 baksmali 補。

---

## 14. 導航是怎麼做的？（補充：WiFi vs 視覺）

**結論：主定位/建圖 = 超聲波聲納 + 輪式里程計（+ MCU 側 IMU），全局規劃與 DWA 局部規劃都在下位機（MCU）；
雙目視覺只做「避障 / 過門 / 對樁」的輔助與精修；WiFi RSSI 完全沒有參與定位。**

### 14.1 為什麼不是 WiFi

| 證據 | 位置 |
|---|---|
| 唯一跟 RSSI 有關的 App 是測試工具：package `robot_test.efrobot.com.getrssi`，用 achartengine 畫 RSSI 曲線 | `re/out/wifi/`（`getWifiStrength.apk`） |
| `NavigationService` / `NavigationManager` 裡 `wifi|rssi` 命中數 = **0** | grep 結果 |
| 地圖記錄格式只有 (x, y, θ) + 12 個聲納值，沒有任何 AP/BSSID/信號欄位 | `NavigationService.java:2260-2320` |
| `robot-core` 的 `WifiManager` 只用來讀 WiFi 開關/狀態（狀態上報），不取 scan 結果 | `RobotControlService.java:461` |

### 14.2 主定位 = 聲納佔用柵格 SLAM

1. MCU 以「位姿 + 12 路聲納距離」為一筆記錄上報：TARGET **3081** DIR **1281**
   （`data[5:8]`=x float、`[9:12]`=y float、`[13:16]`=θ float、`[21:68]` = SN2…SN13 共 12 個聲納值），
   App 存成 `.opt_map/strNewMap.txt`（`NavigationService.java:2255`）。
2. Android 端再呼叫 **`libmapOptimize-lib.so`** 做離線聲納地圖優化
   （`MapOptimizeOffLine.mapOptimize(filePath, robotNumber, minX, minY, maxX, maxY)`，`NavigationService.java:2528`）。
   該 .so 的符號直接說明演算法：`MLS_Mapping::mSP_map_construct`、`AllSonarZ::CreateSonarCone`、
   `MLS_Mapping::calc_sound_pressure`、`measure_status_desicion`、`map_by_correct_measure`、
   `MAP_GRID / UNIT_GRID / SONAR_RECORD / UNIT_SONAR_INDEX` → **聲納錐模型 + 佔用網格**。
3. 位姿查詢：TARGET 3082（`LocationTask`）`1025 request`，回包 `type==1` 是 (x,y,θ) 浮點；`type==2/3` 代表無座標（未定位）。
   App 只「取用」位姿，不自己算 → **SLAM/定位在下位機**。
4. 沒有雷射雷達：`system/vendor/modules/*.ko` 只有 camera（ov/gc/imx…）、IMU（bma250、bmg160、akm8963、mpu6500、l3gd20）、
   touch、wifi/bt、nand、hdmi；**沒有任何 lidar / laser / tof / radar 驅動**，協議裡也沒有 scan 資料幀。
5. 局部規劃 = DWA（Dynamic Window Approach）：`NAVIGATION_DWA_CONTROL=1541`、`DWA_FRONT/LEFT/RIGHT/BACK/STOP`，
   是 ROS `move_base` 的典型命名，跑在 MCU 上。

### 14.3 視覺（雙目 + OpenCV）做什麼

`StereoVision`（JNI，載入 `libvision*.so`）對外介面本身就是用途清單：

| JNI | 用途 | 結果去向 |
|---|---|---|
| `CollisionAvoidance` / `CollisionAvoidanceGps` | 立體視差求障礙物距離（帶位姿版本） | 丟 `3079/1282` 給導航，或本地停輪 |
| `GetDoor` / `GetDoorNavi` / `GetDoorRevise` | 門的識別、過門時的門中心/角度估算與地圖門修正 | `sendNavigationCameraData(0, 2, …)` → `3079/1282` |
| `GetCharging` / `GetChargingNew` | 回充時辨識充電樁並算對樁偏差 | `sendNavigationCameraData(1, 4, …)` → `3079/1282` |
| `GetCamConfig` / `CalculateRobotCalibPos` / `CalculateRobotCalibTwoAngle` | 雙目標定、外參 | 存 `cameraParams` |

即 `case 0=門 / 1=充電樁 / 2=避障 / 3=導航避障`（`NavigationService.processCameraData()`），
算完 `RobotManager.getCustomTaskInstance().sendCameraData(3079, 1282, type, number, identifyData)`
（`NavigationService.java:1110`）——**視覺是給 MCU 導航的「感知外掛」，不是定位源**。

### 14.4 一句話分工

```
MCU：里程計 + 陀螺 + 12 路超聲波 → 聲納佔用柵格 SLAM / 位姿 (x,y,θ) → 全局規劃 + DWA 局部規劃
Android：拿位姿與網格 → 離線聲納地圖優化（libmapOptimize）→ 地圖/UI/雲端
雙目相機：立體深度 → 避障 / 過門 / 對樁（結果回灌 3079/1282）
紅外 + 防跌落：最後一道安全停輪，不參與定位
WiFi：只有診斷 App，與導航無關
```

---

## 15. 建圖（教它認路）流程與「園區」可行性

### 15.1 建圖 = 有人帶它走一圈（Teach & Repeat，不是自主任務）

| 步驟 | 指令 | 說明 |
|---|---|---|
| 開始建圖 | TARGET **3080** DIR **1537** body `0x00` | `MapTask.startBuildMap()`；`map_state=1` |
| 走場地 | 3077 輪子指令 / 手機遙控 | 同時 MCU 上報 3081/1281（位姿 + 12 路聲納） |
| 結束建圖 | DIR **1537** body `0x01` | `stopBuildMap()`；並觸發 1026 上報環境資訊 |
| 取消 / 編輯 | body `0x02` / `0x03` | `cancelBuildMap()` / `editBuildMap()` |
| 查地圖 | DIR **1027** | 回 3080/1283：`row`、`column`、`unit`(float，每格公尺) |
| 地圖優化結束 | DIR **1028** body `end:4B` | 手機端另可發廣播 `com.efrobot.seivices.OPTIMIZATION` |
| 地圖刪除 | DIR **1538** | `deleteMap()` |

建圖期間額外行為：
- `robotSafeCheck()` 在建圖中直接 return（**不套用輪子避障參數**），所以走的時候要慢。
- `MapImageCollectService` 會同步抓雙目影像（640×480）上傳 OSS — 這就是「帶小胖認識這裡」的視覺樣本。
- 門的位置用 `GetDoor` 記錄（`NAVIGATION_MARK_DOOR`）。

原廠前置條件（`SocketService`，任一不滿足就報「地圖無法建立」）：電量 ≤10、正在充電、
投影開啟、建圖/導航/出樁/接樁中、SOS、跳舞、家庭影院、定時找你、新聞、百科、猜一猜、童話、
影片、音樂、笑話、相聲、拍照、錄影、英文學習、小學課堂、睡前故事、語音播放…，且同時只能一台手機建圖。

> 另外：**開蓋會 `stopWheel()`、開托盤會清任務並停輪**，所以建圖全程要蓋好面罩、托盤歸位。

### 15.2 園區規模的現實評估

| 場景 | 是否可行 | 原因 |
|---|---|---|
| 單層辦公室 / 展廳（走廊 ≥1.2 m、家具固定） | 可行 | 聲納有足夠回波，里程漂移可接受 |
| 大廳中央空地 / 玻璃幕牆 / 欄杆 / 窗簾 | 差 | 超聲波無回波或穿透，地圖會爛；玻璃幾乎隱形 |
| 多層樓 | 不可行 | 單層 2D 柵格，無電梯/樓層概念 |
| 室外 / 半室外 | 不建議 | 無 GPS、無雷射、無防水；地面材質與人群干擾聲納 |
| 整個園區多棟 | 不可行 | 無閉環能力的大尺度純里程+聲納會漂到無法導航 |

### 15.3 若一定要園區級自主移動

1. **分段小地圖**：只建關鍵區段（前台↔展廳↔會議室），地圖以充電樁為原點，換樁/大搬家具就重畫。
2. **繞過原廠導航自己做**：規避 3078/3079 的高層邏輯，直接用 3077 差速輪指令（`WheelTask.customMove`）
   + 1291 速度/1292 里程回饋做閉環，外掛雷射或深度相機自建 SLAM/代價地圖；
   機器人本體已具備差速輪 + 編碼器 + 12 路聲納，硬體上夠用，但安全層（防跌落 154-156、紅外、
   超聲波、SOS、撞擊 1281）要自己接。
