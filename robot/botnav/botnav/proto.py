"""Fabo E01 幀封裝（重建自 robot-core SerialPortWriter/Reader）。

    FD | LEN_HI LEN_LO | TARGET(2B) DIR(2B) BODY(N, 補 0) | CHECK | F8
    LEN = len(payload)+5 ; CHECK = LEN_HI+LEN_LO+sum(payload)
"""
from __future__ import annotations

ESC = {0xFD: (0xFE, 0x7D), 0xF8: (0xFE, 0x78), 0xFE: (0xFE, 0x7E)}

T_WHEEL = 3077          # 運動：輪 / 頭 / 翅 / 避障
T_CONTROL = 3073        # 燈帶 / 蜂鳴器 / 電源
T_MAP = 3080            # 建圖
T_NAV = 3079            # 導航（原廠高層邏輯）

# 輪子方向碼
W_FWD, W_LEFT, W_RIGHT, W_BACK = 257, 258, 259, 260
W_STOP, W_ESTOP = 261, 272
W_TURN_L, W_TURN_R = 263, 264
W_CUSTOM = 262
W_SAFE = 1537
# 頭 / 翅
H_MOVE, H_STOP = 268, 269
WING_MOVE, WING_STOP = 270, 271
# 控制
LED = 1538

# 東鵬自定義左右輪的方向碼：0=反轉 1=停止 2=正轉
D_REV, D_STOP, D_FWD = 0, 1, 2


def frame(target: int, direction: int, body: bytes = b"", body_len: int = 4) -> bytes:
    """body_len = Java 端 createDataArray 的 N（body 會被補 0 到 body_len）。"""
    if len(body) > body_len:
        raise ValueError(f"body {len(body)}B > declared {body_len}B")
    payload = (target.to_bytes(2, "big") + direction.to_bytes(2, "big")
               + body + bytes(body_len - len(body)))
    ln = len(payload) + 5
    chk = ((ln >> 8) + (ln & 0xFF) + sum(payload)) & 0xFF
    out = bytearray([0xFD, (ln >> 8) & 0xFF, ln & 0xFF])
    for b in payload + bytes([chk]):
        out += bytes(ESC[b]) if b in ESC else bytes([b])
    out.append(0xF8)
    return bytes(out)


def _u(v: int, n: int) -> bytes:
    return int(v).to_bytes(n, "big", signed=False)


# ---------------- 輪子 ----------------
def wheel(move: int, speed: int = 150, new_task: bool = True) -> bytes:
    """move ∈ {257 前, 258 左, 259 右, 260 後}；speed 0..400。"""
    return frame(T_WHEEL, move, _u(speed, 2) + bytes([1 if new_task else 0]), 6)


def wheel_stop() -> bytes:
    return frame(T_WHEEL, W_STOP, b"", 4)


def wheel_estop() -> bytes:
    return frame(T_WHEEL, W_ESTOP, b"", 4)


def wheel_turn(right: bool, speed: int = 120, angle_deg: int = 45,
               new_task: bool = True) -> bytes:
    """定角度轉向：angle 0..360。"""
    d = W_TURN_R if right else W_TURN_L
    return frame(T_WHEEL, d, _u(speed, 2) + _u(angle_deg, 2) + bytes([1 if new_task else 0]), 8)


def wheel_custom(l_speed: int, l_dir: int, r_speed: int, r_dir: int,
                 new_task: bool = True) -> bytes:
    """差速：dir 0=反轉 1=停止 2=正轉（可做弧線 / 原地轉）。"""
    body = _u(l_speed, 2) + bytes([l_dir]) + _u(r_speed, 2) + bytes([r_dir]) + bytes([1 if new_task else 0])
    return frame(T_WHEEL, W_CUSTOM, body, 10)


def safe_control(ir_mask: int = 28, ult_type: int = 0, ult_mask: int = 513) -> bytes:
    """避障參數：ir 位圖、ult 位圖（bit N-1 = 探頭 N）。"""
    return frame(T_WHEEL, W_SAFE, bytes([ir_mask, ult_type]) + _u(ult_mask, 2), 8)


# ---------------- 頭 / 翅 ----------------
def head(angle: int = 120, speed: int = 60) -> bytes:
    """angle 0..240（120=中），speed 0..100。"""
    return frame(T_WHEEL, H_MOVE, bytes([speed & 0xFF, angle & 0xFF]), 6)


def head_stop() -> bytes:
    return frame(T_WHEEL, H_STOP, b"", 4)


def wings(l_speed: int = 30, l_angle: int = 30, r_speed: int = 30, r_angle: int = 30) -> bytes:
    return frame(T_WHEEL, WING_MOVE, bytes([l_speed, l_angle, r_speed, r_angle]), 8)


def wings_stop() -> bytes:
    return frame(T_WHEEL, WING_STOP, b"", 4)


# ---------------- 控制 ----------------
def led(brightness: int = 70) -> bytes:
    return frame(T_CONTROL, LED, bytes([brightness & 0xFF]), 5)


# ---------------- 建圖 ----------------
def map_build(v: int) -> bytes:
    """v: 0=開始 1=結束 2=取消 3=編輯。"""
    return frame(T_MAP, 1537, bytes([v & 0xFF]), 5)


def parse(buf: bytes):
    """解析一帧（回傳 dict 或 None），用於自測 / 嗅探。"""
    if len(buf) < 9 or buf[0] != 0xFD or buf[-1] != 0xF8:
        return None
    unesc = {0x7D: 0xFD, 0x78: 0xF8, 0x7E: 0xFE}
    body, i = bytearray(), 1
    while i < len(buf) - 1:
        if buf[i] == 0xFE:
            body.append(unesc[buf[i + 1]]); i += 2
        else:
            body.append(buf[i]); i += 1
    ln = (body[0] << 8) | body[1]
    ok = ln == len(buf) and (sum(body[:-1]) & 0xFF) == body[-1]
    payload = bytes(body[2:-1])
    return {"len": ln, "ok": ok,
            "target": int.from_bytes(payload[0:2], "big"),
            "dir": int.from_bytes(payload[2:4], "big"),
            "data": payload[4:]}
