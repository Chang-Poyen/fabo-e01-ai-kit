# 鲸鱼娘形象包（云端下发）

把 **DeepSeek娘 / 鲸鱼娘** 的 Live2D 模型做成「形象包」，由 WSL 上的资源服务下发，
机器人按需下载、校验、缓存、上屏。表情仍然走原来的 `ui.face` 通道，形象只是多了一个
`ui.avatar` 字段。

![八种表情](docs/expressions.png)

`neutral / happy / sad / angry / surprised / thinking / love / sleepy`，从左到右、上排到下排。

---

## 1. 用的是哪个模型

| 项 | 内容 |
|---|---|
| 模型 | `c_0120` · **DS鲸鱼娘**（VTube Studio 模型） |
| 绑骨 / 原画 | B站 **@氵六青** |
| 角色设定 | **上善无形** → **ZipZipPipe**（加 DeepSeek 元素 + 女仆装，明确声明 CC BY-NC-SA 4.0） |
| 打包仓库 | [Andersen216/dsh-whale-girl-live2d](https://github.com/Andersen216/dsh-whale-girl-live2d)（代码 MIT，美术 CC BY-NC-SA 4.0） |
| 规格 | 2 × 2048² 贴图，44 个表情，8 个动作（idle / 自拍 / 番茄酱 / 吹泡泡 / 喷水 / 开盖…） |
| 体积 | 原始模型 4.3 MB；烘焙后的表情包 5.6 MB |

> **许可**：CC BY-NC-SA 4.0 —— 署名、**非商业**、相同方式共享。自用/送人没问题；
> 一旦这台机器人变成收费产品、带货或周边，就必须先取得作者授权。
> 分发时把 `pack.json` 里的 `author` / `license` / `source` 一起带上。

### 还看过的其他来源（都没选）

| 仓库 | 有什么 | 为什么没用 |
|---|---|---|
| [A8Chann/dsh-pet-live2d](https://github.com/A8Chann/dsh-pet-live2d) | 同一套 `c_0120`，表情名是英文，多几个 motion | 和上面同源，中文表情名更好对门面 |
| [tegnike/deepseek-chan-vrm](https://github.com/tegnike/deepseek-chan-vrm) | 鲸鱼娘 **VRM 3D** 模型 | 3D，API 19 上跑不动 |
| [bloodarea/dsh-pets](https://github.com/bloodarea/dsh-pets) | 鲸鱼娘 **Spine 4.2** 包（不是 Live2D） | 格式不同，且只有三视图切换，没有拆件 |
| [xkk6663/dsh-live2d-mao](https://github.com/xkk6663/dsh-live2d-mao) | 带 Live2D 桌宠 | 里面是 Live2D 官方示例 **Haru**，不是鲸鱼娘 |
| [wytyKen/awesome-whale-girl](https://github.com/wytyKen/awesome-whale-girl) | 鲸鱼娘资源总表 | 用来找上面这些的索引 |

---

## 2. 为什么不直接在机器人上跑 moc3

`c_0120.moc3` 是 Cubism 3/4 格式，**只有 Live2D 官方的 Cubism Core 能解析**（格式不公开，
没有开源实现）。要在 API 19 的 Fabo-E01 上跑真 Live2D，得同时满足：

1. 拿到 `liblive2dcubismcore.so`（armeabi-v7a）—— 只能从 Live2D 官网下载 SDK 并接受许可，
   仓库/第三方不能随便分发；
2. 把 Cubism SDK for Java 的 Framework（几十个类）+ GLSurfaceView 渲染管线塞进这个
   纯 `aapt+javac+d8` 的手工构建里；
3. 祈祷 PowerVR G6230 的 GLES 3.0 驱动在 4.4 上不挑食。

所以这一版走**服务端烘焙**：WSL 用模型自己的 Web 运行时（pixi + pixi-live2d-display +
live2dcubismcore.min.js）把每个表情渲染成透明 PNG，机器人只负责播放。好处是：

- 零原生依赖，APK 还是 53 KB，API 19 直接跑；
- 想要新表情 = 加一行映射、重新烘焙，机器人下次对话自动换包；
- 将来真上了 Cubism Core，`AvatarView` 换成 GLSurfaceView 即可，协议不用动。

代价：只有静帧（呼吸 + 眨眼是 Canvas 补的），没有实时物理摆动和口型。

---

## 3. 架构

```
                WSL (CIALLO0721 · 192.168.22.132)                     Fabo-E01
┌────────────────────────────────────────────┐        ┌──────────────────────────┐
│ agent_server.py :8002                      │        │ com.dsh.ai               │
│   ui.avatar / ui.bg = {id,ver,url,sha256}  │◀──────▶│  applyUi()               │
│                                            │  直连   │   ├ face / status        │
│ asset_server.py :8010                      │  内网   │   ├ avatar → AvatarSync   │
│   /avatars/index.json                      │        │   └ bg     → 同一套同步   │
│   /avatars/<id>/<ver>.zip                  │───────▶│  解压到                   │
│ packs/<id>/<ver>/  ← 烘焙 / 生成产物        │        │  files/avatar/<id>/<ver>/ │
└────────────────────────────────────────────┘        │  AvatarView / Background  │
                                                      └──────────────────────────┘
```

> **机器人直连 WSL**（内网可达），Mac 上没有任何隧道或技能桥了。
> WSL 的 IP 每天漂，`ui.avatar.url` / `ui.bg.url` 由 agent 按请求的 `Host` 重写
> （`retarget_url`），所以 `server.json` 里的 `public_base` 写死也不影响机器人下载。

### 协议：`/agent/chat` 的 `ui` 字段

```json
{
  "reply": "你好呀！",
  "ui": {
    "face": "happy",
    "status": "说话中…",
    "bubble": "你好呀！",
    "sources": [],
    "avatar": {
      "id": "deepseek_chan",
      "ver": "1.0.0",
      "url": "http://192.168.22.88:8010/avatars/deepseek_chan/1.0.0.zip",
      "sha256": "0259692bfc8a7615d7a9a7e0be4d35b7427c3718f04af2b78d7f423b8c3f4b1f",
      "size": 5786639
    }
  }
}
```

App 侧规则（`MainActivity.applyAvatar`）：

- 本地有 `<id>/<ver>/.ok` → 直接用，不联网；
- 没有 → 后台下载 → `sha256` 对不上就删掉重来 → 解压到 `.tmp` → 改名 → 写 `.ok`；
- 下载/解压失败 → 日志 `AVATAR fail …`，界面退回眼睛模式（不黑屏）；
- 同一个 `id@ver` 一轮没下完不会被下一条消息重复触发。

### 包格式

```
# 形象包（kind 缺省 = avatar）
pack.json                {id, ver, name, author, license, source, canvas{w,h}, default, faces{}}
faces/<face>.png         睁眼帧
faces/<face>.closed.png  闭眼帧（眨眼用，可以缺省）

# 背景包（kind = background）
pack.json                {id, ver, kind:"background", image:"bg.png", canvas{w,h}}
bg.png
```

1.1.0 起多一段摸头动画：

```
pat/00.png … pat/05.png   被摸头时播的 6 帧（用模型的 ParamAngleZ/Y 烘出来的）
pack.json: "pat": {"fps": 10, "frames": ["pat/00.png", …]}
```

`AvatarView` 只认 `pack.json`：画布尺寸、默认表情、每个表情的两张图、摸头帧列表。
`BackgroundView` 只认 `image`，等比放大后居中裁切铺满。

`ui` 里两个字段是并列的，一次下发两个包：

```json
{"ui":{"face":"happy",
  "avatar":{"id":"deepseek_chan","ver":"1.0.0","url":"http://192.168.22.132:8010/avatars/deepseek_chan/1.0.0.zip","sha256":"…","size":5786639},
  "bg":    {"id":"blue_tech",   "ver":"1.0.0","url":"http://192.168.22.132:8010/avatars/blue_tech/1.0.0.zip","sha256":"…","size":236517}}}
```

资源服务的清单里带 `kind`，agent 按 kind 各取第一个。

---

## 3.5 背景包（可爱科技风 · 蓝色）

背景不是素材站找的，是**程序生成**的：`bake/gen_bg.py` 用 PIL 画一张 1280×800 的
深蓝渐变 + 青色极光 + 网格 + 星星 + 圆环 + 光斑（无第三方素材，许可干净）。

```bash
python3 bake/gen_bg.py ./out --id blue_tech --ver 1.0.0   # → out/bg.png + out/pack.json
# 传到 WSL 的 packs/blue_tech/1.0.0/，再 ./publish.sh
```

![背景](docs/bg-blue-tech.png)

真机上背景铺最底层，立绘居中，台词框压在两者之上。

## 4. 烘焙（WSL / Mac 都能跑）

```bash
# 一次性准备（WSL 上没 node 的话）
#   node → 解压到 ~/opt，npm i puppeteer；或者直接在 Mac 上跑，传 CHROME_PATH
python3 -m http.server 8099 --bind 127.0.0.1 --directory bake/site &   # 提供模型 + 运行时

node bake/render.js probe                  # 先看取景（输出 probe-*.png）
node bake/render.js out ./pack             # 烘焙 8 个表情 × 睁/闭 → pack/
```

- 取景由 `ZOOM` / `DX` / `DY` 控制，当前 `0.17 / -55 / 0` = **整只角色（头 + 两侧头发 + 尾巴 + 小桌子）**。
  ⚠️ 早期用的 `0.30 / 0 / 30`（胸像）会把头饰和两侧头发切出画面——**素材就切了，端上再怎么缩放都救不回来**。
  判断办法：扫一遍 PNG 的 alpha，看内容有没有贴死四条边：

  ```python
  from PIL import Image; import numpy as np
  A = np.array(Image.open("faces/neutral.png").convert("RGBA").getchannel("A"))
  ys, xs = np.where(A > 24)
  print(xs.min(), ys.min(), xs.max(), ys.max())   # 0 / 0 / 639 / 799 = 四边都切了
  ```

- 烘焙时还会写一个 `pack.json` 的 `bounds`（**所有帧内容框的并集**），端上直接用它做取景基准；
  不然每换一次表情画幅会因为内容框不同而跳一下（早期就踩过这个坑）。
- 表情用 `exprs.json`（从模型 `manifest.json` 抽出来的「表情名 → 参数表」）**手动 blend**，
  因为 expressionManager 在有 idle 动作时会被冲掉；
- 每张图都重新 `boot()` 模型 —— 表情是叠加量，不重建会串味。

表情映射在 `bake/render.js` 的 `FACE_MAP`：

| 门面 `ui.face` | 模型表情 |
|---|---|
| `neutral` | （不套，模型待机脸） |
| `happy` | 开心兴奋 |
| `sad` | 悲伤 |
| `angry` | 生气 |
| `surprised` | 感叹号 |
| `thinking` | 问号 |
| `love` | 爱心眼 |
| `sleepy` | 闭眼口水 |

---

## 5. 部署 / 换包

```bash
# Mac：把服务和配置传到 WSL（首次或改了 server.json/asset_server.py）
scp -P 12333 asset_server.py server.json publish.sh poyen@frp-toe.com:~/assets/live2d/

# WSL：打包 + 重启资源服务（systemd 用户服务，占 :8010）
ssh -p 12333 poyen@frp-toe.com 'cd ~/assets/live2d && ./publish.sh'

# 验证（在 WSL 本机跑，:8010 绑 0.0.0.0，内网也能直连）
curl -s http://127.0.0.1:8010/avatars/index.json | python3 -m json.tool
curl -s -o /dev/null -w '%{http_code} %{size_download}\n' \
  http://127.0.0.1:8010/avatars/deepseek_chan/1.0.0.zip
```

只补摸头帧（不用重烘表情）：`node bake/render.js pat ./pack`（会顺带更新 `pack.json` 的 `pat` 段）。

换新表情 / 新形象：

1. 改 `bake/render.js` 的 `FACE_MAP`（或换 `bake/site/model/` 里的模型）；
2. `node bake/render.js out ./pack`，`PACK_VER=1.1.0` 换版本号；
3. 传到 WSL 的 `packs/<id>/<ver>/`，`./publish.sh`；
4. 机器人下一轮对话自动下载新版本（旧目录会被替换）。

WSL 目录：

```
~/assets/live2d/
├── asset_server.py / server.json / publish.sh
├── src/deepseek_chan/          原始 Live2D 模型（4.3 MB，c_0120.*）
├── bake/site/                  烘焙用的静态站（vendor 运行时 + 模型 + exprs.json）
└── packs/deepseek_chan/
    ├── 1.0.0/                  解开的包（pack.json + faces/）
    └── 1.0.0.zip               实际下发的文件（5.6 MB）
```

---

## 6. 已验证 / 待验证

已验证：

- `asset_server.py` 在 WSL :8010 出清单和 zip，经 Mac 隧道 3 MB/s；
- `/agent/chat` 的 `ui.avatar` 字段正确下发给机器人（真机日志
  `AGENT ui {…"avatar":{…}}`）；
- 机器人收到后开始下载：日志 `AVATAR download deepseek_chan@1.0.0 5786639B`，
  缓存目录里出现 `1.0.0.part` → `1.0.0.tmp/faces/*.png`（解压进行中）。

待验证（当时机器人掉线，ping 不通）：

- 解压完成 → `AVATAR ready` → 立绘上屏的实际效果与位置；
- 8 种表情在真机上的切换节奏（现在切表情是硬切 + 0.1s 淡入）。

---

## 7. 下一步可做

- **真 Live2D**：拿到 Cubism SDK（Java + Core armeabi-v7a）后，`AvatarView` 换成
  `GLSurfaceView` 版本，`pack.json` 加一个 `live2d` 段指向 moc3 + motion，App 优先走真渲染、
  失败回落静帧。协议不变。
- **口型**：模型有 `LipSync` 参数组（`ParamMouthOpenY` 之类），静帧版可以用 TTS 的
  音量包络做两帧切换（闭嘴/张嘴），成本很低。
- **动作**：`c_0120` 自带 8 个 motion（自拍、吹泡泡、喷水…），同样可以烘焙成小序列帧，
  按 `ui.motion` 触发，比如回充时播「挥手」。
- **换装**：模型有 44 个表情，其中墨镜、圆眼镜、头箍、猫猫贴纸这些可以做成
  `ui.accessory`，和表情正交叠加（烘焙时把两组参数一起 blend 即可）。

## 奶蛙形象包（naiwa，2026-12-08）

素材来自 [Nailong-Studio/NaiWa-Wallpaper](https://github.com/Nailong-Studio/NaiWa-Wallpaper)（406 个二创素材，
**每个文件都标了 license**：MIT / CC BY 4.0）。挑了 8 张 emote PNG 做成形象包：

| face | 素材 |
|---|---|
| neutral | 奶蛙-悠闲站立.png |
| happy | 奶蛙-立绘-站立.png |
| sad | 奶蛙-委屈低落.png |
| angry | 奶蛙-气鼓鼓.png（白底抠图） |
| surprised | 奶蛙-疑惑.png（白底抠图） |
| thinking | 奶蛙-托腮.png（白底抠图） |
| love | 奶蛙-吐舌比心.png |
| sleepy | 奶蛙-打哈欠.png |

生成：`python3 bake/gen_avatar.py packs/naiwa/1.0.0 --id naiwa --ver 1.0.0 --name 奶蛙 --src <八张图目录>`
（`gen_avatar.py` 自带的自定义图模式：等比缩放、贴底居中、透明画布；没给 `.closed.png` 就不眨眼）。
agent 侧用 `avatar_id: "naiwa"` 指定；换回其它包改这一项即可（当前默认 `nailong`）。

> 素材 MIT/CC BY 4.0 可再用，**奶蛙角色本身的权利仍属原方**：自用可以，别商用。

## 奶龙形象包 2.0.0（waifu2x 放大版，2026-12-08）

素材：[zhangkk833-byte/dsh-nailong-pet](https://github.com/zhangkk833-byte/dsh-nailong-pet) 的精灵帧
（README 注明取自 CC BY 4.0 图集，126~161×198 的小图）。用 waifu2x（art CUnet，ONNX）做 **2×2 = 4×**
放大到 ~500×792，预乘 alpha 避免透明边发黑，再按 8 表情装包。

| face | 帧 |
|---|---|
| neutral | r00_c00（站姿） |
| happy | r04_c01（大笑） |
| sad | r05_c00（打哈欠/低落） |
| angry | r08_c03（斜眼） |
| surprised | r05_c01（张嘴） |
| thinking | r08_c00（手抵下巴） |
| love | r08_c01（脸红比心） |
| sleepy | r05_c03（躺平） |

放大模型：`Library-Mutsumi/waifu2x_onnx` 的 `cunet/art/noise0_scale2x.onnx`（4.9MB，CPU 推理）。
注意它的输出是 `2*输入 - 72`：四周补 36 再裁回，否则会得到“放大的局部”。

> 精灵图没有闭眼帧，所以这一版不眨眼；要眨眼就补 `<face>.closed.png` 重烘。
