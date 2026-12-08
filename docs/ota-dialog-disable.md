# 禁掉「檢查到新的升級包」全屏彈窗（Fabo E01 / 192.168.22.145）

2026-12-08 處理。彈窗無關閉鍵，只有「夜間自動升級 / 馬上升級」兩個按鈕，蓋在 Settings 上，
會擋住機器人操作。

![彈窗](evidence/ota_dialog.png)

## 元兇

`com.softwinner.update`（全志 Softwinner 的 OTA 客戶端，系統套用）

| 項 | 值 |
|---|---|
| APK | `/system/app/Update.apk`（2.4 MB，與 system 同簽名） |
| 進程 | `com.softwinner.update`，uid `u0_a39`(10039)，`PERSISTENT` |
| 窗口 | `ty=2003`（SYSTEM_ALERT_WINDOW）**懸浮層，不是 Activity**，所以返回鍵/手勢都關不掉 |
| 服務 | `com.softwinner.update/.UpdateService`，被 `com.efrobot.robot.core/.services.RobotControlService` bind |
| 定時 | AlarmManager RTC `startService(UpdateService)`，另有 `lastActivity` 週期性檢查 |

窗口 dump（`dumpsys window windows`）：

```
Window{419079c8 u0 com.softwinner.update}:
  mSession=... 2388:u0a10039   package=com.softwinner.update appop=SYSTEM_ALERT_WINDOW
  mAttrs=WM.LayoutParams{(0,0)(639x376) gr=#11 ty=2003 ...}
mCurrentFocus=Window{419079c8 u0 com.softwinner.update}
```

`uiautomator dump` 拿到的文案：

```
检查到新的升级包
新的升级包已经准备好 请选择以下方式进行升级
夜间自动升级 / 马上升级
```

即：**不是系統升級（Settings/SystemUpdate），是全志的 OTA 應用在聯網後自己彈的。**
`/cache` 裡並沒有真正的 `update.zip`，所謂「升級包已準備好」是它自己的說辭。

## 為甚麼 `pm disable` 沒用

這台 ROM 的 `pm`/`am` 是啞炮 —— 回 `rc=0`、零輸出、狀態不變：

```sh
pm disable com.softwinner.update      # rc=0，但 dumpsys 仍 enabled=0
pm disable --user 0 ...               # 同上
pm disable com.softwinner.update/.UpdateService  # 同上
am force-stop com.softwinner.update   # rc=0，PID 不變
```

`pm list packages` 本身正常（94 條），所以是 PMS 對 persistent 系統包靜默拒絕，不是 adb 的問題。
要走 root 直接動 `/system`。

## 處置（root）

root 通道用 `rootkit/exploit` 留下的 `:31337` 全權 shell（`u:r:init_shell:s0`，Permissive）：

```sh
printf 'id\n' | nc 192.168.22.145 31337
# uid=0(root) ... context=u:r:init_shell:s0
```

實際執行的三步：

```sh
mount -o rw,remount /system
mv /system/app/Update.apk /system/app/Update.apk.disabled
kill -9 <pid>
```

說明：

* 只 `kill` 不行 —— 套用是 `PERSISTENT` 且被 robot-core bind，system_server 會立刻用快取路徑
  重拉（實測 pid 2388 → 8423），並崩出 `Application Error: com.softwinner.update`。
* APK 移走後 PMS 仍在記憶體裡認得這個包，**必須重開機**才會從包列表消失。
* 重開機後 `/system` 保持在 rw（`remount` 不持久，但這次沒改回 ro，下次開機自然回 ro）。

## 驗證（重開機後）

```sh
pm path com.softwinner.update          # 無輸出
pm list packages | grep -i softwinner  # 無
ps | grep -i softwinner                # 無
dumpsys window | grep mCurrentFocus    # com.efrobot.launcher/...LauncherActivity
dumpsys alarm | grep -ci softwinner    # 0
ls -l /system/app/Update.*             # Update.apk.disabled
```

![已消失](evidence/after_disable.png)

（圖中剩下的是 `重要提醒` 安全提示，屬 launcher/settings 的正常首次提示，與 OTA 無關。）

## 回滾

```sh
mount -o rw,remount /system
mv /system/app/Update.apk.disabled /system/app/Update.apk
reboot
```

或直接重刷 `archive/` 裡的原廠 `update.zip`。

## 備註

* `:31337` 的 root shell 不持久（logcat 頁快取補丁，重開機即失效），重開機後要用
  `rootkit/exploit/root.sh` 重新觸發；`/system/xbin/su` 的 suid 仍有效（`u:r:shell:s0`，受限域）。
* adb 走 Wi-Fi 時 `.145:5555` 會偶發 `offline`（adbd 卡死），從 WSL 那台
  （`ssh -p 12333 poyen@frp-toe.com`，已授權）連是同一個 adb server，比較穩。
