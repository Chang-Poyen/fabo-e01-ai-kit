"""計畫校驗與動作 → 幀的映射（所有上限都在這裡把關）。"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import proto

# ── 硬上限（可被 CLI 調低，不能調高） ──────────────────────────
HARD = dict(max_speed=250, max_turn_speed=180, max_angle=180,
            min_duration=150, max_duration=3000, max_steps=24, max_total_ms=60000)


@dataclass
class Limits:
    max_speed: int = 170          # 輪速（固件 0..400，這裡保守）
    max_turn_speed: int = 120
    max_angle: int = 90
    min_duration: int = 150
    max_duration: int = 2500
    max_steps: int = 16
    max_total_ms: int = 45000
    heartbeat_ms: int = 250       # 續行重發間隔

    def __post_init__(self):
        for k, v in HARD.items():
            if getattr(self, k, v) > v:
                raise ValueError(f"{k} 超過硬上限 {v}")


@dataclass
class Step:
    action: str
    params: dict
    index: int = 0
    kind: str = "motion"           # motion / pose / light / stop
    duration_ms: int = 0

    def __str__(self) -> str:
        p = " ".join(f"{k}={v}" for k, v in self.params.items())
        return f"{self.index:02d} {self.action:<10} {p}"


MOTION = {"forward", "back", "left", "right", "turn_left", "turn_right", "arc"}
POSE = {"head", "wings"}
LIGHT = {"led"}


def _num(d: dict, key: str, default, lo, hi, errs: list[str], ctx: str):
    v = d.get(key, default)
    try:
        v = int(v)
    except (TypeError, ValueError):
        errs.append(f"{ctx}.{key} 不是整數: {d.get(key)!r}")
        return default
    if not (lo <= v <= hi):
        errs.append(f"{ctx}.{key}={v} 超出 {lo}..{hi}")
        return max(lo, min(hi, v))
    return v


def validate(plan: dict, lim: Limits) -> tuple[list[Step], list[str]]:
    """回傳 (steps, errors)。errors 非空時呼叫端必須放棄執行。"""
    errs: list[str] = []
    if not isinstance(plan, dict):
        return [], ["計畫不是 JSON 物件"]
    raw = plan.get("steps")
    if not isinstance(raw, list) or not raw:
        return [], ["計畫缺少非空的 steps 陣列"]
    if len(raw) > lim.max_steps:
        errs.append(f"steps 數量 {len(raw)} > {lim.max_steps}")
        raw = raw[: lim.max_steps]

    steps: list[Step] = []
    total = 0
    for i, item in enumerate(raw):
        ctx = f"steps[{i}]"
        if not isinstance(item, dict):
            errs.append(f"{ctx} 不是物件")
            continue
        act = str(item.get("action", "")).strip().lower()
        if act in {"forward", "back", "left", "right"}:
            sp = _num(item, "speed", min(150, lim.max_speed), 0, lim.max_speed, errs, ctx)
            dur = _num(item, "duration_ms", 800, lim.min_duration, lim.max_duration, errs, ctx)
            steps.append(Step(act, {"speed": sp, "duration_ms": dur}, i, "motion", dur))
            total += dur
        elif act in {"turn_left", "turn_right"}:
            sp = _num(item, "speed", min(110, lim.max_turn_speed), 0, lim.max_turn_speed, errs, ctx)
            ang = _num(item, "angle_deg", 45, 1, lim.max_angle, errs, ctx)
            # 以 90°/秒 粗估轉向時間，僅用於安全計時
            dur = int(max(lim.min_duration, min(lim.max_duration, ang * 1000 / 90)))
            steps.append(Step(act, {"speed": sp, "angle_deg": ang, "duration_ms": dur}, i, "motion", dur))
            total += dur
        elif act == "arc":
            ls = _num(item, "left_speed", 120, 0, lim.max_speed, errs, ctx)
            rs = _num(item, "right_speed", 160, 0, lim.max_speed, errs, ctx)
            dur = _num(item, "duration_ms", 800, lim.min_duration, lim.max_duration, errs, ctx)
            steps.append(Step(act, {"left_speed": ls, "right_speed": rs, "duration_ms": dur}, i, "motion", dur))
            total += dur
        elif act == "head":
            ang = _num(item, "angle", 120, 0, 240, errs, ctx)
            sp = _num(item, "speed", 60, 0, 100, errs, ctx)
            steps.append(Step(act, {"angle": ang, "speed": sp}, i, "pose", 0))
        elif act == "wings":
            la = _num(item, "angle", 30, 0, 110, errs, ctx)
            steps.append(Step(act, {"angle": la}, i, "pose", 0))
        elif act == "led":
            br = _num(item, "brightness", 70, 0, 255, errs, ctx)
            steps.append(Step(act, {"brightness": br}, i, "light", 0))
        elif act == "stop":
            steps.append(Step(act, {}, i, "stop", 0))
        elif act == "estop":
            steps.append(Step(act, {}, i, "stop", 0))
        else:
            errs.append(f"{ctx}.action 不支援: {act!r}")

    if total > lim.max_total_ms:
        errs.append(f"總時長 {total}ms 超過 {lim.max_total_ms}ms")
    if not steps and not errs:
        errs.append("計畫解析後沒有可用動作")
    return steps, errs


def frame_for(step: Step, new_task: bool = True) -> bytes:
    a, p = step.action, step.params
    if a == "forward":
        return proto.wheel(proto.W_FWD, p["speed"], new_task)
    if a == "back":
        return proto.wheel(proto.W_BACK, p["speed"], new_task)
    if a == "left":
        return proto.wheel(proto.W_LEFT, p["speed"], new_task)
    if a == "right":
        return proto.wheel(proto.W_RIGHT, p["speed"], new_task)
    if a == "turn_left":
        return proto.wheel_turn(False, p["speed"], p["angle_deg"], new_task)
    if a == "turn_right":
        return proto.wheel_turn(True, p["speed"], p["angle_deg"], new_task)
    if a == "arc":
        return proto.wheel_custom(p["left_speed"], proto.D_FWD,
                                  p["right_speed"], proto.D_FWD, new_task)
    if a == "head":
        return proto.head(p["angle"], p["speed"])
    if a == "wings":
        return proto.wings(p["angle"], p["angle"], p["angle"], p["angle"])
    if a == "led":
        return proto.led(p["brightness"])
    if a == "stop":
        return proto.wheel_stop()
    if a == "estop":
        return proto.wheel_estop()
    raise ValueError(f"未知動作 {a}")
