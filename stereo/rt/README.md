# stereo/rt — P1 实时双目（视差 → 障碍距离）

```
机器人                                   WSL
stereo_stream.c                          rt_stereo.py
  MJPEG 640x480 双路                        adb shell 拉起
  时间戳最近邻配对  ── 直连 TCP :6000 ──►   解码 → 校正(alpha=-1) → SGBM 640x480
  90KB/对，5-10Hz                           → 地面平面滤除 → 左/中/右障碍距离
```

## 用法

```sh
# WSL（机器人侧程序由 adb 自动拉起）
cd ~/stereo/rt
../venv/bin/python rt_stereo.py --seconds 20 --rate 10 --direct

# 不用 --direct 时走 adb forward（更慢，约 4.5fps）
../venv/bin/python rt_stereo.py --seconds 10 --rate 5
```

每帧一行 JSON：

```json
{"n":73,"fps":7.65,"proc_ms":21.9,"valid_pct":42.9,"obst_pct":2.8,"ground":true,
 "near_m":0.46,"med_m":2.39,"bins":[3.32,1.86,0.46],"skew_ms":9.5,"bytes":90112}
```

| 字段 | 含义 |
|---|---|
| `fps` | 实际处理帧率 |
| `proc_ms` | 单帧处理耗时（解码+校正+SGBM+滤地面） |
| `valid_pct` | 有效视差像素占比 |
| `obst_pct` | 高出地面 >12cm 的障碍像素占比 |
| `near_m` / `med_m` | 障碍的 5% 分位 / 中位距离 |
| `bins` | 左/中/右三档 5% 分位距离 |
| `skew_ms` | 左右帧时间戳偏差 |
| `bytes` | 每对 JPEG 字节数 |

## 实测（2026-12-08，机器人 192.168.22.145）

| 项 | adb forward | 直连 TCP |
|---|---|---|
| 帧率（请求 10Hz） | 4.46 fps | **7.69 fps** |
| 每对字节 | 90 KB | 90 KB |
| 传输吞吐 | ~320 KB/s | **~690 KB/s** |
| 单帧处理 | 17–31 ms | 16–36 ms |
| 有效视差 | ~42% | ~43% |
| 时间戳偏差 | 3–6 ms | 3–10 ms |

**精度**：离线用同一套校正+SGBM 跑 1m 棋盘，中心深度 **0.986 m**（真值 1.000，误差 1.4%）。

## 已知问题

1. **地面滤除还很粗糙**：用下半幅点云拟合地平面再剔除，空房间会正确返回 null，
   但面对大面积平坦地面时偶尔仍把地板边缘算成 0.45m 的"障碍"。下一步用固定相机高度+俯仰角
   做几何地面模型，或用 RANSAC 多迭代。
2. **7.7fps 受传输限制**：2.4G WiFi 重传多（机器人侧 retry 12030 次）。想上 10Hz 可以
   降低 MJPEG 质量（UVC 未必支持）或让机器人只发 320×240（精度会掉一半）。
3. 障碍距离目前是"整幅 5% 分位"，没有跟踪/时域滤波，会有抖动。

## P1 验收（1/2/3m）

```sh
ssh -p 12333 poyen@frp-toe.com
bash ~/stereo/rt/sweep.sh
```

脚本会：检查机器人 → 10 秒倒计时 → 采 24 对（1.2s 间隔）→ 拉回 WSL → 按 PnP 距离
自动分成 1.0/2.0/3.0m 三桶，比 "PnP 参考距离" 和 "立体视差距离"，输出：

```
  1.0m: n= 8  PnP=0.99  视差=1.02  误差=+3.1%  [PASS]
  2.0m: n= 8  PnP=2.01  视差=2.08  误差=+3.5%  [PASS]
  3.0m: n= 6  PnP=3.02  视差=3.18  误差=+5.3%  [PASS]
结论: PASS — 1-3m 误差都在 10% 内
```

判定：三个距离段都有 ≥3 帧、误差 ≤10% → PASS。

### 为什么 3m 不能用棋盘

25cm 的棋盘在 3m 处只有约 **35px 宽、每格 3.5px**，角点检测会失败（实测 1.9m 还能检出，3m 不行）。
3m 档改用**墙面法**：把机器人正对一面平墙、用卷尺量好距离（如 3.00m），跑实时链路读中央区域的深度：

```sh
cd ~/stereo/rt
../venv/bin/python rt_stereo.py --seconds 8 --rate 10 --direct
# 看输出里的 med_m（中央中位深度），和卷尺值比，误差 ≤10% 即通过
```

### 机器人 adb offline 怎么办

机器人 adbd 偶尔会卡住（Android 4.4 老毛病）。用 31337 的 root shell 重启：

```sh
(echo "P=\$(ps | grep /sbin/adbd | grep -v grep | awk '{print \$2}'); kill -9 \$P"; sleep 2) | nc -w 5 192.168.22.116 31337
adb connect 192.168.22.116:5555
```

如果反复 offline，通常是局域网里另一台机器（例如 192.168.22.132）在抢 adbd 的唯一连接槽，
在机器人上临时拒绝它：`iptables -I INPUT -s 192.168.22.132 -p tcp --dport 5555 -j REJECT`。

## 下一步（P1 收尾）

- 用棋盘在 **1/2/3m** 各测一次，确认 `near_m` 误差 <10%
- 地面模型换成"相机高度 + 俯仰角"的固定平面（一次性标定，比每帧 RANSAC 稳）
- 加时域中值滤波，抑制单帧抖动
- 跑通后再进 P2（VO）
