"""傳輸層：把幀寫進機器人的 /dev/ttyS1（經 adb），以及只讀取狀態的探測。

為什麼走 adb + printf：
  init.sun9i.rc 對 /dev/ttyS1 做了 chmod 777，shell 可直接寫；
  每幀一次 write(2)（busybox printf 是單次寫入），不會和 robot-core 的幀交錯到半帧。
"""
from __future__ import annotations

import shutil
import subprocess
import time
from dataclasses import dataclass, field


def _adb_bin() -> str:
    return shutil.which("adb") or "adb"


class Transport:
    def write(self, frame: bytes) -> None:  # pragma: no cover - 介面
        raise NotImplementedError

    def hint_delay(self, seconds: float) -> None:
        """提示「下一幀前應等待」——只對離線腳本有意義。"""

    def close(self) -> None:
        pass


class DryRunTransport(Transport):
    """只印不送（安全預設）。"""

    def __init__(self, sink=None):
        self.sink = sink or (lambda s: print("  [dry] " + s))

    def write(self, frame: bytes) -> None:
        self.sink(frame.hex(" ").upper())


class FileTransport(Transport):
    """把幀累積成可貼到設備上執行的 shell 腳本。"""

    def __init__(self):
        self.lines: list[str] = []

    def hint_delay(self, seconds: float) -> None:
        if seconds > 0:
            self.lines.append(f"busybox sleep {seconds:.2f}")

    def write(self, frame: bytes) -> None:
        hexs = "".join(f"\\x{b:02X}" for b in frame)
        self.lines.append(f"busybox printf '{hexs}' > /dev/ttyS1")

    def script(self) -> str:
        return "#!/system/bin/sh\nset -e\n" + "\n".join(self.lines) + "\n"


class AdbTransport(Transport):
    def __init__(self, serial: str | None = None, dev: str = "/dev/ttyS1",
                 timeout: float = 5.0, verbose: bool = False):
        self.adb = _adb_bin()
        self.serial = serial
        self.dev = dev
        self.timeout = timeout
        self.verbose = verbose
        self._prefix = [self.adb] + (["-s", serial] if serial else [])

    # ---- 低階 ----
    def shell(self, cmd: str, timeout: float | None = None) -> tuple[int, str]:
        p = subprocess.run(self._prefix + ["shell", cmd], capture_output=True,
                           timeout=timeout or self.timeout)
        return p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace")

    def connected(self) -> bool:
        rc, out = self.shell("echo __ok__", timeout=3)
        return rc == 0 and "__ok__" in out

    # ---- Transport ----
    def write(self, frame: bytes) -> None:
        hexs = "".join(f"\\x{b:02X}" for b in frame)
        rc, out = self.shell(f"busybox printf '{hexs}' > {self.dev}")
        if self.verbose:
            print(f"  [tx] {frame.hex(' ').upper()}")
        if rc != 0:
            raise RuntimeError(f"寫入 {self.dev} 失敗: {out.strip()[:200]}")


@dataclass
class RobotState:
    mask: int | None = None       # 0=蓋子開, 1=蓋子關（/sys/class/input/inputN/mask_value）
    battery: int | None = None    # dumpsys battery level
    charging: bool | None = None  # dumpsys battery AC/USB powered
    tray: int | None = None       # 1=托盤開（需 root 讀 prefs）
    notes: list[str] = field(default_factory=list)

    def summary(self) -> str:
        m = {0: "開", 1: "關", None: "?"}.get(self.mask, str(self.mask))
        parts = [f"蓋子={m}", f"電量={self.battery if self.battery is not None else '?'}%",
                 f"充電={'是' if self.charging else ('否' if self.charging is False else '?')}"]
        if self.tray is not None:
            parts.append(f"托盤={'開' if self.tray == 1 else '關'}")
        return "  ".join(parts)


def probe(serial: str | None = None) -> RobotState:
    """盡力讀取狀態；任何一項讀不到就留 None，不影響主流程。"""
    st = RobotState()
    tr = AdbTransport(serial=serial)
    if not tr.connected():
        st.notes.append("adb 未連上，跳過狀態檢查")
        return st

    rc, out = tr.shell("ls /sys/class/input/*/mask_value 2>/dev/null | head -1")
    path = out.strip().splitlines()[0] if rc == 0 and out.strip() else ""
    if path:
        rc, val = tr.shell(f"cat {path}")
        try:
            st.mask = int(val.strip())
        except ValueError:
            st.notes.append(f"mask_value 讀到非整數: {val.strip()[:20]!r}")

    rc, out = tr.shell("dumpsys battery 2>/dev/null")
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("level:"):
            try:
                st.battery = int(line.split(":", 1)[1])
            except ValueError:
                pass
        if line.startswith("AC powered:"):
            st.charging = line.split(":", 1)[1].strip() == "true"
    if st.battery is None:
        st.notes.append("dumpsys battery 讀不到")
    return st
