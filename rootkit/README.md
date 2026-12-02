# rootkit/ — 提权链 + 固件补丁 + DB 修复

> ⚠️ 这目录里的东西**只对你自己这台 Fabo E01 有效**，且在改坏之前请先确认
> [`../archive/MANIFEST.md`](../archive/MANIFEST.md) 里那份原厂 `update.zip` 还在。

三件事分开看：

| 目录 | 目标 | 代价 |
|---|---|---|
| [`exploit/`](exploit/) | 从 `uid=2000(shell)` 拿到 `init` 域全能力 root | 改 `/system/xbin/su` 的 page cache，需重刷才彻底回滚 |
| [`firmware-patch/`](firmware-patch/) | 废掉厂商「系统完整性/版本合法性」弹窗 | 刷机有变砖风险；也有两条不刷机的路 |
| [`db-repair/`](db-repair/) | 以 app uid 读写厂商 sqlite（`legality`、prefs） | 换机/清数据后要重做 |

---

## 1. 提权链（`exploit/`）

CVE-2016-5195 **Dirty COW** —— 内核 3.4.39（2013 年），远早于修复版本。

```
① Dirty COW 覆写 /system/xbin/su 的 page cache
   → 得到 uid=0(root)，但仍在 u:r:shell:s0 域
   → CapBnd 只有 SETUID|SETGID：setenforce / mount / /system 写全部被拒

② Dirty COW 覆写 /system/bin/logcat 首页
   → setprop persist.sys.evolver.debuglog 0→1 让 init 重新 exec 它
   → init 域执行，CapEff=CapBnd=ffffffffffffffff，写 /sys/fs/selinux/enforce=0
   → SELinux Permissive + 0.0.0.0:31337 root shell
```

关键坑（全踩过，`REPORT.md` 有完整复盘）：

- `mmap()` 可能返回 >`0xB0000000` 的地址，32 位 `lseek(2)` 传的是**带符号**偏移会拒 —— 必须用 `_llseek`。
- 用「读回自己映射的页」验证竞态是**假阳性**：lost race 时 payload 只在私有 COW 页里。
  必须重新 `open()+read()` 目标文件才算数。
- 非 PIE + `p_offset=0x54` 的 ELF 会让 `load_elf_binary()` 失败并被 SIGKILL ——
  单页 payload 需要 `PHDRS { text PT_LOAD FILEHDR PHDRS; }` 让 `p_offset==0`。

| 文件 | 用途 |
|---|---|
| `dcow.c` `start.S` `dcow` | Dirty COW 原语（ARMv7、freestanding、`_llseek`、fresh-read 验证） |
| `payload.S` `payload` `payload.pad` | stage-1：替换 setuid `su`（`setresuid(0)` + `execve("/system/bin/sh")`） |
| `execsh_tiny.S` `execsh_tiny.pad` `execsh_page1.bin` | 只占一页的 `su` payload（单页竞态用） |
| `onepage.ld` `rootshell.c` `rootshell2.pad` | 一页 ELF → init 域 TCP root shell + `setenforce 0` |
| `pwnlogcat.c` `pwnlogcat.pad` | 第一次「init 域能执行代码」的验证件 |
| `root.sh` | 重启后一键复现（`sh /data/local/tmp/root.sh`） |
| `su.orig` | 原厂 `/system/xbin/su`，回滚用 |
| `ctxprobe.c` `t_open.c` `tinyA.S` `hello.S` `hi.S` | 域/上下文探针、`open` 探针、最小 ELF 样例 |
| `check3.sh` `enum2.sh` `explore.sh` `sensors_payload.sh` | 拿到 root 后的设备侦察脚本 |

完整报告：[`REPORT.md`](REPORT.md)。侦察原始输出：[`docs/`](docs/)。

> `boot.img`（16 MB）、`ramdisk/`、`kernel.bin` 不在本目录 —— 在
> [`../archive/firmware/`](../archive/firmware/)（`boot.img` sha1 `6d9e99d9…`，未修改过）。

---

## 2. 固件补丁（`firmware-patch/`）

**问题**：刷机后联网，屏幕被全屏拦截 ——「无法进入… 本型号机器人不支持此系统 原因:版本冲突」。

**根因**：`com.efrobot.robot.core` 的 `RobotControlService` 每次状态上报都读
`efrobot.db → robot_version.legality`，等于 2 就 `new BanDialog().show()` 并清掉任务队列。
`legality` 是 `robot.services` 上报服务器后回写的 —— 刷过机就永远是 2。

**补丁**：改 dex 里 4 处等长条件分支（`if-eqz v6` → `if-eq v6, v6` 之类），
不改码表、不改 `insns_size`，只重算 checksum/SHA-1。**不重签 APK**（重签会丢
`android.uid.system`，整个机器人控制服务就起不来）。

三条路，按可行性排序：

| 方案 | 命令 | 前提 |
|---|---|---|
| 刷机（最干净） | `./build_firmware.sh` 生成 `update-patched.zip` | 有 PC 线刷工具 / 关掉验签的 recovery |
| A：DB 触发器（不刷机） | `./apply_db_trigger.sh <ip>:5555` | 需要 root + `../db-repair/asuid` |
| B：在线换 APK | `./patch_on_device.sh <ip>:5555` | root 有 `CAP_SYS_ADMIN` 能 remount `/system` |

> 我们**没有厂商私钥**，重打包后 OTA 签名必然对不上 —— 所以 AOSP recovery 验签那条路走不通。
> `update-patched.zip` 已按「只留原厂」的决定删除，需要时用 `./build_firmware.sh`
> 从 [`../archive/firmware/update.zip`](../archive/firmware/update.zip) 重新生成（约 5 分钟）。
> 详见 [`firmware-patch/README.md`](firmware-patch/README.md)。

---

## 3. DB 修复（`db-repair/`）

`asuid` / `uidrun` 是小型 ARM 程序，把进程切到指定 uid 后再 exec ——
因为厂商数据库归 `com.efrobot.*` 的 uid，`su` 拿到了 root 但没有 `dac_override` 时
**root 反而读不了**，得「降」到那个 uid 才能开 sqlite。

```sh
# 以 app uid 跑 sqlite
./asuid 10060 "/system/bin/sqlite3 /data/data/com.efrobot.robot.services/databases/efrobot.db 'select legality from robot_version'"
```

`repair.sh` 是做过的整体修复流程，`merge_db.py` 用来合并多份 dump 出来的库。
侦察拿到的原始库在 [`../archive/recon/dumps/`](../archive/recon/dumps/)。

---

## 4. 验证提权是否还在

```sh
printf 'id\ngetenforce\n' | nc 192.168.22.197 31337
# 期望：uid=0(root) context=u:r:init_shell:s0 / Permissive
```

不在了就：

```sh
adb push exploit/root.sh exploit/dcow exploit/rootshell2.pad /data/local/tmp/
adb shell 'chmod 755 /data/local/tmp/dcow && sh /data/local/tmp/root.sh'
```

## 5. 回滚

| 改动 | 回滚 |
|---|---|
| `/system/bin/logcat` page cache | **重启即恢复**（page cache 不进磁盘） |
| `/system/xbin/su` | 有 `:31337` 时 `mount -o rw,remount /system` 后 `cat su.orig > /system/xbin/su`；否则重刷 |
| `/system/app/*.apk` | 用原厂 `update.zip` 里的同名 APK 覆盖，删 `/data/dalvik-cache` 对应 odex |
| `efrobot.db` 触发器 | `DROP TRIGGER keep_legal` |
| boot 分区 | **从未修改** |
