# Bot2 — 小胖机器人（Fabo E01）全栈工作区

Evolver **Fabo E01** 机器人（Android 4.4.2 / API 19，sun9i `kylin` 板，ARMv7）的
**对话 App + 内网后端 + 串口直控 + 提权/固件补丁** 四块工程。

> 厂商云端已停服。动作改走串口直驱（`/dev/ttyS1`）+ 本地 SDK，对话/NLU/ASR/TTS 全部搬到自己内网。

---

## 1. 顶层结构

```
Bot2/
├── app-ai-chat/     com.dsh.ai —— 机器人上那个 AI 对话 App（视觉小说 UI）
├── backend/         机房侧 4 个服务：agent(8002) / voice(8000) / search(8001) / avatar(8010)
├── robot/           本体能力：外骨骼清单、串口帧工具、自然语言导航、相机探针
├── stereo/          双目视觉项目（标定采集 + 标定/深度误差，独立于 AI App）
├── rootkit/         提权链（Dirty COW）+ 固件补丁 + DB 修复
├── docs/            跨领域规划与评估
└── archive/         固件与派生大文件 —— **git 忽略，只留本地**
```

| 目录 | 解决什么问题 | 入口 |
|---|---|---|
| `app-ai-chat/` | 机器人屏幕长什么样、怎么听怎么说 | [`app-ai-chat/README.md`](app-ai-chat/README.md) |
| `backend/` | 大脑、耳朵嘴巴、联网、形象包从哪来 | [`backend/README.md`](backend/README.md) |
| `robot/` | 怎么让它真的动起来 | [`robot/README.md`](robot/README.md) |
| `stereo/` | 双目标定、深度误差、纯视觉底子 | [`stereo/README.md`](stereo/README.md) |
| `rootkit/` | 怎么拿到 root、怎么去掉厂商校验 | [`rootkit/README.md`](rootkit/README.md) |
| `archive/` | 固件原包、逆向产物、旧截图 | [`archive/MANIFEST.md`](archive/MANIFEST.md) |

---

## 2. 数据流

```
   ┌────────────────────── 机器人 192.168.22.197 ───────────────────────┐
   │ com.dsh.ai                                                         │
   │   ├ 视觉小说 UI（立绘 / 台词框 / 8 表情 / 背景 / 摸头动画）           │
   │   ├ 语音：按住头录音 → ASR → 回复 → TTS 播放（唤醒「小胖小胖」）      │
   │   └ 技能执行器：串口 /dev/ttyS1 + SKILL 广播                         │
   └───────┬───────────────────────┬─────────────────────┬──────────────┘
           │ POST /agent/chat      │ /v1/audio/*         │ 下载形象包
           ▼                       ▼                     ▼
   ┌──── WSL 192.168.22.x（DHCP 每天漂）────┐
   │ :8002 agent  （DeepSeek 工具循环）      │
   │ :8000 voice  （faster-whisper + Piper） │
   │ :8010 avatar （形象 / 背景包）          │
   │ :8001 search （只绑 127.0.0.1，agent 调）│
   │ :8004/udp 发现（应答广播）              │
   │ :9880 dania  （GPT-SoVITS 克隆音色）    │
   └────────────────────────────────────────┘
```

> **Mac 不在鏈路裡**：沒有隧道、沒有 adb 技能橋（`skill_bridge.py` 已刪）。
> 動作由 agent 隨回覆下發 `actions[].json`，App 收到就用串口 `/dev/ttyS1` / `SKILL` 廣播自己執行。
>
> **2026-12-04 起後端地址不再寫死**：現場不給固定 IP，WSL 每天漂（`.132`→`.173`→`.190`）。
> `agent_server.py` 在 UDP 8004 應答 `XIAOPANG-DISCOVER`，App 在啟動 / 請求失敗 / 每分鐘巡檢時
> 自動重找（廣播 → 掃網段兩級兜底），形象包 URL 也按請求 Host 重寫。
> 詳見 [`backend/README.md`](backend/README.md#地址不固定udp-8004-自动发现)。

---

## 3. 端口总表

| 端口 | 服务 | 主机 | 代码 |
|---|---|---|---|
| 8000 | 语音 ASR + TTS（OpenAI 兼容） | WSL（IP 漂） | [`backend/voice/server.py`](backend/voice/server.py) |
| 8001 | 联网搜索（只绑 127.0.0.1） | WSL（IP 漂） | [`backend/search/search_server.py`](backend/search/search_server.py) |
| 8002 | Agent 大脑（DeepSeek 工具循环） | WSL（IP 漂） | [`backend/agent/agent_server.py`](backend/agent/agent_server.py) |
| 8004/udp | 内网自动发现（应答 `XIAOPANG-DISCOVER`） | WSL（IP 漂） | 同上 `discovery_loop()` |
| 8010 | 形象 / 背景包下发 | WSL（IP 漂） | [`backend/avatar/asset_server.py`](backend/avatar/asset_server.py) |
| 9880 | GPT-SoVITS `dania` 克隆音色 | WSL（IP 漂） | [`backend/voice/gptsovits/`](backend/voice/gptsovits/) |
| 31337 | root shell（提权链产物） | 机器人 | [`rootkit/exploit/`](rootkit/exploit/) |
| 5555 | adb（所有脚本的底座） | 机器人 | — |

---

## 4. 设备与地址

| 角色 | 地址 | 备注 |
|---|---|---|
| 机器人 adb | `192.168.22.203:5555` | 历史地址见过 `.148` / `.166` / `.50` / `.197` / `.232`，以现场为准 |
| WSL（大脑 + 语音 + 搜索 + 形象） | `192.168.22.x`，**每天漂** | `CIALLO0721`，16 核 / 15 GB / RTX 5050 8 GB；**不要写死**，机器人靠 UDP 8004 自动发现 |
| WSL SSH | `ssh -p 12333 poyen@frp-toe.com`（外网）/ `ssh poyen@192.168.22.x`（内网，防火墙已放行） | frp 反向隧道 + 局域网直连 |

> Mac 只用来编译/装机，不在运行时链路里。

---

## 5. 快速开始

```bash
# 1) 后端（WSL）：填 key 后部署 → systemd 拉起 agent/voice/search/avatar
cd backend/agent
cp config.example.json config.json     # 填 deepseek_key
./deploy_agent.sh

# 2) App（Mac）：编译 + 装机
cd ../../app-ai-chat
./build.sh
adb -s 192.168.22.197:5555 install -r deepseekai.apk

# 3) 让机器人指向后端 —— 通常不需要：App 会在启动/连不上时自己广播发现
#    只有要强制指定某个地址时才用这条
adb -s 192.168.22.203:5555 shell "am broadcast -f 0x20 -a com.dsh.ai.DEBUG_CONFIG \
  --es agent http://192.168.22.190:8002/agent/chat"
```

验证：

```bash
curl -X POST http://127.0.0.1:8002/agent/chat -H 'Content-Type: application/json' \
  -d '{"session":"robot1","text":"往前走一米"}'
```

---

## 6. 旧路径 → 新路径

2026-12-02 重组过一轮，旧文档里的路径按这张表换算：

| 旧 | 新 |
|---|---|
| `adbroot-192.168.22.50/ai/` | `app-ai-chat/` |
| `adbroot-192.168.22.50/ai/tools/vendor-db-repair/` | `rootkit/db-repair/` |
| `adbroot-192.168.22.50/voice-server/` | `backend/voice/` |
| `adbroot-192.168.22.50/websearch/` | `backend/search/` |
| `adbroot-192.168.22.50/app/` | `robot/robotctl/` |
| `adbroot-192.168.22.50/voice/` | `app-ai-chat/legacy/com.dsh.voice/` |
| `adbroot-192.168.22.50/REPORT.md` | `rootkit/REPORT.md` |
| `agent/` | `backend/agent/` |
| `avatar/` | `backend/avatar/` |
| `exoskeleton/` | `robot/exoskeleton/` |
| `botnav/` | `robot/botnav/` |
| `tools/eframe.py` | `robot/eframe.py` |
| `tools/camprobe/` | `robot/camprobe/` |
| `docs/patches/` | `app-ai-chat/docs/patches/` |
| `docs/robot-*.md` | `robot/docs/` |
| `firmware-patch/` | `rootkit/firmware-patch/` |
| `re/REPORT_系統邏輯.md` | `robot/docs/firmware-system-logic.md` |
| `update.zip` | `archive/firmware/update.zip`（不入库） |
| `re/` | `archive/reverse/`（不入库） |

---

## 7. 这个仓库的规矩

- **`archive/` 永不入库。** 里面有 875 MB 原厂 OTA、boot.img、dex 转储、逆向树。
  GitHub 单文件 100 MB 硬限，进去也推不上去。要看里面有什么，读
  [`archive/MANIFEST.md`](archive/MANIFEST.md)。
- **密钥不入库。** `.apikey`、`backend/agent/config.json`、`app-ai-chat/dsh.key` 全在
  `.gitignore` 里。`config.example.json` 是模板。
- **仓库必须 private。** 不是因为固件，是因为 `rootkit/` 里有提权链 + 签名私钥。
- **Live2D 美术是 CC BY-NC-SA 4.0**（`backend/avatar/` 的烘焙 PNG 属派生作品）。
  代码可以另议许可，美术要署名 + 非商业 + 相同方式共享。
