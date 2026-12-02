#!/usr/bin/env python3
"""Skill Bridge（跑在 Mac 上）—— 把 HTTP 請求變成 adb → 機器人 SKILL 廣播。

Agent（WSL）→ 本服務 :8003 → adb shell am broadcast → 機器人動作

  POST /skill  {"move":{"dir":"forward","speed":60,"ms":800}}
               {"act":{"part":"wing","dir":"wave"}}
  POST /probe  {}                      → 回傳 105 項狀態
  GET  /health

啟動：python3 skill_bridge.py        （ADB / ROBOT_SERIAL 可用環境變數覆蓋）
"""
import json
import os
import socket
import subprocess
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DISCOVER_PORT = int(os.environ.get("DISCOVER_PORT", "8004"))
AGENT_PORT = int(os.environ.get("AGENT_PORT", "8002"))


def lan_ip():
    """取得本機在「朝向機器人」那條路由上的 IP（避免代理/虛擬網卡拿到 198.18.x.x）。"""
    targets = []
    if SERIAL:
        targets.append(SERIAL.split(":")[0])
    targets += ["8.8.8.8"]
    for t in targets:
        try:
            sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sk.connect((t, 9))
            ip = sk.getsockname()[0]
            sk.close()
            if ip and not ip.startswith("127."):
                return ip
        except Exception:
            continue
    return "127.0.0.1"


def udp_responder():
    """機器人廣播 XIAOPANG-DISCOVER，這裡回報本機 IP，讓它免配置找上門。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("0.0.0.0", DISCOVER_PORT))
    print(f"[discover] listening udp/{DISCOVER_PORT}", flush=True)
    while True:
        try:
            data, addr = sock.recvfrom(256)
        except Exception:
            continue
        if data.strip().upper().startswith(b"XIAOPANG-DISCOVER"):
            reply = json.dumps({"ip": lan_ip(), "port": AGENT_PORT}).encode()
            try:
                sock.sendto(reply, addr)
                print(f"[discover] {addr[0]} -> {reply.decode()}", flush=True)
            except Exception:
                pass


ADB = os.environ.get("ADB", "adb")
SERIAL = os.environ.get("ROBOT_SERIAL", "")   # 空 = 自動探測

# 機器人 IP 會變（DHCP），所以每次啟動/失敗時自動找 Fabo-E01
def detect_serial():
    try:
        out = subprocess.run([ADB, "devices"], capture_output=True, text=True, timeout=8).stdout
        for line in out.splitlines():
            if "\tdevice" not in line:
                continue
            dev = line.split("\t")[0].strip()
            try:
                model = subprocess.run([ADB, "-s", dev, "shell", "getprop ro.product.model"],
                                       capture_output=True, text=True, timeout=5).stdout.strip()
            except Exception:
                continue
            if model.upper().startswith("FABO"):
                return dev
    except Exception:
        pass
    return ""

if not SERIAL:
    SERIAL = detect_serial()
    print("[bridge] auto-detected robot serial:", SERIAL or "(none)")
PORT = int(os.environ.get("PORT", "8003"))
PKG = "com.dsh.ai"


def sh(cmd, timeout=20):
    p = subprocess.run([ADB, "-s", SERIAL, "shell", cmd],
                       capture_output=True, text=True, timeout=timeout)
    return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()


def tail_log(n=6):
    _, out = sh(f"tail -{n} /sdcard/ai.log")
    return out


def do_skill(payload):
    js = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    cmd = f"am broadcast -f 0x20 -a {PKG}.SKILL --es json '{js}'"
    code, out = sh(cmd)
    time.sleep(0.5)
    log = tail_log(4)
    ok = code == 0 and "Broadcast completed" in out
    return {"ok": ok, "sent": js, "log": log}


def do_probe():
    sh(f"am broadcast -f 0x20 -a {PKG}.PROBE")
    time.sleep(4)
    _, out = sh('sed -n "/PROBE-BEGIN/,/PROBE-END/p" /sdcard/ai.log | tail -112')
    values = {}
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("PROBE get") and "=" in line:
            k, v = line[len("PROBE "):].split("=", 1)
            values[k] = v
    return {"ok": bool(values), "count": len(values), "state": values}


class Handler(BaseHTTPRequestHandler):
    server_version = "xiaoPangBridge/1.0"

    def log_message(self, fmt, *args):
        print("%s %s" % (time.strftime("%H:%M:%S"), fmt % args), flush=True)

    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if urllib.parse.urlparse(self.path).path == "/health":
            _, out = sh("getprop sys.boot_completed")
            return self._send(200, {"ok": out.strip() == "1", "serial": SERIAL})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except Exception as e:
            return self._send(400, {"error": f"bad json: {e}"})
        if path == "/skill":
            return self._send(200, do_skill(payload))
        if path == "/probe":
            return self._send(200, do_probe())
        return self._send(404, {"error": "not found"})


if __name__ == "__main__":
    threading.Thread(target=udp_responder, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    srv.daemon_threads = True
    print(f"[bridge] 0.0.0.0:{PORT} → adb {SERIAL}", flush=True)
    srv.serve_forever()
