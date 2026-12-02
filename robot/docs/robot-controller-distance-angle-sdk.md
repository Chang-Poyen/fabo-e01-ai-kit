# 机器人控制器：距离 / 角度参数与 SDK 逆向

- 对象：Fabo-E01（`192.168.22.166:5555`，Android 4.4.2），下位机 MCU 走 `/dev/ttyS1` @ 115200 8N1
- SDK：`/system/app/robot-test-sdk.apk`（已从实机拉取、反编译：`com.efrobot.library.task.WheelManager`）
- 服务：`/system/app/robot-core.apk`（实机 md5 `1004af46bdd514a8adc3a243791eb4cd`，与 `firmware-patch/apk/robot-core.apk` 完全一致；
  同协议的反编译见 `re/out/robot-core/`，是另一次构建，行号以它为准）
- 结论日期：2026-12-02；**帧格式与里程回读已在实机验证**（§8）

> **版本说明**：现场同时存在三份 robot-core 构建——实机跑的那份（md5 `1004af46…`，与 `firmware-patch/apk/robot-core.apk`
> 相同）、`update.zip` 里的原厂包、以及工作区 `re/out/robot-core/` 的反编译结果。三者**函数顺序不同、行号差约 280 行**，
> 但协议相关代码逐行相同（`WheelTask.java`、`SerialPortWriter.java` 的 `diff` 均为空）。
> **本文行号一律以工作区 `re/out/robot-core/` 为准**（`RobotControlService.java` 在实机那份里要多 +278 行）。
> 另外 `robot-test-sdk.apk`（App 侧 DexClassLoader 加载的 SDK）是**更老的版本**：没有避障重载，
> 回馈监听是 `registerWheelFeedbackChangeListener(OnRobotStateChangeListener)`，不是新版那个 `OnWheelMileageReceiver`。

---

## 0. 结论速览

| 问题 | 结论 |
|---|---|
| 有没有距离相关的 SDK | **有**。`WheelManager.moveToFrontByDistance(distance[, speed])` / `moveToBackByDistance(...)` |
| 有没有角度相关的 SDK | **有**。`WheelManager.moveToLeftByAngle([speed,] angle)` / `moveToRightByAngle(...)` |
| 距离单位 | **毫米（mm）**，帧内 2 字节大端，建议 10~3000 |
| 角度单位 | **度（°）**，帧内 2 字节大端，1~360，原地转身 |
| 速度单位 | 无量纲档位 **0~400**，默认 **200**（`SPEED_MAX=400`、`SPEED_DEFAULT=200`） |
| 谁负责停在目标点 | MCU 按里程停在目标点 —— **但每 500 ms 必须补发同一帧（newTask=0 心跳），否则 ~2 秒就自己停**（实测：1 米指令不补发只走 0.3 米） |
| 能不能读回走了多远 | **能**。`0x0502` 帧回传左右轮计数，**7.03546 count/mm**；SDK 侧 `getWheelFeedback()` / `registerWheelFeedbackChangeListener()` |
| 能不能不用装 App 直接发 | **能**。`/dev/ttyS1` 权限 `crwxrwxrwx`（0666），`adb shell` 就能写；工具见 `robot/eframe.py` |

**一句话**：距离/角度是 MCU 一级指令（265/266/263/264），SDK 只是把 JSON 翻译成这四个码；参数就是 `speed(2B) + distance|angle(2B)`，单位 mm / 度。

---

## 1. 三层结构与调用链

```
App ──► WheelManager.moveToFrontByDistance(1000, 150)          ← SDK 层（robot-test-sdk.apk）
          │  JSON: {"wheel":{"direction":"front_distance","distance":1000,"speed":"150"}}
          ▼
      RobotManager.execute(0, json)  →  Binder: IRobotConnect.executeTask(pkg, RobotMessage{index=0,data=json})
          ▼
      RobotControlService（robot-core）──► WheelTask.parseJson()  ← 协议层
          │  direction=265 → 12 字节 payload + target 3077
          ▼
      SerialPortWriter.processData()  →  FD len payload chk F8 → SerialPort.write(/dev/ttyS1, 115200)
          ▼
      MCU（下位机）：自己按 distance/speed 走到位、自己停 → 回 0x0502 里程帧
```

关键文件（工作区路径）：

| 层 | 文件 | 关键位置 |
|---|---|---|
| SDK API | `re/out/robot-core/sources/com/efrobot/library/task/WheelManager.java` | 58~160 距离/角度方法；204~244 JSON 拼装 |
| SDK 状态回读 | `.../library/RobotManager.java` | 1593 `getWheelFeedback`、1597 `registerWheelFeedbackChangeListener`（工作区这份是**新版**签名 `OnWheelMileageReceiver`；实机 SDK 里是老的 `OnRobotStateChangeListener`） |
| 协议常量 | `re/out/robot-core/sources/com/efrobot/robot/core/task/WheelTask.java` | 15~25 指令码；16~23 距离/角度码 |
| 协议拼包 | 同上 | 104~138 定距；152~162 定角；396~423 `putData` |
| 帧封装 | `.../core/task/SerialPortWriter.java` | 58~73 `processData`、75~88 转义 |
| 串口打开 | `.../core/utils/CompatibleUtils.java` | 60~70 `openSerialPort("/dev/ttyS1", 115200)` |
| 里程闭环 | `.../core/services/RobotControlService.java` | 2040~2080、3216~3229、6736 |

---

## 2. SDK 层：距离 / 角度 API（实机安装版）

`RobotManager.getInstance(ctx).getWheelInstance()` 返回 `WheelManager`：

```java
// 定距（mm）
void moveToFrontByDistance(int distance);
void moveToFrontByDistance(int distance, int speed);
void moveToBackByDistance(int distance);
void moveToBackByDistance(int distance, int speed);

// 定角（度，原地转）
void moveToLeftByAngle(int angle);
void moveToLeftByAngle(int speed, int angle);
void moveToRightByAngle(int angle);
void moveToRightByAngle(int speed, int angle);

// 里程回馈开关（0=关 1=单次 2=连续）
void setWheelFeedBackState(InfraredManager.BACK_STATUS.OPEN_BACK);   // = 1
void setWheelFeedBackState(InfraredManager.BACK_STATUS.CLOSE_BACK);  // = 0

// 标定参数回读（1030）—— 仅新版有，实机那份 SDK 没有这个方法
void executeFeedbackDemarcateParam(int type);
```

新版 SDK（robot-core 内自带的那份）还多了 8 个带避障开关的重载：

```java
moveToFrontByDistanceObstacleAvoidance(int distance, int obstacleAvoidanceState)
moveToFrontByDistanceObstacleAvoidance(int distance, int speed, int obstacleAvoidanceState)
moveToBackByDistanceObstacleAvoidance(int distance, int speed, int obstacleAvoidanceState)
moveToLeftByAngleObstacleAvoidance(int speed, int angle, int obstacleAvoidanceState)
moveToRightByAngleObstacleAvoidance(int speed, int angle, int obstacleAvoidanceState)
```

**实机安装版没有这些避障重载**（已对反编译结果逐条核对），要避障只能走 §7 的位掩码表。

### 参数语义

| 参数 | 类型 | 范围 | 默认 | 说明 |
|---|---|---|---|---|
| `distance` | int | 10~60000（建议 ≤3000） | 无（必填） | **毫米**；代码里没有任何上限校验 |
| `angle` | int | 1~360（`ANGLE_MAX=360`） | 0 | **度**，原地左/右转 |
| `speed` | int | 0~400（`SPEED_MAX=400`） | **200** | `check(speed,400,0)` |
| `obstacle_avoidance` | int | 0/1/2/3 | 2 | 2,3 会触发避障策略（见 §7） |

> `SPEED_DEFAULT` / `SPEED_MAX` 在反编译里显示成 `RobotState.ROBOT_DATA_INDEX_NAVIGATION`(=200) 和 `ROBOT_STATE_INDEX_ULT_MOTOR_UPDATE`(=400)，是编译器内联常量造成的假象，见 `RobotState.java:128`、`RobotState.java:329`。

---

## 3. 协议层：帧与指令码

### 3.1 串口帧（TX / RX 同一套，来自 `SerialPortWriter.processData`）

```
FD  [len_hi] [len_lo]  <payload…>  [checksum]  F8
len      = payload_len + 5           （整帧长度，含 FD…F8）
checksum = (len_hi + len_lo + Σ payload) & 0xFF
转义（len、payload、checksum 一律转义）：FD→FE 7D    F8→FE 78    FE→FE 7E
payload  = [target 2B BE][order 2B BE][body…]
```

对照实机抓包：`fd 00 0e | 0c 05 05 04 18 00 00 00 00 | 40 | f8`
→ len=14=9+5 ✓，checksum `0x00+0x0E+0x0C+0x05+0x05+0x04+0x18 = 0x40` ✓。

target：`3077/0x0C05` 轮子、`3073` 控制（灯/头）、`3075` 超声波、`3079` 导航、`3333` 轮子（备用）。

### 3.2 距离 / 角度四条指令

| order | 名字 | body 布局（BE） | payload 长度 |
|---|---|---|---|
| **265** `0x0109` | 前进定距 | `speed(2) distance(2) newTask(1) 00 00 00` | 12 |
| **266** `0x010A` | 后退定距 | `speed(2) distance(2) newTask(1) 00 00 00` | 12 |
| **263** `0x0107` | 左转定角 | `speed(2) angle(2) newTask(1) 00 00 00` | 12 |
| **264** `0x0108` | 右转定角 | `speed(2) angle(2) newTask(1) 00 00 00` | 12 |
| 257 / 258 / 259 / 260 | 前/左/右/后（不限距） | `speed(2) newTask(1) 00 00 00` | 10 |
| 261 `0x0105` | 停 | 空（4 字节 0） | 8 |
| 272 `0x0110` | 强制停 | 空 | 8 |
| 262 `0x0106` | 单轮自定义 | `lspeed(2) ldir(1) rspeed(2) rdir(1) new(1)` + 3 填充 | 14 |
| 1539 `0x0603` | 里程回馈开关 | `order(1) 00×5` | 10 |

`newTask=1` 表示新任务；**心跳帧 = 同一帧把 newTask 改成 0，每 500 ms 补发一次**（原厂 `TaskManager.TIME_EXECUTE_HEART_TASK = 500`、`WheelTask.setIsNewTask(false)`）。

> ⚠️ 两个会让人以为「指令没生效」的坑（都实测踩过）：
> 1. **payload 长度必须是 12**（body 8）。多补 4 个字节变成 16，MCU 一声不响地丢掉。
> 2. **不补发心跳只走约 2 秒**：1000 mm 的定距指令单发一帧只走 ~300 mm；补发 newTask=0 的同一帧之后走 1011 mm。

现成帧（`robot/eframe.py --dry-run` 生成，可直接写 `/dev/ttyS1`）：

```
前进 1000mm 速度150 : fd 00 11 0c 05 01 09 00 96 03 e8 01 00 00 00 ae f8
后退  500mm 速度150 : fd 00 11 0c 05 01 0a 00 96 01 f4 01 00 00 00 b9 f8
左转   90°  速度150 : fd 00 11 0c 05 01 07 00 96 00 5a 01 00 00 00 1b f8
右转   45°  速度150 : fd 00 11 0c 05 01 08 00 96 00 2d 01 00 00 00 ef f8
停止                : fd 00 0d 0c 05 01 05 00 00 00 00 24 f8
里程回馈 单次       : fd 00 0f 0c 05 06 03 01 00 00 00 00 00 2a f8
```

---

## 4. 单位换算：这是最容易搞错的地方

`RobotControlService.checkEndDistanceSpacing()`（`RobotControlService.java:2042`、`:2062`）是厂家自己写的里程闭环，公式把单位钉死了：

```java
// 距离：两轮位移绝对值之和 ÷ 14.07092  = 已走毫米数
int distanceChange = (int) Math.rint(
    (Math.abs(leftWheelMileage  - leftWheelSpacing)
   + Math.abs(rightWheelMileage - rightWheelSpacing)) / 14.07092d);

// 转角：差速 / 轮距 × 180/π
int turnAngle = (int) Math.abs(Math.rint(
    (((rightWheelMileage - rightWheelSpacing) - (leftWheelMileage - leftWheelSpacing)) * 180)
    / ((7.03546d * this.wheelSpacing) * Math.PI)));
```

由此得到全部标定常数：

| 常量 | 值 | 含义 | 出处 |
|---|---|---|---|
| 里程当量 | **7.03546 count/mm**（0.1421 mm/count） | 编码器计数→毫米，`TRANSCODING_COEFFICIENT` | `RobotControlService.java:303`、`:2042`、`:2062` |
| 轮距 `wheelSpacing` | **447.0 mm**（默认，存 prefs） | 差速转弯半径 | `RobotControlService.java:292`、`:468` |
| 到位阈值（距离） | **50 mm** | 差 ≤50mm 就算到位 | `RobotControlService.java:2044` |
| 到位阈值（角度） | **2°** | 差 ≤2° 就算到位 | `RobotControlService.java:2063` |

反推硬件：`1440 count/rev ÷ 7.03546 ≈ 204.7 mm/rev → 轮径 ≈ 65 mm`（1440 = 360 线编码器 × 4 倍频）。
**注意这是推断**，实测标定方法见 §8.3。

用这组常数可以把里程帧直接翻译成物理量：

```
里程 1000 count  =  142.1 mm
两轮差 100 count =  转角 = 100×180/(7.03546×447×π) = 1.82°
```

---

## 5. 里程回读（距离闭环的反馈源）

### 5.1 帧

MCU → 主机，target `3077`，order **`0x0502`(1282)**，payload 16 字节：

```
0c 05 05 02 | 80 00 80 a1 | 80 00 2c 97 | 00 00 00 00
target order  leftMileage(4B BE)  rightMileage(4B BE)  (保留4B)
```

实机抓包（原样）：

```
0c 05 05 02 80 00 80 a1 80 00 2c 97 00 00 00 00    checksum OK
```

- 厂家解析：`data[4..7]` → 左轮，`data[8..11]` → 右轮，4 字节大端（`RobotControlService.java:3222`）
- **只需要差值**：绝对值带 `0x8000` 前缀（疑似符号位/计数基址），厂家也只用 `当前 - 基线`
- 本机实测：**约 1 Hz 持续上报**，不发任何请求也会有（见 §8.2）

### 5.2 SDK 三种读法

| 方式 | 代码 | 说明 |
|---|---|---|
| 拉取 | `robotManager.getWheelFeedback()` | 返回 `int`（左边那个 4 字节），-999=未就绪 |
| 监听 | `robotManager.registerWheelFeedbackChangeListener(listener)` → `onRobotSateChange(index=158, value)` | **推荐**；index = `ROBOT_STATE_INDEX_WHEEL_FEEDBACK`(158) |
| 校准 | `robotManager.getWheelCalibrationFeedback()` | 1030 标定参数 |

> ⚠️ `WheelManager.getWheelFeedBackCodes(WheelFeedBackCallBack)` 在实机安装版里是**死代码**：`dispatchFeedBack()` 全仓库无调用者（已核对反编译），别用它。

### 5.3 让 MCU 开始/停止上报

```
payload = 0c 05 06 03 [order] 00 00 00 00 00       order: 0=关 1=单次 2=连续
```

MCU 会回一帧 `0c 05 06 03 00 00 00 00 00` 作为应答（实机验证，见 §8.1）。

---

## 6. 厂家自己的闭环（这些参数怎么被用起来）

`RobotControlService` 里有一段**只在工厂标定模式生效**的里程闭环：

```java
// 1) 收到 265/266/263/264 任务组，且 isDemarcate=true
private boolean fixedDistanceClosedLoop(TaskGroup taskGroup) {   // :6736
    ... if (direction==265||266||263||264) { isFixedDistanceClosedLoop = true; ... }
}
// 2) 首次收到 0x0502：记录基线 leftWheelSpacing/rightWheelSpacing，重发任务
// 3) 收到 0x050b（轮子停稳）：算已走距离/角度，差值超过 50mm / 2° 就把「剩余量」再下一次
distanceSpacingTask.moveToFrontByDistance(getDistance() - distanceChange);
distanceSpacingTask.moveToLeftByAngle(200, getAngle() - turnAngle);
```

**要点（很容易踩坑）**：

1. 这套闭环**只对 TaskGroup 生效**（`executeTaskGroup` 路径，`RobotControlService.java:1213`）；SDK 的 `moveToFrontByDistance()` 发的是**单任务**，走 `executeParseTask` → `mTaskManager.executeTask(task)`，**不进入闭环**。
2. 开关是两条广播（都不需要权限）：

```bash
adb shell am broadcast -a com.android.robot.demarcate.PARAMS          # isDemarcate = true
adb shell am broadcast -a com.android.robot.DEMARCATE --ef wheelSpacing 447.0   # 轮距
```

3. 闭环的目的是**修系统误差**：MCU 自己走会短一点，厂家用里程补。所以：
   - 你直接发 265 → 走的是「MCU 原生精度」；
   - 打开 `isDemarcate` → 变成「MCU + 安卓侧里程修正」。
4. `isDemarcate` 一旦为 true，任意一次普通轮子任务都会把 `isFixedDistanceClosedLoop` 置 false（`:1130`、`:1213`），所以闭环是「一次一个任务组」的。

---

## 7. 其它和距离 / 角度有关的控制器参数

### 7.1 避障距离（1537 `WHEEL_BARRIER_ENABLE`）

`WheelTask.setSafeControl(infrared, ultrasonicCheckType, ultrasonic, camera)` 是**位掩码**下发，厂家按运动方向切换：

| 场景 | 红外掩码 | 超声波掩码 | 解出来的探头 |
|---|---|---|---|
| 前进（257/265） | 28 | 513 | 红外 2,3,4 + 超声 1,10 |
| 后退（260/266） | 0 | 16 | 超声 5 |
| 左轮前进 / 右停 | 28 | 897 | 红外 2,3,4 + 超声 1,8,9,10 |
| 右轮前进 / 左停 | 28 | 1539 | 红外 2,3,4 + 超声 1,2,10,11 |
| 左轮后退 / 右停 | 0 | 48 | 超声 5,6 |
| 停止 / 导航 | 0 | 0 | 全关 |

位定义：红外 bit n → 第 n 号；超声波 bit n → 第 n 号（513 = 2^0+2^9）。
出处 `RobotControlService.java:624~760`（`robotSafeCheck`）。

超声波距离阈值：`UltrasonicTask.controlUltrasonicFeedbackByLowerPosition(probe, distance)` 里写死了 `distance < 400` 走短帧，**阈值单位也是 mm**。

### 7.2 角度类参数

| 部位 | 范围 | 默认 | 指令 | 说明 |
|---|---|---|---|---|
| 头部 | 0~240（120=正前） | 120 | 268 动 / 269 停 | `HeadTask.java:20` |
| 翅膀 | 0~110 | 0 | 270 / 271 | `WingTask.java:10` |
| 轮子转向 | 0~360 | 0 | 263 / 264 | 本节主题 |

### 7.3 导航层（带地图）

`NavigationManager.startNavigation(float endX, float endY, float endAngle)` → target 3079(`0x0C07`)，order 1537(`0x0601`)，payload 21 字节 = `type(1) + x(4B float) + y(4B float) + angle(4B float) + 8 字节填充`。
回调 `OnLocationChangeListener.onLocationChange(int, float x, float y, float angle)` 可读当前位姿。
无地图时只有 `goToChargingWithoutMap()` / `outChargingPile()`，**拿不到任意距离/角度**——所以要做「走一米、转九十度」只能靠 §3 的轮子级指令。

---

## 8. 实机验证记录（本次）

### 8.1 下发链路 + MCU 应答

```bash
$ python3 robot/eframe.py -s 192.168.22.166:5555 stop
已下发 13 bytes -> /dev/ttyS1

$ python3 robot/eframe.py -s 192.168.22.166:5555 odom once
已下发 15 bytes -> /dev/ttyS1
```

抓到的 RX 里出现 MCU 对 1539 的应答（只有当我们发过 1539 才出现，不发就没有）：

```
0c 05 06 03 00 00 00 00 00    chk OK
```

→ 证明 **帧格式/转义/校验/target/order 全部正确**，MCU 认了我们的包。

### 8.2 里程帧（0x0502）

6 秒空跑统计（没发任何指令）：

```
3077/1284 (0x0504) 29 帧
3077/1291 (0x050b)  9 帧
3077/1282 (0x0502)  6 帧   ← 里程，约 1 Hz
3075/1281           2 帧   (超声波)
3074/1281           2 帧
3083/1281           2 帧
```

里程帧原文：`0c 05 05 02 80 00 80 a1 80 00 2c 97 00 00 00 00`，静止时数值稳定不漂。

### 8.3 距离/角度实走（已实测，2026-12-02）

用 `robot/eframe.py` 和 `backend/agent/calibrate_walk.py` 实测，里程取自 MCU 自己上报的 `0x0502`：

| 指令 | 实走 | 误差 |
|---|---|---|
| 前进 200 mm @100 | 197.4 mm | -1.3% |
| 后退 200 mm @100 | -203.6 mm | +1.8%（方向正确：266 = 后退） |
| 后退 300 mm @120 | -302.7 mm | +0.9% |
| 前进 300 mm @150 | 303.0 mm | +1.0% |
| 前进 1000 mm @150 | **1011.4 mm** | +1.1% |
| 左转 90° @150 | **89.0°** | -1.1% |
| 前进 1000 mm @150（**不**补心跳） | 300.7 mm | -70% ← 心跳缺失的典型症状 |
| 计时前进 10000 ms @20 | 10000 ms 准时停 | 0（日志 `auto-stop after 10000ms`） |

复现命令（车前方留空）：

```bash
python3 agent/calibrate_walk.py --dist 300 --speed 150     # 指令 vs 实走，直接读串口里程帧
python3 robot/eframe.py -s 192.168.22.166:5555 front 300    # 纯串口，自带心跳补发
```

## 9. 三条用法（按侵入性排序）

### A. 改自己的 App（推荐，最稳）

补丁：`app-ai-chat/docs/patches/distance-angle-1.3.12.patch`（已 `patch -p1` 验证可打、已实测 `build.sh` 编出 APK，现装机版本 1.3.13-distangle）

```bash
cd app-ai-chat && patch -p1 < docs/patches/distance-angle-1.3.12.patch
sh build.sh && adb -s 192.168.22.166:5555 install -r deepseekai.apk   # 现成包：app-ai-chat/deepseekai-1.3.13-distangle.apk
```

补上了：

- `RobotMove.Cmd` 增加 `dist`(mm) / `turn`(°)；`parse()` 认 `{"move":{"dir":"forward","dist":1000}}` 和 `{"move":{"dir":"left","turn":90}}`
- `exec()` 优先串口直驱 265/266/263/264，失败回退 SDK `moveToFrontByDistance` / `moveToLeftByAngle`
- **不再**在 `ms` 到点时补发 stop（定距/定角由 MCU 自己停），改为 `ODOM+250ms` 里程观测日志
- system prompt 增加两条协议，模型才会说「走一米」时给 `dist:1000`

触发：

```bash
adb shell am broadcast -a com.dsh.ai.SKILL --es json '{"move":{"dir":"forward","dist":1000,"speed":150}}'
adb shell am broadcast -a com.dsh.ai.SKILL --es json '{"move":{"dir":"left","turn":90,"speed":150}}'
```

### B. 纯串口（不装任何东西）

`robot/eframe.py`：`front / back / left / right / stop / odom / raw / sniff / decode`，
自带帧编解码、里程换算、`--dry-run` 看十六进制。原理就是直接写 `/dev/ttyS1`（0666）。

### C. 在自己的代码里反射 SDK（不改服务）

```java
Class<?> rm = Class.forName("com.efrobot.library.RobotManager");
Object mgr = rm.getMethod("getInstance", Context.class).invoke(null, ctx);
Object wheel = rm.getMethod("getWheelInstance").invoke(mgr);
rm.getMethod("connectRobotControlService").invoke(mgr);          // 必须先连上服务
wheel.getClass().getMethod("moveToFrontByDistance", int.class, int.class).invoke(wheel, 1000, 150);
wheel.getClass().getMethod("moveToLeftByAngle", int.class, int.class).invoke(wheel, 150, 90);
```

---

## 10. 坑（都是逆向时踩到的）

| # | 坑 | 说明 |
|---|---|---|
| 1 | `check(v,max,min)` 的**下限是空实现** | `Task.java:162`：`if (v < min) { }` —— 负数速度会原样塞进 2 字节字段。别传负数 |
| 2 | `distance` / `angle` **完全不校验** | `WheelTask.parseJson` 里只有 `speed` 走 `check()`，距离/角度直接 `putByte(x,2)`，>65535 会截断 |
| 3 | 老版 `com.efrobot.robot.task.WheelTask`（robot-services 里那份）**单参数重载是坏的** | `moveToFrontByDistance(int distance)` 内部调用 `moveToFrontByDistance(SPEED_DEFAULT, distance)`，参数顺序反了 → 发出去 speed=距离、distance=200。**别用 robot-services 里那份**，用 SDK 的 `WheelManager` |
| 4 | `moveToFrontByDistance()` **不进闭环** | 单任务走 `executeTask`，不经过 `fixedDistanceClosedLoop` |
| 5 | `1539 order=0` 实测**关不掉**上报 | 发 0 之后 0x0502 仍 1 Hz。要用就直接读，别指望开关 |
| 6 | `adb shell cat /dev/ttyS1` 有 **CRLF 污染** | 输出走 pty，`0x0A→0x0D 0x0A`（实测）；`robot/eframe.py` 已做还原 |
| 7 | 串口被 `robot-core` 独占读 | 自己 `cat /dev/ttyS1` 会跟服务的读线程**抢字节**，可能让它丢状态帧。要读就短读，正式做法走 SDK 监听 |
| 8 | `SPEED_DEFAULT/MAX` 反编译残缺 | 显示成 `ROBOT_DATA_INDEX_NAVIGATION` 之类，其实是 200/400 |
| 9 | **不补心跳只走 ~2 秒** | 265/266/257 都一样；1 米指令单发一帧只走 0.3 米。必须每 500 ms 补发 newTask=0 |
| 10 | **payload 多 4 字节 = 无效帧** | body 给 8 时 `frame()` 的 bodyLen 也要给 8（payload 12）；给 12 会拼成 16 字节，MCU 直接忽略 |

---

## 11. 相关文档

- `docs/robot-app-move-logic.md` —— 前后移动逻辑、三入口一条链
- `app-ai-chat/docs/patches/distance-angle-1.3.12.patch` —— 本报告 §9A 的补丁
- `robot/eframe.py` —— 帧工具（发 + 收 + 换算）
- `re/out/robot-core/` —— robot-core 全量反编译（协议代码与实机一致，本文行号以此为准）
