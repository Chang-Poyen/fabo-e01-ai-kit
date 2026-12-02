#!/usr/bin/env python3
"""走多远标定：验证「前进一米」到底走了多少，并生成 agent/calib.json。

跑在 Mac 上（要 adb + 机器人在线）。两种模式：

  1) 验证定距指令（需要 App 打过 distance-angle 补丁，会打 ODOM 日志）
     python3 calibrate_walk.py --dist 300 --speed 150
     → 发 {"move":{"dir":"forward","dist":300}}，从 /sdcard/ai.log 的 ODOM 行读里程，
       打印「指令 300mm / 实走 xxx mm / 误差 x%」。这一条不需要米尺。

  2) 标定计时速度（任何版本 App 都能用，但要米尺）
     python3 calibrate_walk.py --speed 150 --ms 3000 --measured-cm 45
     → 算 mm/s，写 calib.json 的 mm_s_per_speed，以后后端按这个换算 ms 兜底。
     省略 --measured-cm 就交互式问你要数字。

标定完重跑 agent（不要重启也行，下次 /agent/chat 会读新的 calib.json）。

参数：
  --dir forward|back|left|right   默认 forward
  --dist 300                     定距(毫米)，模式 1
  --speed 150 --ms 3000          计时，模式 2
  --measured-cm 45               模式 2 的实测距离（厘米）
  --serial 192.168.22.166:5555   指定设备；默认自动找 Fabo
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CALIB = os.path.join(HERE, "calib.json")
PKG = "com.dsh.ai"
COUNT_PER_MM = 7.03546          # 下位机里程当量（RobotControlService.TRANSCODING_COEFFICIENT）
TRACK_MM = 447.0
ADB = os.environ.get("ADB", "adb")


def adb(serial, *args, timeout=25):
    cmd = [ADB] + (["-s", serial] if serial else []) + list(args)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def detect_serial():
    out = adb(None, "devices").stdout
    for line in out.splitlines():
        if "\tdevice" not in line:
            continue
        dev = line.split("\t")[0].strip()
        try:
            m = adb(dev, "shell", "getprop ro.product.model").stdout.strip().upper()
        except Exception:
            continue
        if m.startswith("FABO"):
            return dev
    return ""


def broadcast(serial, payload):
    js = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    r = adb(serial, "shell", "am broadcast -f 0x20 -a %s.SKILL --es json '%s'" % (PKG, js))
    ok = "Broadcast completed" in (r.stdout + r.stderr)
    return ok, js


def log_tail(serial, n=400):
    return adb(serial, "shell", "tail -%d /sdcard/ai.log" % n).stdout


def log_lines(serial):
    try:
        return int(adb(serial, "shell", "wc -l /sdcard/ai.log").stdout.split()[0])
    except Exception:
        return 0


def log_since(serial, line_no, n=400):
    """只取第 line_no 行之后的新日志（避免把上一次动作的 ODOM 算进来）。"""
    return adb(serial, "shell", "tail -n +%d /sdcard/ai.log | tail -%d" % (line_no + 1, n)).stdout


def sniff_odom(serial, seconds):
    """读 /dev/ttyS1 里的 0x0502 里程帧，返回 [(left, right), ...]。

    注意：会和 robot-core 的读线程抢字节，只读几秒。SDK 的 getWheelFeedback() 在这台
    机器上没被填充（只有 -10000 哨兵），所以只能从串口拿真计数。
    """
    p = subprocess.Popen([ADB] + (["-s", serial] if serial else []) + ["shell", "cat /dev/ttyS1"],
                         stdout=subprocess.PIPE)
    buf, end = bytearray(), time.time() + seconds
    import select
    while time.time() < end:
        r, _, _ = select.select([p.stdout], [], [], 0.5)
        if r:
            chunk = p.stdout.read1(8192) if hasattr(p.stdout, "read1") else p.stdout.read(1)
            if not chunk:
                break
            buf += chunk
    p.kill()
    out = []
    for pl, ok in unframe(bytes(buf).replace(b"\r\n", b"\n")):
        if len(pl) >= 12 and ((pl[0] << 8) | pl[1]) == 3077 and ((pl[2] << 8) | pl[3]) == 1282:
            out.append((int.from_bytes(pl[4:8], "big"), int.from_bytes(pl[8:12], "big")))
    return out


def unframe(buf):
    """0xFD ... 0xF8 帧切分（与 tools/eframe.py 同一套，转义 + 校验）。"""
    frames, i, n = [], 0, len(buf)
    while i < n:
        if buf[i] != 0xFD:
            i += 1
            continue
        j, raw = i + 1, bytearray()
        while j < n and buf[j] != 0xF8:
            b = buf[j]
            if b == 0xFE and j + 1 < n:
                e = buf[j + 1]
                raw.append(0xFD if e == 0x7D else 0xF8 if e == 0x78 else 0xFE if e == 0x7E else e)
                j += 2
                continue
            raw.append(b)
            j += 1
        if j >= n:
            break
        if len(raw) >= 3:
            chk = (raw[0] + raw[1] + sum(raw[2:-1])) & 0xFF
            if chk == raw[-1]:
                frames.append((bytes(raw[2:-1]), True))
        i = j + 1
    return frames


def write_calib(mm_s_per_speed, extra=None):
    old = {}
    if os.path.exists(CALIB):
        try:
            old = json.load(open(CALIB, encoding="utf-8"))
        except Exception:
            old = {}
    old.update({"mm_s_per_speed": round(mm_s_per_speed, 4)})
    if extra:
        old.setdefault("measured", []).append(extra)
    json.dump(old, open(CALIB, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return old


def _delta_mm(before, after):
    """两次嗅探之间左右轮走了多少 mm（两轮平均）。"""
    if not before or not after:
        return None
    l0, r0 = before[-1]
    l1, r1 = after[-1]
    return ((l1 - l0) + (r1 - r0)) / 2.0 / COUNT_PER_MM


def mode_dist(a, serial):
    print("== 定距验证：%s %d mm @ speed %d" % (a.dir, a.dist, a.speed))
    before = sniff_odom(serial, 1.5)
    ok, js = broadcast(serial, {"move": {"dir": a.dir, "speed": a.speed, "dist": a.dist}})
    print("  广播:", js, "->", "OK" if ok else "FAILED")
    if not ok:
        return 2
    time.sleep(max(2.0, a.dist / float(max(20, a.speed))) + 1.5)
    after = sniff_odom(serial, 2.5)
    mm = _delta_mm(before, after)
    if mm is None:
        print("  没从串口读到 0x0502 里程帧（robot-core 可能正占着串口），改用模式 2 用米尺量")
        return 3
    mm = abs(mm)
    err = (mm - a.dist) / a.dist * 100.0
    print("  里程帧：%s -> %s" % (before[-1], after[-1]))
    print("  指令 %d mm ／ 实走 %.1f mm ／ 误差 %+.1f%%" % (a.dist, mm, err))
    if abs(err) <= 8:
        print("  → 定距指令准，保持 dist 走法")
    else:
        print("  → 偏差偏大，可记下系数 %.3f（实走/指令），或改用米尺标 mm_s_per_speed" % (mm / a.dist))
    return 0


def mode_time(a, serial):
    print("== 计时标定：%s speed %d ms %d" % (a.dir, a.speed, a.ms))
    before = sniff_odom(serial, 1.5)
    ok, js = broadcast(serial, {"move": {"dir": a.dir, "speed": a.speed, "ms": a.ms}})
    print("  广播:", js, "->", "OK" if ok else "FAILED")
    if not ok:
        return 2
    time.sleep(a.ms / 1000.0 + 1.5)
    after = sniff_odom(serial, 2.5)
    auto_mm = _delta_mm(before, after)
    cm = a.measured_cm
    if auto_mm:
        print("  （串口里程）本次走了约 %.1f mm" % abs(auto_mm))
        if cm is None and abs(auto_mm) > 30:
            cm = abs(auto_mm) / 10.0
            print("  用串口里程当实测值")
    if cm is None:
        try:
            cm = float(input("  用米尺量一下车走了多少厘米：").strip())
        except Exception:
            print("  没输入，取消")
            return 2
    mm = cm * 10.0
    mm_s = mm / (a.ms / 1000.0)
    per_speed = mm_s / a.speed
    print("  实走 %.0f mm / %.2f s = %.1f mm/s  → %.3f mm/s 每档速度" % (mm, a.ms / 1000.0, mm_s, per_speed))
    cfg = write_calib(per_speed, {"speed": a.speed, "ms": a.ms, "mm": round(mm, 1)})
    print("  已写入 %s : %s" % (CALIB, json.dumps(cfg, ensure_ascii=False)))
    print("  以后「前进一米」的计时兜底 ms = 1000 / (speed × %.3f) × 1000" % per_speed)
    return 0


def main():
    ap = argparse.ArgumentParser(description="走路距离标定")
    ap.add_argument("--dir", default="forward", choices=["forward", "back", "left", "right"])
    ap.add_argument("--dist", type=int, default=None, help="定距验证(mm)")
    ap.add_argument("--speed", type=int, default=150)
    ap.add_argument("--ms", type=int, default=3000)
    ap.add_argument("--measured-cm", type=float, default=None)
    ap.add_argument("--serial", default="")
    a = ap.parse_args()

    serial = a.serial or detect_serial()
    if not serial:
        print("找不到机器人（adb devices 里没有 Fabo 设备），用 --serial IP:5555 指定")
        return 1
    print("设备:", serial)
    if a.dist:
        return mode_dist(a, serial)
    return mode_time(a, serial)


if __name__ == "__main__":
    sys.exit(main())
