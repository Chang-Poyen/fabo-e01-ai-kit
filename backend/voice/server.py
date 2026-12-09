#!/usr/bin/env python3
# 統一 ASR + TTS 服務（OpenAI 兼容）
#   POST /v1/audio/transcriptions   multipart file=@a.wav -> {"text": "..."}
#   POST /v1/audio/speech           {"model":"tts","input":"...","voice":"auto"} -> audio/mpeg
#   GET  /v1/audio/voices           可用音色清單
#   GET  /health
#
# TTS 默认走本地 Kokoro-82M（CPU，约 0.25 倍实时）：一条回复只用一把嗓子——
#   按主体语言选 中文 zf_xiaoxiao / 英文 af_heart / 日文 jf_alpha，
#   句中夹的外语词用 espeak IPA 塞进同一音色（不会切成两个人声）。
# 兜底顺序：Kokoro -> edge-tts（在線，網絡好時更自然，有超時）-> Piper（純離線，只有中文）。
# dania 克隆音色仍保留，但默认不启用（DANIA_ENABLED=1 才走 GPT-SoVITS）。
import asyncio
import io
import json
import re
import subprocess
import os
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import wave

import numpy as np

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PIPER_MODEL = os.environ.get("PIPER_MODEL", os.path.join(APP_DIR, "models", "zh_CN-huayan-medium.onnx"))
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "small")
WHISPER_DEVICE = os.environ.get("WHISPER_DEVICE", "cuda")
WHISPER_COMPUTE = os.environ.get("WHISPER_COMPUTE", "float16")
CPU_THREADS = int(os.environ.get("CPU_THREADS", "8"))
# 默认不再给 initial_prompt / hotwords：这两个会把「孙笑川 / 小胖 / Fabo」写进解码上下文，
# 遇到半截语音、机器人自己的回音、含糊的 0.8s 片段时 Whisper 会把提示词原样吐出来
# （实测截一段 TTS 尾巴会返回 "小胖 Fabo 孙笑川，小胖小胖"）。
# 要恢复热词纠偏，在 services.env 里显式设 ASR_PROMPT / ASR_HOTWORDS 即可。
ASR_HOTWORDS = os.environ.get("ASR_HOTWORDS", "")
ASR_PROMPT = os.environ.get("ASR_PROMPT", "")
# 实际说外语时自动切语言（哪怕客户端写死 language=zh）
ASR_DETECT = os.environ.get("ASR_DETECT", "1").strip().lower() not in ("", "0", "false", "no", "off")
ASR_SWITCH_PROB = float(os.environ.get("ASR_SWITCH_PROB", "0.85"))       # 短句：要很确定才切
ASR_SWITCH_PROB_LONG = float(os.environ.get("ASR_SWITCH_PROB_LONG", "0.6"))  # 长句：低一点
ASR_SWITCH_MIN_SEC = float(os.environ.get("ASR_SWITCH_MIN_SEC", "1.5"))
# 解码束宽：1 = 贪心（最快），5 = 准一些；GPU 上多花的时间可以忽略
ASR_BEAM = max(1, int(os.environ.get("ASR_BEAM", "1")))

# ---------------- TTS 配置 ----------------
# kokoro = 本地多語言（默認，穩）；edge = 微軟在線（更自然但依賴網絡）；piper = 純離線，只有中文
TTS_ENGINE = os.environ.get("TTS_ENGINE", "kokoro").strip().lower()
EDGE_VOICE_ZH = os.environ.get("VOICE_ZH", "zh-CN-XiaoxiaoNeural")
EDGE_VOICE_EN = os.environ.get("VOICE_EN", "en-US-AvaNeural")
EDGE_VOICE_JA = os.environ.get("VOICE_JA", "ja-JP-NanamiNeural")
EDGE_RETRIES = max(1, int(os.environ.get("EDGE_RETRIES", "2")))
EDGE_TIMEOUT = float(os.environ.get("EDGE_TIMEOUT", "12"))
MAX_SPEECH_CHARS = int(os.environ.get("MAX_SPEECH_CHARS", "4000"))

KOKORO_ENABLED = os.environ.get("KOKORO_ENABLED", "1").strip().lower() not in ("", "0", "false", "no", "off")
KOKORO_MODEL = os.environ.get("KOKORO_MODEL", "hexgrad/Kokoro-82M")
KOKORO_VOICE_ZH = os.environ.get("KOKORO_VOICE_ZH", "zf_xiaoxiao")
KOKORO_VOICE_EN = os.environ.get("KOKORO_VOICE_EN", "af_heart")
KOKORO_VOICE_JA = os.environ.get("KOKORO_VOICE_JA", "jf_alpha")
KOKORO_SR = 24000
# Kokoro 音色命名：af_heart / zf_xiaoxiao / jf_alpha ...（前綴=語言+性別）
_KOKORO_VOICE_RE = re.compile(r"^(zf|zm|af|am|bf|bm|jf|jm|ef|em|ff|hf|hm|if|im|pf|pm)_[a-z0-9_]+$")

# 舊 App 把 voice 寫死成 "dania"；默認把它當"正常音色"，避免機器人繼續用克隆音。
# 真想用克隆音：voice 填 "dania.clone"，或把 DANIA_ENABLED 設成 1。
DANIA_ENABLED = os.environ.get("DANIA_ENABLED", "0").strip().lower() not in ("", "0", "false", "no", "off")
# ---------------- GPT-SoVITS（克隆/角色音色，同一实例切权重） ----------------
GPT_SOVITS_URL = os.environ.get("GPT_SOVITS_URL", "http://127.0.0.1:9880")
DANIA_URL = os.environ.get("DANIA_URL", GPT_SOVITS_URL + "/tts")     # 旧名，保留
DANIA_REF = os.environ.get("DANIA_REF", "/home/poyen/voice/models/dania/output.wav_0009342720_0009558400.wav")
DANIA_PROMPT = os.environ.get("DANIA_PROMPT", "怎么啊？如果有你在也不放心，那就干脆给我也装个限制器或者炸弹喽。")
DANIA_GPT = os.environ.get("DANIA_GPT", "/home/poyen/voice/models/dania/dania-e15.ckpt")
DANIA_SOVITS = os.environ.get("DANIA_SOVITS", "/home/poyen/voice/models/dania/dania_e16_s2192.pth")

NAILONG_GPT = os.environ.get("NAILONG_GPT", "/home/poyen/voice/models/nailong/NaiLong-e16.ckpt")
NAILONG_SOVITS = os.environ.get("NAILONG_SOVITS", "/home/poyen/voice/models/nailong/NaiLong_e14_s504.pth")
NAILONG_REF = os.environ.get("NAILONG_REF", "/home/poyen/voice/models/nailong/reference.wav")
NAILONG_PROMPT = os.environ.get("NAILONG_PROMPT", "啊，我才不要这样，好害羞啊。")

# 一个 GPT-SoVITS 实例只能同时加载一套权重：按 voice 切，切一次约 2-4s，切完缓存当前模型
GSV_VOICES = {
    "dania": {"name": "dania", "gpt": DANIA_GPT, "sovits": DANIA_SOVITS,
              "ref": DANIA_REF, "prompt": DANIA_PROMPT, "prompt_lang": "zh", "lang": "zh"},
    "nailong": {"name": "nailong", "gpt": NAILONG_GPT, "sovits": NAILONG_SOVITS,
                "ref": NAILONG_REF, "prompt": NAILONG_PROMPT, "prompt_lang": "zh", "lang": "auto"},
}
GSV_DEFAULT_MODEL = os.environ.get("GSV_DEFAULT_MODEL", "dania")

# 同音/近音人名/术语的兜底纠正（热词之外的第二道保险）
_NAME_FIX = [
    ("孙孝川", "孙笑川"), ("孙小川", "孙笑川"), ("孙晓川", "孙笑川"),
    ("孙校川", "孙笑川"), ("孙啸川", "孙笑川"), ("孙潇川", "孙笑川"),
]


def fix_names(text: str) -> str:
    text = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", text)
    text = text.strip().strip("，,。. ")
    for a, b in _NAME_FIX:
        text = text.replace(a, b)
    return text


# Whisper 对「半截语音 / 回音 / 认不出的短片段」会稳定地吐口播套话
# （原来是吐 initial_prompt 里的「小胖 Fabo 孙笑川」，去掉热词后就变成这些；
#  small 吐「谢谢大家收看 / 字幕by…」，turbo 还会吐「MING PAO…」）。
# 只对 1.5s 以内的短片段生效：这个长度里正常只会是 1~4 个字的短命令（停/左转/往前走）。
_HALLUCI_SUB = ("字幕", "收看", "观看", "点赞", "订阅", "打赏", "amara.org", "明镜与点点")
_HALLUCI_EQ = ("谢谢大家", "感谢大家", "请大家点赞")


def junk_short(text: str, seconds: float) -> bool:
    """短片段里只可能是幻觉：空串 / 超过 4 个字 / 口播套话 -> True（调用方丢弃）。"""
    if not text or seconds > 1.5:
        return False
    t = text.strip().strip("，,。.!！?？ \t").lower()
    if not t:
        return True
    if seconds <= 1.0 and len(t) > 4:      # 1 秒内说 5 个字以上：必是幻觉
        return True
    if any(h in t for h in _HALLUCI_SUB):
        return True
    return any(t == h for h in _HALLUCI_EQ)


app = FastAPI(title="dsh voice server")
_CACHE = {}
_FFMPEG = None
_PIPER_LOCK = threading.Lock()
_KOKORO = {}
_KOKORO_MODEL_OBJ = None
_KOKORO_LOCK = threading.Lock()
_KOKORO_SYNTH_LOCK = threading.Lock()


def ffmpeg_exe():
    global _FFMPEG
    if _FFMPEG is None:
        import imageio_ffmpeg
        _FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
    return _FFMPEG


def ffmpeg(args, data: bytes, timeout: int = 60):
    """把 data 餵給 ffmpeg 的 stdin，返回 stdout（失敗返回 None）。"""
    try:
        p = subprocess.run([ffmpeg_exe(), "-hide_banner", "-loglevel", "error"] + args,
                           input=data, capture_output=True, timeout=timeout)
        if p.returncode == 0 and p.stdout:
            return p.stdout
        if p.stderr:
            print("[ffmpeg]", p.stderr.decode("utf-8", "ignore")[:300], flush=True)
    except Exception as e:
        print("[ffmpeg] failed", repr(e), flush=True)
    return None


def encode_mp3(wav_bytes: bytes, rate: int = 24000, bitrate: str = "48k"):
    return ffmpeg(["-f", "wav", "-i", "pipe:0", "-ac", "1", "-ar", str(rate),
                   "-codec:a", "libmp3lame", "-b:a", bitrate, "-f", "mp3", "pipe:1"], wav_bytes, 30)


def to_mp3(wav_bytes: bytes):
    return encode_mp3(wav_bytes, 16000, "32k")


def mp3_to_wav(mp3_bytes: bytes):
    return ffmpeg(["-f", "mp3", "-i", "pipe:0", "-ac", "1", "-ar", "16000", "-f", "wav", "pipe:1"], mp3_bytes, 30)


def concat_mp3(parts):
    """把多段 edge mp3 拼成一條；失敗返回 None。"""
    if len(parts) == 1:
        return parts[0]
    if not parts:
        return None
    try:
        with tempfile.TemporaryDirectory() as d:
            files = []
            for i, b in enumerate(parts):
                p = os.path.join(d, "%d.mp3" % i)
                with open(p, "wb") as f:
                    f.write(b)
                files.append(p)
            args = ["-y"]
            for p in files:
                args += ["-i", p]
            flt = "".join("[%d:a]" % i for i in range(len(files)))
            flt += "concat=n=%d:v=0:a=1[out]" % len(files)
            args += ["-filter_complex", flt, "-map", "[out]",
                     "-codec:a", "libmp3lame", "-b:a", "48k", "-ar", "24000", "-ac", "1",
                     "-f", "mp3", "pipe:1"]
            p = subprocess.run([ffmpeg_exe(), "-hide_banner", "-loglevel", "error"] + args,
                               capture_output=True, timeout=90)
            if p.returncode == 0 and p.stdout:
                return p.stdout
            print("[tts] concat failed", p.stderr.decode("utf-8", "ignore")[:300], flush=True)
    except Exception as e:
        print("[tts] concat failed", repr(e), flush=True)
    return None


# ---------------- 語言判定 / 文本清洗 ----------------
_HAN_RE = re.compile(r"[\u4e00-\u9fff]")
_KANA_RE = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]")   # 平假名 + 片假名 + 半角片假名
_LATIN_RE = re.compile(r"[A-Za-z]")
_SENT_SPLIT_RE = re.compile(r"(?<=[。！？!?；;…\n])|(?<=[.!?])(?=\s)")


def detect_lang(text: str):
    if _KANA_RE.search(text or ""):
        return "ja"
    if _HAN_RE.search(text or ""):
        return "zh"
    if _LATIN_RE.search(text or ""):
        return "en"
    return None


def has_cjk(text: str) -> bool:
    return bool(_HAN_RE.search(text or "") or _KANA_RE.search(text or ""))


_LATIN_GROUP_RE = re.compile(r"[A-Za-z][A-Za-z0-9'’\-]*(?:\s+[A-Za-z][A-Za-z0-9'’\-]*)*")
_CJK_RUN_RE = re.compile(r"[\u3040-\u30ff\u3001-\u303f\u4e00-\u9fff]+")


def _split_runs(chunk: str, lang: str):
    """一句話裡中英日混排時，把另一種文字切出來，避免外語詞被吞掉。"""
    if lang in ("zh", "ja"):
        out, last = [], 0
        for m in _LATIN_GROUP_RE.finditer(chunk):
            if m.start() > last:
                out.append((lang, chunk[last:m.start()]))
            out.append(("en", m.group(0)) if len(m.group(0)) >= 2 else (lang, m.group(0)))
            last = m.end()
        if last < len(chunk):
            out.append((lang, chunk[last:]))
        return out or [(lang, chunk)]
    if lang == "en":
        out, last = [], 0
        for m in _CJK_RUN_RE.finditer(chunk):
            if m.start() > last:
                out.append(("en", chunk[last:m.start()]))
            out.append(("ja" if _KANA_RE.search(m.group(0)) else "zh", m.group(0)))
            last = m.end()
        if last < len(chunk):
            out.append(("en", chunk[last:]))
        return out or [(lang, chunk)]
    return [(lang, chunk)]


def plan_segments(text: str, force_lang: str = ""):
    """按句子切分並歸類語言，連續同語言合併 -> [(lang, chunk), ...]"""
    segs = []
    for chunk in _SENT_SPLIT_RE.split(text or ""):
        if not chunk.strip():
            continue
        lang = force_lang or detect_lang(chunk)
        if not lang:
            lang = segs[-1][0] if segs else "zh"
        for run_lang, run in (_split_runs(chunk, lang) if not force_lang else [(lang, chunk)]):
            if not run.strip():
                continue
            if not re.search(r"[A-Za-z0-9\u3040-\u30ff\u4e00-\u9fff]", run) and segs:
                segs[-1][1] += run      # 純標點/空白併進前一段
                continue
            if segs and segs[-1][0] == run_lang:
                segs[-1][1] += run
            else:
                segs.append([run_lang, run])
    return [(l, c) for l, c in segs]


def edge_voice_for(lang: str) -> str:
    return {"zh": EDGE_VOICE_ZH, "en": EDGE_VOICE_EN, "ja": EDGE_VOICE_JA}.get(lang, EDGE_VOICE_ZH)


_CLEAN_RULES = [
    (re.compile(r"```.*?```", re.S), " "),          # 代碼塊
    (re.compile(r"`([^`]*)`"), r"\1"),              # 行內代碼
    (re.compile(r"https?://\S+|www\.\S+"), " "),    # 鏈接
    (re.compile(r"(\*\*|__)(.*?)\1"), r"\2"),       # 粗體
    (re.compile(r"^\s*[#>*\-+]\s+", re.M), " "),    # 列表 / 標題記號
    (re.compile(r"\[\d+\]"), " "),                  # 引用角標
]


def clean_text(text: str) -> str:
    out = text or ""
    for pat, rep in _CLEAN_RULES:
        out = pat.sub(rep, out)
    out = re.sub(r"[ \t\u00a0]+", " ", out)
    out = re.sub(r"\n{2,}", "\n", out)
    return out.strip()


# ---------------- ASR ----------------
asr = None
asr_info = ""
tts = None
tts_info = "kokoro:" + ",".join([KOKORO_VOICE_ZH, KOKORO_VOICE_EN, KOKORO_VOICE_JA])


def read_wav(data: bytes):
    """把 16-bit PCM WAV 解成 16k 單聲道 float32，繞過 PyAV 版本問題。"""
    with wave.open(io.BytesIO(data), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("only 16-bit PCM wav supported")
        ch = w.getnchannels()
        rate = w.getframerate()
        raw = w.readframes(w.getnframes())
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if rate != 16000:
        # 線性重採樣（夠用；App 端固定 16k）
        n = int(len(a) * 16000 / rate)
        a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)
    return a


def load_asr():
    global asr, asr_info
    from faster_whisper import WhisperModel
    attempts = []
    if WHISPER_DEVICE != "cpu":
        attempts.append((WHISPER_DEVICE, WHISPER_COMPUTE))
    attempts.append(("cpu", "int8"))
    for dev, ct in attempts:
        try:
            m = WhisperModel(WHISPER_MODEL, device=dev, compute_type=ct, cpu_threads=CPU_THREADS)
            # 觸發一次推理，確保 CUDA kernel 真的可用
            with open(os.path.join(APP_DIR, "silence.wav"), "rb") as f:
                m.transcribe(read_wav(f.read()), language="zh")
            asr = m
            asr_info = f"{WHISPER_MODEL}/{dev}/{ct}"
            print("[asr] loaded", asr_info, flush=True)
            return
        except Exception as e:
            print("[asr] load failed", dev, ct, repr(e), flush=True)
            asr_info = f"failed:{dev}:{e}"
    print("[asr] all attempts failed:", asr_info, flush=True)


def piper_voice():
    """Piper 離線音色，第一次用到才加載（edge 正常時根本不加載）。"""
    global tts, tts_info
    with _PIPER_LOCK:
        if tts is None:
            from piper import PiperVoice
            tts = PiperVoice.load(PIPER_MODEL)
            tts_info = "piper:" + os.path.basename(PIPER_MODEL)
            print("[tts] piper loaded", tts_info, flush=True)
    return tts


@app.on_event("startup")
def startup():
    if TTS_ENGINE == "piper":
        try:
            piper_voice()
        except Exception as e:
            print("[tts] piper load failed", repr(e), flush=True)
    load_asr()
    threading.Thread(target=warm_tts, daemon=True).start()


@app.get("/health")
def health():
    return {
        "ok": asr is not None,
        "asr": asr_info,
        "asr_detect": ASR_DETECT,
        "engine": TTS_ENGINE,
        "kokoro": {
            "enabled": KOKORO_ENABLED,
            "single_voice": True,
            "loaded": sorted(_KOKORO),
            "voices": {"zh": KOKORO_VOICE_ZH, "en": KOKORO_VOICE_EN, "ja": KOKORO_VOICE_JA},
        },
        "edge_voices": {"zh": EDGE_VOICE_ZH, "en": EDGE_VOICE_EN, "ja": EDGE_VOICE_JA},
        "piper": tts_info if tts is not None else "not-loaded",
        "dania": DANIA_ENABLED,
        "gptsovits": {"url": GPT_SOVITS_URL, "current": _GSV_CURRENT["name"],
                      "voices": sorted(GSV_VOICES)},
    }


@app.get("/v1/audio/voices")
def voices():
    data = [
        {"id": "auto", "language": "auto", "note": "按文本自动切中/英/日（默认）"},
        {"id": "kokoro:" + KOKORO_VOICE_ZH, "language": "zh-CN", "note": "本地中文"},
        {"id": "kokoro:" + KOKORO_VOICE_EN, "language": "en-US", "note": "本地英文"},
        {"id": "kokoro:" + KOKORO_VOICE_JA, "language": "ja-JP", "note": "本地日文"},
        {"id": "mix", "language": "auto", "note": "逐段换母语嗓子（会听到多个音色，旧行为）"},
        {"id": "edge", "language": "auto", "note": "微軟在線音色（需外網）"},
        {"id": "piper", "language": "zh-CN", "note": "離線兜底（huayan）"},
        {"id": "nailong", "language": "auto", "note": "奶龙 · GPT-SoVITS 微调（中英日粤）"},
    ]
    if DANIA_ENABLED:
        data.append({"id": "dania", "language": "zh", "note": "GPT-SoVITS 克隆音色"})
    return {"object": "list", "data": data}


_LANG_ALIAS = {
    "cn": "zh", "zh-cn": "zh", "cmn": "zh", "chinese": "zh",
    "jp": "ja", "ja-jp": "ja", "japanese": "ja",
    "en-us": "en", "en-gb": "en", "english": "en",
    "auto": "", "detect": "", "none": "",
}


@app.post("/v1/audio/transcriptions")
async def transcribe(
    file: UploadFile = File(...),
    model: str = Form("whisper-1"),
    language: str = Form("auto"),
    response_format: str = Form("json"),
):
    if asr is None:
        raise HTTPException(503, "ASR not ready")
    data = await file.read()
    if not data:
        raise HTTPException(400, "empty file")
    audio = read_wav(data)

    requested = (language or "").strip().lower()
    requested = _LANG_ALIAS.get(requested, requested)
    lang = requested or None            # None = 自动检测

    detected, prob = None, 0.0
    if ASR_DETECT and hasattr(asr, "detect_language"):
        try:
            detected, prob, _ = asr.detect_language(audio)
        except Exception as e:
            print("[asr] detect failed", repr(e), flush=True)

    # 客户端把 language 写死成 zh（旧 App），但实际在说外语 -> 自动切过去。
    # 短句（<1.5s）检测不稳（「嗯」会被认成日语），要 prob 很高才切。
    seconds = len(audio) / 16000.0
    final = lang or (detected or "zh")
    if lang == "zh" and detected and detected != "zh":
        confident = prob >= ASR_SWITCH_PROB or (
            prob >= ASR_SWITCH_PROB_LONG and seconds >= ASR_SWITCH_MIN_SEC)
        if confident:
            final = detected
            print("[asr] zh->%s (p=%.2f, %.1fs)" % (detected, prob, seconds), flush=True)

    is_zh = final == "zh"
    segments, info = asr.transcribe(audio, language=final, beam_size=ASR_BEAM,
                                    vad_filter=True, condition_on_previous_text=False,
                                    initial_prompt=(ASR_PROMPT or None) if is_zh else None,
                                    hotwords=(ASR_HOTWORDS or None) if is_zh else None)
    text = "".join(s.text for s in segments).strip()
    if is_zh:
        text = fix_names(text)
        if junk_short(text, seconds):
            print("[asr] drop junk %.1fs: %r" % (seconds, text), flush=True)
            text = ""
    return {"text": text, "language": final,
            "language_probability": round(float(prob), 3),
            "detected": detected, "requested": requested,
            "duration": getattr(info, "duration", 0.0)}


class SpeechRequest(BaseModel):
    model: str = "tts"
    input: str = ""
    voice: str = ""
    response_format: str = "mp3"
    speed: float = 1.0


def _cache_put(key, data, ctype):
    if len(_CACHE) > 300:
        _CACHE.clear()
    _CACHE[key] = (data, ctype)


def _audio_response(data: bytes, ctype: str, extra: dict = None):
    headers = {"Content-Length": str(len(data))}
    if extra:
        headers.update(extra)
    return Response(content=data, media_type=ctype, headers=headers)


@app.post("/v1/audio/speech")
def speech(req: SpeechRequest):
    raw = (req.input or "").strip()
    if not raw:
        raise HTTPException(400, "empty input")
    text = (clean_text(raw) or raw)[:MAX_SPEECH_CHARS]
    voice = (req.voice or "").strip()
    lv = voice.lower()
    speed = max(0.5, min(2.0, float(req.speed or 1.0)))
    fmt = (req.response_format or "mp3").lower()

    t0 = time.time()
    ck = ("speech", lv, round(speed, 2), fmt, text)
    if ck in _CACHE:
        data, ctype = _CACHE[ck]
        return _audio_response(data, ctype)

    # 1) GPT-SoVITS 角色音色：nailong / dania.clone
    if lv.startswith("nailong") or lv in ("nai long", "nl"):
        return nailong_speech(text)
    if lv.startswith("dania.") or lv.startswith("gptsovits") or (lv == "dania" and DANIA_ENABLED):
        return dania_speech(text)

    # 2) 純離線 Piper（顯式指定）
    if lv in ("piper", "huayan") or lv.startswith("zh_cn-huayan"):
        data, ctype = piper_speech(text)
        _cache_put(ck, data, ctype)
        return _audio_response(data, ctype)

    # 3) 默認 Kokoro（本地）；voice=edge / 具體 *-Neural 走 edge
    kokoro_voice_explicit = voice if _KOKORO_VOICE_RE.match(lv) else ""
    force_lang = lv if lv in ("zh", "cn", "en", "ja", "jp") else ""
    force_lang = {"cn": "zh", "jp": "ja"}.get(force_lang, force_lang)
    explicit_voice = voice if lv.endswith("neural") else ""

    mode = "mix" if lv in ("mix", "multi", "mixed") else "single"
    engine = TTS_ENGINE
    if explicit_voice or lv in ("edge", "azure"):
        engine = "edge"
    elif lv in ("kokoro", "local") or kokoro_voice_explicit:
        engine = "kokoro"

    data = None
    ctype = "audio/mpeg"
    used = []

    if engine == "kokoro" and KOKORO_ENABLED:
        try:
            data, ctype, used = kokoro_speech(text, speed, force_lang, kokoro_voice_explicit, mode)
        except Exception as e:
            print("[tts] kokoro failed:", repr(e), flush=True)

    if data is None and engine != "piper":
        try:
            data, used = edge_speech(text, explicit_voice=explicit_voice,
                                     force_lang=force_lang, speed=speed)
            ctype = "audio/mpeg"
        except Exception as e:
            print("[tts] edge failed:", repr(e), flush=True)

    if data is not None:
        print("[tts] %s voice=%s used=%s %dB %.2fs %r" % (
            engine, lv or "auto", "+".join(used), len(data), time.time() - t0, text[:20]), flush=True)
        if fmt == "wav" and ctype == "audio/mpeg":
            wav = mp3_to_wav(data)
            if wav:
                _cache_put(ck, wav, "audio/wav")
                return _audio_response(wav, "audio/wav")
        _cache_put(ck, data, ctype)
        return _audio_response(data, ctype, {"X-TTS-Voice": "+".join(used)})

    # 4) 全掛了：退回 Piper（中文可用；英文/日文發音差，但總比沒聲音好）
    print("[tts] falling back to piper", flush=True)
    data, ctype = piper_speech(text)
    _cache_put(ck, data, ctype)
    return _audio_response(data, ctype)


def edge_synth(text: str, voice: str, speed: float = 1.0) -> bytes:
    import edge_tts
    rate = "%+d%%" % int(round((speed - 1.0) * 100))

    async def go():
        buf = bytearray()
        async for chunk in edge_tts.Communicate(text, voice, rate=rate).stream():
            if chunk.get("type") == "audio":
                buf.extend(chunk["data"])
        return bytes(buf)

    async def guarded():
        return await asyncio.wait_for(go(), timeout=EDGE_TIMEOUT)

    last = None
    for attempt in range(EDGE_RETRIES):
        try:
            data = asyncio.run(guarded())
            if data:
                return data
            last = "empty audio"
        except Exception as e:
            last = e
        if attempt + 1 < EDGE_RETRIES:
            time.sleep(0.4)
    raise RuntimeError("edge tts failed: %r" % (last,))


def edge_speech(text: str, explicit_voice: str = "", force_lang: str = "",
                speed: float = 1.0):
    """返回 (mp3 bytes, 實際用到的音色列表)。"""
    if explicit_voice:
        return edge_synth(text, explicit_voice, speed), [explicit_voice]

    segs = plan_segments(text, force_lang)
    if not segs:
        segs = [("zh", text)]

    parts = []
    used = []
    for lang, chunk in segs:
        parts.append(edge_synth(chunk, edge_voice_for(lang), speed))
        if edge_voice_for(lang) not in used:
            used.append(edge_voice_for(lang))

    if len(parts) == 1:
        return parts[0], used

    merged = concat_mp3(parts)
    if merged:
        return merged, used

    # 拼接失敗就整段用主語言念
    dominant = max(segs, key=lambda s: len(s[1]))[0]
    return edge_synth(text, edge_voice_for(dominant), speed), [edge_voice_for(dominant)]


# ---------------- Kokoro（本地多語言，默認） ----------------
_LATIN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9'’\-]*")
_FOREIGN_RUN_RE = re.compile(
    r"[A-Za-z][A-Za-z0-9'’\-]*(?:\s+[A-Za-z][A-Za-z0-9'’\-]*)*|[\u3040-\u30ff]+")


def dominant_lang(text: str) -> str:
    """整段回复的主語言：按音節數/詞數粗估，保證一條回复只用一把嗓子。"""
    han = len(_HAN_RE.findall(text or ""))
    kana = len(_KANA_RE.findall(text or ""))
    latin = len(_LATIN_WORD_RE.findall(text or ""))
    scores = {"zh": han, "ja": kana * 2 + han * 0.3, "en": latin * 2}
    return max(scores, key=scores.get)


def _espeak_ipa(text, language):
    """用 espeak-ng 把外文詞轉成 IPA（中文/日文嗓子也能念英文）。"""
    from phonemizer.backend import EspeakBackend
    import misaki.espeak  # noqa: F401  設定 espeak 動態庫路徑
    backend = _MIXED_ESPEAK.get(language)
    if backend is None:
        backend = EspeakBackend(language=language, preserve_punctuation=True,
                                with_stress=True, tie="^")
        _MIXED_ESPEAK[language] = backend
    return backend.phonemize([text])[0]


_MIXED_ESPEAK = {}


class _MixedZhG2P:
    """中文音色裡混英文/日文詞：把外文詞先轉成 espeak IPA，再交給 Kokoro 念。
    這樣仍然是同一個音色，不會出現第二個人聲。"""

    def __call__(self, text):
        import cn2an
        import jieba
        from misaki.zh import ZHG2P

        def zh_ipa(part):
            if not part:
                return ""
            part = ZHG2P.map_punctuation(cn2an.transform(part, "an2cn"))
            out = []
            for seg in re.findall(r"[\u4e00-\u9fff]+|[^\u4e00-\u9fff]+", part):
                if re.match(r"[\u4e00-\u9fff]", seg):
                    out.append(" ".join(ZHG2P.word2ipa(w) for w in jieba.lcut(seg, cut_all=False)))
                else:
                    out.append(seg)
            return "".join(out)

        out, last = [], 0
        for m in _FOREIGN_RUN_RE.finditer(text or ""):
            if m.start() > last:
                out.append(zh_ipa(text[last:m.start()]))
            run = m.group(0)
            try:
                if run[:1].isascii():
                    out.append(" " + _espeak_ipa(run, "en-us") + " ")
                else:
                    out.append(" " + _espeak_ipa(run, "ja") + " ")
            except Exception:
                out.append(" " + run + " ")
            last = m.end()
        if last < len(text or ""):
            out.append(zh_ipa(text[last:]))
        ps = " ".join(x for x in out if x and x.strip())
        return ps, None


class _MixedJaG2P:
    """日文音色裡混英文詞：英文走 espeak IPA，日文走 JAG2P，保持一把嗓子。"""

    def __init__(self):
        self._base = None

    def __call__(self, text):
        from misaki import ja
        if self._base is None:
            self._base = ja.JAG2P()
        out, last = [], 0
        for m in _LATIN_GROUP_RE.finditer(text or ""):
            if m.start() > last:
                out.append(self._base(text[last:m.start()])[0])
            run = m.group(0)
            try:
                out.append(" " + _espeak_ipa(run, "en-us") + " ")
            except Exception:
                out.append(" " + run + " ")
            last = m.end()
        if last < len(text or ""):
            out.append(self._base(text[last:])[0])
        return " ".join(x for x in out if x and x.strip()), None


def kokoro_voice_lang(voice: str) -> str:
    return {"zf": "zh", "zm": "zh", "jf": "ja", "jm": "ja"}.get((voice or "")[:2], "en")


def kokoro_voice_for(lang: str) -> str:
    return {"zh": KOKORO_VOICE_ZH, "en": KOKORO_VOICE_EN, "ja": KOKORO_VOICE_JA}.get(
        lang, KOKORO_VOICE_ZH)


def kokoro_pipeline(lang: str):
    """按語言取 KPipeline；三種語言共用同一份 82M 權重。"""
    global _KOKORO_MODEL_OBJ
    from kokoro import KPipeline, KModel
    with _KOKORO_LOCK:
        pipe = _KOKORO.get(lang)
        if pipe is None:
            if lang == "en":
                # misaki 的英文 G2P 依賴 spacy 模型，缺了會去 GitHub 下載（很慢）；
                # 這裡提前擋掉，讓上層直接退回 edge。
                import spacy
                if not spacy.util.is_package("en_core_web_sm"):
                    raise RuntimeError("en_core_web_sm not installed")
            if _KOKORO_MODEL_OBJ is None:
                _KOKORO_MODEL_OBJ = KModel(repo_id=KOKORO_MODEL).eval()
                print("[tts] kokoro model loaded", KOKORO_MODEL, flush=True)
            code = {"zh": "z", "en": "a", "ja": "j"}[lang]
            pipe = KPipeline(lang_code=code, model=_KOKORO_MODEL_OBJ)
            if lang == "zh":
                # 中文音色自己念英文/日文詞，保持一把嗓子
                pipe.g2p = _MixedZhG2P()
            elif lang == "ja":
                pipe.g2p = _MixedJaG2P()
            _KOKORO[lang] = pipe
            print("[tts] kokoro ready lang=%s code=%s voice=%s" % (lang, code, kokoro_voice_for(lang)),
                  flush=True)
        return pipe


def pcm_to_wav(pcm, rate: int = KOKORO_SR) -> bytes:
    data = np.clip(np.asarray(pcm, dtype=np.float32), -1.0, 1.0)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((data * 32767.0).astype(np.int16).tobytes())
    return buf.getvalue()


def _latinize(text: str) -> str:
    """英文為主但夾了中文/日文時，先轉拼音/羅馬字，保證英文嗓子也念得出來。"""
    if not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", text or ""):
        return text
    out, last = [], 0
    for m in re.finditer(r"[\u3040-\u30ff]+|[\u4e00-\u9fff]+", text):
        out.append(text[last:m.start()])
        run = m.group(0)
        try:
            if _KANA_RE.search(run):
                from misaki.cutlet import Cutlet
                out.append(" " + Cutlet()(run)[0] + " ")
            else:
                from pypinyin import lazy_pinyin
                out.append(" " + " ".join(lazy_pinyin(run)) + " ")
        except Exception:
            out.append(" " + run + " ")
        last = m.end()
    out.append(text[last:])
    return "".join(out)


def kokoro_speech(text: str, speed: float = 1.0, force_lang: str = "",
                  explicit_voice: str = "", mode: str = "single"):
    """返回 (audio bytes, content_type, [voice...])。
    mode=single：整條用主語言的一把嗓子（外語詞用 IPA/拼音塞進同一音色）；
    mode=mix：逐段換語言音色（舊行為，追求每種語言都用母語嗓時用）。"""
    if mode == "mix" and not force_lang:
        segs = plan_segments(text)
    else:
        lang = force_lang or dominant_lang(text)
        segs = [(lang, _latinize(text) if lang == "en" else text)]
    segs = segs or [("zh", text)]
    parts = []
    used = []
    with _KOKORO_SYNTH_LOCK:          # torch 模型不並發，逐句串行合成
        for lang, chunk in segs:
            pipe = kokoro_pipeline(lang)
            voice = (explicit_voice if explicit_voice and kokoro_voice_lang(explicit_voice) == lang
                     else kokoro_voice_for(lang))
            if voice not in used:
                used.append(voice)
            got = False
            for _, _, audio in pipe(chunk, voice=voice, speed=speed):
                a = audio.detach().cpu().numpy() if hasattr(audio, "detach") else np.asarray(audio)
                if a is not None and len(a):
                    parts.append(a.astype(np.float32))
                    got = True
            if not got:
                raise RuntimeError("kokoro empty audio: %r" % chunk[:20])
    wav = pcm_to_wav(np.concatenate(parts), KOKORO_SR)
    mp3 = encode_mp3(wav, KOKORO_SR, "48k")
    if mp3:
        return mp3, "audio/mpeg", used
    return wav, "audio/wav", used


def warm_tts():
    """啟動後台預熱：中文最常用，先把模型和 jieba 拉起來。"""
    try:
        if KOKORO_ENABLED and TTS_ENGINE == "kokoro":
            for sample in ("你好。", "Hello.", "こんにちは。"):
                kokoro_speech(sample)
            print("[tts] kokoro warmup done zh/en/ja", flush=True)
    except Exception as e:
        print("[tts] kokoro warmup failed", repr(e), flush=True)


# ---------------- Piper（離線兜底） ----------------
def to_16k_wav(data: bytes) -> bytes:
    import audioop
    with wave.open(io.BytesIO(data), "rb") as w:
        ch, sw, sr = w.getnchannels(), w.getsampwidth(), w.getframerate()
        frames = w.readframes(w.getnframes())
    if ch > 1:
        frames = audioop.tomono(frames, sw, 0.5, 0.5)
        ch = 1
    if sr != 16000:
        frames, _ = audioop.ratecv(frames, sw, ch, sr, 16000, None)
        sr = 16000
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(sw)
        w.setframerate(16000)
        w.writeframes(frames)
    return out.getvalue()


def piper_speech(text: str):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        try:
            piper_voice().synthesize_wav(text, w)
        except TypeError:
            piper_voice().synthesize_wav(text, w, None)
    audio = to_16k_wav(buf.getvalue())
    mp3 = to_mp3(audio)
    if mp3:
        return mp3, "audio/mpeg"
    return audio, "audio/wav"


# ---------------- dania（GPT-SoVITS 克隆音色，可選） ----------------
_GSV_LOCK = threading.Lock()
_GSV_CURRENT = {"name": GSV_DEFAULT_MODEL}


def _gsv_http(path, params=None, payload=None, timeout=180):
    url = GPT_SOVITS_URL.rstrip("/") + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _gsv_switch(cfg):
    """把 9880 实例的 GPT/SoVITS 权重换成目标音色（同一时间只能挂一套）。"""
    if _GSV_CURRENT["name"] == cfg["name"]:
        return
    for ep, path in (("/set_gpt_weights", cfg["gpt"]), ("/set_sovits_weights", cfg["sovits"])):
        t0 = time.time()
        body = _gsv_http(ep, {"weights_path": path})
        if b'"success"' not in body:
            raise RuntimeError("%s 失败: %s" % (ep, body[:200]))
        print("[tts] %s <- %s (%.1fs)" % (ep, os.path.basename(path), time.time() - t0), flush=True)
    _GSV_CURRENT["name"] = cfg["name"]


def gptsovits_speech(text: str, name: str):
    cfg = GSV_VOICES[name]
    ck = ("gsv", name, text)
    if ck in _CACHE:
        data, ctype = _CACHE[ck]
        return _audio_response(data, ctype)
    payload = {
        "text": text, "text_lang": cfg["lang"],
        "ref_audio_path": cfg["ref"], "prompt_text": cfg["prompt"],
        "prompt_lang": cfg["prompt_lang"],
        "text_split_method": "cut5", "media_type": "wav",
    }
    with _GSV_LOCK:
        _gsv_switch(cfg)
        try:
            audio = _gsv_http("/tts", payload=payload)
        except Exception as e:
            raise HTTPException(502, f"{name} tts failed: {e}")
    if not audio.startswith(b"RIFF"):
        raise HTTPException(502, f"{name} tts bad audio: " + str(audio[:200]))
    audio = to_16k_wav(audio)
    mp3 = to_mp3(audio)
    if mp3:
        _cache_put(ck, mp3, "audio/mpeg")
        return _audio_response(mp3, "audio/mpeg")
    _cache_put(ck, audio, "audio/wav")
    return _audio_response(audio, "audio/wav")


def dania_speech(text: str):
    return gptsovits_speech(text, "dania")


def nailong_speech(text: str):
    return gptsovits_speech(text, "nailong")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
