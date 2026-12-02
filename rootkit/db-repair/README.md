# 廠商 App 崩潰循環修復（`com.efrobot.robot.services`）

## 症狀

機器人屏幕上每 1~2 秒彈一次

```
很抱歉,程序出现异常,即将退出
```

而且 `/sdcard/efrobot/crash/` 會被幾萬個日誌文件塞滿，`ls` 那個目錄會卡死。

## 根因

這不是本 App（`com.dsh.ai`）的問題，是廠商 `robot-services.apk`（`com.efrobot.robot.services`）
的資料庫升級 bug：

```
SQLiteException: duplicate column name: voiceprint
  ALTER TABLE robot_owner_info ADD voiceprint varchar(50)
  DBOpenHelper.onUpgrade(DBOpenHelper.java:211)
  SQLiteOpenHelper.getDatabaseLocked
  LocationDao.query(LocationDao.java:82)
  SocketService$1.run(SocketService.java:317)
```

- 代碼裡 `DBOpenHelper.DB_VERSION = 18`，但設備上 `efrobot.db` 的 `PRAGMA user_version` 只有 **8**。
- 打開資料庫時 `onUpgrade(8 → 18)` 逐條跑；其中一步 `ALTER TABLE robot_owner_info ADD voiceprint`
  在新建表時已經帶了 `voiceprint`，於是拋「duplicate column」。
- `SQLiteOpenHelper` 把 `onUpgrade` 包在事務裡，異常 → 回滾 → `user_version` 永遠停在 8，
  下次再跑同樣失敗。`SocketService` 啟動 → 查資料庫 → 崩潰 → 被系統重啟 → 再崩，無限循環。
- 崩潰由廠商 `CrashHandler` 接管，它 `Toast.makeText(ctx, "很抱歉,程序出现异常,即将退出").show()`，
  就是那條蠢 toast。它不是崩潰對話框，所以 `/data/system/dropbox` 裡沒有記錄，`logcat` 也被 ROM 關掉了。

## 修法

不去改廠商 APK（改 /system 需要重簽，風險大），而是**修資料庫**：

1. 停掉 App，把 `databases/efrobot.db`（version 8）改名為 `efrobot.db.old`，刪掉 `-journal`。
2. 啟動 App → 庫文件不存在 → `SQLiteOpenHelper.onCreate()` 會按 v18 建全套表（20 張，含
   `robot_owner_info`、`robot_state_info`、`domain_name_list` …），不再走壞掉的 `onUpgrade`。
3. 把舊庫裡還有的資料（`app_info` 15 行、`app_white_list` 66 行、`member_info`、`robot_info`、
   `robot_setting`）按「兩邊都有的列」`INSERT OR IGNORE` 合併進新庫。
4. 推回設備，`chmod 660`，重啟 App。

結果：`user_version=18`、新表齊全、舊資料保留，崩潰循環停止 → toast 消失。

## 為什麼需要 `uidrun`

機器人的 root（`/system/xbin/su`）只有 `CAP_SETUID/CAP_SETGID`，**沒有 `CAP_DAC_OVERRIDE`**，
所以 root 也讀不了 `/data/data/com.efrobot.robot.services/`（0700/0711）。但機器人 App uid 是
10060，`setuid(10060)` 之後就能讀寫它自己的資料。`uidrun` 就是一個 40 行的 ARM 靜態程序：
`setgid(10060) → setuid(10060) → execve("/system/bin/sh", {"sh","-c",argv[1]})`。

另外 `dalvikvm`/`app_process` 在這台 ROM 上起不來（runtime init 失敗），所以用純彙編，不依賴 libc。

## 用法

```sh
cd rootkit/db-repair
./build-uidrun.sh                       # 用 clang + build-tools 的 lld 交叉編譯 ARM 靜態程序
./repair.sh 192.168.22.197:5555         # 體檢 + 修復（會備份舊庫到 /sdcard）
```

`repair.sh` 會：

1. 用 `uidrun` 把 `efrobot.db` 複製到 app 私有 `files/`（755），`adb pull` 出來；
2. 檢查 `PRAGMA user_version`，已經是 18 就直接退出；
3. 舊庫改名、清 journal、拉起 App 讓它重建；
4. 拉新庫，用 `merge_db.py` 合併舊資料；
5. 推回、重啟 App、報告崩潰日誌數量變化。

## 驗證

修好之後應該看到：

```
$ adb shell 'ls /sdcard/efrobot/crash | wc -l'
132                     # 數字不再增長（修之前每 2 秒 +1）
$ adb shell 'dumpsys activity processes | grep -c "PERS.*robot.services"'
1                       # 進程穩定存活
```

## 順手清理

舊的崩潰日誌被旋轉到了 `/sdcard/efrobot/crash_old_*`（幾萬個文件，`ls` 會很久）。確認新庫穩定後可以刪：

```sh
adb shell 'rm -rf /sdcard/efrobot/crash_old_*'   # 慢，建議後台跑
```
