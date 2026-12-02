# Fabo-E01 机器人 — 真实设置（root 提取）

- 设备：`192.168.22.148:5555`，Fabo-E01，Android 4.4.2，kernel 3.4.39
- 平台：**EF Robot「小胖」** 定制固件（30 个 `com.efrobot.*` 套件）
- 提取方式：root shell（`:31337`，`u:r:init_shell:s0`，Permissive）直接读 `/data/data` 与 SettingsProvider

> 结论先说：机器人的“真正设置”不在系统设置界面，而是分散在 3 个 SQLite 库 +
> 一批 SharedPreferences 里。系统 Settings UI 只是其中很小一部分。

---

## 1. 身份 / 序列号（efrobot.db `robot_info` + robot.services `control.xml`）

| 项 | 值 |
|---|---|
| 机器编号 robotNumber | `100000044408` |
| 硬件 ID hyId | `90161011` |
| hyValue（hash） | `128daefcb2db445ba0e823dac17fed91` |
| 整机 SN ultSN | `6722371951528572066eff48` |
| 机械臂 SN armSN | `12e600006064054612e8000060640546` |
| 电机驱动 SN motorDriverSN | `00383638525051170032004f` |
| Android ID（ro.serialno） | `38708c0040101e4e286a` |
| Settings android_id | `430c6a19ace33559` |
| 蓝牙 MAC | `22:22:7E:05:FD:85`（persist 里另有一份 `22:22:00:b8:f7:e7`） |
| idCode | `000000000000` |
| 净化器标识 purifier | `1#2#1#0#0` |
| 版本 mark / channel / legality | `2` / `CH10003` / `0` |
| 白名单版本 | `67`（库内 66 条） |
| 昵称 | `小胖` |
| 密码 / 绑定账号 | 无（`password`、`binding_list` 表为空） |

## 2. 硬件控制参数（robotdata.db → `hardware_control`）

| 参数 | 值 | 含义 |
|---|---|---|
| light_belt | `1` | 灯带开启 |
| wheel_speed | `-1` | 轮速参数未标定（默认） |
| auto_charge | `20` | 自动回充阈值 20% |
| last_shutdown_electric_quantity | `82` | 上次关机电量 82% |
| default_charge_spots_id | `0` | 默认充电点 |
| control_flag | `System` | 控制来源 |
| wheel / left_wheel / right_wheel / head / wing | 空 | 未单独配置 |

## 3. 实时硬件状态（robot.core → `core_config.xml`）

| 项 | 值 |
|---|---|
| 电池电压 batteryVoltageInfo | `27426`（约 27.4V） |
| 电量 electricityInfo / batteryLevelStatusInfo | `147` / `52` |
| 充电状态 batteryChargeStatusInfo | `1`（充电中） |
| 主板功率 mainBoardPowerInfo | `4930` |
| 充电座功率 padPowerInfo | `12546` |
| 投影仪功率 projectorPowerInfo | `1771`，ProjectorState `0` |
| 电机功率 motorPowerInfo | `0` |
| sleep / shut_down / map_state | `false` / `true` / `0` |
| 净化器状态 | `净化器不存在` |
| lastRunTime | `1675465` |

## 4. 语音 / 交互（cn.efrobot.speech）

| 项 | 值 |
|---|---|
| 英文语音模型 SPEECH_MODEL_IN_ENGLISH | `true` |
| 录音 ENTER_RECORD | `true` |
| HCI 模式 IS_HCI | `true` |
| 唤醒词序号 awake_index | `1` |
| 休眠应答序号 sleepanswer_index | `1` |
| qa3_3 | `6` |
| 讯飞设备 ID | `227cc86e8a1e4febeb75f29fcf6f413f8` |
| 默认输入法 | `com.iflytek.inputmethod/.FlyIME` |
| 本地语音库 | 动作 34、表情 40、回答 109、脑筋急转弯 91、问题 109 |
| 休眠时段 | `3` 点开始，`5` 点结束 |

## 5. 投影 / 显示（launcher `control.xml`）

| 项 | 值 |
|---|---|
| projection_btn / all_all_btn | `102` / `103` |
| keystone（梯形校正） | `0` |
| seekBarLuminance（亮度档） | `3` |
| flipVertical / flipHorizontal | `false` / `false` |
| isOpenMasks（遮罩） | `false` |
| start_sleep | `true` |
| OTA_IS_STRAT | `0` |
| modifiedTime | `1768731090000` |

## 6. 系统层（settings.db）

**global**

| key | value |
|---|---|
| adb_enabled | `1` |
| install_non_market_apps | `1` |
| robot_ota | `2` |
| wifi_on / bluetooth_on | `1` / `1` |
| airplane_mode_on | `0` |
| 动画 scale（window/transition/animator） | `0` / `0` / `0` |
| development_settings_enabled | `1` |

**system**

| key | value |
|---|---|
| volume_music / ring / system / voice / alarm / notification | `11 / 5 / 7 / 4 / 6 / 5` |
| screen_off_timeout | `120000` (2 min) |
| screen_brightness | `174` |
| hdmi_output_mode / hdmi_persent | `4` / `25700` |
| accelerometer_coordinate | `default` |
| iflytek_ime_uid | `170713091211221344` |
| com.baidu.deviceid | `C0A0E0A72C83C87BE7A97F27F3ECD71A` |

**persist 属性**

| key | value |
|---|---|
| persist.sys.language / country | `zh` / `CN` |
| persist.sys.hdmimode | `4` |
| persist.sys.nobootmusic | `0` |
| persist.sys.evolver.debuglog | `1` |
| persist.sys.evolver.project / projecttime | `0` / `-1` |

**网络**：wlan0 `192.168.22.148/24`，网关 `192.168.22.1`，DNS `222.222.222.222`、`223.5.5.5`

## 7. 应用白名单（efrobot.db `app_white_list`，66 条）

`com.thestore.hd, com.tmall.mobile.pad, com.taobao.apad, com.suning.pad.ebuy, com.duowan.pad,
com.kugou.playerHD, com.tencent.qqmusicpad, com.efrobot.guests, com.rgsc.jqr.daqingzw,
com.socket.scshd, com.efrobot.guest, com.kwblesdk.BluetoothLeService, com.tencent.minihd.qq,
com.tencent.mm, com.efrobot.compounded.diy, com.efrobot.robot.sdk.jhzspeechsdk,
com.efrobot.percepcore, com.efrobot.testself.test_battery_curve_record, com.hct.lot,
com.push.Youku_PushService, com.mukitech.clouddoctortest, com.huasky.robot,
com.rgsc.jqr.huiruizhiyao, com.youku.phone, com.hct.robot, iHuaze.Robot.Service, ...`

（库内共 66 条，版本号 67，最近更新时间戳 `1768731078xxx`）

## 8. 跳舞 / DIY / 家电

| 模块 | 状态 |
|---|---|
| dance.db | 空；`last_dance=3`，`mask_state=0`，`isDanceContinuous=false` |
| diy_table | 20 个问题 / 20 个回答 / 20 个小场景 / 1 个 itemscene；动作、离线问题为空 |
| household control.db | 家电品牌/型号/AC 值全部为空（未配置家电） |
| 地图/位置/家具 | `location`、`robot_map`、`furniture` 全空（尚未建图） |
| 心跳/服务 | `service.xml` 记录各服务被杀时间；`notification_system` 全是“智能软件/语音/硬件/心跳/情感正常” |

## 9. 隐藏入口（工程 / 工厂）

| 组件 | 说明 |
|---|---|
| `com.efrobot.factorytools/.MainActivity` | 工厂工具 |
| `com.efrobot.servicetest/.MainActivity` | 服务测试 |
| `com.efrobot.robot_test/.OverallTestActivity`、`.BinocularVisionActivity` | 整机/双目测试 |
| `com.efrobot.cam.calibration/.HomeActivity` | 摄像头标定 |
| `com.efrobot.robot_test_procedure/.MainActivity` | 测试流程 |
| `com.efrobot.settings/.activity.SettingActivity` | 机器人设置主界面 |
| `com.efrobot.settings/.activity.FaceActivity` | 表情设置 |

启动示例：`am start -n com.efrobot.factorytools/.MainActivity`


## 10. 套件版本（固件组成）

| 套件 | versionName |
|---|---|
| com.efrobot.settings | `1.3.2025091922` |
| com.efrobot.launcher | `1.3.2025091922` |
| cn.efrobot.speech | `2.0.2025092115` |
| com.efrobot.robot.core | `1.3.2020041115` |
| com.efrobot.robot.services | `1.2.2020120714` |
| com.efrobot.factorytools | `1.0.2020031504` |
| com.efrobot.lower | `1.0.2018011905` |

## 11. 数据位置（root 可直接读写）

| 文件 | 内容 |
|---|---|
| `/data/data/com.efrobot.settings/databases/robotdata.db` | 硬件控制、密码、绑定、系统应答 |
| `/data/data/com.efrobot.robot.services/databases/efrobot.db` | 机器信息、白名单、地图、成员、语言/音调 |
| `/data/data/com.efrobot.robot.core/shared_prefs/core_config.xml` | 实时电池/功率/状态 |
| `/data/data/cn.efrobot.speech/databases/control.db` | 语音命令/应答/表情/问答 |
| `/data/data/com.android.providers.settings/databases/settings.db` | Android 系统设置 |
| `/data/property/persist.*` | 持久属性（语言、HDMI、启动音乐） |

已导出到本目录：`rbot/`（robotdata.db、efrobot.db、core_data.db + prefs）、
`data2/`（speech/household/dance/diy 数据库）、`settings.db`、`robot_settings.txt`。
