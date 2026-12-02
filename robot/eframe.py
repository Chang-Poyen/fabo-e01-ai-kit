#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
eframe.py — E01 / Fabo 機器人下位機（MCU）串口幀工具

逆向依據（全部來自實機 APK 反編譯）：
  SerialPortWriter.processData() : com.efrobot.robot.core.task.SerialPortWriter
  WheelTask                      : com.efrobot.robot.core.task.WheelTask
  CompatibleUtils                : openSerialPort("/dev/ttyS1", 115200)

幀格式
    FD  [len_hi] [len_lo]  <payload...>  [checksum]  F8
    len      = payload_len + 5
    checksum = (len_hi + len_lo + sum(payload)) & 0xFF
    轉義（連 checksum 一起轉義）：FD -> FE 7D / F8 -> FE 78 / FE -> FE 7E
    payload  = [target 2B BE][order 2B BE][body...]
    target   = 3077 (0x0C05) 輪子 / 3073 控制 / 3075 超聲波 / 3079 導航

距離/角度指令（order）
    265 前進定距  body = speed(2) distance(2) newTask(1)          -> 12B
    266 後退定距  body = speed(2) distance(2) newTask(1)          -> 12B
    263 左轉定角  body = speed(2) angle(2)   newTask(1)           -> 12B
    264 右轉定角  body = speed(2) angle(2)   newTask(1)           -> 12B
    257/258/259/260 前/左/右/後  body = speed(2) newTask(1)       -> 10B
    261 停止      body = (空)                                     -> 8B
    1539 里程回饋 body = order(1)   0=關 1=單次 2=連續            -> 10B
回饋（MCU -> 主機）
    1282 (0x0502)  body = leftMileage(4B BE) rightMileage(4B BE)  單位：計數
                   換算 7.03546 count/mm（≈1440 count/rev，輪徑約 65mm）

用法
    ./eframe.py front 1000                 # 前進 1000mm（自動每 0.5s 補發心跳）
    ./eframe.py front 1000 --speed 150
    ./eframe.py back 500
    ./eframe.py left 90                    # 原地左轉 90 度
    ./eframe.py right 45 --speed 180
    ./eframe.py stop
    ./eframe.py odom on|off
    ./eframe.py raw 0c 05 01 09 00 c8 03 e8 01 00 00 00
    ./eframe.py --dry-run front 1000       # 只印十六進位，不下發
    ./eframe.py sniff 8                    # 讀 8 秒串口（會與 robot-core 搶字節，慎用）
"""

import os
import subprocess
import sys
import tempfile
import time

STX = 0xFD
ETX = 0xF8
ESC = 0xFE

T_WHEEL = 3077

O_FRONT, O_LEFT, O_RIGHT, O_BACK = 257, 258, 259, 260
O_STOP = 261
O_LEFT_ANGLE, O_RIGHT_ANGLE = 263, 264
O_FRONT_DIST, O_BACK_DIST = 265, 266
O_WHEEL_FEEDBACK = 1539

SPEED_DEFAULT = 200      # WheelTask.SPEED_DEFAULT = RobotState.ROBOT_DATA_INDEX_NAVIGATION = 200
SPEED_MAX = 400          # WheelTask.SPEED_MAX = ROBOT_STATE_INDEX_ULT_MOTOR_UPDATE = 400

ADB = os.environ.get("ADB", "adb")
SERIAL = "/dev/ttyS1"


# ---------------------------------------------------------------- 編碼
def esc(b):
    if b == STX:
        return bytes([ESC, 0x7D])
    if b == ETX:
        return bytes([ESC, 0x78])
    if b == ESC:
        return bytes([ESC, 0x7E])
    return bytes([b])


def frame(payload):
    """payload = target(2) + order(2) + body。回傳可直接寫入 /dev/ttyS1 的位元組。"""
    ln = len(payload) + 5
    hi, lo = (ln >> 8) & 0xFF, ln & 0xFF
    chk = (hi + lo + sum(payload)) & 0xFF
    out = bytearray([STX])
    out += esc(hi) + esc(lo)
    for b in payload:
        out += esc(b)
    out += esc(chk) + bytes([ETX])
    return bytes(out)


def u16(v):
    return bytes([(v >> 8) & 0xFF, v & 0xFF])


def payload(target, order, body=b""):
    return u16(target) + u16(order) + body


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def p_front_dist(mm, speed=SPEED_DEFAULT, new_task=1):
    return payload(T_WHEEL, O_FRONT_DIST, u16(speed) + u16(mm) + bytes([new_task, 0, 0, 0]))


def p_back_dist(mm, speed=SPEED_DEFAULT, new_task=1):
    return payload(T_WHEEL, O_BACK_DIST, u16(speed) + u16(mm) + bytes([new_task, 0, 0, 0]))


def p_left_angle(deg, speed=SPEED_DEFAULT, new_task=1):
    return payload(T_WHEEL, O_LEFT_ANGLE, u16(speed) + u16(deg) + bytes([new_task, 0, 0, 0]))


def p_right_angle(deg, speed=SPEED_DEFAULT, new_task=1):
    return payload(T_WHEEL, O_RIGHT_ANGLE, u16(speed) + u16(deg) + bytes([new_task, 0, 0, 0]))


def p_move(order, speed=SPEED_DEFAULT):
    return payload(T_WHEEL, order, u16(speed) + bytes([1, 0, 0, 0]))


def p_stop():
    return payload(T_WHEEL, O_STOP, bytes(4))


def p_odom(mode):
    # 廠商 WheelTask.setWheelFeedBack(): createDataArray(4+6) → body 6 bytes
    return payload(T_WHEEL, O_WHEEL_FEEDBACK, bytes([mode, 0, 0, 0, 0, 0]))


# ---------------------------------------------------------------- 解碼
def unframe(buf):
    """從位元組流中切出幀，回傳 (payload, checksumOk) 清單。"""
    frames = []
    i, n = 0, len(buf)
    while i < n:
        if buf[i] != STX:
            i += 1
            continue
        j, raw, ok = i + 1, bytearray(), True
        while j < n and buf[j] != ETX:
            b = buf[j]
            if b == ESC and j + 1 < n:
                e = buf[j + 1]
                raw.append(STX if e == 0x7D else ETX if e == 0x78 else ESC if e == 0x7E else e)
                j += 2
                continue
            raw.append(b)
            j += 1
        if j >= n:
            break                      # 幀未收完
        if len(raw) >= 3:
            chk = (raw[0] + raw[1] + sum(raw[2:-1])) & 0xFF
            frames.append((bytes(raw[2:-1]), chk == raw[-1]))
        i = j + 1
    return frames


def explain(p):
    if len(p) < 4:
        return "短幀 " + p.hex(" ")
    tgt = (p[0] << 8) | p[1]
    order = (p[2] << 8) | p[3]
    body = p[4:]
    if order == 1282 and tgt == T_WHEEL and len(body) >= 8:
        left = int.from_bytes(body[0:4], "big", signed=False)
        right = int.from_bytes(body[4:8], "big", signed=False)
        return ("里程 %d/%d count  =  %.1f / %.1f mm  (差 %.1f mm)"
                % (left, right, left / 7.03546, right / 7.03546,
                   (left - right) / 14.07092))
    names = {257: "前進", 258: "左移", 259: "右移", 260: "後退", 261: "停止",
             263: "左轉定角", 264: "右轉定角", 265: "前進定距", 266: "後退定距",
             1539: "里程回饋", 1283: "輪/頭/翅狀態"}
    return "target=%d order=%d(0x%04X %s) body=%s" % (tgt, order, order, names.get(order, "?"), body.hex(" "))


# ---------------------------------------------------------------- adb
def adb(serial, *args, **kw):
    cmd = [ADB] + (["-s", serial] if serial else []) + list(args)
    return subprocess.run(cmd, capture_output=True, **kw)


def send(frame_bytes, serial=None, dry=False):
    if dry:
        print("frame:", frame_bytes.hex(" "), "  (%d bytes)" % len(frame_bytes))
        return 0
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".bin")
    tmp.write(frame_bytes)
    tmp.close()
    remote = "/data/local/tmp/eframe.bin"
    r = adb(serial, "push", tmp.name, remote)
    if r.returncode != 0:
        sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return 1
    r = adb(serial, "shell", "cat %s > %s" % (remote, SERIAL))
    os.unlink(tmp.name)
    if r.returncode != 0 or r.stderr:
        sys.stderr.write((r.stdout + r.stderr).decode("utf-8", "replace"))
        return 1
    return 0


def hold(first_frame, hb_frame, seconds, serial=None, gap=0.5):
    """先發 new=1 的幀，再每 gap 秒補發 new=0 的心跳幀。

    下位機收不到刷新約 2 秒就自己停（實測），1 米的定距指令不補發只走 ~0.3 米。
    """
    rc = send(first_frame, serial)
    if rc != 0:
        return rc
    end = time.time() + max(0.5, seconds)
    n = 0
    while time.time() < end:
        time.sleep(gap)
        send(hb_frame, serial)
        n += 1
    print("補發心跳 %d 次（%.1fs）" % (n, seconds))
    return 0


def sniff(seconds, serial=None):
    print("讀 %s %ds（會與 robot-core 的讀執行緒搶字節，僅供快速確認）" % (SERIAL, seconds))
    p = subprocess.Popen([ADB] + (["-s", serial] if serial else [])
                         + ["shell", "cat %s" % SERIAL], stdout=subprocess.PIPE)
    end = time.time() + seconds
    buf = bytearray()
    import select
    while time.time() < end:
        r, _, _ = select.select([p.stdout], [], [], 0.5)
        if r:
            chunk = p.stdout.read1(4096) if hasattr(p.stdout, "read1") else p.stdout.read(1)
            if not chunk:
                break
            buf += chunk
    p.kill()
    # adb shell 的輸出走 pty，ONLCR 會把 0x0A 變成 0x0D 0x0A（實測），先還原
    buf = bytes(buf).replace(b"\r\n", b"\n")
    for pl, ok in unframe(buf):
        print(("OK  " if ok else "BAD ") + explain(pl))
    if not buf:
        print("(沒收到任何字節)")


# ---------------------------------------------------------------- CLI
def main(argv):
    dry = False
    dev = None
    no_hb = False
    args = []
    it = iter(argv)
    for a in it:
        if a == "--dry-run":
            dry = True
        elif a == "--no-hb":
            no_hb = True
        elif a in ("-s", "--serial"):
            dev = next(it)
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            args.append(a)
    if not args:
        print(__doc__)
        return 1

    cmd = args[0]
    rest = args[1:]
    hb = None
    speed = SPEED_DEFAULT
    if "--speed" in rest:
        k = rest.index("--speed")
        speed = clamp(int(rest[k + 1]), 0, SPEED_MAX)
        rest = rest[:k] + rest[k + 2:]

    if cmd == "front":
        mm = clamp(int(rest[0]), 1, 60000)
        f, hb, win = frame(p_front_dist(mm, speed, 1)), frame(p_front_dist(mm, speed, 0)), mm * 2.0 / max(20, speed) + 2
    elif cmd == "back":
        mm = clamp(int(rest[0]), 1, 60000)
        f, hb, win = frame(p_back_dist(mm, speed, 1)), frame(p_back_dist(mm, speed, 0)), mm * 2.0 / max(20, speed) + 2
    elif cmd == "left":
        deg = clamp(int(rest[0]), 1, 360)
        f, hb, win = frame(p_left_angle(deg, speed, 1)), frame(p_left_angle(deg, speed, 0)), deg * 2.0 / max(8.0, speed * 0.2564) + 2
    elif cmd == "right":
        deg = clamp(int(rest[0]), 1, 360)
        f, hb, win = frame(p_right_angle(deg, speed, 1)), frame(p_right_angle(deg, speed, 0)), deg * 2.0 / max(8.0, speed * 0.2564) + 2
    elif cmd in ("forward", "fwd"):
        f = frame(p_move(O_FRONT, speed))
    elif cmd in ("backward",):
        f = frame(p_move(O_BACK, speed))
    elif cmd == "stop":
        f = frame(p_stop())
    elif cmd == "odom":
        mode = 2 if rest and rest[0] in ("on", "2") else (1 if rest and rest[0] == "once" else 0)
        f = frame(p_odom(mode))
    elif cmd == "raw":
        hx = " ".join(rest).replace(",", " ").split()
        f = frame(bytes(int(x, 16) for x in hx))
    elif cmd == "sniff":
        return sniff(int(rest[0]) if rest else 5, dev) or 0
    elif cmd == "decode":
        hx = " ".join(rest).replace(",", " ").split()
        for pl, ok in unframe(bytes(int(x, 16) for x in hx)):
            print(("OK  " if ok else "BAD ") + explain(pl))
        return 0
    else:
        print(__doc__)
        return 1

    if hb is not None and not no_hb:
        rc = hold(f, hb, win, dev) if not dry else send(f, dev, True)
        if dry:
            print("心跳幀:", hb.hex(" "))
        return rc
    rc = send(f, dev, dry)
    if rc == 0 and not dry:
        print("已下發 %d bytes -> %s" % (len(f), SERIAL))
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
