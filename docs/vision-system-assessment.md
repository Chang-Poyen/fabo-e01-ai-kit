# 小胖 Fabo-E01 视觉系统评估（2026-12-02 实机实测）

> 设备：`192.168.22.166:5555`　Fabo-E01 / Android 4.4.2 / 全志 sun9i（A80 八核）/ 2 GB RAM / 10.1" 1280×800
> 方法：`dumpsys`、sysfs、厂家 APK 逆向、**自建 Camera1 探针 APK 实机跑分**、双目取帧 + OpenCV 分析
> 结论先说：**主摄可用、指标达标（640×480@29fps、720p@24fps、5MP 拍照、H.264 录像）；双目只服务厂家的"门检测/充电桩识别"，对外没有接口；整机没有任何人脸/人形识别、跟随、深度或视觉避障能力。**

---

## 一、一句话结论

| 问题 | 答案 |
|---|---|
| 能取到画面吗？ | **能。** 普通第三方 App（非系统签名）实测可开主摄，`640×480@29fps / 720p@24fps / 1080p@13fps`，NV21 预览帧 + 5MP JPEG + H.264 录像全部可用 |
| 升级计划 C4「人形辨识」的 15fps 门槛过了吗？ | **过了。** 640×480 实测 29.2fps，720p 24.2fps，远超门槛 |
| 端上能跑人形/人脸检测吗？ | 能跑轻量级（Haar / HOG / MobileNet-SSD），但 A80 无 NPU，**720p 连续推理不现实**；建议取流回传 5050 GPU |
| 双目视觉能用吗？ | 硬件在（2×640×480 UVC），但**只有厂家视觉库能直取**，Android Camera API 看不到；视差可出，米级深度需先标定 |
| 有现成人脸识别/跟随/避障吗？ | **没有。** SDK 里 `RobotFace` 是"显示表情"，不是识别人脸；避障靠超声/红外，不靠视觉 |
| 集成成本 | 低。AI App 加 `CAMERA` 权限 + Camera1 取流 ≈ 几十行；拍照问答当天可通 |

---

## 二、硬件清单（实机核对）

整机共 **3 个图像传感器**，分属两套完全独立的通路：

| 节点 | 驱动 / ID | 分辨率 | 物理位置（按说明书） | 谁可以访问 |
|---|---|---|---|---|
| `/dev/video0` | UVC `038f:0345` lihappe8 "USB 2.0 PC Camera"（EHCI 1-1.1） | 640×480 RGB24（厂家取流尺寸） | 身体正面「视觉传感器」**左目** | 仅原生 V4L2；**Android Camera API 不可见** |
| `/dev/video1` | 同上（EHCI 3-1.1） | 640×480 RGB24 | 身体正面「视觉传感器」**右目** | 同上 |
| `/dev/video2` | `sunxi_vfe.1` + HAL `camera.kylin.so`（V4L2Camera Module, XSJ） | 预览至 1920×1080；拍照 2592×1936 | 头部「摄像头」（说明书标注 500 万像素 CMOS、2×LED 补光、自动对焦） | **Android Camera API**：相机 App / 聊天 App / 任意第三方 App |

旁证：

- `/data/JHZ/Binocular-Left -> /sys/bus/usb/drivers/uvcvideo/1-1.1:1.0/video4linux`
- `/data/JHZ/Binocular-Right -> /sys/bus/usb/drivers/uvcvideo/3-1.1:1.0/video4linux`
  → 两个 UVC 摄像头就是厂家命名的「左目 / 右目」，插在两条独立 EHCI 总线上，互不抢带宽。
- `camera.cfg`（`/system/etc/camera.cfg`）只配了 `video2` 一路：配置注释为 `ov5640`，`number_of_camera = 1`，`FOV 63.5°(H) × 39.4°(V)`（4:3 方像素推算垂直应约 49°，配置值仅供参考），`25 fps`，AF/变焦/HDR/WB/EV 全开。
- `getenforce = Permissive`，`/dev/video0~2` 权限 `0666` → 想自己直取双目，原生代码即可（但需要 NDK，Mac 上目前没装）。

![双目实时预览](vision/assets/stereo-live.png)

*厂家 DoorDetection 测试 App 的实时双目画面（左/右 640×480），上方是「识别门」输出：`左→ X:0 X:0 dis:0`。*

---

## 三、实测数据（自建探针 APK，非系统 App）

探针源码在 `tools/camprobe/`，装到机器上跑的原始输出：`vision/assets/camprobe-report.txt`

```
getNumberOfCameras() = 1
camera 0: facing=0 orientation=0  <-- OPEN OK
camera 1: open failed (RuntimeException: Fail to connect to camera service)

preview: 1920x1080 1280x720 640x480 320x240
picture: 2592x1936 1600x1200 1280x1024
preview formats: 17(NV21) 842094169(YV12)
focus modes: auto infinity macro fixed
flash=off   focus=auto   wb=auto   fps-range=5000-60000

 640x480   frames=175 in 6001 ms  => 29.2 fps
1280x720   frames=145 in 6000 ms  => 24.2 fps
1920x1080  frames= 78 in 6001 ms  => 13.0 fps
 320x240   frames=178 in 6001 ms  => 29.7 fps

JPEG 1524535 bytes (1489 KB) in 2044 ms -> /sdcard/camprobe_2592x1936.jpg
recorded 5.0 s (prepare 45 ms, stop 58 ms), file=1297889 bytes
```

| 项目 | 实测值 | 备注 |
|---|---|---|
| 预览帧率 | **640×480 → 29.2**；720p → 24.2；1080p → 13.0；320×240 → 29.7 | 两轮重复测，±1 fps |
| 预览格式 | NV21、YV12 | 直接可喂 OpenCV / TFLite |
| 拍照 | **2592×1936 JPEG，1.5–1.9 MB，0.9–2.0 s** | 时间波动来自自动对焦 |
| 录像 | H.264 Baseline，640×480，容器 30.25 fps，2.43 Mbps | 录 5 s 实际得 4.29 s（起录/停录延迟，prepare 45 ms / stop 58 ms） |
| 对焦 | auto / infinity / macro / fixed | 无 continuous-video（设了会 `setParameters failed`） |
| 补光 | `camera.cfg` 配了 on/off/auto/red-eye/torch | 相机 App 没暴露入口，**未实测点灯** |
| 5MP 成色 | 1:1 看细节偏软（FFT 截止 ≈0.35 cyc/px，约合 1.8k px 有效宽度） | 别按 5MP 估远距离识别，实际按 ~1.3–2MP 用 |

![探针实机界面](vision/assets/camprobe-screen.png)

*CamProbe 运行中：右侧 1280×720 实时预览，左侧为逐项测量结果。*

![HAL 相机预览](vision/assets/hal-preview.png)

*系统自带 Camera2（定制版 20250921-30）走 HAL 打开 `video2` 的预览。*

![5MP 样张](vision/assets/photo-5mp.png)

*主摄 2592×1936 样张（缩略）。*

![5MP 1:1 裁切](vision/assets/photo-5mp-1to1-crop.png)

*同一张照片 1:1 裁切：边缘发软、木纹不辨，说明"500 万"更多是插值输出，实际有效细节约 1.8MP 量级。*

---

## 四、厂家视觉栈（逆向结论）

### 4.1 门检测链路（已实测可跑）

- App：`com.efrobot.cam.show`（APK 名 `robot-test-doordetection.apk`，应用名 **DoorDetection**）
- 原生库：`libvisionGetDoor.so`（门检测）、`libvisionCameraUtils.so`（V4L2 取流，支持 **left / right / up 三路**）、`libffmpegutils5.so`
- 三个库都**静态链进了 OpenCV**（core / imgproc / calib3d / features2d / objdetect / video …），本质是传统 CV，不是深度学习
- 点「识别门」会往 `/sdcard/1L.bmp / 1R.bmp …` 落盘调试帧（实测 640×480×24bit）
- 界面输出 `左→ X:0 X:0 dis:0`：左右目各自的门坐标 + 距离，房间内无门时全 0

### 4.2 标定链路

- App：`com.efrobot.cam.calibration`（应用名「**新标定板摄像头参数生成**」，2020 年版）
- 原生库：`libcameraCalibration_25.so`、`libvisionCameraCalibration.so`、`libvisionCameraUtils.so`
- 产物写到 `/camera_params.txt`，并广播 `com.efrobot.robot.upload.CAMERA_PARAMS`
- **现场没找到标定文件**（`/sdcard/camera_params.txt` 不存在），说明这台机器的双目标定参数在私有分区或从未标定

### 4.3 双目质量（对落盘帧做 ORB 匹配）

- 1266 对匹配点，水平视差中位数 **9.6 px**（5.8–13.5 px）
- **垂直错位恒定 ≈6.9 px**（p90 7.5 px）→ 两只相机有装配高度差/轻微旋转，**必须先标定+极线校正**
- 未标定直接 SGBM：有效像素仅 46%，边缘大面积飞点 —— 所以"自己拿双目算深度"这条路，前置条件是标定

![双目原图](vision/assets/stereo-pair.png)

![ORB 匹配](vision/assets/stereo-matches.png)

![未标定 SGBM 视差](vision/assets/stereo-disparity.png)

### 4.4 SDK / 系统里预留的视觉钩子

| 能力 | 入口 | 现状 |
|---|---|---|
| 导航摄像头取流 | `NavigationManager.registerGlobalOnNavigationCameraListener` / `OnNavigationCameraListener` | 只有厂家体系内可用 |
| 相机参数（内参） | `ControlManager.getCameraParams` / `ROBOT_DATA_INDEX_GET_CAMERA_PARAMS` | 有接口，未取值验证 |
| 相机命令 | `CAMERA_ORDER_DOOR / CAMERA_ORDER_DOOR_NAVIGATION / CAMERA_ORDER_CAMERA_OBSTACLE / CAMERA_ORDER_CAMERA_CHARGING / CAMERA_ORDER_CAMERA_CLOSE` | 视觉门导航、视觉避障、视觉充电桩识别的枚举都在 |
| 识别类型 | `CAMERA_IDENTIFY_DOOR`、`CAMERA_IDENTIFY_CHARGING` | 门 + 充电桩两种目标 |
| 立体视觉类 | `com.efrobot.robot.stereovision.StereoVision` | 门检测 App 里引用了该类；SDK 包内未导出公开方法 |
| 远程视频 | `enterVideoService / exitVideoService / getVideoService`、`VIDEO_SERVICE_STATE_REMOTE_CONTROL(_SOS)` | 遥控/远程视频通道存在 |
| 下位机相机数据 | `CustomTaskManager.sendCameraData(int,int,int,int,float[])` | 可把视觉结果发给 MCU |

### 4.5 现状：视觉导航没开

`getHasMap=false`、`navState=0`、`buildMapState=0` —— 没有地图，门导航/到点导航都不会启用；`charging_pile_params.txt` 里是「4 个配置数 + 24 字节 ASCII 充电桩 SN（`E0114704V00120170426`）+ 4 个参数（`-35,22,59,79`）」，说明充电桩视觉识别也是按型号配好、按需触发。

### 4.6 其它视觉相关 App

| 包名 | 作用 | 说明 |
|---|---|---|
| `com.android.camera2` | 定制相机 | 走 HAL，预览/拍照/录像 |
| `com.efrobot.robot.video`（聊天） | 视频通话 | 腾讯 TRTC + IM SDK，`CAMERA` + `RECORD_AUDIO`，视频通话链路是通的 |
| `com.efrobot.cam.show` | 门检测测试 | 见上 |
| `com.efrobot.cam.calibration` | 双目标定 | 见上 |
| `com.dsh.ai`（本项目） | AI 对话 | **目前没有 `CAMERA` 权限，也没有任何取流代码** |

---

## 五、能做什么 / 不能做什么

| 能力 | 结论 | 依据 |
|---|---|---|
| 拍 5MP 照片 | ✅ 可用 | 实测 2592×1936 JPEG |
| 实时取流给自己算法 | ✅ 可用（主摄） | 640×480@29 / 720p@24，NV21 |
| 录像 | ✅ 可用 | H.264 640×480@30，2.4 Mbps |
| 视频通话 / 远程看画面 | ✅ 已有 | 腾讯 TRTC 聊天 App + VideoService |
| 门检测 + 测距（厂家） | ✅ 能用 | 门检测 App 可跑，出 X/dis |
| 充电桩视觉识别（厂家） | ⚠️ 有代码路径，未实测 | `CAMERA_IDENTIFY_CHARGING` + 参数文件 |
| 双目视差/深度（自己做） | ⚠️ 硬件在，需标定 | 垂直错位 6.9px，标定文件缺失 |
| 人脸检测（Haar/TFLite） | ⚠️ 可集成，需自建 | 无现成能力，端上算力有限 |
| 人脸识别（认人） | ❌ 没有 | SDK/APK 里无相关实现 |
| 人形跟随 | ❌ 没有 | 无相关 SDK/服务 |
| 物体识别 / OCR / 二维码 | ❌ 没有 | 需自己接（云端或端上模型） |
| 夜间/红外成像 | ❌ 没有 | 只有可见光 CMOS + 2×LED 补光 |
| 深度相机 / 激光雷达 | ❌ 没有 | 避障是超声 + 红外阵列 |
| 视觉避障 | ❌ 未启用 | 有枚举 `CAMERA_ORDER_CAMERA_OBSTACLE`，但导航未建图 |

### 5.1 马上能做的 7 件事（按投入产出排序）

| # | 用法 | 需要什么 | 工期 |
|---|---|---|---|
| 1 | **拍照问答**：「看看这是什么」「帮我读一下这张纸」→ 5MP 拍一张 → VLM | App 加 CAMERA + HTTP 上传 | 0.5 天 |
| 2 | **迎宾/人形检测**（C4）：720p 取流 → GPU 检测 → 语音问候 + 表情 | 上面 + WSL 推理服务 | 2–3 天 |
| 3 | **远程看画面**：复用 VideoService/聊天 App 的 TRTC 通道，或自建 MJPEG 推流 | 网络打通 | 1–2 天 |
| 4 | **定点拍照/巡逻记录**：定时或收到指令拍 5MP 存本地 + 上传 | App 定时器 | 0.5 天 |
| 5 | **访客登记**（S8）：人脸检测 + 语音问答 + 记录 | 人脸库/比对（可先用 GPU） | 1 周 |
| 6 | **门检测导航**（厂家）：先建图，再用 `CAMERA_ORDER_DOOR_NAVIGATION` | 建图 + 门标记 | 依赖建图 |
| 7 | **充电桩视觉对齐**（厂家）：`CAMERA_IDENTIFY_CHARGING` + 桩参数 | 已配好，需触发验证 | 1 天 |

> 1–4 全部只用主摄 + 现有网络，不碰厂家私有库；5 需要人脸库；6–7 依赖厂家导航链路。

---

## 六、结合升级计划（C4 人形辨识 / S8 访客登记）怎么落地

### 6.1 门槛判定

计划里的判定线是「≥640×480 @ 15fps → 本地轻量检测；否则推 GPU」。

- 主摄 640×480 = **29.2fps**，720p = **24.2fps** → **本地检测在带宽/帧率上完全成立**
- 但 A80 八核无 NPU：MobileNet-SSD(300×300, int8) 预计 3–8fps，Haar 人脸在 640×480 约 5–10fps（需在机实测）
- **建议：取流在端上、推理在 5050。** 端上只做"有没有人/有没有动"的粗筛（Haar 或帧差），命中后把 1 帧 JPEG 推到 GPU 做 YOLO/RT-Detr 精检，2s 内回包完全够

### 6.2 距离-像素换算（HFOV 63.5°，f = W/2 / tan(31.75°)）

| 分辨率 | f (px) | 3m 处人脸(0.16m) | 3m 处全身(1.7m) | 5m 处人脸 | 5m 处全身 |
|---|---|---|---|---|---|
| 640×480 | 517 | 28 px | 293 px | 17 px | 176 px |
| 1280×720 | 1034 | 55 px | 586 px | 33 px | 352 px |
| 1920×1080 | 1551 | 83 px | 879 px | 50 px | 528 px |
| 2592×1936 | 2094 | 112 px | 1187 px | 67 px | 712 px |

- Haar 人脸下限 ~24–30 px → **640×480 只够 3m 内**，3–5m 必须上 720p
- HOG/SSD 人形下限 ~50–80 px 宽 → 720p 在 5m 仍可用
- **推荐工作分辨率 1280×720**（24fps 足够、单帧 NV21 1.38MB）

### 6.3 推荐链路（不改机器人固件）

```
com.dsh.ai（加 CAMERA 权限）
  └ Camera1: setPreviewSize(1280,720) + setPreviewCallbackWithBuffer
       ├ 每 N 帧抽 1 帧 → 端上 Haar/帧差粗筛（<10ms）
       └ 命中 → NV21→JPEG(q70) → POST http://192.168.22.132:8002/vision
                                   WSL: YOLOv8n/RT-DETR → {person:true, bbox, dist}
                                   回包 → TTS「你好呀，我看到你了」+ 表情
```

要点：

1. **不要用 `takePicture` 做触发**：实测 0.9–2.0s（含 AF），赶不上"3m 内 2s 问候"；用预览帧，延迟 <100ms
2. 相机是独占的：聊天 App 视频通话时会占住主摄，`Camera.open()` 要 try/catch 并在失败时降级
3. 4.4 没有运行时权限，`CAMERA` 在 manifest 声明即授权，安装即可用
4. 主摄在待机/面罩打开态会拦动作（日志 `STATE blocked: 面罩是打開的（待機姿態）`），视觉问候别和动作强绑定
5. 若要做「拍照问答」：5MP 拍一张 → 缩到 1280 长边 → 传 VLM（WSL 上跑 DeepSeek-VL 或走 API）→ 回答；这条链路今天就能通

### 6.4 双目怎么用（可选，成本高）

- 只有原生 V4L2 能取（`/dev/video0`、`/dev/video1`，SELinux Permissive，0666）
- 需要 NDK 交叉编译；Mac 上目前**没有 NDK**（`~/Library/Android/sdk` 只有 build-tools/platforms）
- 要先跑标定（厂家标定 App 或自建棋盘格），否则垂直错位 6.9px 会让视差图大面积失效
- 产出价值：门/墙/障碍的米级距离、窄通道通过性 —— 但机器人已有超声+红外，**优先级低于主摄人形检测**

---

## 七、复现步骤（10 分钟）

```sh
D=192.168.22.166:5555

# 1) 硬件/服务核对
adb -s $D shell "dumpsys media.camera | head -12"
adb -s $D shell "for v in /sys/class/video4linux/video*; do echo \$v \$(cat \$v/name); done"
adb -s $D shell "cat /system/etc/camera.cfg | head -40"

# 2) 跑探针（源码在 tools/camprobe，已带 build.sh）
cd tools/camprobe && ./build.sh
adb -s $D install -r build/camprobe.apk
adb -s $D shell "am start -n com.dsh.camprobe/.MainActivity"
sleep 45
adb -s $D shell "cat /sdcard/camprobe_report.txt"

# 3) 看厂家双目门检测
adb -s $D shell "am start -n com.efrobot.cam.show/.MainActivity"
# 点「打开」→ 左右目实时预览；点「识别门」→ 落盘 1L.bmp/1R.bmp

# 4) 系统相机
adb -s $D shell "am start -n com.android.camera2/com.android.camera.CameraActivity"
adb -s $D shell "input keyevent 27"     # 拍照 → /sdcard/DCIM/Camera/
```

> 探针装完记得卸：`adb -s $D uninstall com.dsh.camprobe`

---

## 八、风险 / 坑（按优先级）

| 风险 | 影响 | 对策 |
|---|---|---|
| 主摄独占 | 视频通话/相机 App 占用时取流失败 | `Camera.open()` 失败降级 + 重试；通话期间不做视觉 |
| 5MP 是插值 | 远距离识别精度不及预期 | 按 720p~2MP 规划，别按 5MP 算像素预算 |
| 无 NPU | 端上连续推理掉帧、发热 | 端上只做粗筛，精检回传 GPU |
| 双目未标定 | 自算深度不可用 | 先跑标定 App 或棋盘格标定，再做极线校正 |
| 双目不在 HAL | 普通 App 拿不到 | 需 NDK 原生 V4L2；或只用主摄 |
| 待机态拦动作 | 问候+转头联动会失败 | 视觉输出只走语音/表情，动作单独判断状态 |
| Android 4.4 | 无运行时权限、无 Camera2 完整支持 | 用 Camera1（已验证） |
| 摄像头位置待确认 | 主摄在头部（说明书标注），实测头部转动被待机态拦截、画面未变；`getHeadAngle` 恒为 0（该 getter 未实现） | 解除待机后复测「转头=转视角」 |

---

## 九、交付物

| 文件 | 说明 |
|---|---|
| `docs/vision-system-assessment.md` | 本报告 |
| `tools/camprobe/` | Camera1 探针源码 + `build.sh`（aapt/javac/d8/apksigner，无 Gradle）+ 已签名 `build/camprobe.apk` |
| `tools/camprobe/README.md` | 探针用法 |
| `docs/vision/assets/` | 全部实测截图与原始测量输出 |
