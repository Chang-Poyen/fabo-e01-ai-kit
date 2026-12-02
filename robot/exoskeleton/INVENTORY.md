# 外骨骼清單（Fabo E01 / 實測）

> 由 `gen_inventory.py` 生成：`probe-latest.txt`（105 項實測）+ `sdk-api.json`（SDK 能力面）。

> 所有動作都走 App 的 `com.dsh.ai.SKILL` 廣播通道（`exo.sh`），不依賴已停服的廠商雲端。


## 1. 可控執行器（已接線並實測）

| 部件 | 技能 | SKILL JSON | 底層通道 | 狀態 |
|---|---|---|---|---|
| 輪子 ×2（差速） | `walk` | `{"move":{"dir":"forward|back|left|right","speed":20-200,"ms":300-5000}}` | 串口 T_WHEEL=3077 / DIR 257前 260後 258左 259右；停 261 | ✅ 實測：輪速回報 dir=2，車體前後移動 |
| 全停 | `stop` | `{"move":{"dir":"stop"}}` | 3077/261 + SDK stop() | ✅ |
| 頭部 | `head` | `{"act":{"part":"head","dir":"left|right|center|nod|shake","angle":0-240,"ms":800}}` | 串口 3077 / DIR 268（body=[speed,angle]）、停 269 | ✅ 實測：點點頭、右轉 |
| 翅膀 ×2 | `wing` | `{"act":{"part":"wing","dir":"up|down|wave","ms":1200}}` | 串口 3077 / DIR 270（body=[Lspeed,Langle,Rspeed,Rangle]）、停 271 | ✅ 實測：挥手 |
| 燈帶 | `led` | `{"act":{"part":"led","brightness":0-100}}` | 串口 T_CONTROL=3073 / DIR 1538（body=[亮度]） | ✅ 實測：亮度 60 |
| 充電樁（回） | `dock` | `{"move":{"dir":"dock"}}` | SDK NavigationManager.goToChargingWithoutMap()（紅外引導，無地圖） | ✅ 實測：navState 0→3、輪子轉動 |
| 晚安關機 | `shutdown` | `{"act":{"part":"power","dir":"off"}}` | 先 connectChargingPile + 回樁，偵測到充電（batteryState=3）→ 發 ACTION_REQUEST_SHUTDOWN | ✅ 實測：廣播可真的關機 |
| 充電樁（離） | `undock` | `{"move":{"dir":"undock"}}` | stopChargingPile() + disconnect() 解鎖，再串口後退 2.5s 退出樁面 | ✅ 實測：停充電後輪子恢復轉動並離開樁面 |

## 2. 可讀狀態 / 傳感器（實測值）


### 電源 / 電池

| getter | 實測值 |
|---|---|
| `getBatteryLevel` | `85` |
| `getBatteryState` | `3` |
| `getBatteryVoltage` | `28077` |
| `getElectric` | `156` |
| `getMainBoardPower` | `4936` |
| `getMotorPower` | `0` |
| `getPadPower` | `12546` |
| `getRobotStateWheelElectricity` | `2` |

### 輪子（驅動）

| getter | 實測值 |
|---|---|
| `getLeftWheelActivePassiveState` | `0` |
| `getLeftWheelDirection` | `0` |
| `getLeftWheelMotorElectricity` | `50` |
| `getLeftWheelSpeed` | `0` |
| `getLeftWheelState` | `-2` |
| `getLeftWheelSuspendState` | `0` |
| `getRightWheelActivePassiveState` | `0` |
| `getRightWheelDirection` | `0` |
| `getRightWheelMotorElectricity` | `50` |
| `getRightWheelSpeed` | `0` |
| `getRightWheelState` | `-2` |
| `getRightWheelSuspendState` | `0` |
| `getSettingWheelsState` | `true` |
| `getWheelCalibrationFeedback` | `-10000`（未上報） |
| `getWheelFeedback` | `-10000`（未上報） |

### 頭部

| getter | 實測值 |
|---|---|
| `getHeadActivePassiveState` | `0` |
| `getHeadAngle` | `0` |
| `getHeadKeyState` | `0` |
| `getHeadMotorElectricity` | `16` |
| `getHeadState` | `0` |

### 翅膀（左右）

| getter | 實測值 |
|---|---|
| `getLeftWingActivePassiveState` | `0` |
| `getLeftWingAngle` | `0` |
| `getLeftWingState` | `0` |
| `getRightWingActivePassiveState` | `0` |
| `getRightWingAngle` | `0` |
| `getRightWingState` | `0` |
| `getWingMotorElectricity` | `16` |

### 面罩 / 托盤 / 按鍵

| getter | 實測值 |
|---|---|
| `getBootUpReason` | `-10000`（未上報） |
| `getMaskState` | `0` |
| `getMaskStateSwitch` | `1` |
| `getPowerKeyState` | `-10000`（未上報） |
| `getSosKeyState` | `-10000`（未上報） |
| `getTrayState` | `-10000`（未上報） |

### 環境傳感器

| getter | 實測值 |
|---|---|
| `getHumidity` | `16` |
| `getInitInfraredState` | `0` |
| `getPeculiarSmell` | `33` |
| `getPm2_5` | `22` |
| `getTemperature` | `25` |
| `getUltSN` | `6722371951528572066eff48` |
| `getUltVersion` | `E01_UR04S00220170526` |

### 充電樁

| getter | 實測值 |
|---|---|
| `getBindChargingPile` | `14489147` |
| `getChargingPileDate` | `_-10000_-10000` |
| `getChargingPileElectric` | `0` |
| `getChargingPileFrequency` | `-10000`（未上報） |
| `getChargingPileId` | `dd163b` |
| `getChargingPileLimit` | `0` |
| `getChargingPileNum` | `-10000`（未上報） |
| `getChargingPileSN` | `dd163b` |
| `getChargingPileVersion` | `E0114704V00120170426` |
| `getChargingPileVoltage` | `0` |
| `getHasConnectedPile` | `1` |

### 投影儀

| getter | 實測值 |
|---|---|
| `getProjectorBluePlus` | `-10000`（未上報） |
| `getProjectorFactoryInfoAndVersion` | `ERR`（未上報） |
| `getProjectorGreenPlus` | `-10000`（未上報） |
| `getProjectorHotCloseTime` | `-1` |
| `getProjectorPower` | `1793` |
| `getProjectorPrepareComplete` | `1` |
| `getProjectorRedPlus` | `-10000`（未上報） |
| `getProjectorState` | `0` |
| `getProjectorState3dModel` | `-10000`（未上報） |
| `getProjectorTemperatureState` | `0` |

### 淨化器

| getter | 實測值 |
|---|---|
| `getPurifierFanSpeed` | `-10000`（未上報） |
| `getPurifierState` | `2` |
| `getPurifierWorkTime` | `0` |

### 導航 / 地圖

| getter | 實測值 |
|---|---|
| `getBuildMapState` | `0` |
| `getDanceState` | `0` |
| `getMapState` | `0` |
| `getNavigationScene` | `0` |
| `getNavigationState` | `0` |
| `getRobotLocation` | `0` |

### 系統 / 版本

| getter | 實測值 |
|---|---|
| `getArmSN` | `12e600006064054612e8000060640546` |
| `getArmVersion` | `E0100100V01920170726` |
| `getRobotName` | `小胖` |
| `getRobotNumber` | `null`（未上報） |
| `getRobotVersion` | `1` |
| `getSpeechModel` | `-1` |
| `getSpeechModelTiming` | `0` |
| `getUpdateCurrentState` | `-10000`（未上報） |
| `getVersionLegality` | `1` |
| `getVideoService` | `0` |

### 其他

| getter | 實測值 |
|---|---|
| `getDiyState` | `0` |
| `getLastPackageName` | `com.dsh.ai` |
| `getLinuxSaveNumber` | `B0579W00009` |
| `getMotorDriverSN` | `00383638525051170032004f` |
| `getMotorDriverVersion` | `E01MOT04V45220170606` |
| `getOldChargingPileVersion` | `-10000`（未上報） |
| `getPublicKey` | `UNKNOWN`（未上報） |
| `getRobotDiagnosisCmdOnOff` | `-10000`（未上報） |
| `getRobotMD5State` | `-10000`（未上報） |
| `getRobotMemberCountDownTime` | `-9223372036854775808` |
| `getRobotMemberState` | `-1` |
| `getRobotTimeDifference` | `0` |
| `getRobotUpLoadPath` | `UNKNOWN`（未上報） |
| `getRobotUpLoadPathPrepare` | `-10000`（未上報） |
| `getRobotUpLoadSwitchState` | `-10000`（未上報） |
| `getToken` | `UNKNOWN`（未上報） |

## 3. 尚未接線 / 待開發（SDK 已有接口）

- **投影儀**（`ProjectorManager`）：open/closeProjector、changeBrightness/Contrast/ColorTemp/Resolution、horizontalLeftOverturn、getProjectorPower/State/TemperatureState、3D 模型切換
- **淨化器**（`PurifierManager`）：open/close/setFanSpeed/resetRunTime、getPurifierState/FanSpeed/WorkTime
- **托盤**（`getTrayState`）：實測 -10000（此機型未接或未上報）
- **超聲波避障**（`UltrasonicTaskManager`）：startInitUltState / controlUltrasonic / checkMoveByUltrasonic（回調式）
- **紅外測距陣列**（`InfraredManager`）：getInfraredInitParams / ThresholdParams / registerGetInfrareParamsListener
- **安全檢查**（`SafeCheckManager`）：initSafeCheckState（回傳 SafetyCheckModel）
- **地圖 / 建圖**（`NavigationManager / getBuildMapState`）：目前 hasMap=false、沒建過圖；建圖後 goToCharging 可用
- **舞蹈 / 表情**（`DanceManager`）：dance 動作組（enterDance/exitDance）
- **語音組 / 分組控制**（`SpeechGroupManager / GroupManager`）：多機聯動（本機單台，暫不需要）

## 4. 串口協議（/dev/ttyS1，Fabo E01 MCU）

```
FD | LEN_HI LEN_LO | TARGET(2B) DIR(2B) BODY(N, 補0) | CHECK | F8
CHECK = LEN_HI+LEN_LO+sum(payload) & 0xFF；0xFD/0xF8/0xFE 需轉義為 FE 7D / FE 78 / FE 7E
```

| TARGET | 用途 | DIR 碼 |
|---|---|---|
| 3077 `T_WHEEL` | 輪 / 頭 / 翅 / 避障 | 257前 258左 259右 260後 261停 272急停 262差速 263/264定角轉彎 268頭 269頭停 270翅 271翅停 1537避障 |
| 3073 `T_CONTROL` | 燈帶 / 蜂鳴 / 電源 | 1538 燈帶亮度 |
| 3079 `T_NAV` | 原廠導航（高層） | 未逆完 |
| 3080 `T_MAP` | 建圖 | 1537（0開始/1結束/2取消/3編輯） |

驗證過的幀：前進 `FD 00 0F 0C 05 01 01 00 96 01 00 00 00 B9 F8`、停 `FD 00 0D 0C 05 01 05 00 00 00 00 24 F8`。


## 5. SDK 能力面（反射可調）

| 管理器 | 方法數 | 代表性方法 |
|---|---|---|
| `WheelManager` | 30 | customLeftWheel, customRightWheel, executeAngleTask, executeDistanceTask, executeFeedBack, executeSingleWheelTask |
| `HeadManager` | 12 | executePositionTask, executeTask, moveLeft, moveLeft, moveRight, moveRight |
| `WingManager` | 14 | executeDoubleWingTask, executeTask, moveDown, moveDown, moveToByAngle, moveToByAngle |
| `ProjectorManager` | 21 | change3D2DModel, changeBluePlus, changeBrightness, changeColorTemp, changeContrast, changeGreenPlus |
| `PurifierManager` | 8 | close, executeTask, open, query, resetRunTime, setFanSpeed |
| `InfraredManager` | 24 | executeInfraredTask, executeInitInfrared, executeSetInfraredTask, format, setInfraredThreSholdData, setInfraredThresholdFeedBack |
| `UltrasonicTaskManager` | 7 | checkMoveByUltrasonic, controlUltrasonic, sendByteData, startInitUltState |
| `SafeCheckManager` | 4 | initSafeCheckState, sendByteData |
| `NavigationManager` | 75 | OnMarkDoor, connectChargingPile, continueNavigation, deleteDoor, deleteMap, executeMapTask |
| `ChargingPileManager` | 23 | bindChargingPile, connect, disconnect, disconnect, executeOrder, executeOrder |
| `ControlManager` | 12 | reboot, rebootPower, rebootPower, setLightBeltBrightness, setRobotNumber, shutDown |
| `DanceManager` | 7 | dance, dance, reset, stop |
| `SpeechGroupManager` | 7 | execute, execute, reset, stop |
| `GroupManager` | 11 | execute, execute, execute, removeAllListener, removeListener, reset |
| `CustomTaskManager` | 18 | format, putByte, putByte, putByte, sendByteData, sendCameraData |
| `DiagnosisCmdManager` | 4 | diagnosisCmdOnOff, sendByteData |
| `ConfigManager` | 4 | sendByteData, setLogUpload |

`RobotManager` 另有 105 個狀態 getter、49 個動作/設置方法（完整清單見 `sdk-api.json`）。


## 6. 工具

```sh
./exo.sh probe                 # 105 項狀態
./exo.sh walk forward 120 1000 # 前進 1s
./exo.sh head nod              # 點頭
./exo.sh wing wave             # 揮手
./exo.sh led 70                # 燈帶
./exo.sh dock                  # 回充電樁
./exo.sh stop                  # 全停
```

給 Agent 用的 function schema 在 `capabilities.json`（可直接餵 function calling）。

