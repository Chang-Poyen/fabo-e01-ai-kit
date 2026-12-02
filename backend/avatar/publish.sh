#!/bin/sh
# 在 WSL 上跑：把 packs/<id>/<ver>/ 打成 packs/<id>/<ver>.zip，然后重启资源服务。
#   ./publish.sh            # 打包 + 重启
#   ./publish.sh --no-zip   # 只重启
set -e
cd "$(dirname "$0")"
ROOT=$(python3 -c 'import json;print(json.load(open("server.json"))["root"])')
PORT=$(python3 -c 'import json;print(json.load(open("server.json"))["port"])')

if [ "$1" != "--no-zip" ]; then
  for d in "$ROOT"/*/*/; do
    [ -f "$d/pack.json" ] || continue
    id=$(basename "$(dirname "$d")")
    ver=$(basename "$d")
    zip="$ROOT/$id/$ver.zip"
    echo "==> $id@$ver"
    rm -f "$zip"
    # WSL 上没有 zip 命令，用 python 打（目录内容放在包根上）
    python3 - "$d" "$zip" <<'PY'
import os, sys, zipfile
src, out = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for root, dirs, files in os.walk(src):
        dirs.sort()
        for f in sorted(files):
            p = os.path.join(root, f)
            z.write(p, os.path.relpath(p, src))
PY
    sha=$(sha256sum "$zip" | cut -d' ' -f1)
    printf '%s  %s.zip\n' "$sha" "$ver" > "$ROOT/$id/$ver.sha256"
    ls -la "$zip"
  done
fi

if [ -f asset.pid ] && kill -0 "$(cat asset.pid)" 2>/dev/null; then
  kill "$(cat asset.pid)"; sleep 1
fi
nohup python3 asset_server.py > asset.log 2>&1 &
echo $! > asset.pid
sleep 1
curl -s -m 5 "localhost:$PORT/health"; echo
