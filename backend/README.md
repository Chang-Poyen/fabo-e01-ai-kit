# backend/ — 机房侧四个服务

机器人只负责「录音、放音、画界面、发串口帧」，**所有重活都在这里**。
四个服务全部零第三方依赖或单文件可跑，不看厂商云端脸色。

---

## 端口与服务

| 端口 | 子目录 | 主机 | 作用 | 启动 |
|---|---|---|---|---|
| 8002 | [`agent/`](agent/) | WSL `.132` | DeepSeek 工具循环、记忆、动作日志、界面下发 | `./deploy_agent.sh`（从 Mac 推上去） |
| 8003 | [`agent/`](agent/) | Mac `.88` | HTTP → `adb` → `SKILL` 广播，把技能落到机器人 | `./start_bridge.sh` |
| 8000 | [`voice/`](voice/) | WSL `.132` | faster-whisper ASR + Piper TTS（OpenAI 兼容） | `~/voice/restart.sh`（服务器端） |
| 9880 | [`voice/gptsovits/`](voice/gptsovits/) | WSL `.132` | GPT-SoVITS `dania` 克隆音色 | `~/voice/start_dania.sh` |
| 8001 | [`search/`](search/) | Mac `.88` | 联网搜索（bing/ddg/baidu，可插 tavily/brave/bocha） | `./start_search.sh` |
| 8010 | [`avatar/`](avatar/) | WSL `.132` | 形象包 / 背景包清单与 zip 下发 | `./publish.sh`（服务器端） |

依赖方向（箭头 = 谁调谁）：

```
app-ai-chat ──▶ agent:8002 ──▶ skill_bridge:8003 ──▶ adb ──▶ 机器人串口
                    │
                    ├──▶ search:8001     （要联网时）
                    └──▶ avatar:8010     （下发 ui.avatar / ui.bg）

app-ai-chat ──▶ voice:8000 ──▶ （音色 dania 时再调 :9880）
```

> 机器人当前**直连 WSL**（`192.168.22.132:8002` 与 `:8010`），Mac 上的 8002/8010 隧道已废弃，
> `start_bridge.sh` 只剩 :8003。

---

## 起服务的顺序

```bash
# ① Mac：搜索 + 技能桥（先起，agent 要回调）
cd backend/search && ./start_search.sh
cd ../agent     && ./start_bridge.sh

# ② Mac：把大脑推到 WSL 并重启
cd ../agent && ./deploy_agent.sh      # 会顺带 curl /health

# ③ WSL：语音与形象（重开 Windows/WSL 后必做，tmux 不跨重启）
ssh -p 12333 poyen@frp-toe.com '~/voice/restart.sh'
ssh -p 12333 poyen@frp-toe.com 'cd ~/assets/live2d && ./publish.sh'
```

---

## 各服务要点

### agent（大脑，:8002）

- **配置**：`cp config.example.json config.json`，填 `deepseek_key`。
  `config.json` 已被 `.gitignore` 忽略，别提交。
- **纯标准库**写的 HTTP 服务 —— WSL 上没有 fastapi/uvicorn 默认环境，所以刻意零依赖。
- 9 个 tool：`robot_walk / robot_head / robot_wing / robot_led / robot_dock /
  robot_undock / robot_shutdown / robot_probe / web_search / remember / recall`。
  模型被要求**先调工具再回话**，所以动作一定真的下发。
- 接口：`POST /agent/chat`、`GET /agent/profile`、`POST /agent/remember`、`GET /health`。
- 距离/角度换算常量在 `agent_server.py`（`MM_S_PER_SPEED` / `TRACK_MM` / `WALK_MS_CAP`），
  跑 `calibrate_walk.py` 会写 `calib.json`，部署时一起带上。
- 详见 [`agent/README.md`](agent/README.md)。

### voice（耳嘴，:8000 / :9880）

- ASR：faster-whisper `small / cuda / float16`（8 GB 显存可换 medium）。
- TTS：Piper `zh_CN-huayan-medium` 离线；`dania` 走 GPT-SoVITS `v2ProPlus`；日语走 edge-tts。
- **tmux session 不跨重启**，WSL 重启后 `restart.sh` 必须把 8000 和 9880 都拉起来，
  否则选 `dania` 音色会 502（机器人不出声，但 ASR 照常 200）。
- dania 必须用 `run_dania.py` 启动，直接跑 `api_v2.py` 会 400（torchaudio 缺 torchcodec）。
- 详见 [`voice/README.md`](voice/README.md)。

### search（联网，:8001）

- 只开三件事：改关键词 → 多引擎取正文 → 纯文本回给 agent / App。
- 详见 [`search/README.md`](search/README.md)。

### avatar（形象，:8010）

- 服务端烘焙：WSL 用模型自己的 Web 运行时把 Live2D 每个表情渲成透明 PNG，
  端上只负责播放 —— 所以 API 19 上零原生依赖、APK 还是几十 KB。
- 协议字段：`ui.avatar = {id, ver, url, sha256, size}`，`ui.bg` 同构。
- ⚠️ **美术许可 CC BY-NC-SA 4.0**：署名 + 非商业 + 相同方式共享，分发时带上
  `pack.json` 里的 `author / license / source`。
- 详见 [`avatar/README.md`](avatar/README.md)。

---

## 排障速查

```bash
curl -s localhost:8002/health                       # 大脑
curl -s localhost:8000/health                       # 语音（只有 voice 活着时也是 ok）
curl -s -o /dev/null -w '%{http_code}\n' localhost:9880/   # dania 挂了会是 000
curl -s localhost:8003/health                       # 技能桥
curl -s localhost:8001/health                       # 搜索
curl -s localhost:8010/avatars/index.json           # 形象清单
ssh -p 12333 poyen@frp-toe.com 'tmux ls'            # voice / dania 两个 session 在不在
```

机器人侧：

```bash
adb -s 192.168.22.197:5555 logcat -s AGENT:V SKILL:V AVATAR:V UI:V
```
