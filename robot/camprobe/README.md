# CamProbe — Fabo-E01 相机探针

一个 17 KB 的小 APK，用来在不 root、不依赖系统签名的情况下，实测机器人摄像头的真实指标：

- Android Camera HAL 暴露了几路相机（本机 = 1 路）
- 支持哪些预览 / 拍照尺寸、预览格式、对焦模式
- 各尺寸下的真实预览帧率（数 `onPreviewFrame` 回调）
- 5MP 拍照的延迟和 JPEG 体积
- H.264 录像是否可用

结果同时显示在屏幕上、写入 `/sdcard/camprobe_report.txt`、并打 `CamProbe` tag 的 logcat。

## 构建

只依赖 Android SDK build-tools + JDK，不需要 Gradle：

```sh
./build.sh          # 产出 build/camprobe.apk
```

脚本会：`javac → d8 → aapt package → zip classes.dex → zipalign → apksigner`（v1 签名，兼容 4.4）。
签名用的 `debug.keystore` 保存在本目录，保证重复构建可覆盖安装。

## 安装 / 运行

```sh
D=192.168.22.166:5555
adb -s $D install -r build/camprobe.apk
adb -s $D shell "am start -n com.dsh.camprobe/.MainActivity"
sleep 45
adb -s $D shell "cat /sdcard/camprobe_report.txt"
adb -s $D uninstall com.dsh.camprobe     # 用完卸掉
```

## 注意

- 全部测完约 40–50 秒（4 个尺寸 × 6 秒 + 拍照 + 录像）。
- 相机是独占的：跑之前先 `am force-stop com.android.camera2`，并确认聊天 App 没在视频通话。
- 设 `FOCUS_MODE_CONTINUOUS_VIDEO` 会触发 `setParameters failed`（本机只支持 auto/infinity/macro/fixed），脚本里已避开。
- 预览需要 SurfaceView；界面右侧的小窗就是 1280×720 的实时预览。
