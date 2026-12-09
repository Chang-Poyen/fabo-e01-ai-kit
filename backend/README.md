# backend/ — 机房侧四个服务

机器人只负责「录音、放音、画界面、发串口帧」，**所有重活都在这里**。
四个服务全部零第三方依赖或单文件可跑，不看厂商云端脸色。

---

## 端口与服务

| 端口 | 子目录 | 主机 | 作用 | 启动 |
|---|---|---|---|---|
| 8002 | [`agent/`](agent/) | WSL（IP 每漂） | DeepSeek 工具循环、记忆、动作日志、界面下发 | `./deploy_agent.sh`（从 Mac 推上去） |
| 8004/udp | [`agent/`](agent/) | WSL（IP 每漂） | 内网自动发现：应答机器人的 `XIAOPANG-DISCOVER` 广播 | 跟 agent 同进程 |
| 8000 | [`voice/`](voice/) | WSL（IP 每漂） | faster-whisper ASR + Kokoro 多语言 TTS（OpenAI 兼容） | `systemctl --user restart bot2@voice` |
| 9880 | [`voice/gptsovits/`](voice/gptsovits/) | WSL（IP 每漂） | GPT-SoVITS `dania` 克隆音色（可选，默认不走） | `~/voice/start_dania.sh` |
| 8001 | [`search/`](search/) | WSL（只绑 127.0.0.1） | 联网搜索（bing/ddg/baidu），只给 agent 调 | `bot2@search` |
| 8005 | [`vision/`](vision/) | WSL（IP 每漂） | 有人来了就打招呼：YuNet 检测 + 迟滞/冷却 | `./deploy_vision.sh` |
| 8010 | [`avatar/`](avatar/) | WSL（IP 每漂） | 形象包 / 背景包清单与 zip 下发 | `./publish.sh`（服务器端） |

依赖方向（箭头 = 谁调谁）：

```
app-ai-chat ──▶ agent:8002 ──▶ search:8001   （要联网时）
     │              │
     │              └──▶ avatar:8010         （下发 ui.avatar / ui.bg）
     └──▶ voice:8000 ──▶ （音色 dania 时再调 :9880）

agent 返回的 actions[].json 由 App 自己执行（串口 /dev/ttyS1 + SKILL 广播）
```

> **Mac 不在这条链路里**：没有 8002/8010 隧道，也没有 adb 技能桥（`skill_bridge.py` 已删除）。
> 机器人 ↔ WSL 直连，动作在 App 本地落地。
> WSL 的 IP 由 DHCP 每天漂（`.132` → `.173` → `.190` 都见过），**任何地方都不要写死后端 IP**，
> 机器人靠 UDP 8004 自动发现 —— 见下一节。

---

## 地址不固定：UDP 8004 自动发现

现场网络不给固定 IP，WSL 的地址每天都会变。所以后端地址由机器人自己找：

1. **后端起应答器**：`agent_server.py` 里 `discovery_loop()` 绑 `0.0.0.0:8004`，
   收到 `XIAOPANG-DISCOVER` 就用「收包的那张网卡的地址」回一条 JSON：
   `{"tag":"xiaopang-wsl","ip":...,"port":8002,"voice":8000,"search":8001,"avatar":8010}`
   —— 用收包网卡地址是为了多网卡 / mirrored 网络下也不会指错。
2. **App 三级探测**（`MainActivity.discoverHost()`）：
   - prefs 里上次成功的 `host` → 直接打 `/health`（通常 100 ms 内命中）；
   - UDP 广播（`255.255.255.255` + 各网卡广播地址）；
   - 兜底扫本网段（/22 以内）的 8002，用 `/health` 里的 `"service":"xiaopang-agent"` 认人，
     实测 510 个地址约 3 秒。
3. **触发时机**：应用启动、`/agent/chat` 失败、以及每 60 秒的后台巡检（连续 2 次失败才切，
   避免一次抖动就换地址）。
4. **形象包 URL 跟着走**：agent 返回 `ui.avatar/url` 时按请求的 `Host` 重写（`retarget_url`），
   所以 `avatar/server.json` 里的 `public_base` 写死也没关系，不用跟着 IP 改。

前置条件：Windows 防火墙放行 UDP 8004（WSL 是 mirrored 网络，入站默认被拦）：

```powershell
netsh advfirewall firewall add rule name="WSL-DISCOVER-8004" dir=in action=allow ^
  protocol=UDP localport=8004 remoteip=192.168.22.0/23 profile=any
```

验证（任意内网机器，应收到一条 JSON）：

```bash
python3 -c "import socket;s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);\
s.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1);s.settimeout(3);\
s.sendto(b'XIAOPANG-DISCOVER',('255.255.255.255',8004));print(s.recvfrom(512)[0].decode())"
```

广播被 AP / 防火墙挡掉也不影响使用 —— 会退到扫描，只是慢 3 秒。

---

## 起服务的顺序

```bash
# ① 把大脑推到 WSL 并重启
cd backend/agent && ./deploy_agent.sh      # 会顺带 curl /health

# ② WSL：语音（systemd 一般会自己拉起；改了 server.py 才需要手动 restart）
ssh -p 12333 poyen@frp-toe.com 'systemctl --user restart bot2@voice'

# ③ 形象包只在改了美术时才需要重新发布
ssh -p 12333 poyen@frp-toe.com 'cd ~/assets/live2d && ./publish.sh'
```

> Mac 侧**没有要起的服务了**。搜索在 WSL（`bot2@search`），技能桥已删除。
> WSL 侧五个服务：`systemctl --user status 'bot2@*'`（agent / voice / search / avatar / dania）。

---

## 各服务要点

### agent（大脑，:8002）

- **配置**：`cp config.example.json config.json`，填 `deepseek_key`；
  `weather_key` 选填（和风天气），不填就自动用 Open-Meteo。
  `config.json` 已被 `.gitignore` 忽略，别提交。
- **纯标准库**写的 HTTP 服务 —— WSL 上没有 fastapi/uvicorn 默认环境，所以刻意零依赖。
- 15 个 tool：机器人动作 7 个（`robot_walk/head/wing/led/dock/undock/shutdown/face`）、
  本机状态 3 个（`get_time / get_battery / get_location`，读 App 每轮上报的 `device` 字段）、
  天气 1 个（`get_weather`，固定数据源 + 自动定位）、`web_search`、`remember / recall`。
  模型被要求**先调工具再回话**，所以动作一定真的下发。
- 天气/定位在 [`agent/weather.py`](agent/weather.py)：和风（有 key）→ Open-Meteo → wttr.in；
  定位顺序是 设备经纬度 → 设备城市 → 公网 IP → 默认城市。
- 接口：`POST /agent/chat`、`GET /agent/profile`、`POST /agent/remember`、`GET /health`。
- 距离/角度换算常量在 `agent_server.py`（`MM_S_PER_SPEED` / `TRACK_MM` / `WALK_MS_CAP`），
  跑 `calibrate_walk.py` 会写 `calib.json`，部署时一起带上。
- 详见 [`agent/README.md`](agent/README.md)。

### voice（耳嘴，:8000 / :9880）

- ASR：faster-whisper `large-v3-turbo / cuda / int8_float16`（2026-12-09 从 small 升上来，
  GPU 约 0.6GB；beam=5）；中/英/日自动识别，客户端传 `language=zh` 时听到外语才切（阈值 0.85）。
  模型放 `~/voice/models/whisper-large-v3-turbo`（1.6 GB，不入库），参数在
  `~/.config/bot2/services.env`（`WHISPER_MODEL` / `ASR_BEAM` / `ASR_SWITCH_PROB_LONG`）。
- TTS：**Kokoro-82M** 本地 CPU，中/英/日一把模型三把嗓子（`zf_xiaoxiao` / `af_heart` / `jf_alpha`），
  约 0.25 倍实时、不依赖外网；一条回复只用一个音色，句中夹的外语词用 espeak IPA 塞进同一音色。
  兜底顺序 Kokoro → edge-tts（在線）→ Piper（離線中文）。
- `dania` 克隆音色（GPT-SoVITS `v2ProPlus`）仍保留，但**默认关**：旧 App 里的 `voice=dania`
  现在等同「正常音色」，要用克隆音得填 `dania.clone` 或设 `DANIA_ENABLED=1`。
- **`voice=nailong` = 奶龙**：GPT-SoVITS v2ProPlus 微调权重（`~/voice/models/nailong/`），
  和 dania 共用 9880 实例，按请求切权重（切换 3~5s，之后 ~1s），中/英/日/韩/粤都念。
- 进程是 systemd user service：`systemctl --user status bot2@voice`；改完 `server.py` 记得 restart。
- dania 必须用 `run_dania.py` 启动，直接跑 `api_v2.py` 会 400（torchaudio 缺 torchcodec）。
- 音色列表/换音色见 [`voice/README.md`](voice/README.md)。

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
curl -s localhost:8001/health                       # 搜索
curl -s localhost:8010/avatars/index.json           # 形象清单
ssh -p 12333 poyen@frp-toe.com 'systemctl --user status bot2@voice bot2@dania'
```

机器人侧：

```bash
adb -s 192.168.22.197:5555 logcat -s AGENT:V SKILL:V AVATAR:V UI:V
```

## Windows 防火墙（WSL mirrored 模式）

WSL2 用 `networkingMode=mirrored` 时，局域网能不能访问由 Windows 防火墙决定。现有规则是按端口逐条加的
（8000/8001/8002/8010/22/8004）。要一次性放行**内网到 WSL 的所有端口**：

```sh
# WSL 里执行（管理员）
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w ~/scripts/allow-wsl-lan.ps1)"
# 只撤销：加 -Remove
```

规则名 `WSL-LAN-ALL-TCP` / `WSL-LAN-ALL-UDP`，来源限定 `192.168.22.0/23`，幂等。
