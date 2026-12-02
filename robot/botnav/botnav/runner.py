"""執行器：把已校驗的步驟送出去，含續行心跳、中止與強制停止。"""
from __future__ import annotations

import threading
import time
from typing import Callable

from . import proto, safety
from .safety import Limits, Step
from .transport import Transport


class Runner:
    def __init__(self, transport: Transport, limits: Limits | None = None,
                 log: Callable[[str], None] = print):
        self.t = transport
        self.lim = limits or Limits()
        self.log = log
        self.abort = threading.Event()
        self._lock = threading.Lock()
        self._moving = False

    # ── 安全停止 ────────────────────────────────────────────
    def stop(self, estop: bool = False) -> None:
        with self._lock:
            if not self._moving and not estop:
                return                                   # 已經停著就不重複送
            self._moving = False
            try:
                self.t.write(proto.wheel_estop() if estop else proto.wheel_stop())
            except Exception as e:                      # 停止失敗只能告警
                self.log(f"!! 停止指令送出失敗: {e}")

    # ── 單步 ────────────────────────────────────────────────
    def _run_motion(self, step: Step) -> None:
        t0 = time.monotonic()
        end = t0 + step.duration_ms / 1000.0
        self._moving = True
        self.t.write(safety.frame_for(step, new_task=True))
        self.log(f"  → {step}  [{step.duration_ms}ms]")
        nxt = t0 + self.lim.heartbeat_ms / 1000.0
        while not self.abort.is_set():
            now = time.monotonic()
            if now >= end:
                break
            time.sleep(min(0.02, max(0.0, end - now)))
            if time.monotonic() >= nxt and time.monotonic() < end:
                self.t.hint_delay(self.lim.heartbeat_ms / 1000)
                try:
                    self.t.write(safety.frame_for(step, new_task=False))   # 續行心跳
                except Exception as e:
                    self.log(f"!! 心跳失敗，立即停止: {e}")
                    self.abort.set()
                    break
                nxt += self.lim.heartbeat_ms / 1000.0
        self.log(f"    完成 {time.monotonic() - t0:.2f}s")

    # ── 整份計畫 ────────────────────────────────────────────
    def run(self, steps: list[Step]) -> bool:
        if not steps:
            self.log("沒有可執行的步驟")
            return False
        self.abort.clear()
        ok = True
        try:
            for idx, step in enumerate(steps):
                if self.abort.is_set():
                    self.log("已中止")
                    ok = False
                    break
                if step.kind == "motion":
                    self._run_motion(step)
                elif step.kind == "pose":
                    self.t.write(safety.frame_for(step))
                    self.log(f"  → {step}")
                elif step.kind == "light":
                    self.t.write(safety.frame_for(step))
                    self.log(f"  → {step}")
                    time.sleep(0.15)
                elif step.kind == "stop":
                    self.stop(estop=(step.action == "estop"))
                    self.log(f"  → {step.action}")
                    time.sleep(0.1)
                # 動作與動作之間不強制停車（保持連續），但非運動動作前先停
                if step.kind == "motion" and idx + 1 < len(steps) \
                        and steps[idx + 1].kind != "motion":
                    self.stop()
        finally:
            self.stop()
        return ok
