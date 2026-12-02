# robot/ — 本体能力（怎么让它真的动）

这一层不碰对话，只管「**把字节送到下位机**」和「**怎么读它的状态**」。
全部走两条路：App 的 `com.dsh.ai.SKILL` 广播（需要 App 在跑），或直写串口 `/dev/ttyS1`（有 adb 就够）。

---

## 目录

| 路径 | 是什么 | 怎么用 |
|---|---|---|
| [`exoskeleton/`](exoskeleton/) | **能力面总清单**：9 项可控执行器 + 105 项可读状态的实测量，外加 function calling 用的 schema | 先读 [`exoskeleton/INVENTORY.md`](exoskeleton/INVENTORY.md) |
| [`exoskeleton/exo.sh`](exoskeleton/exo.sh) | 命令行技能通道 | `./exo.sh probe`、`./exo.sh walk forward 120 1000` |
| [`eframe.py`](eframe.py) | 串口帧工具：发也收 | `./eframe.py front 1000`、`./eframe.py left 90` |
| [`botnav/`](botnav/) | 自然语言 → DeepSeek 出 JSON 计划 → 校验 → 直写串口 | `cd botnav && python3 -m botnav "去客厅"` |
| [`camprobe/`](camprobe/) | 相机探针 APK（`com.dsh.camprobe`），实测 HAL 路数 / 尺寸 / 真实帧率 | `./build.sh` → 装机 |
| [`robotctl/`](robotctl/) | 早期直控 App（`com.dsh.robotctl`），SDK 路子，留作对照 | — |
| [`docs/`](docs/) | 回桩 / 移动 / 定距定角 / 固件系统逻辑 四份逆向文档 | — |

---

## 两条通道，什么时候用哪条

| | SKILL 广播 | 直写串口 |
|---|---|---|
| 依赖 | 机器人上 `com.dsh.ai` 在跑 | 只要 adb + `/dev/ttyS1` 可写（`0666`） |
| 覆盖 | 9 项执行器 + 回桩 + 关机（走 SDK） | 轮子 / 头 / 翅膀 / 灯带 |
| 回桩、导航 | ✅ 唯一可行（SDK `NavigationManager`） | ❌（或要自己实现红外引导） |
| 里程反馈 | ✅ App 读 0x0502 后上报 | ✅ 直接读帧 |
| 典型用途 | 日常动作、Agent 下发 | 标定、压测、App 没启动时调试 |

---

## 串口协议（速查）

```
FD [len_hi] [len_lo] <payload> [checksum] F8
len = payload_len + 5;  checksum = (len_hi + len_lo + sum(payload)) & 0xFF
转义：FD→FE 7D / F8→FE 78 / FE→FE 7E
payload = [target 2B BE] [order 2B BE] [body]

target: 3077 轮子 / 3073 控制 / 3075 超声波 / 3079 导航
order : 257/258/259/260 前/左/右/后   body = speed(2) newTask(1)       → 10 B
        261 停止                     body = (空)                       → 8 B
        263/264 左/右定角             body = speed(2) angle(2) newTask(1) → 12 B
        265/266 前/后定距             body = speed(2) dist(2) newTask(1)  → 12 B
        268 头 / 269 停转             body = speed(2) angle(2)
        270 翅膀 / 271 停             body = Lspeed,Langle,Rspeed,Rangle
        1538 灯带（target 3073）      body = brightness(1)
        1539 开启里程反馈             body = order(1) 0=关 1=单次 2=连续
反馈: 1282 (0x0502) body = leftMileage(4B BE) rightMileage(4B BE)
      换算 7.03546 count/mm（≈1440 count/rev，轮径约 65 mm）
```

三个必须踩准的点（踩错就静默不动）：

1. **265/266/263/264 的 payload 必须 12 字节**，多 4 字节下位机直接忽略。
2. **走动中每 500 ms 要补发同一帧**（`newTask=0`），下位机约 2 s 收不到刷新就自己停。
3. **新动作进来先取消上一个动作的 pending stop**，否则短的会把长的掐掉。

细节与实测数据见 [`docs/robot-controller-distance-angle-sdk.md`](docs/robot-controller-distance-angle-sdk.md)：
1000 mm → 1011 mm（+1.1%）、后退 300 mm → -302.7 mm（-0.9%）、90° → 89.0°。

---

## 已知状态（2026-12-02 实测）

| 部件 | 状态 |
|---|---|
| 轮子 ×2（差速） | ✅ 前后左右 + 定距 + 定角 |
| 全停 / 急停 | ✅ |
| 头（转向 / 点头 / 摇头） | ✅ |
| 翅膀 ×2（举起 / 放下 / 挥手） | ✅ |
| 灯带 0–100 | ✅ |
| 回充电桩（红外引导） | ✅ `navState 0→3` |
| 离开充电桩 | ✅ `stopChargingPile()` + 后退退出桩面 |
| 晚安关机 | ✅ 回桩 → 检测 `batteryState=3` → `ACTION_REQUEST_SHUTDOWN` |
| 导航到点 | ⚠️ `hasMap=false`（未建图），只能靠回桩 |
| 相机 | 1 路，见 [`camprobe/README.md`](camprobe/README.md) |

---

## 注意

- `eframe.py sniff` 会和 `robot-core` 抢串口字节，慎用。
- `adb shell cat /dev/ttyS1` 有 CRLF 污染（`0x0A→0x0D 0x0A`），`eframe.py` 已做还原。
- 走路前确认：面罩关、托盘归位、不在充电桩上、不在建图/导航中。
