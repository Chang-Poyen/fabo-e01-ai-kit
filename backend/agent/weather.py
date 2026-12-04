#!/usr/bin/env python3
"""天气：固定数据源，不走搜索引擎。

为什么不用 web_search：搜索引擎返回的是百科/旅游页，天气数据既不准也不稳定。
这里直接调结构化天气 API，失败才降级。

数据源（按顺序）：
  1) 和风天气 QWeather —— config.json 里配了 "weather_key" 才用（国内最稳，中文）
  2) Open-Meteo       —— 免 key，WMO code 自己翻中文（默认）
  3) wttr.in          —— 兜底，`?format=j1`

定位（按顺序）：
  设备上报的经纬度 → 设备上报的城市 → 本机公网 IP（ip-api，缓存 30 分钟）→ 配置默认城市

单独跑：
    python3 weather.py                 # 自动定位
    python3 weather.py 上海            # 指定城市
    python3 weather.py --json 上海     # 只输出 JSON
"""
import json
import sys
import time
import urllib.parse
import urllib.request

UA = {"User-Agent": "xiaopang-agent/1.0"}
TIMEOUT = 8
DEFAULT_CITY = "上海"
IP_CACHE_TTL = 1800

_IP_CACHE = {"ts": 0.0, "data": None}
_GEO_CACHE = {}

# WMO weather code → 中文
WMO = {
    0: "晴", 1: "晴间多云", 2: "多云", 3: "阴",
    45: "雾", 48: "雾凇",
    51: "毛毛雨", 53: "小雨", 55: "中雨", 56: "冻毛毛雨", 57: "冻雨",
    61: "小雨", 63: "中雨", 65: "大雨", 66: "冻雨", 67: "冻雨",
    71: "小雪", 73: "中雪", 75: "大雪", 77: "雪粒",
    80: "阵雨", 81: "强阵雨", 82: "暴雨", 85: "阵雪", 86: "强阵雪",
    95: "雷阵雨", 96: "雷阵雨伴冰雹", 99: "雷阵雨伴冰雹",
}
DIRS = ["北", "东北", "东", "东南", "南", "西南", "西", "西北"]


def describe(code):
    try:
        return WMO.get(int(code), "未知")
    except Exception:
        return "未知"


def wind_dir(deg):
    try:
        return DIRS[int((float(deg) % 360) / 45.0 + 0.5) % 8] + "风"
    except Exception:
        return ""


def beaufort(ms):
    """m/s → 蒲福风级。"""
    try:
        v = float(ms)
    except Exception:
        return None
    for i, lim in enumerate([0.3, 1.6, 3.4, 5.5, 8.0, 10.8, 13.9, 17.2, 20.8, 24.5, 28.5, 32.7]):
        if v < lim:
            return i
    return 12


def _get(url, headers=None, timeout=TIMEOUT):
    req = urllib.request.Request(url, headers=headers or UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


# ---------------------------------------------------------------- 定位
def ip_location():
    """本机公网 IP 定位（缓存 30 分钟）。"""
    now = time.time()
    if _IP_CACHE["data"] and now - _IP_CACHE["ts"] < IP_CACHE_TTL:
        return _IP_CACHE["data"]
    try:
        d = _get("http://ip-api.com/json/?lang=zh-CN&fields=status,country,regionName,city,lat,lon,timezone")
        if d.get("status") == "success":
            out = {"city": d.get("city") or d.get("regionName") or "",
                   "region": d.get("regionName") or "",
                   "lat": d.get("lat"), "lon": d.get("lon"), "src": "ip"}
            _IP_CACHE.update(ts=now, data=out)
            return out
    except Exception:
        pass
    return None


def geocode(city):
    """城市名 → 经纬度（Open-Meteo geocoding，中文名可用）。"""
    city = (city or "").strip()
    if not city:
        return None
    if city in _GEO_CACHE:
        return _GEO_CACHE[city]
    try:
        q = urllib.parse.quote(city)
        d = _get("https://geocoding-api.open-meteo.com/v1/search"
                 "?name=%s&count=1&language=zh&format=json" % q)
        res = (d.get("results") or [])
        if res:
            r = res[0]
            out = {"city": r.get("name") or city,
                   "region": r.get("admin1") or "",
                   "lat": r.get("latitude"), "lon": r.get("longitude"), "src": "geocode"}
            _GEO_CACHE[city] = out
            return out
    except Exception:
        pass
    return None


def locate(device=None, default_city=DEFAULT_CITY):
    """按优先级定位：设备经纬度 → 设备城市 → 公网 IP → 默认城市。"""
    device = device or {}
    try:
        lat, lon = device.get("lat"), device.get("lon")
        if lat is not None and lon is not None:
            return {"lat": float(lat), "lon": float(lon),
                    "city": (device.get("city") or "").strip() or "当前位置",
                    "src": "device"}
    except Exception:
        pass
    city = (device.get("city") or "").strip()
    if city:
        g = geocode(city)
        if g:
            g["src"] = "device-city"
            return g
    ip = ip_location()
    if ip and ip.get("lat") is not None:
        return ip
    g = geocode(default_city) or {}
    g = dict(g)
    g["src"] = "default"
    return g


# ---------------------------------------------------------------- 数据源
def _open_meteo(lat, lon, days=3):
    url = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
           "&current=temperature_2m,apparent_temperature,relative_humidity_2m,"
           "weather_code,wind_speed_10m,wind_direction_10m,precipitation"
           "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"
           "&timezone=Asia%%2FShanghai&forecast_days=%d&wind_speed_unit=ms" % (lat, lon, days))
    d = _get(url)
    cur, day = d.get("current") or {}, d.get("daily") or {}
    now = {
        "temp": cur.get("temperature_2m"),
        "feels": cur.get("apparent_temperature"),
        "text": describe(cur.get("weather_code")),
        "humidity": cur.get("relative_humidity_2m"),
        "wind_ms": cur.get("wind_speed_10m"),
        "wind_dir": wind_dir(cur.get("wind_direction_10m")),
        "precip": cur.get("precipitation"),
    }
    days_out = []
    for i, date in enumerate(day.get("time") or []):
        days_out.append({
            "date": date,
            "high": (day.get("temperature_2m_max") or [None])[i],
            "low": (day.get("temperature_2m_min") or [None])[i],
            "text": describe((day.get("weather_code") or [None])[i]),
            "rain_prob": (day.get("precipitation_probability_max") or [None])[i],
        })
    return {"now": now, "days": days_out, "source": "open-meteo"}


def _qweather(lat, lon, key, days=3):
    loc = "%.4f,%.4f" % (float(lon), float(lat))   # 和风是 经度,纬度
    now = _get("https://devapi.qweather.com/v7/weather/now?location=%s&key=%s&lang=zh" % (loc, key))
    daily = _get("https://devapi.qweather.com/v7/weather/%dd?location=%s&key=%s&lang=zh"
                 % (3 if days <= 3 else 7, loc, key))
    n = now.get("now") or {}
    out_now = {
        "temp": n.get("temp"), "feels": n.get("feelsLike"), "text": n.get("text"),
        "humidity": n.get("humidity"), "wind_dir": n.get("windDir"),
        "wind_scale": n.get("windScale"), "precip": n.get("precip"),
    }
    days_out = []
    for d in (daily.get("daily") or [])[:days]:
        days_out.append({
            "date": d.get("fxDate"), "high": d.get("tempMax"), "low": d.get("tempMin"),
            "text": d.get("textDay"), "rain_prob": d.get("precip"),
        })
    return {"now": out_now, "days": days_out, "source": "qweather"}


def _wttr(city, days=3):
    d = _get("https://wttr.in/%s?format=j1&lang=zh" % urllib.parse.quote(city or "Shanghai"))
    cur = (d.get("current_condition") or [{}])[0]
    out_now = {
        "temp": cur.get("temp_C"), "feels": cur.get("FeelsLikeC"),
        "text": ((cur.get("lang_zh") or [{}])[0].get("value") if cur.get("lang_zh") else "") or
                (cur.get("weatherDesc") or [{}])[0].get("value", ""),
        "humidity": cur.get("humidity"),
        "wind_dir": (cur.get("winddir16Point") or ""), "wind_scale": cur.get("windspeedKmph"),
    }
    days_out = []
    for w in (d.get("weather") or [])[:days]:
        days_out.append({
            "date": w.get("date"),
            "high": w.get("maxtempC"), "low": w.get("mintempC"),
            "text": ((w.get("hourly") or [{}])[4].get("lang_zh") or [{}])[0].get("value", "")
                    if w.get("hourly") else "",
            "rain_prob": "",
        })
    return {"now": out_now, "days": days_out, "source": "wttr.in"}


def report(device=None, city=None, key=None, days=3):
    """主入口：返回 {ok, city, lat, lon, now, days, summary, source}。"""
    loc = locate(device)
    if city:
        g = geocode(city)
        if g:
            loc = g
        else:
            loc = dict(loc, city=city)
    lat, lon = loc.get("lat"), loc.get("lon")
    city_name = loc.get("city") or DEFAULT_CITY
    data = None
    if lat is not None and lon is not None:
        if key:
            try:
                data = _qweather(lat, lon, key, days)
            except Exception:
                data = None
        if data is None:
            try:
                data = _open_meteo(lat, lon, days)
            except Exception:
                data = None
    if data is None:
        try:
            data = _wttr(city_name, days)
        except Exception as e:
            return {"ok": False, "city": city_name, "error": str(e), "summary": "天气服务暂时连不上"}
    now, day0 = data["now"], (data["days"][0] if data["days"] else {})
    out = {
        "ok": True, "city": city_name, "region": loc.get("region", ""),
        "lat": lat, "lon": lon, "loc_src": loc.get("src"),
        "now": now, "days": data["days"], "source": data["source"],
    }
    out["summary"] = summary(out)
    return out


def summary(r):
    """给模型/语音播报用的一句话。"""
    n, ds = r.get("now") or {}, r.get("days") or []
    city = r.get("city") or ""
    parts = ["%s现在%s" % (city, n.get("text") or "")]
    if n.get("temp") is not None:
        parts.append("%s℃" % n.get("temp"))
    if n.get("humidity") not in (None, ""):
        parts.append("湿度%s%%" % n.get("humidity"))
    if n.get("wind_scale"):
        parts.append("%s%s级" % (n.get("wind_dir") or "", n.get("wind_scale")))
    elif n.get("wind_ms") is not None:
        b = beaufort(n.get("wind_ms"))
        if b is not None:
            parts.append("%s%d级" % (n.get("wind_dir") or "", b))
    line = "，".join(parts)
    if ds:
        d0 = ds[0]
        if d0.get("high") is not None:
            line += "。今天%s，%s~%s℃" % (d0.get("text") or "", d0.get("low"), d0.get("high"))
    if len(ds) > 1:
        d1 = ds[1]
        line += "；明天%s，%s~%s℃" % (d1.get("text") or "", d1.get("low"), d1.get("high"))
    return line


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    as_json = "--json" in sys.argv
    key = ""
    try:
        import os
        cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
        key = json.load(open(cfg_path, encoding="utf-8")).get("weather_key", "")
    except Exception:
        pass
    r = report(city=(args[0] if args else None), key=key)
    if as_json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print(r.get("summary") or r)
