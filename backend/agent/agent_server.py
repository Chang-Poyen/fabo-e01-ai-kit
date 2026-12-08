#!/usr/bin/env python3
"""小胖 Agent 框架（純標準庫）—— 記憶 / 檔案 / 技能 / 聯網搜索

跑在 5050 那台 WSL（CIALLO0721），給機器人 App 當「大腦」：
    機器人 App ──POST /agent/chat──▶ 本服務 ──工具循環──▶ DeepSeek
                                     │
                                     ├─ 動作：跟回覆一起回給 App，由 App 本地執行（串口/SKILL）
                                     ├─ 聯網：本機 :8001 search
                                     └─ 發現：UDP 8004 應答，App 自己找上門

啟動：
    python3 agent_server.py                 # 0.0.0.0:8002
    PORT=8002 python3 agent_server.py

接口：
    POST /agent/chat        {"session":"robot1","text":"向前走一小步"}
    GET  /agent/profile?session=robot1
    POST /agent/remember    {"session":"robot1","key":"name","value":"小明"}
    GET  /health
"""
import json
import os
import re
import socket
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import weather

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "agent.db")
CFG = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))

PORT = int(os.environ.get("PORT", CFG.get("port", 8002)))
DEEPSEEK_URL = CFG.get("deepseek_url", "https://api.deepseek.com/chat/completions")
API_KEY = os.environ.get("DEEPSEEK_API_KEY") or CFG.get("deepseek_key", "")
SEARCH_URL = CFG.get("search_url", "http://127.0.0.1:8001/v1/search")
# 云端形象包（avatar/asset_server.py 在本机 :8010）：这里只读它的清单
AVATAR_INDEX = CFG.get("avatar_index", "http://127.0.0.1:8010/avatars/index.json")
MODEL = CFG.get("model", "deepseek-chat")
# 天氣數據源：配了和風天氣 key 就走和風，否則 Open-Meteo（免 key）
WEATHER_KEY = CFG.get("weather_key", "")
# 內網自動發現：機器人廣播 XIAOPANG-DISCOVER 到 UDP 8004，這裡回報自己「現在」的 IP
DISCOVER_PORT = int(os.environ.get("DISCOVER_PORT", CFG.get("discover_port", 8004)))

# ---------------------------------------------------------------- 走路：距离/角度 → 指令
# 实机标定：docs/robot-app-dock-logic.md:245 记录「3 s @ speed 150 走了 40~60 cm」
#   → 150 档 ≈ 133~200 mm/s，取 1 speed ≙ 1 mm/s（150 档 = 150 mm/s，3 s ≈ 45 cm，正落在实测区间）。
# 真机量过之后写 agent/calib.json：{"mm_s_per_speed": 0.9}
CALIB_FILE = os.path.join(HERE, "calib.json")


def _load_calib():
    try:
        v = float(json.load(open(CALIB_FILE, encoding="utf-8")).get("mm_s_per_speed", 1.0))
        return v if 0.2 <= v <= 5.0 else 1.0
    except Exception:
        return 1.0


MM_S_PER_SPEED = _load_calib()   # 每 1 档速度 = 多少 mm/s
TRACK_MM = 447.0                 # 轮距（RobotControlService.wheelSpacing 默认值）
# App 端 auto-stop 上限：1.3.13 補丁包（distance-angle）把輪子放寬到 12000；老版本 1.3.11 是 5000。
# 走超過「cap × speed(mm/s)」的距離時會自動提速（上限 200），保證計時兜底也走得到。
WALK_MS_CAP = int(os.environ.get("WALK_MS_CAP") or CFG.get("walk_ms_cap", 12000))
WALK_MM_MAX = 10000              # 单条指令最大 10 m（与 App 端 parse 的 dist 上限一致）
DEG_S_MIN = 4.0                  # 转角最低角速度，防止除零/时间爆炸

DB_LOCK = threading.Lock()


# ---------------------------------------------------------------- 記憶 / 檔案
def db():
    con = sqlite3.connect(DB, timeout=5)
    con.execute("""CREATE TABLE IF NOT EXISTS messages(
        id INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT, role TEXT, content TEXT, ts REAL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS profile(
        session TEXT, key TEXT, value TEXT, ts REAL, PRIMARY KEY(session, key))""")
    con.execute("""CREATE TABLE IF NOT EXISTS events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT, skill TEXT, args TEXT, result TEXT, ts REAL)""")
    return con


def recent(session, n=12):
    with DB_LOCK, db() as con:
        rows = con.execute(
            "SELECT role, content FROM messages WHERE session=? ORDER BY id DESC LIMIT ?",
            (session, n)).fetchall()
    return [{"role": r, "content": c} for r, c in reversed(rows)]


def save_msg(session, role, content):
    with DB_LOCK, db() as con:
        con.execute("INSERT INTO messages(session, role, content, ts) VALUES(?,?,?,?)",
                    (session, role, content, time.time()))


def profile_of(session):
    with DB_LOCK, db() as con:
        rows = con.execute("SELECT key, value FROM profile WHERE session=?", (session,)).fetchall()
    return dict(rows)


def remember(session, key, value):
    with DB_LOCK, db() as con:
        con.execute("INSERT OR REPLACE INTO profile(session, key, value, ts) VALUES(?,?,?,?)",
                    (session, key, value, time.time()))


def log_event(session, skill, args, result):
    with DB_LOCK, db() as con:
        con.execute("INSERT INTO events(session, skill, args, result, ts) VALUES(?,?,?,?,?)",
                    (session, skill, json.dumps(args, ensure_ascii=False),
                     str(result)[:300], time.time()))
        con.execute("DELETE FROM events WHERE id NOT IN "
                    "(SELECT id FROM events ORDER BY id DESC LIMIT 200)")


# ---------------------------------------------------------------- 工具
def http_json(url, payload=None, timeout=25):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def mm_per_s(speed):
    return max(1.0, speed * MM_S_PER_SPEED)


def deg_per_s(speed):
    """原地转身角速度：两轮差速 v/轮距。speed 档 → mm/s → rad/s → °/s。"""
    return max(DEG_S_MIN, 2.0 * mm_per_s(speed) / TRACK_MM * 57.29578)


def walk_json(dir_, speed=150, distance_m=None, angle_deg=None, ms=None):
    """把「走多远 / 转多少度」翻译成 App 认的 move JSON。

    - 带距离 → dist(mm)：下位机 MCU 自己按毫米闭环停车（需 App 打过 dist 补丁），
      同时一定带上按标定算出来的 ms，老 App 也能靠计时走到差不多的位置。
    - 带角度 → turn(度)：同上，走 263/264。
    - 都不带 → 原来的 ms 计时。
    """
    speed = int(max(20, min(200, int(speed or 150))))   # App 端 parse 把 speed 夹在 20~200
    mv = {"dir": dir_, "speed": speed}
    note = ""

    if distance_m is not None and dir_ in ("forward", "back"):
        mm = int(round(max(0.05, min(WALK_MM_MAX / 1000.0, float(distance_m))) * 1000))
        # 走太远时 App 的 auto-stop 会到点就停 → 先提速，让计时兜底也尽量走够（上限 200）
        need = mm / (WALK_MS_CAP / 1000.0)
        if need > mm_per_s(speed):
            speed = int(min(200, -(-need // MM_S_PER_SPEED)))
            mv["speed"] = speed
        mv["dist"] = mm
        mv["ms"] = int(max(300, min(WALK_MS_CAP, round(mm / mm_per_s(speed) * 1000))))
        note = "%d mm" % mm
    elif angle_deg is not None and dir_ in ("left", "right"):
        deg = int(round(max(1.0, min(360.0, float(angle_deg)))))
        # 同理：角度太大时提速，免得计时兜底被 auto-stop 掐断
        need_deg_s = deg / (WALK_MS_CAP / 1000.0)
        if need_deg_s > deg_per_s(speed):
            want = need_deg_s * TRACK_MM / (2.0 * 57.29578 * MM_S_PER_SPEED)
            speed = int(min(200, max(speed, -(-want // 1))))
            mv["speed"] = speed
        mv["turn"] = deg
        mv["ms"] = int(max(300, min(WALK_MS_CAP, round(deg / deg_per_s(speed) * 1000))))
        note = "%d°" % deg
    else:
        mv["ms"] = int(max(300, min(WALK_MS_CAP, int(ms or 1000))))

    return {"move": mv}, note


def tool_robot_walk(a, s):
    dir_ = (a.get("dir") or "forward").strip().lower()
    js, note = walk_json(dir_, a.get("speed", 150), a.get("distance_m"), a.get("angle_deg"), a.get("ms"))
    log_event(s, "walk", js, "queued %s" % note)
    out = {"ok": True, "json": js}
    if note:
        out["expect"] = {"forward": "约前进 ", "back": "约后退 ",
                         "left": "约左转 ", "right": "约右转 "}.get(dir_, "") + note
    return out


def tool_robot_head(a, s):
    js = {"act": {"part": "head", "dir": a.get("dir", "center"), "angle": int(a.get("angle", 120)), "ms": int(a.get("ms", 800))}}
    log_event(s, "head", js, "queued")
    return {"ok": True, "json": js}

def tool_robot_wing(a, s):
    js = {"act": {"part": "wing", "dir": a.get("dir", "wave"), "ms": int(a.get("ms", 1200))}}
    log_event(s, "wing", js, "queued")
    return {"ok": True, "json": js}

def tool_robot_led(a, s):
    js = {"act": {"part": "led", "brightness": int(a.get("brightness", 70))}}
    log_event(s, "led", js, "queued")
    return {"ok": True, "json": js}

def tool_robot_dock(a, s):
    js = {"move": {"dir": "dock"}}
    log_event(s, "dock", js, "queued")
    return {"ok": True, "json": js}


def tool_web_search(a, s):
    q = a.get("query", "")
    try:
        url = f"{SEARCH_URL}?q={urllib.parse.quote(q)}&n=4&deep=0"
        r = http_json(url, timeout=25)
        items = [{"title": x.get("title", ""), "snippet": x.get("snippet", "")[:200]}
                 for x in r.get("results", [])[:4]]
        return {"ok": bool(items), "results": items}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ---------------------------------------------------------------- 本機狀態 / 天氣
# App 每次 POST /agent/chat 都帶一份 device{time,epoch,tz,battery,charging,lat,lon,city}，
# 這裡存最近一份，get_time / get_battery / get_location / get_weather 都讀它。
DEVICE = {}
WEEK = "一二三四五六日"


def device_of(s):
    return DEVICE.get(s) or {}


def tool_get_time(a, s):
    d = device_of(s)
    now = time.time()
    lt = time.localtime(now)
    srv = time.strftime("%Y-%m-%d %H:%M:%S", lt)
    srv_week = "周" + WEEK[(lt.tm_wday) % 7]
    dev = str(d.get("time") or "")
    epoch = d.get("epoch")
    skew = None
    try:
        if epoch:
            skew = int(now - float(epoch))
    except Exception:
        skew = None
    # 機器人系統時鐘經常沒對時（開機是 1970），差一天以上就不採信
    if dev and (skew is None or abs(skew) < 86400):
        week = ""
        try:
            week = "周" + WEEK[(time.localtime(float(epoch)).tm_wday) % 7]
        except Exception:
            pass
        return {"ok": True, "time": dev, "weekday": week, "tz": d.get("tz", ""), "source": "device"}
    out = {"ok": True, "time": srv, "weekday": srv_week,
           "tz": time.strftime("%Z"), "source": "server"}
    if dev:
        out["device_time"] = dev
        out["note"] = "机器人系统时钟没对时，这里用后端时间"
    return out


BATTERY_STATE_TXT = {0: "未充电", 1: "线充", 2: "涓流充电", 3: "正常充电", 4: "浮充", 5: "充满"}


def tool_get_battery(a, s):
    d = device_of(s)
    if d.get("battery") is None:
        return {"ok": False, "error": "机器人还没有上报电量（App 未连接或没带 device 字段）"}
    lvl = d.get("battery")
    st = d.get("battery_state")
    mv = d.get("battery_mv")
    out = {
        "ok": True, "level": lvl,
        "charging": bool(d.get("charging")),
        "state": BATTERY_STATE_TXT.get(st, st) if st is not None else "",
        "voltage_v": round(mv / 1000.0, 2) if mv else None,
        "source": d.get("battery_src") or "unknown",
        "temp_c": d.get("battery_temp"),
    }
    # 可信度：MCU 報 100% 但還在充（state 1/2/3）→ 那是「頂格夾住」，不是真充滿
    try:
        src = out.get("source")
        out["confidence"] = ("low" if src != "mcu" or (lvl == 100 and st in (1, 2, 3))
                             else "high")
    except Exception:
        pass
    # MCU 的百分比標定偏樂觀：報 100% 卻還在「正常充電」、電壓又沒到 28.8V 以上，多半沒真充滿
    try:
        if lvl == 100 and st == 3 and mv and mv < 28800:
            out["note"] = ("MCU 报 100%%，但仍在正常充电、电压只有 %.1fV（8 串磷酸铁锂充满约 29.2V），"
                           "百分比可能偏乐观，以电压为准" % (mv / 1000.0))
    except Exception:
        pass
    return out


def tool_get_location(a, s):
    d = device_of(s)
    try:
        if d.get("lat") is not None and d.get("lon") is not None:
            return {"ok": True, "lat": d["lat"], "lon": d["lon"], "city": d.get("city", ""),
                    "accuracy_m": d.get("acc"), "source": d.get("loc_src") or "device"}
    except Exception:
        pass
    loc = weather.locate(d)
    note = ""
    if loc.get("src") == "ip":
        note = "机器人没有 GPS，这里按公网出口 IP 估算"
    elif loc.get("src") == "default":
        note = "机器人没有 GPS 也没配城市，用默认城市"
    return {"ok": True, "city": loc.get("city"), "region": loc.get("region", ""),
            "lat": loc.get("lat"), "lon": loc.get("lon"), "source": loc.get("src"), "note": note}


def tool_get_weather(a, s):
    city = (a.get("city") or "").strip() or None
    try:
        r = weather.report(device_of(s), city=city, key=WEATHER_KEY)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    log_event(s, "weather", {"city": city}, r.get("summary", "")[:300])
    return r


def tool_robot_shutdown(a, s):
    js = {"act": {"part": "power", "dir": "off"}}
    log_event(s, "shutdown", js, "queued")
    return {"ok": True, "json": js}

def tool_robot_undock(a, s):
    js = {"move": {"dir": "undock"}}
    log_event(s, "undock", js, "queued")
    return {"ok": True, "json": js}

def tool_robot_face(a, s):
    mood = a.get("mood", "neutral")
    remember(s, "_face", mood)
    return {"ok": True, "face": mood}


def tool_remember(a, s):
    remember(s, str(a.get("key", ""))[:60], str(a.get("value", ""))[:400])
    return {"ok": True}


def tool_recall(a, s):
    prof = profile_of(s)
    evs = []
    with DB_LOCK, db() as con:
        for r in con.execute("SELECT skill, args, result, ts FROM events WHERE session=? "
                             "ORDER BY id DESC LIMIT 8", (s,)):
            evs.append({"skill": r[0], "args": r[1], "result": r[2]})
    return {"ok": True, "profile": prof, "recent_actions": evs}


TOOLS = [
    {"type": "function", "function": {
        "name": "robot_walk",
        "description": ("让机器人前进/后退/左转/右转/停止。用户说了距离（「走一米」「后退半米」）"
                        "就填 distance_m（单位米）；说了角度（「左转90度」）就填 angle_deg（单位度）；"
                        "只有「随便走一下/走一会儿」才用 ms 计时。定距/定角由下位机自己闭环停车。"),
        "parameters": {"type": "object", "properties": {
            "dir": {"type": "string", "enum": ["forward", "back", "left", "right", "stop"]},
            "distance_m": {"type": "number", "minimum": 0.05, "maximum": 10,
                           "description": "走多远，单位米。一米=1，半米=0.5，30厘米=0.3"},
            "angle_deg": {"type": "integer", "minimum": 1, "maximum": 360,
                          "description": "原地转多少度，单位度。左转90度=90"},
            "speed": {"type": "integer", "minimum": 20, "maximum": 200},
            "ms": {"type": "integer", "minimum": 300, "maximum": 12000,
                   "description": "只有没给距离/角度时才用，计时走多久"}}, "required": ["dir"]}}},
    {"type": "function", "function": {
        "name": "robot_head", "description": "转动头部/点头/摇头",
        "parameters": {"type": "object", "properties": {
            "dir": {"type": "string", "enum": ["left", "right", "center", "nod", "shake"]},
            "angle": {"type": "integer", "minimum": 0, "maximum": 240},
            "ms": {"type": "integer"}}, "required": ["dir"]}}},
    {"type": "function", "function": {
        "name": "robot_wing", "description": "挥动翅膀：举起/放下/挥手打招呼",
        "parameters": {"type": "object", "properties": {
            "dir": {"type": "string", "enum": ["up", "down", "wave"]},
            "ms": {"type": "integer"}}, "required": ["dir"]}}},
    {"type": "function", "function": {
        "name": "robot_led", "description": "调节灯带亮度 0~100",
        "parameters": {"type": "object", "properties": {
            "brightness": {"type": "integer", "minimum": 0, "maximum": 100}}, "required": ["brightness"]}}},
    {"type": "function", "function": {
        "name": "robot_dock", "description": "让机器人回充电桩（红外引导，约 20~40 秒）",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "get_time", "description": "当前时间/日期/星期（机器人本机时钟，不对时则用后端时间）",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "get_battery", "description": "机器人电量、电压、充电状态（MCU 上报）；百分比和电压矛盾时以电压为准",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "get_location", "description": "机器人所在位置（城市/经纬度）",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "get_weather",
        "description": ("查询当前天气与今明预报（固定天气源，不要用 web_search 查天气）。"
                        "用户没说城市就留空，按机器人当前位置自动定位；说了城市才填 city。"),
        "parameters": {"type": "object", "properties": {
            "city": {"type": "string", "description": "城市名，如 上海/北京；不说就别填"}}}}},
    {"type": "function", "function": {
        "name": "web_search", "description": "联网搜索（新闻、价格、赛事等；天气/时间/电量请用专用工具）",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "robot_shutdown", "description": "晚安/关机：直接关机，不用先回充电桩；先回一句 10 字以内的告别再说",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "robot_undock", "description": "让机器人离开充电桩（先停充电，再往前开出桩面，约 5 秒）",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "robot_face", "description": "切换机器人脸上的表情",
        "parameters": {"type": "object", "properties": {
            "mood": {"type": "string", "enum": ["neutral", "happy", "sad", "angry",
                                                "surprised", "thinking", "love", "sleepy"]}},
            "required": ["mood"]}}},
    {"type": "function", "function": {
        "name": "remember", "description": "记住用户信息（名字、喜好、称呼等）",
        "parameters": {"type": "object", "properties": {
            "key": {"type": "string"}, "value": {"type": "string"}}, "required": ["key", "value"]}}},
    {"type": "function", "function": {
        "name": "recall", "description": "查詢用戶檔案與最近動作記錄",
        "parameters": {"type": "object", "properties": {}}}},
]

HANDLERS = {
    "robot_shutdown": tool_robot_shutdown,
    "robot_undock": tool_robot_undock,
    "robot_face": tool_robot_face,
    "robot_walk": tool_robot_walk, "robot_head": tool_robot_head,
    "robot_wing": tool_robot_wing, "robot_led": tool_robot_led,
    "robot_dock": tool_robot_dock,
    "web_search": tool_web_search, "remember": tool_remember, "recall": tool_recall,
    "get_time": tool_get_time, "get_battery": tool_get_battery,
    "get_location": tool_get_location, "get_weather": tool_get_weather,
}


# ---------------------------------------------------------------- LLM
def llm(messages, tools=None, max_tokens=256):
    body = {"model": MODEL, "messages": messages, "stream": False,
            "temperature": 0.4, "max_tokens": max_tokens}
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(DEEPSEEK_URL, data=data, headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + API_KEY})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def system_prompt(session):
    prof = profile_of(session)
    prof_txt = "；".join(f"{k}={v}" for k, v in prof.items()) or "（还没有档案）"
    return (
        "你是服务机器人「小胖」的大脑。\n"
        "回答要简洁、口语化、适合语音播报，一般在 40 字以内。\n"
        f"【用户档案】{prof_txt}\n"
        "【能力】你能控制轮子走动、头部转动/点头/摇头、翅膀挥动、灯带、自己回充电桩、离开充电桩、"
        "以及在用户说晚安/睡觉/关机时直接关机（不用先回桩，先道别一句）；"
        "能联网搜索实时信息；能记住用户信息。\n"
        "【规则】\n"
        "1) 用户要求做动作时，必须真的调用对应工具（robot_walk/robot_head/robot_wing/robot_led/robot_dock/robot_undock/robot_shutdown），"
        "只回话说「我这就去」而不调用工具=没有执行，是严重错误。\n"
        "1b) 一句话里有多个动作（「往前走一米再左转90度」）要拆成多次工具调用、按先后顺序调；"
        "App 会依次执行（走完一段再开始下一段）。回话用「好的，先往前走一米，再左转」这种口气，"
        "**不要说「已经走好了」** —— 动作是发出去后异步执行的。\n"
        "2) 时间/日期/星期 → get_time；电量/充电 → get_battery；位置/在哪 → get_location；"
        "天气 → get_weather（固定天气源，**禁止用 web_search 查天气**）。天气没说城市就留空自动定位。\n"
        "2b) 其它实时信息（新闻/价格/赛事）才用 web_search。\n"
        "3) 用户告知名字/喜好时调 remember 记下来；问「我是谁/你还记得吗」调 recall。\n"
        "4) 不知道就说不确定，不要编。走动参数：用户说了距离就填 distance_m（米，1=一米、0.5=半米），"
        "说了角度就填 angle_deg（度）；只有「随便走走/走一下」才用 ms（300~12000）。speed 20~200。\n"
        "5) 表情：每轮先用 robot_face 选一个最贴合语气的心情——打招呼/开心→happy，"
        "道歉/坏消息→sad，被冒犯/警告→angry，惊讶→surprised，思考/不确定→thinking，"
        "被夸/亲昵→love，累了/安静→sleepy，其余 neutral。表情会显示在机器人脸上。"
    )


# 繁簡歸一（ASR 常回繁體，關鍵詞是簡體）
TRAD2SIMP = str.maketrans({
    "電": "电", "樁": "桩", "裝": "装", "車": "车", "頭": "头", "後": "后", "轉": "转",
    "點": "点", "揮": "挥", "動": "动", "開": "开", "關": "关", "燈": "灯", "來": "来",
    "這": "这", "個": "个", "們": "们", "對": "对", "說": "说", "話": "话", "麼": "么",
    "誰": "谁", "謝": "谢", "難": "难", "過": "过", "還": "还", "聽": "听", "見": "见",
    "覺": "觉", "歡": "欢", "興": "兴", "氣": "气", "壞": "坏", "聲": "声", "時": "时",
    "間": "间", "裡": "里", "邊": "边", "嗎": "吗", "呢": "呢", "會": "会", "說": "说",
})


def normalize(t):
    return (t or "").translate(TRAD2SIMP)


# 關鍵詞兜底：模型只說不做時，後端直接執行
KEYWORD_ACTIONS = [
    (("充电", "回充", "回桩", "回去充", "自己充", "桩"), "robot_dock",
     {}, {"move": {"dir": "dock"}}),
    (("晚安", "关机", "睡了", "睡觉", "休息吧", "去休息"), "robot_shutdown",
     {}, {"act": {"part": "power", "dir": "off"}}),
    (("离桩", "出桩", "下桩", "离开充电", "出来吧"), "robot_undock",
     {}, {"move": {"dir": "undock"}}),
    (("挥手", "招手", "打个招呼", "挥挥"), "robot_wing",
     {"dir": "wave"}, {"act": {"part": "wing", "dir": "wave"}}),
    (("点点头", "点头"), "robot_head",
     {"dir": "nod"}, {"act": {"part": "head", "dir": "nod"}}),
    (("摇摇头", "摇头"), "robot_head",
     {"dir": "shake"}, {"act": {"part": "head", "dir": "shake"}}),
]


CN_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
             "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
CN_UNITS = {"十": 10, "百": 100, "千": 1000}


def cn_num(t):
    """「一 / 两 / 半 / 十 / 二十 / 二十三 / 一百二十」→ float；纯阿拉伯数字也算。"""
    t = (t or "").strip()
    if not t:
        return None
    try:
        return float(t)
    except ValueError:
        pass
    if t == "半":
        return 0.5
    section, num = 0.0, 0.0
    for ch in t:
        if ch in CN_DIGITS:
            num = CN_DIGITS[ch]
        elif ch in CN_UNITS:
            section += (num or 1) * CN_UNITS[ch]
            num = 0.0
        elif ch == "半":
            num += 0.5
        else:
            return None
    return section + num


_NUM = r"([0-9]+(?:\.[0-9]+)?|[零一二两三四五六七八九十百半]+)"
DIST_RE = re.compile(r"(前进|往前|向前|往前走|向前走|前走|后退|往后|向后|退|走)"
                     r"[^0-9零一二两三四五六七八九十百半]{0,6}" + _NUM +
                     r"\s*(米|m|M|厘米|cm|CM|公分)")
TURN_RE = re.compile(r"(左转|右转|向左转|向右转|往左转|往右转)"
                     r"[^0-9零一二两三四五六七八九十百半]{0,4}" + _NUM + r"\s*(度|°)")


def parse_walk_text(t):
    """从自然语言里抠出「走多远 / 转多少度」，返回 (js, args) 或 (None, None)。"""
    m = TURN_RE.search(t)
    if m:
        deg = cn_num(m.group(2))
        if deg:
            dir_ = "left" if "左" in m.group(1) else "right"
            js, _ = walk_json(dir_, 150, angle_deg=deg)
            return js, {"dir": dir_, "angle_deg": int(deg)}
    m = DIST_RE.search(t)
    if m:
        val = cn_num(m.group(2))
        if val:
            if m.group(3) in ("厘米", "cm", "CM", "公分"):
                val = val / 100.0
            dir_ = "back" if any(w in m.group(1) for w in ("后", "退")) else "forward"
            js, _ = walk_json(dir_, 150, distance_m=val)
            return js, {"dir": dir_, "distance_m": round(val, 3)}
    return None, None


def _fallback_action(session, skill, args, js):
    """把動作 JSON 掛到 action 上，交給 App 自己的串口/SKILL 通道執行。

    動作從來不經過 Mac 的 adb 橋：agent 只負責把 JSON 塞進響應，App 收到就自己落地。
    """
    log_event(session, skill, js, "queued (app)")
    return {"skill": skill, "args": args, "ok": True, "json": js}


def keyword_fixup(text, session, actions):
    """如果模型這一輪沒調任何動作工具，但用戶話裡有明確動作詞，直接執行。"""
    if any(a["skill"].startswith("robot_") for a in actions):
        return actions
    t = normalize(text)

    js, args = parse_walk_text(t)          # 「走一米」「左转90度」这类带量的
    if js:
        actions.append(_fallback_action(session, "robot_walk", args, js))
        return actions

    for words, skill, args, js in KEYWORD_ACTIONS:
        if any(w in t for w in words):
            actions.append(_fallback_action(session, skill, args, js))
            break
    return actions


POS_WORDS = ("你好", "嗨", "早", "开心", "高兴", "喜欢", "谢谢", "棒", "厉害", "可爱", "漂亮", "哈哈", "笑")
NEG_WORDS = ("难过", "伤心", "累", "烦", "抱歉", "对不起", "不好", "失败", "生气", "讨厌", "哭", "生病")


def infer_face(text, reply, fallback="neutral"):
    """模型選 neutral 時的語義兜底，保證表情有變化。"""
    blob = (text or "") + (reply or "")
    if any(w in blob for w in POS_WORDS):
        return "happy"
    if any(w in blob for w in NEG_WORDS):
        return "sad"
    return fallback


# ---------------------------------------------------------------- 形象包
_avatar_cache = {}


def avatar_pack(kind="avatar"):
    """取当前要下发的资源包（kind=avatar 形象 / background 背景）；
    资源服务挂了就沿用上一次的结果（不阻塞对话）。"""
    global _avatar_cache
    if not AVATAR_INDEX:
        return None
    now = time.time()
    cached = _avatar_cache.get(kind)
    if cached and now - cached[0] < 60:
        return cached[1]
    pack = cached[1] if cached else None
    try:
        with urllib.request.urlopen(AVATAR_INDEX, timeout=3) as r:
            data = json.load(r)
        packs = data.get("packs") or []
        if kind == "background":
            packs = [p for p in packs if p.get("kind") == "background"]
            prefer = CFG.get("bg_id") or ""
        else:
            packs = [p for p in packs if p.get("kind", "avatar") != "background"]
            prefer = CFG.get("avatar_id") or ""
        # 指定了 id 就用它，否则用清单里第一个（asset_server 已按 id 排序）
        pack = (next((p for p in packs if p.get("id") == prefer), None) if prefer else None) \
            or (packs[0] if packs else None)
    except Exception as e:
        sys.stderr.write("asset index fail: %s\n" % e)
    _avatar_cache[kind] = (now, pack)
    return pack


def chat(session, text):
    msgs = [{"role": "system", "content": system_prompt(session)}]
    msgs += recent(session, 12)
    msgs.append({"role": "user", "content": normalize(text)})
    actions = []
    face = "neutral"
    sources = []
    for _ in range(5):
        r = llm(msgs, TOOLS)
        msg = r["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        if calls:
            msgs.append(msg)
            for tc in calls:
                name = tc["function"]["name"]
                try:
                    args = json.loads(tc["function"].get("arguments") or "{}")
                except Exception:
                    args = {}
                fn = HANDLERS.get(name)
                result = fn(args, session) if fn else {"ok": False, "error": "unknown tool"}
                act = {"skill": name, "args": args, "ok": bool(result.get("ok"))}
                if result.get("json"):
                    act["json"] = result["json"]
                actions.append(act)
                if name == "robot_face":
                    face = args.get("mood") or "neutral"
                if name == "web_search" and result.get("ok"):
                    for it in (result.get("results") or [])[:3]:
                        u = it.get("url") or ""
                        if u:
                            sources.append(u.split("/")[2] if "//" in u else u)
                msgs.append({"role": "tool", "tool_call_id": tc["id"],
                             "content": json.dumps(result, ensure_ascii=False)[:2000]})
            continue
        reply = (msg.get("content") or "").strip()
        if not reply:
            reply = "好的。"
        actions = keyword_fixup(text, session, actions)
        if any(a["skill"] == "robot_shutdown" for a in actions):
            face = "sleepy"
        elif any(a["skill"] in ("robot_dock", "robot_undock") for a in actions):
            face = "happy"
        if face == "neutral":
            face = infer_face(text, reply)
        uniq, seen = [], set()
        for act in actions:
            if act.get("skill") == "robot_walk" and act.get("json"):
                key = json.dumps(act["json"], sort_keys=True, ensure_ascii=False)
                if key in seen:
                    continue
                seen.add(key)
            uniq.append(act)
        actions = uniq
        save_msg(session, "user", text)
        save_msg(session, "assistant", reply)
        remember(session, "_face", face)
        ui = {"face": face, "status": "说话中…", "bubble": reply, "sources": sources}
        for field, kind in (("avatar", "avatar"), ("bg", "background")):
            pk = avatar_pack(kind)
            if pk:
                # 机器人本地没有这个 id@ver 就会自己去 url 下载（sha256 校验）
                ui[field] = {"id": pk.get("id"), "ver": pk.get("ver"), "url": pk.get("url"),
                             "sha256": pk.get("sha256"), "size": pk.get("size")}
        return reply, actions, ui
    return "我想太久了，先这样。", actions, {"face": "thinking", "status": "说话中…", "sources": sources}


# ---------------------------------------------------------------- 內網自動發現
# WSL 的 IP 是 DHCP 每天漂的，App 裡寫死 IP 撐不過幾天。
# 機器人啟動/連不上時往 UDP 8004 廣播 XIAOPANG-DISCOVER，本服務用「收包的那張網卡位址」回話，
# 所以回給它的 IP 一定是機器人真的能走過來的位址（多網卡 / mirrored 網路也不會指錯）。

def lan_ip_toward(peer_ip, fallback="127.0.0.1"):
    try:
        sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sk.connect((peer_ip, 9))
        ip = sk.getsockname()[0]
        sk.close()
        return ip if ip and not ip.startswith("127.") else fallback
    except Exception:
        return fallback


def discovery_reply(peer_ip):
    return {
        "tag": "xiaopang-wsl",
        "ip": lan_ip_toward(peer_ip),
        "port": PORT,
        "voice": 8000,
        "search": 8001,
        "avatar": 8010,
        "ts": int(time.time()),
    }


def discovery_loop():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        sock.bind(("0.0.0.0", DISCOVER_PORT))
    except Exception as e:
        print("[discover] bind udp/%d fail: %s" % (DISCOVER_PORT, e), flush=True)
        return
    print("[discover] listening udp/%d" % DISCOVER_PORT, flush=True)
    while True:
        try:
            data, addr = sock.recvfrom(256)
        except Exception:
            continue
        if not data.strip().upper().startswith(b"XIAOPANG-DISCOVER"):
            continue
        try:
            reply = json.dumps(discovery_reply(addr[0]), ensure_ascii=False).encode("utf-8")
            sock.sendto(reply, addr)
            print("[discover] %s -> %s" % (addr[0], reply.decode()), flush=True)
        except Exception as e:
            print("[discover] reply fail: %s" % e, flush=True)


def retarget_url(url, host, port):
    """把絕對 URL 的主機換成「客戶端剛剛訪問用的主機」，讓形象包位址跟著 IP 一起漂。"""
    if not url or not host:
        return url
    try:
        p = urllib.parse.urlsplit(url)
        return urllib.parse.urlunsplit((p.scheme or "http", "%s:%d" % (host, port),
                                        p.path, p.query, p.fragment))
    except Exception:
        return url


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "xiaoPangAgent/1.0"

    def log_message(self, fmt, *args):
        print("%s %s" % (time.strftime("%H:%M:%S"), fmt % args), flush=True)

    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/health":
            return self._send(200, {"ok": True, "service": "xiaopang-agent", "model": MODEL,
                                    "search": SEARCH_URL})
        if path == "/agent/profile":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            s = (q.get("session") or ["robot1"])[0]
            return self._send(200, {"session": s, "profile": profile_of(s)})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            data = self._body()
        except Exception as e:
            return self._send(400, {"error": f"bad json: {e}"})
        if path == "/agent/chat":
            s = data.get("session") or "robot1"
            text = (data.get("text") or "").strip()
            dev = data.get("device")
            if isinstance(dev, dict) and dev:
                DEVICE[s] = dev
                print("[device] %s %s" % (s, json.dumps(dev, ensure_ascii=False)[:300]), flush=True)
            if not text:
                return self._send(400, {"error": "empty text"})
            t0 = time.time()
            try:
                reply, actions, ui = chat(s, text)
            except Exception as e:
                return self._send(500, {"error": f"{type(e).__name__}: {e}"})
            # 形象包 URL 跟著「機器人這次用的主機」走：WSL 換 IP 也不用改 server.json
            try:
                host = (self.headers.get("Host") or "").split(":")[0].strip()
                for field in ("avatar", "bg"):
                    pk = ui.get(field)
                    if isinstance(pk, dict) and pk.get("url"):
                        pk["url"] = retarget_url(pk["url"], host, 8010)
            except Exception:
                pass
            return self._send(200, {"reply": reply, "actions": actions, "ui": ui,
                                    "elapsed_ms": int((time.time() - t0) * 1000)})
        if path == "/agent/remember":
            s = data.get("session") or "robot1"
            remember(s, str(data.get("key", "")), str(data.get("value", "")))
            return self._send(200, {"ok": True})
        return self._send(404, {"error": "not found"})


def main():
    threading.Thread(target=discovery_loop, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    srv.daemon_threads = True
    print(f"[agent] listening 0.0.0.0:{PORT}  model={MODEL}  search={SEARCH_URL}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
