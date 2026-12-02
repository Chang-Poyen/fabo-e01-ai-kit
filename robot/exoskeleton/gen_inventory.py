#!/usr/bin/env python3
"""生成「外骨骼」盤點文檔：讀 probe-latest.txt（實測）+ sdk-api.json（能力面）→ INVENTORY.md

    python3 gen_inventory.py            # 重新生成 INVENTORY.md
"""
import collections
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))

# 狀態讀數分組（前綴 → 分類）
GROUPS = [
    ("電源 / 電池", ["getBattery", "getElectric", "getMotorPower", "getMainBoardPower",
                     "getPadPower", "getRobotStateWheelElectricity", "getWheelElectricityState",
                     "getVoltage"]),
    ("輪子（驅動）", ["getLeftWheel", "getRightWheel", "getWheelCalibration", "getWheelFeedback",
                      "getSettingWheelsState"]),
    ("頭部", ["getHead"]),
    ("翅膀（左右）", ["getLeftWing", "getRightWing", "getWingMotorElectricity"]),
    ("面罩 / 托盤 / 按鍵", ["getMask", "getTray", "getPowerKey", "getSosKey", "getBootUp"]),
    ("環境傳感器", ["getTemperature", "getHumidity", "getPm2_5", "getPeculiarSmell",
                    "getUltSN", "getUltVersion", "getInitInfraredState"]),
    ("充電樁", ["getChargingPile", "getBindChargingPile", "getHasConnectedPile"]),
    ("投影儀", ["getProjector"]),
    ("淨化器", ["getPurifier", "isCanOpenPurifier"]),
    ("導航 / 地圖", ["getNavigation", "getMapState", "getBuildMapState", "hasMap",
                     "getRobotLocation", "getDance"]),
    ("系統 / 版本", ["getArm", "getRobotVersion", "getVersionLegality", "getRobotName",
                     "getRobotNumber", "getBootUpReason", "getUpdateCurrentState",
                     "getSpeechModel", "getVideoService", "getTimeDifference"]),
]

EXECUTORS = [
    ("輪子 ×2（差速）", "walk", '{"move":{"dir":"forward|back|left|right","speed":20-200,"ms":300-5000}}',
     "串口 T_WHEEL=3077 / DIR 257前 260後 258左 259右；停 261",
     "✅ 實測：輪速回報 dir=2，車體前後移動"),
    ("全停", "stop", '{"move":{"dir":"stop"}}', "3077/261 + SDK stop()", "✅"),
    ("頭部", "head", '{"act":{"part":"head","dir":"left|right|center|nod|shake","angle":0-240,"ms":800}}',
     "串口 3077 / DIR 268（body=[speed,angle]）、停 269", "✅ 實測：點點頭、右轉"),
    ("翅膀 ×2", "wing", '{"act":{"part":"wing","dir":"up|down|wave","ms":1200}}',
     "串口 3077 / DIR 270（body=[Lspeed,Langle,Rspeed,Rangle]）、停 271", "✅ 實測：挥手"),
    ("燈帶", "led", '{"act":{"part":"led","brightness":0-100}}',
     "串口 T_CONTROL=3073 / DIR 1538（body=[亮度]）", "✅ 實測：亮度 60"),
    ("充電樁（回）", "dock", '{"move":{"dir":"dock"}}',
     "SDK NavigationManager.goToChargingWithoutMap()（紅外引導，無地圖）", "✅ 實測：navState 0→3、輪子轉動"),
    ("晚安關機", "shutdown", '{"act":{"part":"power","dir":"off"}}',
     "先 connectChargingPile + 回樁，偵測到充電（batteryState=3）→ 發 ACTION_REQUEST_SHUTDOWN", "✅ 實測：廣播可真的關機"),
    ("充電樁（離）", "undock", '{"move":{"dir":"undock"}}',
     "stopChargingPile() + disconnect() 解鎖，再串口後退 2.5s 退出樁面", "✅ 實測：停充電後輪子恢復轉動並離開樁面"),
]

PENDING = [
    ("投影儀", "ProjectorManager", "open/closeProjector、changeBrightness/Contrast/ColorTemp/Resolution、"
     "horizontalLeftOverturn、getProjectorPower/State/TemperatureState、3D 模型切換"),
    ("淨化器", "PurifierManager", "open/close/setFanSpeed/resetRunTime、getPurifierState/FanSpeed/WorkTime"),
    ("托盤", "getTrayState", "實測 -10000（此機型未接或未上報）"),
    ("超聲波避障", "UltrasonicTaskManager", "startInitUltState / controlUltrasonic / checkMoveByUltrasonic（回調式）"),
    ("紅外測距陣列", "InfraredManager", "getInfraredInitParams / ThresholdParams / registerGetInfrareParamsListener"),
    ("安全檢查", "SafeCheckManager", "initSafeCheckState（回傳 SafetyCheckModel）"),
    ("地圖 / 建圖", "NavigationManager / getBuildMapState", "目前 hasMap=false、沒建過圖；建圖後 goToCharging 可用"),
    ("舞蹈 / 表情", "DanceManager", "dance 動作組（enterDance/exitDance）"),
    ("語音組 / 分組控制", "SpeechGroupManager / GroupManager", "多機聯動（本機單台，暫不需要）"),
]


def load_probe():
    values = collections.OrderedDict()
    path = os.path.join(HERE, "probe-latest.txt")
    if not os.path.exists(path):
        return values
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.strip()
        if not line.startswith("PROBE get"):
            continue
        body = line[len("PROBE "):]
        if "=" in body:
            k, v = body.split("=", 1)
            values[k] = v
    return values


def group_of(name):
    for title, prefixes in GROUPS:
        if any(name.startswith(p) for p in prefixes):
            return title
    return "其他"


def main():
    values = load_probe()
    api = json.load(open(os.path.join(HERE, "sdk-api.json"), encoding="utf-8"))
    grouped = collections.OrderedDict((t, []) for t, _ in GROUPS)
    grouped["其他"] = []
    for k, v in values.items():
        grouped.setdefault(group_of(k), []).append((k, v))

    out = []
    w = out.append
    w("# 外骨骼清單（Fabo E01 / 實測）\n")
    w("> 由 `gen_inventory.py` 生成：`probe-latest.txt`（105 項實測）+ `sdk-api.json`（SDK 能力面）。\n")
    w("> 所有動作都走 App 的 `com.dsh.ai.SKILL` 廣播通道（`exo.sh`），不依賴已停服的廠商雲端。\n")

    w("\n## 1. 可控執行器（已接線並實測）\n")
    w("| 部件 | 技能 | SKILL JSON | 底層通道 | 狀態 |\n|---|---|---|---|---|")
    for part, skill, js, ch, st in EXECUTORS:
        w(f"| {part} | `{skill}` | `{js}` | {ch} | {st} |")

    w("\n## 2. 可讀狀態 / 傳感器（實測值）\n")
    for title, rows in grouped.items():
        if not rows:
            continue
        w(f"\n### {title}\n")
        w("| getter | 實測值 |\n|---|---|")
        for k, v in rows:
            mark = "（未上報）" if v in ("-10000", "-999", "ERR", "null", "UNKNOWN") else ""
            w(f"| `{k}` | `{v}`{mark} |")

    w("\n## 3. 尚未接線 / 待開發（SDK 已有接口）\n")
    for part, api_name, detail in PENDING:
        w(f"- **{part}**（`{api_name}`）：{detail}")

    w("\n## 4. 串口協議（/dev/ttyS1，Fabo E01 MCU）\n")
    w("```\nFD | LEN_HI LEN_LO | TARGET(2B) DIR(2B) BODY(N, 補0) | CHECK | F8\n"
      "CHECK = LEN_HI+LEN_LO+sum(payload) & 0xFF；0xFD/0xF8/0xFE 需轉義為 FE 7D / FE 78 / FE 7E\n```\n")
    w("| TARGET | 用途 | DIR 碼 |\n|---|---|---|")
    w("| 3077 `T_WHEEL` | 輪 / 頭 / 翅 / 避障 | 257前 258左 259右 260後 261停 272急停 262差速 263/264定角轉彎 "
      "268頭 269頭停 270翅 271翅停 1537避障 |")
    w("| 3073 `T_CONTROL` | 燈帶 / 蜂鳴 / 電源 | 1538 燈帶亮度 |")
    w("| 3079 `T_NAV` | 原廠導航（高層） | 未逆完 |")
    w("| 3080 `T_MAP` | 建圖 | 1537（0開始/1結束/2取消/3編輯） |")
    w(f"\n驗證過的幀：前進 `FD 00 0F 0C 05 01 01 00 96 01 00 00 00 B9 F8`、"
      f"停 `FD 00 0D 0C 05 01 05 00 00 00 00 24 F8`。\n")

    w("\n## 5. SDK 能力面（反射可調）\n")
    w("| 管理器 | 方法數 | 代表性方法 |\n|---|---|---|")
    for mgr, ms in api["managers"].items():
        names = [m["name"] for m in ms if not m["name"].startswith(("get", "register", "unRegister", "dispatch"))]
        sample = ", ".join(names[:6]) if names else ", ".join([m["name"] for m in ms[:4]])
        w(f"| `{mgr}` | {len(ms)} | {sample} |")
    w(f"\n`RobotManager` 另有 {len(api['robot_state_getters'])} 個狀態 getter、"
      f"{len(api['robot_actions'])} 個動作/設置方法（完整清單見 `sdk-api.json`）。\n")

    w("\n## 6. 工具\n")
    w("```sh\n./exo.sh probe                 # 105 項狀態\n./exo.sh walk forward 120 1000 # 前進 1s\n"
      "./exo.sh head nod              # 點頭\n./exo.sh wing wave             # 揮手\n"
      "./exo.sh led 70                # 燈帶\n./exo.sh dock                  # 回充電樁\n"
      "./exo.sh stop                  # 全停\n```\n")
    w("給 Agent 用的 function schema 在 `capabilities.json`（可直接餵 function calling）。\n")

    open(os.path.join(HERE, "INVENTORY.md"), "w", encoding="utf-8").write("\n".join(out) + "\n")
    print("wrote INVENTORY.md:", len(values), "getters,", len(EXECUTORS), "skills")


if __name__ == "__main__":
    main()
