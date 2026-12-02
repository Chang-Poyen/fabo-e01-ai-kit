#!/usr/bin/env python3
"""聯網搜索服務（供 com.dsh.ai 機器人 App 調用），只用標準庫。

  GET  /v1/search?q=問題&n=5&deep=1&engine=auto
  POST /v1/search   {"query":"問題","n":5,"deep":true,"engine":"auto"}
  GET  /health

返回：
  {"query":..., "engine":"bing", "cached":false, "elapsed_ms":2100,
   "results":[{"title":..., "url":..., "snippet":..., "content":...}],
   "errors":[...]}

啟動：
  python3 search_server.py                 # 0.0.0.0:8001
  PORT=8001 python3 search_server.py
  SEARCH_TOKEN=xxx python3 search_server.py   # 啟用簡單鑑權（?key=xxx 或 X-API-Key）

環境變量：
  PORT              監聽端口，默認 8001
  SEARCH_ENGINE     auto|bing|duckduckgo|baidu|tavily|brave|serper|bocha
  SEARCH_TOKEN      可選鑑權 token
  SEARCH_DEEP_PAGES 正文抓取條數，默認 3
  SEARCH_DEEP_CHARS 每篇正文截斷字數，默認 1500
  SEARCH_CACHE_TTL  結果緩存秒數，默認 600
  TAVILY_API_KEY / BRAVE_API_KEY / SERPER_API_KEY / BOCHA_API_KEY  可選，優先於免費抓取
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import search_core  # noqa: E402

PORT = int(os.environ.get("PORT", "8001"))
TOKEN = os.environ.get("SEARCH_TOKEN", "")
MAX_N = 10
_server_started = time.time()


def _check_token(handler) -> bool:
    if not TOKEN:
        return True
    q = urllib.parse.urlparse(handler.path).query
    key = urllib.parse.parse_qs(q).get("key", [""])[0]
    if not key:
        key = handler.headers.get("X-API-Key", "")
    return key == TOKEN


class Handler(BaseHTTPRequestHandler):
    server_version = "dsh-websearch/1.0"

    def log_message(self, fmt, *args):  # 統一日誌格式，方便 nohup 跟蹤
        sys.stderr.write("%s %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

    # ---------------------------------------------------------------- helpers
    def _send(self, code: int, obj) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _params(self, params: dict) -> tuple[str, int, bool, str]:
        q = (params.get("q") or params.get("query") or [""])[0]
        if isinstance(q, str):
            q = q.strip()
        try:
            n = int((params.get("n") or ["5"])[0])
        except (TypeError, ValueError):
            n = 5
        n = max(1, min(MAX_N, n))
        deep_raw = (params.get("deep") or ["1"])[0]
        deep = str(deep_raw).lower() not in ("0", "false", "no", "off")
        engine = (params.get("engine") or ["auto"])[0]
        return q, n, deep, engine

    def _run(self, params: dict) -> None:
        if not _check_token(self):
            return self._send(401, {"error": "unauthorized"})
        q, n, deep, engine = self._params(params)
        if not q:
            return self._send(400, {"error": "missing q"})
        t0 = time.time()
        try:
            out = search_core.web_search(q, n=n, deep=deep, engine=engine)
        except Exception as e:  # 兜底：服務不因單次異常掛掉
            return self._send(500, {"error": f"{type(e).__name__}: {e}", "query": q})
        out["elapsed_ms"] = int((time.time() - t0) * 1000)
        out["ok"] = bool(out.get("results"))
        self._send(200, out)

    # ---------------------------------------------------------------- routes
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/health":
            return self._send(200, {
                "ok": True,
                "uptime_s": int(time.time() - _server_started),
                "engine": os.environ.get("SEARCH_ENGINE", "auto"),
                "backends": list(search_core.BACKENDS),
                "token": bool(TOKEN),
            })
        if path in ("/", "/docs"):
            body = (b"<h1>dsh websearch</h1><p>GET /v1/search?q=...&amp;n=5&amp;deep=1<br>"
                    b"POST /v1/search {\"query\":\"...\"}<br>GET /health</p>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/v1/search":
            return self._run(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query))
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path != "/v1/search":
            return self._send(404, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            data = json.loads(raw.decode("utf-8") or "{}")
        except Exception as e:
            return self._send(400, {"error": f"bad json: {e}"})
        params = {}
        for k, v in data.items():
            if k == "query":
                params["q"] = [str(v)]
            elif isinstance(v, bool):
                params[k] = ["1" if v else "0"]
            else:
                params[k] = [str(v)]
        if not _check_token(self):
            return self._send(401, {"error": "unauthorized"})
        return self._run(params)


def main() -> None:
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    srv.daemon_threads = True
    print(f"[websearch] listening on 0.0.0.0:{PORT}  engine={os.environ.get('SEARCH_ENGINE','auto')} "
          f"token={'on' if TOKEN else 'off'}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[websearch] bye", flush=True)


if __name__ == "__main__":
    main()
