#!/usr/bin/env python3
# 統一 ASR + TTS 服務（OpenAI 兼容）
#   POST /v1/audio/transcriptions   multipart file=@a.wav -> {"text": "..."}
#   POST /v1/audio/speech           {"model":"piper","input":"...","voice":"zh_CN-huayan"} -> audio/wav
#   GET  /health
import asyncio
import io
import json
import re
import subprocess
import os
import tempfile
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
JA_VOICE = os.environ.get("JA_VOICE", "ja-JP-NanamiNeural")
ASR_HOTWORDS = os.environ.get("ASR_HOTWORDS", "孙笑川 小川 深度求索 小胖 Fabo")
ASR_PROMPT = os.environ.get("ASR_PROMPT", "孙笑川，小川，深度求索，小胖，Fabo")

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
DANIA_URL = os.environ.get("DANIA_URL", "http://127.0.0.1:9880/tts")
DANIA_REF = os.environ.get("DANIA_REF", "/home/poyen/voice/models/dania/output.wav_0009342720_0009558400.wav")
DANIA_PROMPT = os.environ.get("DANIA_PROMPT", "怎么啊？如果有你在也不放心，那就干脆给我也装个限制器或者炸弹喽。")

app = FastAPI(title="dsh voice server")
_CACHE = {}
_FFMPEG = None


def ffmpeg_exe():
    global _FFMPEG
    if _FFMPEG is None:
        import imageio_ffmpeg
        _FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
    return _FFMPEG


def to_mp3(wav_bytes: bytes):
    try:
        p = subprocess.run(
            [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-f", "wav", "-i", "pipe:0",
             "-ac", "1", "-ar", "16000", "-codec:a", "libmp3lame", "-b:a", "32k", "-f", "mp3", "pipe:1"],
            input=wav_bytes, capture_output=True, timeout=30)
        if p.returncode == 0 and p.stdout:
            return p.stdout
    except Exception as e:
        print("[mp3] failed", repr(e), flush=True)
    return None
asr = None
asr_info = ""
tts = None
tts_info = ""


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
    raise RuntimeError("ASR load failed: " + asr_info)


def load_tts():
    global tts, tts_info
    from piper import PiperVoice
    tts = PiperVoice.load(PIPER_MODEL)
    tts_info = os.path.basename(PIPER_MODEL)
    print("[tts] loaded", tts_info, flush=True)


@app.on_event("startup")
def startup():
    load_tts()
    load_asr()


@app.get("/health")
def health():
    return {"ok": asr is not None and tts is not None, "asr": asr_info, "tts": tts_info}


@app.post("/v1/audio/transcriptions")
async def transcribe(
    file: UploadFile = File(...),
    model: str = Form("whisper-1"),
    language: str = Form("zh"),
    response_format: str = Form("json"),
):
    if asr is None:
        raise HTTPException(503, "ASR not ready")
    data = await file.read()
    if not data:
        raise HTTPException(400, "empty file")
    audio = read_wav(data)
    segments, info = asr.transcribe(audio, language=language or None, beam_size=1,
                                    vad_filter=True, condition_on_previous_text=False,
                                    initial_prompt=ASR_PROMPT or None,
                                    hotwords=ASR_HOTWORDS or None)
    text = fix_names("".join(s.text for s in segments).strip())
    return {"text": text, "language": getattr(info, "language", language),
            "duration": getattr(info, "duration", 0.0)}


class SpeechRequest(BaseModel):
    model: str = "piper"
    input: str = ""
    voice: str = ""
    response_format: str = "wav"
    speed: float = 1.0


@app.post("/v1/audio/speech")
def speech(req: SpeechRequest):
    if tts is None:
        raise HTTPException(503, "TTS not ready")
    text = (req.input or "").strip()
    if not text:
        raise HTTPException(400, "empty input")
    ck = (req.voice or "", text)
    if ck in _CACHE:
        return Response(content=_CACHE[ck], media_type="audio/wav")
    if has_kana(text) or (req.voice or "").lower().startswith("ja"):
        ck = ("ja", text)
        if ck in _CACHE:
            return Response(content=_CACHE[ck], media_type="audio/mpeg")
        try:
            audio = ja_speech(text)
        except Exception as e:
            raise HTTPException(502, f"ja tts failed: {e}")
        if not audio:
            raise HTTPException(502, "ja tts empty")
        if len(_CACHE) > 200:
            _CACHE.clear()
        _CACHE[ck] = audio
        return Response(content=audio, media_type="audio/mpeg",
                        headers={"Content-Length": str(len(audio))})
    if (req.voice or "").lower().startswith("dania"):
        return dania_speech(text)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        try:
            tts.synthesize_wav(text, w)
        except TypeError:
            tts.synthesize_wav(text, w, None)
    audio = to_16k_wav(buf.getvalue())
    if len(_CACHE) > 200:
        _CACHE.clear()
    _CACHE[ck] = audio
    mp3 = to_mp3(audio)
    if mp3:
        _CACHE[ck] = mp3
        return Response(content=mp3, media_type="audio/mpeg",
                        headers={"Content-Length": str(len(mp3))})
    return Response(content=audio, media_type="audio/wav",
                    headers={"Content-Length": str(len(audio))})


def has_kana(text: str) -> bool:
    return bool(re.search(r"[\u3040-\u30ff]", text or ""))


def ja_speech(text: str) -> bytes:
    import edge_tts

    async def go():
        c = edge_tts.Communicate(text, JA_VOICE)
        buf = bytearray()
        async for chunk in c.stream():
            if chunk.get("type") == "audio":
                buf.extend(chunk["data"])
        return bytes(buf)

    return asyncio.run(go())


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
        w.setnchannels(1); w.setsampwidth(sw); w.setframerate(16000)
        w.writeframes(frames)
    return out.getvalue()


def dania_speech(text: str):
    body = json.dumps({
        "text": text, "text_lang": "zh",
        "ref_audio_path": DANIA_REF, "prompt_text": DANIA_PROMPT, "prompt_lang": "zh",
        "text_split_method": "cut5", "media_type": "wav",
    }).encode("utf-8")
    req = urllib.request.Request(DANIA_URL, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            audio = r.read()
    except Exception as e:
        raise HTTPException(502, f"dania tts failed: {e}")
    if not audio.startswith(b"RIFF"):
        raise HTTPException(502, "dania tts bad audio: " + str(audio[:200]))
    audio = to_16k_wav(audio)
    mp3 = to_mp3(audio)
    if mp3:
        if len(_CACHE) > 200:
            _CACHE.clear()
        _CACHE[("dania", text)] = mp3
        return Response(content=mp3, media_type="audio/mpeg",
                        headers={"Content-Length": str(len(mp3))})
    if len(_CACHE) > 200:
        _CACHE.clear()
    _CACHE[("dania", text)] = audio
    return Response(content=audio, media_type="audio/wav")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
