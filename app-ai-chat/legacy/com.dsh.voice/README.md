# DeepSeek Voice — 机器人语音对话 Demo

用 **DeepSeek** 替换机器人原来的“对话大脑”，保留它已有的讯飞语音链路（ASR/TTS）。
适用于 Fabo-E01（Android 4.4.2，`cn.efrobot.speech`）。

## 架构

```
麦克风 ──► cn.efrobot.speech (讯飞 ASR)
              │  PUSH_RECOGNITION_RESULTS
              ▼
        com.dsh.voice (本 App)
              │  HTTPS POST /chat/completions
              ▼
        api.deepseek.com  (deepseek-chat)
              │
              ▼
        ACTION_TTS {"content": 回复}
              │
              ▼
        机器人扬声器  ──► 自动再次 SPEECH_START（连续对话）
```

### 用到的机器人接口

| 用途 | Action / Extra |
|---|---|
| 启动识别 | `com.efrobot.speech.action.SPEECH_START`（extra：`packageName`、`isNeedASR`） |
| 识别结果 | `com.efrobot.speech.action.PUSH_RECOGNITION_RESULTS`（extra：`speechRecognationResult`、`packageName`） |
| 语音合成 | `com.efrobot.speech.voice.ACTION_TTS`（extra：`data` = `{"content":"..."}`） |
| 停止识别 | `com.efrobot.speech.action.SPEECH_STOP` |

## 使用

1. 安装 APK：

   ```sh
   adb install -r voice/deepseekvoice.apk
   ```

2. 配置 DeepSeek API Key（二选一）：
   - App 里直接输入后点「开始」（会保存到 SharedPreferences）
   - 或写入文件：`adb push key.txt /sdcard/deepseek_key.txt`
     （文件内容就是 `sk-...` 一行）

3. 打开 App：`adb shell am start -n com.dsh.voice/.MainActivity`
   点「开始」，然后对机器人说话。

4. 「测试」按钮会跳过 ASR，直接用一句话走 DeepSeek→TTS，方便验证网络/Key。


## 唤醒方式（拍头唤醒）

原厂 `cn.efrobot.speech` 的唤醒链路是：**头部按键/触摸（head key）→ MCU → core 更新
headKeyState → 广播 `com.efrobot.speech.action.WAKE_UP_SPEECH` → 语音助手开始识别**。

本 Demo 两种方式都接：

1. **轮询 head key**（与 speech 的 `HeadKeyEvent` 同源）：通过 SDK 的
   `RobotManager.getHeadKeyState()` 每 60ms 读一次，
   `HEADKEY_STATE_AWAKEN = 1` 即判定为拍头 → 立即开始连续对话。
   状态值：`UP=0`、`AWAKEN=1`、`STOP=2`。
2. **监听唤醒广播** `com.efrobot.speech.action.WAKE_UP_SPEECH`
   （可用 `am broadcast` 模拟，便于测试）。

拍头 → 唤醒 → 连续对话：

```
HEADKEY 0 -> 1          # 拍头
唤醒 -> 开始连续对话
-> SPEECH_START
ASR: ...   → HTTP 200 → TTS -> ...
-> SPEECH_START          # 自动继续听（连续对话）
```

## 连续对话

- 每轮回复 TTS 后，按回复长度延迟 1.5–7.5s 自动再次 `SPEECH_START`。
- 12 秒没听到内容 → 重试，最多 3 次 → 回待机。
- 再次拍头可随时重新唤醒（对话中拍头会打断并重新听）。

## 已验证

- `HTTP 200`：用真 key 跑通两轮连续对话（问名字/问时间，均返回 DeepSeek 回复并 TTS）。
- `HTTP 401 Authentication Fails`：假 key 时的鉴权路径验证（TLS/请求体正确）。
- 广播 → DeepSeek → TTS 全链路在真机跑通（日志：`/sdcard/dsvoice.log`）。
- 内建 **DigiCert Global Root G2** 根证书（Android 4.4 根证书库太旧，否则
  `Trust anchor for certification path not found`）。

## 替换旧软件

机器人原来的 `cn.efrobot.speech` 同时承担 **ASR/TTS 引擎** 和 **脸部 UI**。
本 Demo 的做法是：**保留它当引擎，把对话逻辑换成 DeepSeek**。

- 无损替换：装好本 App，点开始即可；`cn.efrobot.speech` 继续提供麦克风/扬声器能力。
- 开机自启：把 `am start -n com.dsh.voice/.MainActivity` 放进开机脚本，
  或告诉我，我可以加一个 `BOOT_COMPLETED` 接收器。
- 如果要彻底不用讯飞（自建 ASR/TTS），这台的 Android 4.4 没有标准
  `RecognitionService`/TTS 引擎（`tts_default_synth=null`），需要接云端
  ASR/TTS 或移植讯飞 SDK，工作量会大很多。

## 已知问题

- `cn.efrobot.speech` 的 Activity 偶尔会卡在 resume，导致所有 App 无法切前台。
  处理：root 杀掉它，系统会自动重启：

  ```sh
  adb shell 'echo "for p in $(ps | grep cn.efrobot.speech | grep -v grep | awk \"{print \\$2}\"); do kill -9 \$p; done" | /system/xbin/su'
  ```

- 底部「右轮停止」是 core 的残留 Toast，与本 App 无关。

## 文件

| 文件 | 说明 |
|---|---|
| `deepseekvoice.apk` | 可直接安装的 Demo |
| `src/com/dsh/voice/MainActivity.java` | 全部逻辑（ASR 广播、DeepSeek、TTS、连续对话） |
| `AndroidManifest.xml` | 权限：INTERNET / READ_EXTERNAL_STORAGE / WRITE_EXTERNAL_STORAGE |
