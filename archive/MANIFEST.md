# archive/ — 固件与派生大文件（**不入 git**）

这个目录被 `.gitignore` 排除（`/archive/*` + `!/archive/MANIFEST.md`），
只有本文件进仓库。理由：GitHub 单文件硬限 100 MB，`update.zip` 一个就 875 MB，
而且这些东西全部**可重建或可重新下载**，没必要在 git 历史里躺 2.5 GB。

- 本地体积合计：**2.5 GB**
- 重建入口：`rootkit/firmware-patch/build_firmware.sh`（依赖本目录的 `firmware/update.zip`）

---

## 1. `firmware/` — 固件（931 MB）

| 文件 | 大小 | SHA-1 / SHA-256 | 说明 |
|---|---|---|---|
| `update.zip` | 875 M | sha256 `78424ce086d084ad315c9804b764fc3f7412b1f70607f6a499953736930ff9cc` | **原厂全量 OTA**（917,606,501 B，SignApk 签名，1726 条目）。唯一保留的固件原包，回滚/重建的唯一依据 |
| `boot.img` | 16 M | sha1 `6d9e99d9da04fb8c591d307b2851b99220f7980d` | 提权之前的 boot 分区备份，**未修改过** |
| `kernel.bin` | 10 M | — | 从 `boot.img` 解出的内核 |
| `ramdisk.gz` | 1.9 M | — | 原压缩 ramdisk |
| `ramdisk/` | 15 M | — | 解包后的 ramdisk（`init.rc`、`init.sun9i.rc`、`sepolicy`、`initlogo.rle` …） |
| `apk/` | 12 M | — | 从设备 pull 的厂商 APK：`robot-core.apk`(2.0 M)、`robot-services.apk`(22 M)*、`robot-factorytools.apk`(8.1 M)、`robot-test-lower-computer.apk`(1.3 M)、`robot-test-sdk.apk`(749 K) |

\* `robot-services.apk` 为补丁版，在 `rootkit/firmware-patch/apk/`。

> **已删除**（2026-12-02，按「只留原厂」的决定）：
> - `update-patched.zip`（874 MB）—— `build_firmware.sh` 产物，5 分钟可重建
> - `update-patched.zip.sig`（634 MB）—— **误产物**，实为一次截断的 zip（头是 `PK\x03\x04`），不是签名

## 2. `reverse/` — `update.zip` 逆向工程（1.2 GB）

原 `re/` 整棵树：`raw/`（解包出的全量文件系统）、`out/`（分析产物）、`tools/`。

报告正文已抽出来入库：`robot/docs/firmware-system-logic.md`（电机/盖子/传感器系统逻辑）。

## 3. `recon/` — 设备侦察产物（41 MB）

| 路径 | 内容 |
|---|---|
| `sdk-dexdump.txt` | 25 M，`robot-test-sdk.apk` 的完整反编译（`robot/exoskeleton/sdk-api.json` 的原料） |
| `dex_factory/` `dex_robot-core/` `dex_robot-test-lower-computer/` `dex_robot-test-sdk/` | 各厂商 APK 抽出的 `classes.dex` |
| `corelib/` | `lib/armeabi-v7a/libGpioControl.so` |
| `rbot/` | 厂商 `core_config.xml` / `robotdata.db` / `efrobot.db` / `sleepStratTime.xml` |
| `dumps/` | `/data` 快照：`prefs/`（robot.services 的库与 prefs）、`data2/`、`settings.db`、`ef2.db`、`ef_check.db`、`efrobot_prefs.tar`、`efrobot_data2.tar`、`su_persist_readback.bin` |

## 4. `screens/` — 旧截图与 uiautomator dump（4.7 MB）

拿到 root 之后做界面侦察时的产物：34 张 png（`rt*` `st*` `ui*` `dv*` `full*` `panel` `tts` `estop` …）
+ 20 个 xml（`ui*.xml` `svc*.xml` `fac.xml` `set.xml` `full*.xml`）。
纯历史参考，`fac2/3/4.xml` 三份重复已删。

## 5. `external-mesl/` — 另一台设备（326 MB）

跟 Fabo E01 无关，是 **Mesl** 那台机器的透明代理线：`apkwork/`（`Mesl.apk` 73 MB + jadx 产物）、
`mesl_live/`（线上 config 快照）、`mesl_tp/`（透明代理脚本）。
分析文档在 `docs/external-mesl/`。

## 6. `docs/` — 官方资料与派生 PDF（9.7 MB）

| 文件 | 说明 |
|---|---|
| `E01商务版使用说明.pdf` | 厂商官方说明书 |
| `upgrade-plan-2026-12_2027-01.pdf` | `docs/upgrade-plan-2026-12_2027-01.md` 的渲染版（md 已入库） |

---

## 换机器 / 重装时怎么恢复

只恢复固件即可干活：

```bash
mkdir -p archive/firmware
cp /备份/update.zip archive/firmware/
shasum -a 256 archive/firmware/update.zip   # 应对上 78424ce0…
```

其余（`reverse/` `recon/` `screens/`）都是**可重造的中间产物**，丢了不致命；
真要重造，路径见 `rootkit/` 和 `robot/exoskeleton/gen_inventory.py`。
