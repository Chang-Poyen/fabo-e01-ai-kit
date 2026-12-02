# 去掉原廠「系統完整性校驗」（無法進入系統 / 版本衝突 警告）

## 問題

機器人刷機後接上網路，屏幕被全屏攔截：

```
无法进入…
本型号机器人不支持此系统
原因:版本冲突,请更换正确的机器人系统…
[关机]
```

偶爾還會在頂部彈「我们检测到您正在使用错误的系统版本，请重新启动机器人…」。

## 根因（逆向 robot-core.apk / robot-services.apk）

`com.efrobot.robot.core` 的 `RobotControlService` 每次狀態上報都會：

```java
int legality = IStatus.readVersionLegalityFormDB();   // 讀 /data 裡 efrobot.db 的 robot_version.legality
if (legality == 2 && xxx != 0) {                      // 2 = 被服務端判定「非法版本」
    new BanDialog(ctx).create();
    ...show();                                        // ← 那個「無法進入」全屏
    TaskManager.clearTaskGroup(); clearHeartTask();    // ← 順便把導航/任務清掉
    executeStopTask();
}
```

`legality` 是 `com.efrobot.robot.services` 上報伺服器後寫進資料庫的：
只要聯網、又偵測到固件版本和伺服器記錄不符（刷過機、換過系統），就寫 2，於是無限彈窗。

**所以「完整性校驗」= 這個 legality 判定，代碼在兩個 APK 的 dex 裡，不在 recovery、也不在
`update-binary` 裡。** 把讀取結果廢掉，警告就沒有了。

## 補丁內容（update.zip 內兩個 APK，只換 `classes.dex`）

| 檔案 | 位置 | 改寫 | 效果 |
|---|---|---|---|
| `robot-core.apk` | `RobotState.readVersionLegalityFormDB` `if-eqz v6` | `if-eq v6, v6` | 永遠走「cursor 為空」分支 → 回 0 |
| `robot-core.apk` | `RobotControlService` `if-ne v0, v1, +0xb9` | `if-eq v0, v0` | 永遠跳過 BanDialog + 停任務 |
| `robot-services.apk` | 同上 `RobotState.readVersionLegalityFormDB` | `if-eq v6, v6` | 服務側讀到的 legality 也是 0 |
| `robot-services.apk` | `HeartBeatService.parseMqttJson` moduleId==3000 分支 | `if-eq v4, v4` | 跳過服務端下發的「msg」橫幅 |
| `robot-services.apk` | `WarningDialog.show` 內 `Dialog.show()` | 6 bytes nop | 那條「我們檢測到您正在使用錯誤的系統版本…」不再顯示 |
| `robot-services.apk` | `RegisterService` 內 `RebootPromptDialog.show()` | 6 bytes nop | 「請重新啟動機器人」對話框不再彈 |

兩個補丁都是**等長指令改寫**（4 bytes），不改碼表、不改寄存器數、不改 `insns_size`，
所以不需要重排任何偏移，dex header 只重算 checksum/SHA-1；分支兩邊在靜態上仍可達，
Dalvik 校驗器不會報 dead code。

為什麼不重新簽 APK：

- `robot-core` 的 manifest 有 `android:sharedUserId="android.uid.system"`，**重簽就會失去 system uid**，
  整個機器人控制服務起不來。
- `/system` 下的 APK 在包解析時是按「trusted」方式收集證書的，不做 JAR 完整性驗證，
  所以**保留原 `META-INF`（原廠證書）+ 只替換 `classes.dex`** 即可，證書不變、system uid 保住。
- 兩個 APK 在 `update.zip` 裡沒有對應 `.odex`，首次開機會在 `/data/dalvik-cache` 重新 odex，
  補丁會生效。（若你的固件帶 `.odex`，要把 `system/app/robot-core.odex`、
  `robot-services.odex` 一起刪掉，否則會用舊 odex。）

## 用法

```sh
cd firmware-patch
./build_firmware.sh                 # 讀 ../../archive/firmware/update.zip → update-patched.zip（約 900MB）
```

腳本會做：取 APK → 打 dex 補丁 → 重建 APK（保留簽名塊）→ 重建整個 zip（其餘 1700+ 文件原樣）
→ 用本機 `dsh.key` 做 SignApk 相容的 v1 簽名。

## 刷機方式與限制（重要）

`update.zip` 是 **recovery OTA**，原包用廠商私鑰簽名（`META-INF/CERT.RSA`）。
我們沒有廠商私鑰，重打包後簽名必然對不上，所以：

| 刷機途徑 | 能否用 `update-patched.zip` |
|---|---|
| PC 燒錄/線刷工具（PhoenixSuit/LiveSuit 類，直接解包寫分區） | **能**（這類工具通常不驗 OTA 簽名） |
| 廠商 OTA App「馬上升級」→ 進 recovery | 取決於 recovery：AOSP recovery 會驗簽名 → 大概率失敗 |
| `adb sideload` / `apply update from ADB` | 同上，驗簽名會失敗 |
| 已關閉簽名校驗的 recovery（自製/TWRP） | **能** |

如果只能走 recovery 驗簽名那條路，還有兩個不刷機的辦法（見下）。

## 不刷機方案 A：資料庫觸發器（已在同系列機器上驗證過思路）

`legality` 存在 `/data/data/com.efrobot.robot.services/databases/efrobot.db` 的
`robot_version` 表。加一個觸發器，讓它永遠被改回 0：

```sh
./apply_db_trigger.sh 192.168.22.197:5555
```

腳本用 `asuid`（`../db-repair/asuid`）切到 app uid，往 DB 裡寫：

```sql
CREATE TRIGGER IF NOT EXISTS keep_legal AFTER UPDATE ON robot_version
BEGIN UPDATE robot_version SET legality = 0 WHERE _id = NEW._id; END;
```

即使 App 聯網後把 `legality` 寫成 2，觸發器也會立刻改回 0，`BanDialog` 不再出現。
缺點：換機器/清資料/刷機後要重做一次。

## 不刷機方案 B：線上換 APK（需要 /system 可 remount）

```sh
./patch_on_device.sh 192.168.22.197:5555
```

流程：把補丁後的兩個 APK push 到 `/data/local/tmp` → `mount -o rw,remount /system`
→ 覆蓋 `/system/app/*.apk` → 刪 `/data/dalvik-cache` 對應 odex → `reboot`。

> 前提是這台機器的 root 有 `CAP_SYS_ADMIN` 能 remount `/system`。之前那台 root 只有
> `CAP_SETUID/CAP_SETGID`，remount 會失敗；失敗就退回方案 A 或線刷。


## 交付物（已生成）

| 文件 | 說明 |
|---|---|
| `update-patched.zip` | 917 MB，1726 條目與原包一致（metadata / updater-script / update-binary / boot.img 原樣），只換了兩個 APK；已用 `dsh.key` 做 SHA-256 JAR 簽名（`jarsigner -verify` = jar verified） |
| `apk/robot-core.apk` | 補丁後的 robot-core（2.0 MB，僅 `classes.dex` 變，META-INF/證書原廠保留） |
| `apk/robot-services.apk` | 補丁後的 robot-services（23 MB） |
| `build_firmware.sh` | 從 `../../archive/firmware/update.zip` 一鍵重構（取 APK → 打補丁 → 重建 → 簽名） |
| `patch_dex.py` | dex 等長補丁工具（重算 checksum/SHA-1） |
| `apply_db_trigger.sh` | 不刷機方案 A：資料庫觸發器，legality 永遠 0 |
| `patch_on_device.sh` | 不刷機方案 B：在線換 APK（需 /system 可 remount） |

SHA-256（前 16 位）：`a0566eaf027ed60a`

## 刷哪個、怎麼刷（決策順序）

1. **先看你有沒有能刷自簽 OTA 的途徑**（PC 燒錄工具 / 關閉驗簽的 recovery）。有 → 直接刷
   `update-patched.zip`，這是最乾淨的結果：固件層就沒有那個校驗了。
2. 如果 recovery 一定驗原廠簽名 → **方案 A（DB 觸發器）** 最快，不用刷機；
   換機、清資料、重新刷機後要再跑一次。
3. 如果 `mount -o rw,remount /system` 能成功（root 有 CAP_SYS_ADMIN）→ **方案 B**，
   一次換掉兩個 APK，重啟生效，最接近刷機效果。

> 目前設備掉線（192.168.22.197 ping 不通），所以以上刷機/在線替換都還沒在實機上驗證；
> 補丁本身是等長指令改寫，dex 用 dexdump 反編譯確認過（`if-eq v6, v6` / `if-eq v0, v0`），
> 且兩個 APK 在固件裡沒有 `.odex`，首次開機會重新 odex。

## 風險

- 刷機有變磚風險，務必先留一份原廠 `update.zip`（本目錄的 `../../archive/firmware/update.zip` 就是）。
- 補丁只廢掉「版本合法性」判定，不改其他功能；`robot-core` 仍在，馬達/面罩/感測照舊。
- 如果廠商還用別的途徑（例如線上升級強制包、或 App 內另一條檢查）彈警告，需要再抓一次
  那個彈窗的窗口 owner 來定位。

## 驗證（刷完/打完補丁後）

```sh
# 1) 資料庫裡的 legality 應該一直是 0
adb shell "echo '/data/local/tmp/asuid 10060 \"/system/bin/sqlite3 /data/data/com.efrobot.robot.services/databases/efrobot.db \\\"select legality from robot_version\\\"\"' | /system/xbin/su"

# 2) 聯網後不應該再出現全屏 BanDialog
adb shell 'dumpsys window windows | grep -E "ty=2003|package=" | head'

# 3) 廠商進程應穩定存活
adb shell 'dumpsys activity processes | grep -c "PERS.*robot.services"'
```
