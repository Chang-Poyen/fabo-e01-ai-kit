#!/usr/bin/env python3
"""聯網搜索核心：多後端搜索 + 正文抓取，只用 Python 標準庫。

給機器人 App（com.dsh.ai）的 /v1/search 用，也可以 `python3 search_core.py 問題` 直接測試。

後端（自動按順序回退）：
  1. tavily   需要 TAVILY_API_KEY
  2. brave    需要 BRAVE_API_KEY
  3. serper   需要 SERPER_API_KEY
  4. bocha    需要 BOCHA_API_KEY
  5. bing     免費，抓 cn.bing.com（無 key，默認可用）
  6. duckduckgo 免費，抓 html.duckduckgo.com（可能被反爬）
  7. baidu    免費，抓 www.baidu.com（可能被驗證頁攔）

用法：
  from search_core import web_search
  r = web_search("今天上海天氣", n=5, deep=True)
"""

from __future__ import annotations

import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from html import unescape

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36")

# 中文引擎常見 GBK，統一用「先 utf-8 失敗再 gbk」的策略解碼
DEFAULT_HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

DEFAULT_TIMEOUT = float(os.environ.get("SEARCH_HTTP_TIMEOUT", "8"))
DEEP_MAX_PAGES = int(os.environ.get("SEARCH_DEEP_PAGES", "3"))
DEEP_MAX_CHARS = int(os.environ.get("SEARCH_DEEP_CHARS", "1500"))
CACHE_TTL = float(os.environ.get("SEARCH_CACHE_TTL", "600"))
_CACHE: dict[str, tuple[float, dict]] = {}


# ---------------------------------------------------------------- HTTP utils

def _decode(raw: bytes, ctype: str) -> str:
    charset = ""
    m = re.search(r"charset=([\w-]+)", ctype or "", re.I)
    if m:
        charset = m.group(1).lower()
    if not charset:
        m = re.search(rb'<meta[^>]+charset=["\']?([\w-]+)', raw[:4096], re.I)
        if m:
            charset = m.group(1).decode("ascii", "ignore").lower()
    for enc in [charset, "utf-8", "gb18030"]:
        if not enc:
            continue
        try:
            return raw.decode(enc, "replace")
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", "replace")


def http_get(url: str, timeout: float = DEFAULT_TIMEOUT,
             headers: dict | None = None, max_bytes: int = 2_000_000) -> tuple[int, str, str]:
    """GET，跟隨重定向；返回 (狀態碼, 文本, 最終 URL)。失敗拋異常。"""
    h = dict(DEFAULT_HEADERS)
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(max_bytes)
        return r.status, _decode(raw, r.headers.get("Content-Type", "")), r.geturl()


def http_post_json(url: str, payload: dict, timeout: float = DEFAULT_TIMEOUT,
                   headers: dict | None = None) -> dict:
    h = dict(DEFAULT_HEADERS)
    h["Content-Type"] = "application/json"
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                 headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(_decode(r.read(4_000_000), r.headers.get("Content-Type", "")))


# ---------------------------------------------------------------- HTML utils

_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(r"<(script|style|noscript|svg|iframe|template)[^>]*>.*?</\1>", re.S | re.I)
_BLOCK_RE = re.compile(r"</?(p|div|br|li|tr|h[1-6]|section|article|table|ul|ol)[^>]*>", re.I)
_WS_RE = re.compile(r"[ \t\u00a0]+")
_LINES_RE = re.compile(r"\n{2,}")


def html_to_text(html: str) -> str:
    html = _SCRIPT_RE.sub(" ", html or "")
    html = _BLOCK_RE.sub("\n", html)
    html = _TAG_RE.sub("", html)
    text = unescape(html)
    text = text.replace("\r", "")
    text = _WS_RE.sub(" ", text)
    text = "\n".join(ln.strip() for ln in text.split("\n"))
    text = _LINES_RE.sub("\n", text)
    return text.strip()


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    for sep in ("。", "！", "？", ". ", "!", "?", "\n"):
        i = cut.rfind(sep)
        if i > limit * 0.5:
            return cut[: i + 1]
    return cut + "…"


def _norm_url(u: str) -> str:
    u = unescape(u or "").strip()
    if u.startswith("//"):
        u = "https:" + u
    return u


def _unwrap_bing(u: str) -> str:
    """bing 有時包一層 /ck/a?u=a1<base64url>"""
    if "bing.com/ck/a" not in u:
        return u
    m = re.search(r"[?&]u=a1([A-Za-z0-9_\-+/=]+)", u)
    if not m:
        return u
    blob = m.group(1)
    blob += "=" * (-len(blob) % 4)
    try:
        return base64.urlsafe_b64decode(blob.encode()).decode("utf-8", "ignore")
    except Exception:
        return u


# ---------------------------------------------------------------- backends

def _mk(title: str, url: str, snippet: str) -> dict:
    return {"title": html_to_text(title), "url": _norm_url(url),
            "snippet": html_to_text(snippet)[:400], "content": ""}


def backend_bing(query: str, n: int) -> list[dict]:
    url = "https://cn.bing.com/search?" + urllib.parse.urlencode(
        {"q": query, "count": str(max(n, 8)), "setlang": "zh-Hans", "ensearch": "0"})
    code, html, _ = http_get(url)
    if code != 200:
        raise RuntimeError(f"bing HTTP {code}")
    out = []
    for block in re.findall(r'<li class="b_algo".*?(?=<li class="b_algo"|</ol>)', html, re.S):
        m = re.search(r"<h2[^>]*>\s*<a[^>]+href=\"([^\"]+)\"[^>]*>(.*?)</a>", block, re.S)
        if not m:
            continue
        u = _unwrap_bing(m.group(1))
        if not u.startswith("http"):
            continue
        snip = ""
        ms = re.search(r'<p[^>]*class="[^"]*b_lineclamp[^"]*"[^>]*>(.*?)</p>', block, re.S)
        if not ms:
            ms = re.search(r"<p[^>]*>(.*?)</p>", block, re.S)
        if ms:
            snip = ms.group(1)
        out.append(_mk(m.group(2), u, snip))
        if len(out) >= n:
            break
    if not out:
        raise RuntimeError("bing 無結果（可能被風控）")
    return out


def backend_duckduckgo(query: str, n: int) -> list[dict]:
    url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query, "kl": "cn-zh"})
    code, html, _ = http_get(url)
    if code not in (200, 202) or "result__a" not in html:
        raise RuntimeError(f"duckduckgo HTTP {code} 或被攔截")
    out = []
    for m in re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', html, re.S):
        u = m.group(1)
        q = urllib.parse.urlparse(u).query
        real = urllib.parse.parse_qs(q).get("uddg", [u])[0]
        out.append(_mk(m.group(2), real, ""))
    snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', html, re.S)
    for i, s in enumerate(snippets):
        if i < len(out):
            out[i]["snippet"] = html_to_text(s)[:400]
    if not out:
        raise RuntimeError("duckduckgo 無結果")
    return out[:n]


def backend_baidu(query: str, n: int) -> list[dict]:
    url = "https://www.baidu.com/s?" + urllib.parse.urlencode({"wd": query, "rn": str(max(n, 10))})
    code, html, _ = http_get(url)
    if code != 200 or "百度安全验证" in html:
        raise RuntimeError(f"baidu HTTP {code} 或被驗證頁攔截")
    out = []
    for block in re.findall(r'<div[^>]+class="result[^"]*c-container.*?(?=<div[^>]+class="result|</body>)',
                            html, re.S):
        m = re.search(r'<h3[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not m:
            continue
        out.append(_mk(m.group(2), m.group(1), ""))
        if len(out) >= n:
            break
    if not out:
        raise RuntimeError("baidu 無結果")
    return out


def backend_tavily(query: str, n: int) -> list[dict]:
    key = os.environ.get("TAVILY_API_KEY")
    if not key:
        raise RuntimeError("未設定 TAVILY_API_KEY")
    data = http_post_json("https://api.tavily.com/search", {
        "api_key": key, "query": query, "max_results": n,
        "search_depth": "advanced", "include_answer": False,
        "include_raw_content": True,
    })
    out = []
    for r in data.get("results", [])[:n]:
        item = _mk(r.get("title", ""), r.get("url", ""), r.get("content", ""))
        item["content"] = _clip(html_to_text(r.get("raw_content") or ""), DEEP_MAX_CHARS)
        out.append(item)
    if not out:
        raise RuntimeError("tavily 無結果")
    return out


def backend_brave(query: str, n: int) -> list[dict]:
    key = os.environ.get("BRAVE_API_KEY")
    if not key:
        raise RuntimeError("未設定 BRAVE_API_KEY")
    url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode(
        {"q": query, "count": str(max(n, 5)), "search_lang": "zh-hans"})
    code, text, _ = http_get(url, headers={"X-Subscription-Token": key,
                                           "Accept": "application/json"})
    if code != 200:
        raise RuntimeError(f"brave HTTP {code}")
    data = json.loads(text)
    out = [_mk(r.get("title", ""), r.get("url", ""), r.get("description", ""))
           for r in data.get("web", {}).get("results", [])[:n]]
    if not out:
        raise RuntimeError("brave 無結果")
    return out


def backend_serper(query: str, n: int) -> list[dict]:
    key = os.environ.get("SERPER_API_KEY")
    if not key:
        raise RuntimeError("未設定 SERPER_API_KEY")
    data = http_post_json("https://google.serper.dev/search",
                          {"q": query, "num": n, "hl": "zh-cn", "gl": "cn"},
                          headers={"X-API-KEY": key})
    out = [_mk(r.get("title", ""), r.get("link", ""), r.get("snippet", ""))
           for r in data.get("organic", [])[:n]]
    if not out:
        raise RuntimeError("serper 無結果")
    return out


def backend_bocha(query: str, n: int) -> list[dict]:
    key = os.environ.get("BOCHA_API_KEY")
    if not key:
        raise RuntimeError("未設定 BOCHA_API_KEY")
    data = http_post_json("https://api.bochaai.com/v1/web-search", {
        "query": query, "count": n, "summary": True, "freshness": "noLimit"},
        headers={"Authorization": "Bearer " + key})
    items = (data.get("data") or {}).get("webPages", {}).get("value", [])[:n]
    out = [_mk(i.get("name", ""), i.get("url", ""), i.get("snippet", "")) for i in items]
    for o, i in zip(out, items):
        o["content"] = _clip(html_to_text(i.get("summary") or ""), DEEP_MAX_CHARS)
    if not out:
        raise RuntimeError("bocha 無結果")
    return out


BACKENDS = {
    "tavily": backend_tavily,
    "brave": backend_brave,
    "serper": backend_serper,
    "bocha": backend_bocha,
    "bing": backend_bing,
    "duckduckgo": backend_duckduckgo,
    "baidu": backend_baidu,
}

DEFAULT_ORDER = ["tavily", "brave", "serper", "bocha", "bing", "duckduckgo", "baidu"]


# ---------------------------------------------------------------- deep read

def deep_read(results: list[dict], max_pages: int = DEEP_MAX_PAGES,
              max_chars: int = DEEP_MAX_CHARS) -> list[dict]:
    """並行抓取前幾條結果的正文，塞進 content 欄位（失敗就留空）。"""
    targets = [r for r in results if r.get("url", "").startswith("http")][:max_pages]
    if not targets:
        return results

    def fetch(item: dict) -> str:
        try:
            code, body, _ = http_get(item["url"], timeout=DEFAULT_TIMEOUT, max_bytes=600_000)
            if code != 200:
                return ""
            ctype = "html" if "<" in body[:200] else "text"
            text = html_to_text(body) if ctype == "html" else body
            text = re.sub(r"\n?(Cookie|版權|Copyright|備案|登錄|註冊|廣告)[^\n]{0,60}", "", text)
            return _clip(text, max_chars) if len(text) > 120 else ""
        except Exception:
            return ""

    with ThreadPoolExecutor(max_workers=min(4, len(targets))) as ex:
        futs = {ex.submit(fetch, t): t for t in targets}
        for f in as_completed(futs):
            try:
                txt = f.result()
            except Exception:
                txt = ""
            if txt:
                futs[f]["content"] = txt
    return results


# ---------------------------------------------------------------- 對外入口

def _engine_order(engine: str) -> list[str]:
    engine = (engine or os.environ.get("SEARCH_ENGINE") or "auto").strip().lower()
    if engine in ("", "auto"):
        return DEFAULT_ORDER
    if engine in BACKENDS:
        return [engine] + [e for e in DEFAULT_ORDER if e != engine]
    return DEFAULT_ORDER


def web_search(query: str, n: int = 5, deep: bool = True, engine: str = "auto",
               timeout: float | None = None) -> dict:
    """搜索並（可選）抓正文。返回 {query, engine, results:[{title,url,snippet,content}], errors}"""
    query = (query or "").strip()
    if not query:
        return {"query": "", "engine": "", "results": [], "errors": ["空查詢"], "cached": False}

    ck = f"{query}|{n}|{int(deep)}|{engine}"
    now = time.time()
    hit = _CACHE.get(ck)
    if hit and now - hit[0] < CACHE_TTL:
        out = dict(hit[1])
        out["cached"] = True
        return out

    errors: list[str] = []
    results: list[dict] = []
    used = ""
    deadline = (timeout or DEFAULT_TIMEOUT * 3) + time.time()

    for name in _engine_order(engine):
        if time.time() > deadline and results:
            break
        try:
            got = BACKENDS[name](query, n)
        except Exception as e:  # 換下一個後端
            errors.append(f"{name}: {type(e).__name__}: {e}")
            continue
        if got:
            results, used = got, name
            break

    if results and deep:
        if any(not r.get("content") for r in results):
            results = deep_read(results)

    out = {
        "query": query,
        "engine": used,
        "results": [
            {"title": r.get("title", ""), "url": r.get("url", ""),
             "snippet": r.get("snippet", ""), "content": r.get("content", "")}
            for r in results
        ],
        "errors": errors,
        "cached": False,
    }
    if len(_CACHE) > 128:
        _CACHE.clear()
    _CACHE[ck] = (now, out)
    return out


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "DeepSeek 最新模型 2025"
    t0 = time.time()
    r = web_search(q, n=int(os.environ.get("N", "5")))
    print(f"# 查詢: {r['query']}   引擎: {r['engine']}   耗時: {time.time()-t0:.1f}s")
    for e in r["errors"]:
        print("  ! ", e)
    for i, item in enumerate(r["results"], 1):
        print(f"\n[{i}] {item['title']}\n    {item['url']}")
        if item["snippet"]:
            print("    摘要:", item["snippet"][:200])
        if item["content"]:
            print("    正文:", item["content"][:300].replace("\n", " "))
