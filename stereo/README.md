# stereo/ — 双目视觉项目（独立，不跑在 AI 语音 App 里）

目标：把 `/dev/video0`、`/dev/video1` 这对 UVC 双目用起来——先标定，再做深度/视觉里程计。

**为什么独立**：相机被别的 App 占用、崩了不连累对话；采集是纯原生程序，`adb push` 就能跑，不用装 APK。

```
stereo/
├── capture/cap_pairs.c     双路取流 + 时间戳最近邻配对 + 存 PPM
├── capture/build.sh        NDK 编译（ARMv7 / API 19 / 动态链接）
├── tools/board.py          生成 A4 标定板（10×7 方格，25mm）
├── tools/board_*.pdf|png   打好的板子（100% 打印）
├── tools/calibrate.py      双目标定 + 深度误差表 + 没相机也能跑的自检
└── deploy_stereo.sh        同步到 WSL 并自检
```

运行时全部在 WSL：`~/stereo/`（venv、采集图 `pairs/`、`calib.yaml`），仓库里只有源码和标定板 PDF。

> 原理与每一层的解释见 [`docs/stereo-tech-stack.md`](../docs/stereo-tech-stack.md)。

---

## 快速开始（三步）

### 1. 打印标定板

`tools/board_A4_9x6_25mm.pdf`，**A4、100% 实际大小、不要缩放**（打印设置里关掉"适应页面"）。
打完用尺子量一下方格：不是 25.0mm 就记下实测值，标定时用 `--square` 传进去。

### 2. 在机器人上采集（全部在 WSL）

WSL 已经有 adb（`systemctl --user status adb` 常驻）和 NDK（`~/android-ndk-r25c`）：

```sh
ssh -p 12333 poyen@frp-toe.com
cd ~/stereo/capture
ANDROID_NDK_HOME=~/android-ndk-r25c ./build.sh
adb connect 192.168.22.145:5555          # 一台机器人只需连一次
adb -s 192.168.22.145:5555 push cap_pairs /data/local/tmp/
adb -s 192.168.22.145:5555 shell \
  "chmod 755 /data/local/tmp/cap_pairs; rm -rf /sdcard/stereo; \
   /data/local/tmp/cap_pairs /sdcard/stereo/pairs 40 500"
```

采集 20 秒、40 对。**必须拍出透视**，否则焦距解不出来（见下）：

| 秒 | 动作 |
|---|---|
| 0–5 | 板子离机器人 **0.5–0.6 m**，正对镜头 |
| 5–10 | 左右倾斜 **±35°**（像翻书一样左右转） |
| 10–15 | 上下倾斜 **±35°**（像点头一样俯仰） |
| 15–20 | 绕板面旋转 ±40°，同时前后移动 0.5→1.0 m |

每个姿态让板子出现在画面**不同位置**（左上、右下、中间）。板子要完整、手别挡角、别糊。
板子占画面宽度 **≥30%**（每格 ≥20px）。

> **为什么必须斜着拍**：棋盘正对镜头时，焦距和距离是耦合的——同一张图既能解释成
> "长焦+远"也能解释成"广角+近"，标定会解出任意 fx（实测 717 vs 406），基线也跟着错。
> 只有拍出透视，fx 才被唯一确定。脚本会算"边缘比 std"，**>0.05 才算够**。

> 离远也没用：1.5 m 时 25cm 的板子只有 ~78px 宽、每格 9px，角点检测会失败或误检。

采集器自带过滤：两路时间戳差 >33ms（1 帧）的帧对**直接丢弃**，不会存进 `pairs/`。

### 3. 标定（WSL）

```sh
# WSL 里直接拉（不再经 Mac）
adb -s 192.168.22.145:5555 pull /sdcard/stereo/pairs ~/stereo/real_pairs

cd ~/stereo/tools
../venv/bin/python calibrate.py --dir ~/stereo/real_pairs --out ~/stereo/calib.yaml
```

输出：内参 `K1/K2`、畸变 `D1/D2`、外参 `R/T`、**基线 B**、重投影误差、深度误差表，
以及校正后的 `rectified/rect_left.png`、`rect_right.png`、`disparity.png` 供肉眼检查。

---

## 标定结果（2026-12-08，实机）

`~/stereo/calib.yaml`：

| 项 | 值 |
|---|---|
| 可用帧 | 30 / 40 |
| 单目 RMS | L=0.27px  R=0.38px |
| 立体 RMS | **0.34px** |
| fx（左/右） | 428.8 / 419.0（差 **2.3%**） |
| 基线 B | **200.6 mm**（方格实测 24mm；T=[-200.4, 0.8, 8.4] mm，几乎纯 X） |
| 姿态多样性 | 边缘比 std=0.089（>0.05 达标） |
| 校正后极线误差 | 中位 **0.25px**、最大 0.58px |
| 交叉验证 | PnP 距离 vs 视差深度：34 帧，0.649m vs 0.689m，**平均差 6.0%**（最差 12.3%） |

深度误差（B=209mm、fx≈424，原始视差）：

| 距离 | 视差 | 0.5px 误差 | 1px 误差 |
|---|---|---|---|
| 1 m | 85.0 px | 0.6 cm | 1.2 cm |
| 2 m | 42.5 px | 2.4 cm | 4.7 cm |
| 3 m | 28.3 px | 5.3 cm | 10.6 cm |
| 5 m | 17.0 px | 14.7 cm | 29.5 cm |

注意事项：
- 这次棋盘偏小（占宽 12–19%），是靠姿态多样性才标出来的；**再近一点（≥30% 宽）精度会更好**
- 畸变系数偏大（k2≈0.91、k3≈-1.96），边缘区域可能有拟合误差；**用 Q 矩阵走校正链路**，不要直接拿原始视差套公式
- 基线 200.6mm 是按方格 24mm 算的，建议再用尺子量一下两个镜头间距核对
- 深度换算用标定里的 `Q`：`cv2.remap`（R1/P1、R2/P2）→ SGBM 视差 → `cv2.reprojectImageTo3D(disp, Q)`

## 深度验证（用已知距离的棋盘）

```sh
cd ~/stereo/tools
# 棋盘放正前方、量好 1.00 m，程序倒计时 8 秒后自动采 5 对并验证
../venv/bin/python verify_depth.py --capture 5 --truth 1.00

# 或者用已经采好的图
../venv/bin/python verify_depth.py --dir ~/stereo/verify_1m --truth 1.00
```

每帧用两种独立方法算距离：PnP（只用左目内参+棋盘尺寸）和视差（校正后 fx·B/d），
比较两者是否一致、以及和真值的误差。**中位数误差 ≤5%、两法一致性 ≤8% → PASS。**

## 1m 深度验证结果（2026-12-08）

棋盘放在正前方 **1.000 m**（尺子量），采 5 对：

```
PnP 距离:  中位 0.984 m   离散 σ 0.001 m
视差距离:  中位 0.987 m   离散 σ 0.003 m
极线残差 |dy| 中位: 0.31 px
两种方法一致性: 平均差 0.4%（最大 0.7%）
真值 1.000 m → PnP 误差 1.6%   视差误差 1.3%
结论: PASS — 深度可用
```

两种互相独立的方法（单目 PnP vs 立体视差）差 0.4%，说明内参、外参、基线、方格尺寸整条链
是一致的。按这个标定，1 m 处误差约 1.5 cm、3 m 处约 10 cm（见上表）。

## 合成自检（不用相机）

```sh
cd ~/stereo/tools && ../venv/bin/python calibrate.py --selftest
```

用已知 `fx=600px / B=120mm` 的虚拟相机渲染 16 组棋盘图，再跑完整标定流程对答案：

```
recovered: fx=597.6px (+0.4%)  B=119.9mm (+0.1%)
SELFTEST PASS
```

深度误差表（按 B=120mm、fx=600 估）：

| 距离 | 视差 | 0.5px 误差 | 1px 误差 |
|---|---|---|---|
| 1 m | 71.7 px | 0.7 cm | 1.4 cm |
| 2 m | 35.8 px | 2.8 cm | 5.6 cm |
| 3 m | 23.9 px | 6.3 cm | 12.6 cm |
| 5 m | 14.3 px | 17.4 cm | 34.9 cm |

> 真实基线要等标定出来才知道；B 越大精度越好。这张表就是"纯视觉能用在哪"的硬边界：
> **3 m 内 ±13 cm 以内，5 m 外只能当"有东西"。**

---

## 时间戳实测（2026-12-08，见 `robot/v4lsync/`）

- 两路都是 30.0 fps（33.31 / 33.32 ms）
- 最近邻配对偏差：4–16 ms（≤ 半帧），足以支撑 0.2–0.3 m/s 的立体视觉
- 偶发 ~190 ms 离群 → 采集器按 33ms 阈值直接丢帧对
- 1280×720 两路同开只有 12 fps（USB2 带宽），所以固定 640×480@30

---

## 已知边界

- 采集/标定只做几何，不含 VIO/建图；里程计、IMU 融合是下一步
- 没做温漂补偿，机器人在不同温度下标一次就够用
- 已不依赖 Mac：WSL 装了 adb（systemd 用户服务 `adb.service` 常驻）和 NDK r25c，
  采集、编译、拉图、标定全部在 WSL 完成
