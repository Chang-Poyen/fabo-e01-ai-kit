# 聯網搜索服務（websearch）

給機器人 App **AI 對話系統**（`com.dsh.ai`）用的搜索後端：一個只用 Python 標準庫的小服務，
默認監聽 `8001`，App 透過內網 HTTP 調它。

```
機器人 (192.168.22.197)                      本機 / 內網伺服器 (192.168.22.88)
┌───────────────────────────┐   HTTP/JSON   ┌──────────────────────────┐
│ com.dsh.ai MainActivity   │ ────────────▶ │ search_server.py :8001   │
│  ├ 判斷要不要搜            │               │  ├ bing / ddg / baidu     │
│  ├ DeepSeek 改寫關鍵詞     │               │  ├ tavily/brave/bocha(*key)│
│  ├ /v1/search 取資料       │               │  └ 抓正文 → 純文字        │
│  └ 帶資料問 DeepSeek       │               │                          │
└───────────────────────────┘               └──────────────────────────┘
```

## 啟動

```sh
cd backend/search
./start_search.sh          # 背景啟動，日誌 websearch.log
./start_search.sh stop     # 停止
curl -s http://127.0.0.1:8001/health
```

前台跑（看日誌方便）：

```sh
python3 search_server.py
```

開機自啟（macOS LaunchAgent，可選）：

```sh
cat > ~/Library/LaunchAgents/com.dsh.websearch.plist <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.dsh.websearch</string>
  <key>ProgramArguments</key>
  <array><string>/usr/bin/python3</string><string>$PWD/search_server.py</string></array>
  <key>EnvironmentVariables</key><dict><key>PORT</key><string>8001</string></dict>
  <key>RunAtLoad</key><true/><key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$PWD/websearch.log</string>
  <key>StandardErrorPath</key><string>$PWD/websearch.log</string>
</dict></plist>
EOF
launchctl load ~/Library/LaunchAgents/com.dsh.websearch.plist
```

> 機器人與本機必須在同網段（或路由可達）。本機 IP 變了就要改 App 裡的搜索地址
> （長按頂部標題 → 設置）。

## 接口

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/v1/search?q=上海今天天气&n=5&deep=1&engine=auto` | 搜索並抓正文 |
| POST | `/v1/search` | JSON：`{"query":"...","n":5,"deep":true}` |
| GET | `/health` | 存活檢查 + 可用後端列表 |

返回：

```json
{
  "ok": true, "query": "上海今天天气", "engine": "bing", "cached": false, "elapsed_ms": 1863,
  "results": [
    {"title": "...", "url": "https://...", "snippet": "...", "content": "抓到的正文…"}
  ],
  "errors": ["tavily: RuntimeError: 未設定 TAVILY_API_KEY"]
}
```

`errors` 裡是回退過程中失敗的後端，不影響最終結果。

## 搜索後端

默認順序（前四個需要 key，沒有就自動跳過）：

| 後端 | key | 備註 |
|---|---|---|
| tavily | `TAVILY_API_KEY` | 質量最好，帶正文 |
| brave | `BRAVE_API_KEY` | 英文強 |
| serper | `SERPER_API_KEY` | 走 Google |
| bocha | `BOCHA_API_KEY` | 中文、國內可達 |
| **bing** | 免費 | 抓 `cn.bing.com`，默認可用 |
| duckduckgo | 免費 | 常被反爬，兜底 |
| baidu | 免費 | 常被驗證頁攔，兜底 |

指定單一後端：`SEARCH_ENGINE=bing python3 search_server.py`。
想更穩更快就配一個 key（`TAVILY_API_KEY` 最省事），其餘不用改。

## 正文抓取

`deep=1` 時並行抓前 3 條結果的網頁正文，去掉 script/style/標籤、壓縮空白、截到
1500 字（`SEARCH_DEEP_CHARS` 可調）。App 再把「標題 + 正文」拼成參考資料給模型。
抓不到正文就退回摘要，不會卡住。

## 環境變量

| 變量 | 默認 | 說明 |
|---|---|---|
| `PORT` | 8001 | 監聽端口 |
| `SEARCH_ENGINE` | auto | 指定後端 |
| `SEARCH_TOKEN` | 空 | 設置後要求 `?key=` 或 `X-API-Key` |
| `SEARCH_DEEP_PAGES` | 3 | 抓正文的條數 |
| `SEARCH_DEEP_CHARS` | 1500 | 每篇正文截斷字數 |
| `SEARCH_CACHE_TTL` | 600 | 相同查詢緩存秒數 |
| `SEARCH_HTTP_TIMEOUT` | 8 | 單次 HTTP 超時 |

## 命令行自測

```sh
python3 search_core.py "DeepSeek 最新模型"        # 打印結果、引擎、耗時
N=3 python3 search_core.py "上海今天天气"
```

## 想併進 voice-server（可選）

`../voice/server.py` 是 FastAPI，把搜索掛上去就少開一個端口：

```python
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "websearch"))
from search_core import web_search

@app.get("/v1/search")
def search(q: str, n: int = 5, deep: int = 1):
    return web_search(q, n=min(n, 10), deep=bool(deep))
```

App 的「搜索服務地址」改成 `http://<voice 主機>:8000/v1/search` 即可。

## 排錯

| 現象 | 原因 / 處理 |
|---|---|
| App 說「搜索失敗」但服務是好的 | 機器人到本機不通：`ping`／確認同一網段；macOS 防火牆放行 python |
| `engine` 一直是 duckduckgo/baidu | bing 被風控，換 `SEARCH_ENGINE` 或配 key |
| 結果和問題無關 | Bing 中文分詞的鍋；App 端已經用 DeepSeek 改寫關鍵詞，仍差就換 tavily/bocha |
| 首次查詢慢（3–5s） | 搜索 + 抓正文的正常耗時；有緩存後很快 |
