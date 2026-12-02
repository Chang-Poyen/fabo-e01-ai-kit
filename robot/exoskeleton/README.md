# 外骨骼工具包（先利其器）

給 Fabo E01 做的一次**實測盤點 + 可直接調用的技能通道**。Agent 之後要接記憶/編排時，
直接吃這裡的 `capabilities.json` 就行，不用再逆向一次。

## 文件

| 文件 | 說明 |
|---|---|
| `INVENTORY.md` | **盤點文檔**：可控執行器 / 105 項實測狀態 / 待開發接口 / 串口協議 |
| `capabilities.json` | 給 function calling 用的技能 schema（6 個技能 + 傳感器分組 + 待開發清單） |
| `exo.sh` | 命令列工具：`probe / walk / head / wing / led / dock / stop / log` |
| `probe-latest.txt` | 最近一次全量探測的原始輸出 |
| `sdk-api.json` | SDK 能力面（105 getter / 49 動作 / 17 管理器的完整方法表） |
| `sdk-dexdump.txt` | `robot-test-sdk.apk` 的反編譯（`sdk-api.json` 的來源） |
| `gen_inventory.py` | 重新生成 `INVENTORY.md`（讀 probe + sdk-api） |

## 用法

```sh
./exo.sh probe                  # 105 項狀態，直接打印
./exo.sh walk forward 120 1000  # 前進 1 秒（速度 20~200，到時自動停）
./exo.sh walk back 100 800
./exo.sh head nod               # 點頭 / left / right / center / shake
./exo.sh wing wave              # 揮手 / up / down
./exo.sh led 70                 # 燈帶 0~100；led off 關燈
./exo.sh dock                   # 回充電樁（紅外引導，20~40 秒）
./exo.sh stop                   # 全停
./exo.sh log 20                 # 看機器人日誌
```

全部走 App 的廣播通道（不需要 root、不經過大模型）：

```
adb shell am broadcast -f 0x20 -a com.dsh.ai.SKILL --es json '{"move":{"dir":"forward","speed":100,"ms":800}}'
adb shell am broadcast -f 0x20 -a com.dsh.ai.PROBE
```

## 重新盤點

```sh
adb -s 192.168.22.197:5555 shell "am broadcast -f 0x20 -a com.dsh.ai.PROBE"
adb -s 192.168.22.197:5555 shell 'sed -n "/PROBE-BEGIN/,/PROBE-END/p" /sdcard/ai.log' > probe-latest.txt
python3 gen_inventory.py        # 重算 INVENTORY.md
```

## 現狀（2026-12-01 實測）

- **能控制**：輪子（差速前後左右/停）、頭（轉/點頭/搖頭）、翅膀（舉/放/揮手）、燈帶、回充電樁。
- **能讀**：電量/電壓、電機電流、溫度/濕度、輪速方向、頭角/翅膀角、面罩、按鍵、充電樁型號電壓、投影儀與淨化器的狀態字段、導航/地圖狀態、臂/超聲波版本號等 105 項。
- **接了 SDK 但還沒接線**：投影儀（開關/亮度/梯形）、淨化器（開關/風速）、超聲波避障回調、紅外測距陣列、建圖。
- **此機型未上報**：托盤狀態、SOS 鍵、電源鍵、輪反饋（都是 `-10000`）。
- **已知坑**：`getHasConnectedPile()` 不可信（不在樁上也回 1）；廠商雲端已停 → SDK 的輪子/頭/翅指令會靜默丟棄，所以全部走串口直驅；`hasMap=false` → 離樁 `outChargingPile()` 無效，回樁用 `goToChargingWithoutMap()`（紅外）。
