# vision — 「有人来了就打招呼」的服务端

只做一件事：**判断画面里有没有人（脸），有就通知 App 打招呼**。不认是谁、不建库、不存图。

```
App(PresenceWatcher) ──720p JPEG q55, 每 400ms──► POST :8005/vision/presence
                                               ◄── {present, greet, text, px, took_ms}
```

- 端口：**8005**，App **直连**（`http://<发现到的host>:8005/vision/presence`），不走 agent 转发
- 局域网要能访问 8005：WSL 是 mirrored 模式，只需 Windows 防火墙放行 → `backend/scripts/allow-wsl-lan.ps1`
- 服务：`systemctl --user status bot2@vision`（模板 `bot2@.service` + `service.sh vision` 分支）
- 运行目录：`~/vision`（venv / models / test 都在 WSL，不入库）

---

## 1. 接口

### `POST /vision/presence`

- body：**JPEG 原始字节**（不是 multipart，也不 base64）
- 返回：

```json
{"ok":true,"present":true,"greet":true,"faces":1,"hits":2,
 "px":73,"box":[1521,326,73,83],"text":"早上好呀，今天也要开心哦！",
 "took_ms":103}
```

| 字段 | 含义 |
|---|---|
| `present` | 当前是否判定"有人"（已过迟滞） |
| `greet` | **本次请求是否要打招呼**（只在"来了"的上升沿且过了冷却时为 true） |
| `text` | 服务端给的兜底问候语（按时段选） |
| `px` | 最大脸的宽度（像素），用来判断距离 |
| `hits` | 连续命中帧数（调试用） |

### `GET /health` / `GET /vision/stats`

参数与运行统计（present / frames / greets / 冷却与复位阈值）。

---

## 2. 判定逻辑（状态机在服务端）

```
有脸 ──► hits+1 ──► hits ≥ TRIGGER_FRAMES ──► present=true
                                              └─ 若是上升沿且过了 COOLDOWN → greet=true（只发一次）
没脸 ──► 超过 RESET_S 秒 ──► hits=0、present=false（人走了）
```

| 环境变量 | 默认 | 作用 |
|---|---|---|
| `FACE_CONF` | 0.85 | YuNet 置信度阈值 |
| `FACE_MIN_PX` | 56 | 脸宽下限；720p 下约 **3.0 m**（165/d，d 为距离） |
| `TRIGGER_FRAMES` | 2 | 连续几帧才算"来了"（防一帧误检） |
| `RESET_S` | 4.0 | 多久没脸算"走了" |
| `COOLDOWN_S` | **10** | 两次招呼的最小间隔（改过：原 60） |
| `MIN_LUMA` | 18 | 画面太暗不判 |
| `PORT` | 8005 | 监听端口 |

按距离调 `FACE_MIN_PX`：165/距离(m) ≈ 脸宽(px)。3 m→55、2.5 m→66、2 m→83。

---

## 3. 局域网放行（只需做一次）

WSL2 开了 `networkingMode=mirrored`，WSL 的端口直接挂在 Windows 主机上，卡点只有 Windows 防火墙。
现有规则是按端口逐条加的（8000/8001/8002/8010…），8005 需要单独放行：

```sh
# 在 WSL 里执行（脚本需要管理员，WSL 当前身份已是管理员）
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w ~/scripts/allow-wsl-lan.ps1)"
```

脚本 `backend/scripts/allow-wsl-lan.ps1` 做两件事（幂等、可 `-Remove` 撤销）：

| 规则 | 方向 | 协议 | 本地端口 | 来源 |
|---|---|---|---|---|
| `WSL-LAN-ALL-TCP` | 入站 | TCP | 任意 | 192.168.22.0/23 |
| `WSL-LAN-ALL-UDP` | 入站 | UDP | 任意 | 192.168.22.0/23 |

> 放行后，**内网所有设备可以访问 WSL 的所有端口**（不止 8005），请只在自己可控的局域网里用。

验证（Mac / 机器人上）：

```sh
curl -s --max-time 3 http://192.168.22.190:8005/health
# {"ok": true, "service": "xiaopang-presence", ...}
```

## 4. 部署

```sh
cd backend/vision
./deploy_vision.sh          # 同步源码 → 建 venv → 下模型 → 加 service.sh 分支 → 重启
```

脚本是幂等的，重复跑只更新代码。模型只在缺失时下载，走 `gh-proxy.com`（WSL 直连 GitHub 不通）。

手工验证：

```sh
ssh -p 12333 poyen@frp-toe.com
cd ~/vision
./venv/bin/python bench.py test/*.png          # 离线看检出与耗时
curl -s -X POST --data-binary @test/sim_close.png http://127.0.0.1:8005/vision/presence
```

---

## 5. 真机实测（2026-12-08，Fabo-E01 192.168.22.145）

| 项 | 实测 |
|---|---|
| App 取流 | `Camera1 1280×720 NV21`，每 400ms 一帧 |
| 实际上传速率 | **2.30 fps**（10 s 内 23 帧） |
| 服务端处理 | 18–50 ms/帧（含 JPEG 解码 + YuNet） |
| 触发 | 脸宽 192 px 时，第 2 帧 `greet=true` |
| App 行为 | 日志 `PRESENCE greet px=192 took=18` → `PRESENCE greeting:` → `TTS ok 11996 bytes` |
| 稳定性 | 相机连开 + 语音唤醒/播报同时工作，无崩溃 |

> adb 掉线时（`offline`）设备上 31337 的 root shell 仍可用：
> `nc 192.168.22.145 31337` → `stop adbd; start adbd`，之后 `adb connect` 恢复。

## 6. 性能（WSL，CPU）

| 项 | 实测 |
|---|---|
| JPEG 解码 + YuNet 检测（720p 输入） | **30–55 ms** |
| 大图（1920×1260） | 90–135 ms |
| 16 核 CPU 占用 | <5% |

GPU 没用上，也没必要；RTX 5050 留给以后的人脸识别/人形检测。

---

## 7. App 端（app-ai-chat）

新增 `PresenceWatcher.java`：

- `Camera.open()` → 1280×720 NV21 → 每 400 ms 压 JPEG（q55）→ POST
- 收到 `greet=true` → `MainActivity.onPresenceGreet()`：台词行 + 表情 happy + TTS
- 说话/聆听/后台时**不打断**；相机被占用（视频通话）退避 5 s 重试
- 清单加了 `CAMERA` 权限；`agentUrl` 为空（没连后端）时不跑

安装：

```sh
cd app-ai-chat && ./build.sh
adb -s <机器人IP>:5555 install -r deepseekai.apk
adb -s <机器人IP>:5555 shell "grep -E 'PRESENCE' /sdcard/ai.log | tail -20"
```

日志关键字：`PRESENCE camera ...` / `PRESENCE greet px=...` / `PRESENCE skip greeting (busy/paused)`。

---

## 8. 已知限制

- 只认正脸：人背对/侧对镜头时可能不触发（需要的时候再上人形检测 YOLO）
- 玻璃、逆光、口罩会降低检出
- 相机独占：聊天 App 视频通话时不能跑
- 没有存图/存特征，因此不涉及生物识别合规问题；以后做"认人"再补同意与加密
