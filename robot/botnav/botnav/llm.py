"""DeepSeek 規劃客戶端：把「自然語言目標」變成 JSON 動作計畫。"""
from __future__ import annotations

import json
import os
import pathlib
import re
import urllib.error
import urllib.request

DEFAULT_BASE = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEFAULT_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

SYSTEM_PROMPT = """你是 Fabo E01（EF Robot 小胖）驅動機器人的動作規劃器。
你只能輸出 JSON，不要輸出解釋、markdown 或程式碼圍欄。

機器人能力（都是開環執行，沒有即時定位回饋）：
- forward / back：前進/後退，speed 0..170，duration_ms 150..2500
- left / right：橫移指令（差速輪實作，效果接近原地轉，非嚴格平移）
- turn_left / turn_right：原地定角度轉，angle_deg 1..90，speed 0..120
- arc：差速弧線，left_speed / right_speed 0..170，duration_ms 150..2500
- head：頭部角度 0..240（120 為中），speed 0..100
- wings：翅膀角度 0..110
- led：燈帶亮度 0..255
- stop：停輪；estop：緊急停止

規劃原則：
1. 開環且無里程回饋，單步要短（建議 600~1500ms），用「小步多次」代替大步。
2. 速度保守：室內 forward 建議 90~140；不確定時更慢。
3. 需要轉向優先用 turn_left/turn_right（度數），不要用 left/right 硬湊。
4. 動作序列要能在平坦單層室內完成；遇到樓梯、玻璃門、人群要 stop 並在 say 裡說明。
5. 最後一步一定是 stop（或 estop）。
6. say 用繁體中文，20~60 字，說明你打算怎麼走。

輸出格式（唯一允許的結構）：
{"say": "先向前一小段，再左轉約 45 度", "steps": [
  {"action": "forward", "speed": 120, "duration_ms": 1000},
  {"action": "turn_left", "speed": 100, "angle_deg": 45},
  {"action": "stop"}
]}
"""

REPAIR_PROMPT = """你上一次的回覆不是合法 JSON 或不符合結構。
請只輸出一個 JSON 物件，格式：
{"say": "...", "steps": [{"action": "...", ...}, ...]}
不要輸出任何其他文字。"""


class LLMError(RuntimeError):
    pass


def extract_json(text: str) -> dict:
    """從回覆中抽出第一個完整 JSON 物件（容忍前後雜訊 / ```json 圍欄）。"""
    if not text:
        raise LLMError("空回覆")
    t = re.sub(r"^\s*```(?:json)?|```\s*$", "", text.strip(), flags=re.M)
    try:
        obj = json.loads(t)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    start = t.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(t)):
            ch = t[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(t[start:i + 1])
                        if isinstance(obj, dict):
                            return obj
                    except json.JSONDecodeError:
                        break
        start = t.find("{", start + 1)
    raise LLMError(f"回覆中找不到合法 JSON: {text[:200]!r}")


def find_key(*names: str) -> str | None:
    for n in names:
        v = os.environ.get(n)
        if v:
            return v.strip()
    for p in (pathlib.Path.cwd() / ".apikey",
              pathlib.Path(__file__).resolve().parents[2] / ".apikey"):
        if p.exists():
            txt = p.read_text().strip()
            if txt:
                return txt.split()[0]
    return None


class DeepSeek:
    def __init__(self, api_key: str | None = None, base_url: str = DEFAULT_BASE,
                 model: str = DEFAULT_MODEL, timeout: float = 60.0):
        self.key = api_key or find_key("DEEPSEEK_API_KEY", "DEEPSEEK_KEY")
        if not self.key:
            raise LLMError("找不到 API key（環境變數 DEEPSEEK_API_KEY 或工作區 .apikey）")
        self.base = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def _post(self, messages: list[dict], json_mode: bool = True) -> str:
        body = {"model": self.model, "messages": messages,
                "temperature": 0.2, "max_tokens": 900}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        req = urllib.request.Request(
            f"{self.base}/chat/completions",
            data=json.dumps(body, ensure_ascii=False).encode(),
            headers={"Authorization": f"Bearer {self.key}",
                     "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            raise LLMError(f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise LLMError(f"連線失敗: {e}") from e
        return data["choices"][0]["message"]["content"]

    def plan(self, goal: str, context: str = "", history: list[dict] | None = None) -> dict:
        msgs = [{"role": "system", "content": SYSTEM_PROMPT}]
        if context:
            msgs.append({"role": "system", "content": "當前機器人狀態：" + context})
        msgs += (history or [])
        msgs.append({"role": "user", "content": goal})
        text = self._post(msgs)
        try:
            return extract_json(text)
        except LLMError:
            msgs.append({"role": "assistant", "content": text})
            msgs.append({"role": "user", "content": REPAIR_PROMPT})
            return extract_json(self._post(msgs))
