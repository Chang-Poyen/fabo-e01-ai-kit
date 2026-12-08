# 需求 1 设计稿：办公室人脸识别 + 见人说人话

> 状态：**待讨论**（先定方案，再开工）
> 范围：识别"是谁" + 按人设对话；不含声纹、不含跟随、不含拍照（那是需求 3/4/5）

---

## 1. 目标

1. 员工走近（≤2.5 m）→ 1.5 s 内认出是谁，打招呼并切换称呼/语气
2. 对话过程中持续知道"对面是谁"，人设贯穿整轮对话（不是只打招呼那一下）
3. 陌生人走"访客模式"：礼貌、不装熟、不透露内部信息
4. 录入/删除可操作，特征加密存，符合最小必要

---

## 2. 现状盘点（已确认）

| 已有的 | 位置 | 能复用 |
|---|---|---|
| 相机（主摄 720p@24 / 1080p@13，NV21） | `/dev/video2` → Camera1 | ✅ 取流没问题，App 还没 `CAMERA` 权限 |
| 对话/ASR/TTS/记忆 | `app-ai-chat` + `backend/agent` + `backend/voice` | ✅ |
| 后端自动发现（UDP 8004） | `agent_server.py discovery_loop` | ✅ 新服务跟 agent 同机即可 |
| systemd user 服务模板 | `bot2@.service` + `~/.local/lib/bot2/service.sh` | ✅ 加 `bot2@vision` |
| 5050 GPU | RTX 5050 8 GB（驱动 610.60） | ✅ 但**没装 cv2/torch/onnxruntime** |

| 缺的 | 说明 |
|---|---|
| 人脸库 + 识别服务 | 全新，`backend/vision/` |
| App 相机取流 | 新增 `FaceWatcher.java` + 权限 |
| 人设注入 | agent 的 `system_prompt()` 目前只有"用户档案"，没有"当前对象是谁" |
| 按人分开的记忆 | 现在所有对话都记在 `session=robot1` 一个篮子里 |

---

## 3. 总体架构

```
机器人 com.dsh.ai
 ├ FaceWatcher（新）：Camera1 1080p → 每 400ms 抓一帧 → JPEG q55
 │    └ POST http://<发现到的host>:8005/vision/faces   （原始 JPEG body）
 │          ← {faces:[{box,name,person_id,score}], took_ms}
 ├ 认出来 → 设置 currentPerson → 调 /agent/greet（拿人设问候语）
 ├ TTS 播报 + 台词框 + 表情
 └ 后续 /agent/chat 带 session="u:<person_id>" + person 字段
                │
                ▼
WSL 192.168.22.x（IP 每天漂，App 靠 UDP 8004 自动发现）
 ├ :8005 vision（新）  YuNet 检测 + SFace 识别 + faces.db + enroll CLI
 ├ :8002 agent         persona 注入 / 按人记忆 / greet
 └ :8000 voice         TTS
```

**为什么单开 8005，不塞进 agent：** agent 是纯标准库、零依赖，塞 cv2 会破坏这个设计；voice 已经用 venv 的先例，vision 同样单独 venv。

---

## 4. 识别链路

### 4.1 采集参数（App 端）

| 参数 | 值 | 理由 |
|---|---|---|
| 预览尺寸 | **1920×1080**（可配 720p） | 3 m 处脸 83 px，720p 只有 55 px 不够认 |
| 采样率 | **2.5 fps**（400 ms 一帧） | 认人不需要 30fps；省 CPU/流量 |
| 编码 | NV21 → JPEG q55，约 200–300 KB | A80 编码 ~120–200 ms/帧，2.5fps 占约 40% 单核 |
| 上传 | 原始 body + `X-Session` 头 | 比 base64 省 33% |
| 带宽 | 0.5–0.8 MB/s | 内网 WiFi 无压力 |

> 720p 在 3 m 只有 55 px，SFace 输入要 112×112，放大识别率会掉；1080p 是识别精度的关键，先按 1080p 做，CPU 顶不住再降。

### 4.2 服务端判定

- 检测：YuNet（OpenCV Zoo，350 KB），输入长边 640，脸 ≥24 px 即可检出
- 识别门槛：**脸宽 ≥64 px 才送 SFace**（1080p 约 3.3 m 内）
- 相似度（余弦）分档：

| 分数 | 处理 |
|---|---|
| ≥ 0.45 且比第二名高 0.08 | 确认身份 |
| 0.36–0.45 | 不确定 → 不叫名字，走"您好"；下一帧再确认 |
| < 0.36 | 陌生人 |

阈值先用业界经验值，**现场用真人照片再标定**（这是 P1 的验收项）。

### 4.3 App 状态机

```
IDLE ──有脸──► SEEN（连续 2 帧同位置）
   SEEN ──脸部≥64px──► RECOGNIZING（上传）
   RECOGNIZING ──≥0.45──► KNOWN（设 currentPerson，打招呼，10s 内不再重复）
              └─<0.36──► VISITOR（客套一句，60s 内不重复）
   KNOWN/VISITOR ──5s 没脸──► IDLE（清 currentPerson）
```

- 正在说话/聆听/视频通话时**只更新身份不打断**
- 同一人 10 s 内不重复打招呼；换人立即切换
- 多人：取画面里**最大那张脸**，其余忽略（V2 再考虑"同时认出两个"）

### 4.4 延迟预算

| 环节 | 耗时 |
|---|---|
| 抓帧+JPEG | 120–200 ms |
| 上传 | 30–80 ms（内网） |
| 检测+识别（WSL CPU） | 20–40 ms |
| 回包+判定 | <10 ms |
| **单轮合计** | **≈200–330 ms** |
| 连续 2 帧确认 + 生成问候语 | **<1.5 s** |

---

## 5. 模型选型

| 方案 | 依赖 | 精度 | 速度 | 结论 |
|---|---|---|---|---|
| **A. OpenCV Zoo：YuNet + SFace** | `opencv-python-headless`（约 60 MB），模型 37 MB | LFW 99.6%，办公室够用 | CPU 16 核：检测 15–30 ms，识别 2–5 ms | **首选**，零 CUDA 风险 |
| B. InsightFace buffalo_l | onnxruntime(+gpu) + 模型 300 MB | 更强（遮挡/侧脸/逆光） | CPU 检测 200–400 ms；GPU 20–40 ms | 精度不够时升级 |
| C. dlib / face_recognition | dlib 编译，慢 | 一般 | CPU 500 ms+ | 不选 |

**先 A，接口做成可替换**：`recognizer.py` 里 `detect()` / `embed()` 两个函数，换后端不动上层。

模型文件放 `backend/vision/models/`：`yunet.onnx`、`sface.onnx`。
WSL 需要能下 GitHub（有 `yanjiao-mihomo` 代理可兜底）；下不下来是 **P1 第一件要验证的事**。

---

## 6. 服务设计（backend/vision）

### 6.1 接口

| 方法 | 路径 | 入参 | 出参 |
|---|---|---|---|
| POST | `/vision/faces` | body=JPEG；header `X-Session` | `{ok, faces:[{box:[x,y,w,h], name, person_id, score, known}], took_ms}` |
| POST | `/vision/enroll` | `{name, role, images:[base64…]}` | `{ok, person_id, n_embeddings}` |
| GET | `/vision/persons` | — | `[{id,name,role,created,photos}]` |
| DELETE | `/vision/persons/<id>` | — | `{ok}` |
| GET | `/health` | — | `{ok, model, persons, device}` |

### 6.2 数据库（SQLite，`faces.db`）

```sql
persons(id TEXT PK, name TEXT, role TEXT, created REAL, consent_ref TEXT)
embeddings(id INTEGER PK, person_id TEXT, vec BLOB, source TEXT, created REAL)
events(id INTEGER PK, person_id TEXT, score REAL, action TEXT, ts REAL)  -- 只记身份，不存图
```

- `vec` 为 float32 平均后的 512 维（每人可存多条，识别取最大分）
- 不存原图（可选保存到 `~/vision/faces/<id>/` 并 `chmod 600`，默认关）

### 6.3 目录与部署

```
backend/vision/
├── vision_server.py     # 标准库 http.server，零框架
├── recognizer.py        # YuNet/SFace 封装（可替换）
├── faces.py             # 库与阈值
├── enroll.py            # CLI：add/list/del/bench
├── models/              # yunet.onnx, sface.onnx（不入库）
└── README.md
```

- systemd：`service.sh` 加 `vision)` 分支，`bot2@vision.service` 自动生效
- 端口 **8005**（8003 老桥已删，8005 无冲突）

---

## 7. App 改造（app-ai-chat）

| 改动 | 文件 | 说明 |
|---|---|---|
| 加权限 | `AndroidManifest.xml` | `CAMERA` |
| 新类 | `FaceWatcher.java` | Camera1 预览 + 抽帧 + 上传 + 状态机 |
| 生命周期 | `MainActivity` | 前台时启动/停止；视频通话/相机被占时暂停 |
| 网络 | 新线程池 | 不占现有单线程 `net`（聊天不能被识别卡住） |
| 问候 | `MainActivity` | `currentPerson` → `/agent/greet` → TTS + 台词框 |
| 会话 | `agentChatOnce` | `session=u:<person_id>`，body 带 `person:{id,name,role}` |
| 降级 | — | 断网/超时 → 不影响对话，只是不认人 |

安全细节：
- `Camera.open()` 失败（视频通话/相机 App 占用）→ 退避 5 s 重试，绝不崩
- 预览回调用 `setPreviewCallbackWithBuffer` 复用 buffer，避免 GC
- 只在屏幕亮 + App 前台时跑

---

## 8. Agent 改造

### 8.1 人设注入

`system_prompt(session)` 增加两段：

```
【当前对话对象】张三｜研发部经理｜称呼"张经理"｜语气：简洁、正式、不寒暄
【人设规则】领导→简短恭敬；同事→轻松直呼其名；访客→礼貌引导、不装熟
【禁区】不透露他人信息/薪资/行程；不评论领导；不替人做承诺
```

### 8.2 新接口

`POST /agent/greet`
入参 `{person_id, name, role, ts}` → 出参 `{reply}`
- 提示词限定 ≤30 字、结合时段（早上/下午/晚上）与上次见面（可查 events）
- LLM 失败 → 模板兜底：`{称呼}，{早上好/下午好/晚上好}`

### 8.3 记忆按人分开

- 会话 session 改成 `u:<person_id>`；陌生人仍用 `robot1`
- 现有 `profile/messages/events` 表不动，天然按 session 隔离
- 好处：A 的档案不会被 B 听到；"我叫什么"只认当前人

---

## 9. 人设表（角色 → 语气）

| 角色 | 称呼 | 语气 | 例子 |
|---|---|---|---|
| 领导 | 姓+职务（王总/李经理） | 简短、正式、不卖萌 | "王总，早上好。今天有三份文件在前台。" |
| 同事 | 名字/昵称 | 轻松、可以玩笑 | "老张，又来蹭咖啡啦？" |
| 访客 | 先生/女士 | 礼貌、引导、不装熟 | "您好，第一次见。需要我带路吗？" |
| 未知/陌生人 | 您 | 中性、简短、不透露信息 | "您好呀，有什么可以帮您？" |

> "见鬼说鬼话" = 陌生人/访客分支的语气切换，**不是**可以瞎编。底线：不泄露他人信息、不冒充熟人、不承诺做不到的事。

---

## 10. 录入流程

### V1（CLI，当天可用）

```bash
cd backend/vision
python3 enroll.py add --name 张三 --role 领导 --photos ~/faces/zhangsan/*.jpg
python3 enroll.py list
python3 enroll.py bench --photos ~/faces/test/    # 出 top1/误识率
```

质量门槛：单人脸、脸宽 ≥120 px、清晰度（拉普拉斯方差）达标、正脸（关键点偏航 <25°），不合格直接拒收并提示重拍。

### V2（可选）

App 内"录入模式"：说"认识一下"→ 连拍 5 张 → 确认姓名/角色 → 入库。

---

## 11. 隐私与合规

- 只存**特征向量**，默认不存原图；存图必须 `chmod 600` 且可一键删
- 录入前要员工同意（记录 `consent_ref`，可用纸质/电子表单编号）
- 删除接口级联删 embeddings/events
- 日志只记 `person_id + score`，不落图、不落姓名明文
- 访客不建库

---

## 12. 验收标准

| 项 | 目标 |
|---|---|
| 已录入员工 top-1 | ≤2.5 m ≥95%；2.5–3.5 m ≥85% |
| 陌生人拒识 | ≥90%（10 个陌生人各 10 次） |
| 误认 | <2% |
| 迎宾延迟 | 人脸入画 → 出声 <1.5 s |
| 稳定性 | 连续 8 h 不崩、相机被占能自恢复 |
| 负载 | WSL CPU <20%；App 单核 <40% |
| 隐私 | 删除后不可再识别 |

---

## 13. 分阶段计划

| 阶段 | 内容 | 人日 | 可验收 |
|---|---|---|---|
| P1 | vision 服务 + 模型下载 + enroll CLI + 离线 bench | 2.5 | 用照片跑出准确率 |
| P2 | App FaceWatcher + 上传 + 识别结果显示 | 2 | 机器人 2–3 m 认出人（先不寒暄） |
| P3 | greet + 人设注入 + 按人 session + 访客分支 | 1.5 | 见人打招呼、称呼对、不串人 |
| P4 | 阈值标定 + 8h 稳定性 + 隐私删除 + 文档 | 1.5 | 验收表全绿 |
| **合计** | | **7.5** | |

---

## 14. 风险与对策

| # | 风险 | 对策 |
|---|---|---|
| 1 | WSL 下不了 GitHub 模型 | 先测；不行走 mihomo 代理 / HF 镜像 |
| 2 | 逆光（大窗）识别掉 | 录入多光照样本；必要时补光/换机位 |
| 3 | 720p 远距离不够 | 默认 1080p；CPU 顶不住再降 |
| 4 | 后端 IP 每天漂 | 沿用 UDP 8004，App 用发现到的 host 拼 :8005 |
| 5 | 相机被视频通话占用 | try/catch + 退避重试 |
| 6 | 阈值水土不服 | P1 用真人照片标定，不照搬论文值 |
| 7 | 员工隐私顾虑 | 同意书 + 只存特征 + 可删 |
| 8 | 机器人 adb 当前不在线 | 联调前需要它上电入网 |

---

## 15. 待你确认（讨论点）

1. **首批名单**：先 5–10 人试点？照片谁提供（手机拍/现场拍）？要不要连职位/称呼一起给？
2. **触发方式**：人进 2.5 m 就自动打招呼，还是只在叫"小胖"时才认？（自动迎宾更惊艳，但会打扰路过的人）
3. **人设尺度**：领导怎么称呼（王总/王经理/王老师）？同事能不能开玩笑？哪些话题禁谈？
4. **陌生人**：只客套，还是允许现场录入？要不要防冒充（工牌/口头暗号）？
5. **记忆**：按人分开存（推荐），还是所有人共用一份？
6. **机器人上线时间**：现在 `adb devices` 是空的，P2 联调需要它在网。

确认后我按 P1 → P2 开工，先交"离线准确率报告 + 机器人上的识别 demo"，再决定要不要上 buffalo_l。
