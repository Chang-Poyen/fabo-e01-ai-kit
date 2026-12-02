#!/usr/bin/env python3
"""形象包资源服务（跑在 WSL 上，机器人经 Mac 隧道访问）。

    GET /health
    GET /avatars/index.json            → 全部形象包清单（带 url / sha256 / size）
    GET /avatars/<id>/<ver>.zip        → 形象包本体
    GET /avatars/<id>/<ver>.json       → 包内 pack.json（调试用）

零依赖（只用标准库），和 agent_server.py 一个风格。
目录结构：
    <root>/<id>/<ver>/            解开的包（pack.json + faces/*.png）
    <root>/<id>/<ver>.zip         现成的包（不存在时按目录自动打）
发布：./publish.sh 打 zip → 写 .sha256 → 重启服务。
"""
import hashlib
import json
import os
import sys
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.json")


def load_conf():
    with open(CONF, "r", encoding="utf-8") as f:
        return json.load(f)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def ver_key(v):
    """给版本号排大小：1.10.0 > 1.9.0。"""
    return tuple(int(x) if x.isdigit() else 0 for x in v.replace("-", ".").split("."))


def scan(root, public_base):
    """扫描 <root>/<id>/<ver>.zip，生成清单（同一个 id 只发最高版本）。"""
    packs = []
    for pid in sorted(os.listdir(root)):
        pdir = os.path.join(root, pid)
        if not os.path.isdir(pdir):
            continue
        for fn in sorted(os.listdir(pdir)):
            if not fn.endswith(".zip"):
                continue
            ver = fn[:-4]
            zpath = os.path.join(pdir, fn)
            try:
                with zipfile.ZipFile(zpath) as z:
                    meta = json.loads(z.read("pack.json").decode("utf-8"))
            except Exception as e:  # 坏包不进清单
                sys.stderr.write("skip %s (%s)\n" % (zpath, e))
                continue
            packs.append({
                "id": pid,
                "ver": meta.get("ver", ver),
                "kind": meta.get("kind", "avatar"),
                "name": meta.get("name", pid),
                "license": meta.get("license", ""),
                "author": meta.get("author", ""),
                "faces": sorted((meta.get("faces") or {}).keys()),
                "url": "%s/avatars/%s/%s.zip" % (public_base, pid, ver),
                "sha256": sha256_of(zpath),
                "size": os.path.getsize(zpath),
            })
    # 同一个 id 可能留着几个旧版本，只发布最高的那个
    newest = {}
    for p in packs:
        cur = newest.get(p["id"])
        if cur is None or ver_key(p["ver"]) > ver_key(cur["ver"]):
            newest[p["id"]] = p
    ordered = [newest[k] for k in sorted(newest)]
    return {"version": 1, "packs": ordered}


class Handler(BaseHTTPRequestHandler):
    server_version = "dsh-avatar/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def do_GET(self):
        conf = load_conf()
        root, base = conf["root"], conf["public_base"].rstrip("/")
        path = self.path.split("?")[0]

        if path == "/health":
            idx = scan(root, base)
            return self._json({"ok": True, "packs": len(idx["packs"])})

        if path == "/avatars/index.json":
            return self._json(scan(root, base))

        if path.startswith("/avatars/"):
            rel = path[len("/avatars/"):]
            parts = rel.split("/")
            if len(parts) != 2 or "/" in parts[0] or ".." in rel:
                return self._json({"error": "bad path"}, 400)
            pid, fn = parts
            fpath = os.path.join(root, pid, fn)
            ctype = {"zip": "application/zip", "json": "application/json; charset=utf-8"}.get(
                fn.rsplit(".", 1)[-1])
            if ctype and os.path.isfile(fpath):
                with open(fpath, "rb") as f:
                    data = f.read()
                return self._send(200, data, ctype)
            return self._json({"error": "not found"}, 404)

        return self._json({"error": "not found"}, 404)


def main():
    conf = load_conf()
    port = conf.get("port", 8010)
    idx = scan(conf["root"], conf["public_base"].rstrip("/"))
    print("avatar server :%d  root=%s" % (port, conf["root"]))
    print("public base   :%s" % conf["public_base"])
    for p in idx["packs"]:
        print("  pack %s@%s  %.2f MB  sha256=%s…  faces=%d" %
              (p["id"], p["ver"], p["size"] / 1e6, p["sha256"][:12], len(p["faces"])))
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
