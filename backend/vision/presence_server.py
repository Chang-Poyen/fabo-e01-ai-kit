#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""presence_server.py — 「有人来了就打招呼」的最小视觉服务。

设计目标：
  * 只判断"画面里有没有人（脸）"，不认是谁 —— 没有库、没有阈值标定、没有隐私负担
  * 状态机在服务端：有迟滞（连续 N 帧才算来了）、冷却（同一次到访只打一次招呼）
  * 零框架：标准库 http.server + OpenCV DNN（YuNet）

接口：
  POST /vision/presence    body = JPEG 原始字节
       -> {"ok":true,"present":bool,"greet":bool,"faces":n,
           "px":最大脸宽,"box":[x,y,w,h],"text":"...","took_ms":n}
  GET  /health             -> 参数、统计
  GET  /vision/stats       -> 当前状态

环境变量：
  PORT(8005) FACE_CONF(0.80) FACE_MIN_PX(44) TRIGGER_FRAMES(2)
  RESET_S(4.0) COOLDOWN_S(10) MODEL(默认同目录 models/yunet.onnx)
"""
import json
import os
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np

BASE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.environ.get("MODEL") or os.path.join(BASE, "models", "yunet.onnx")
PORT = int(os.environ.get("PORT", "8005"))

FACE_CONF = float(os.environ.get("FACE_CONF", "0.85"))   # YuNet 置信度阈值
FACE_MIN_PX = int(os.environ.get("FACE_MIN_PX", "56"))   # 脸宽下限（720p 下约 3.0 m）
TRIGGER_FRAMES = int(os.environ.get("TRIGGER_FRAMES", "2"))  # 连续几帧才算"来了"
RESET_S = float(os.environ.get("RESET_S", "4.0"))        # 多久没脸算"走了"
COOLDOWN_S = float(os.environ.get("COOLDOWN_S", "10"))   # 两次招呼的最小间隔
MIN_LUMA = float(os.environ.get("MIN_LUMA", "18"))       # 太暗不判
# 非空时把「检测到脸」的帧存下来（最多 5 秒一张，招呼帧必存），排查误报用
DUMP_DIR = os.environ.get("DUMP_DIR", "").strip()

GREETINGS = [
    "你好呀，看到你啦！",
    "嗨，有人来了，很高兴见到你～",
    "你好，我在这儿，需要帮忙吗？",
    "哎呀，来客人啦，你好你好！",
]
GREET_MORNING = ["早上好呀，今天也要开心哦！", "早上好，见到你真高兴～"]
GREET_NOON = ["中午好呀，吃饭了没？", "中午好，需要我帮什么忙吗？"]
GREET_EVENING = ["晚上好呀，辛苦啦～", "晚上好，今天过得怎么样？"]


def greeting_text():
    h = time.localtime().tm_hour
    if 5 <= h < 11:
        pool = GREET_MORNING
    elif 11 <= h < 14:
        pool = GREET_NOON
    elif h >= 18 or h < 5:
        pool = GREET_EVENING
    else:
        pool = GREETINGS
    return random.choice(pool)


class Presence:
    """有迟滞的状态机：来了 -> 打招呼；一直在 -> 不重复；走了 -> 复位。"""

    def __init__(self):
        self.lock = threading.Lock()
        self.det_lock = threading.Lock()   # cv2 DNN 不是线程安全的
        self.det = cv2.FaceDetectorYN_create(MODEL, "", (320, 320),
                                             FACE_CONF, 0.3, 5000)
        self.hits = 0
        self.present = False
        self.last_seen = 0.0
        self.last_greet = 0.0
        self.frames = 0
        self.greets = 0
        self.last_box = None
        self.last_px = 0

    def detect(self, img):
        h, w = img.shape[:2]
        with self.det_lock:
            self.det.setInputSize((w, h))
            _, faces = self.det.detect(img)
        out = []
        if faces is not None:
            for f in faces:
                x, y, fw, fh = f[:4]
                score = float(f[-1])
                if fw >= FACE_MIN_PX and score >= FACE_CONF:
                    out.append((float(fw), [int(x), int(y), int(fw), int(fh)], score))
        out.sort(key=lambda t: -t[0])
        return out

    def update(self, faces):
        now = time.time()
        with self.lock:
            self.frames += 1
            if faces:
                self.hits = min(self.hits + 1, 12)
                self.last_seen = now
                self.last_px, self.last_box = faces[0][0], faces[0][1]
            elif now - self.last_seen > RESET_S:
                self.hits = 0
                self.last_px, self.last_box = 0, None

            was = self.present
            self.present = self.hits >= TRIGGER_FRAMES and (now - self.last_seen) <= RESET_S
            greet = False
            text = ""
            if self.present and not was and (now - self.last_greet) > COOLDOWN_S:
                greet = True
                self.last_greet = now
                self.greets += 1
                text = greeting_text()
            return {
                "present": self.present,
                "greet": greet,
                "faces": len(faces),
                "hits": self.hits,
                "px": int(self.last_px),
                "box": self.last_box,
                "text": text,
            }

    def stats(self):
        with self.lock:
            return {"present": self.present, "hits": self.hits, "frames": self.frames,
                    "greets": self.greets, "last_px": int(self.last_px),
                    "cooldown_s": COOLDOWN_S, "reset_s": RESET_S}


PRES = Presence()
_last_dump = 0.0


def _dump_frame(img, faces, r):
    """排查用：把检测到脸的帧（画上框）存到 DUMP_DIR，最多 5 秒一张，招呼帧必存。"""
    global _last_dump
    if not DUMP_DIR or not (faces or r.get("greet")):
        return
    now = time.time()
    if not r.get("greet") and now - _last_dump < 5.0:
        return
    _last_dump = now
    try:
        os.makedirs(DUMP_DIR, exist_ok=True)
        out = img.copy()
        for px, box, score in faces:
            x, y, w, h = box
            cv2.rectangle(out, (x, y), (x + w, y + h), (0, 255, 0), 2)
            cv2.putText(out, f"{int(px)}px {score:.2f}", (x, max(12, y - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
        fn = os.path.join(DUMP_DIR,
                          time.strftime("%Y%m%d-%H%M%S") + f"-px{int(r.get('px', 0))}.jpg")
        cv2.imwrite(fn, out, [cv2.IMWRITE_JPEG_QUALITY, 80])
        print("[presence] dump", fn, "faces=", len(faces), flush=True)
    except Exception as e:
        print("[presence] dump fail", repr(e), flush=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "xiaopang-presence/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/health":
            return self._send(200, {"ok": True, "service": "xiaopang-presence",
                                    "model": os.path.basename(MODEL),
                                    "conf": FACE_CONF, "min_px": FACE_MIN_PX,
                                    "trigger_frames": TRIGGER_FRAMES})
        if path == "/vision/stats":
            return self._send(200, PRES.stats())
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        path = self.path.split("?")[0]
        if path != "/vision/presence":
            return self._send(404, {"error": "not found"})
        n = int(self.headers.get("Content-Length") or 0)
        t_recv = time.time()
        raw = self.rfile.read(n) if n else b""
        recv_ms = int((time.time() - t_recv) * 1000)   # 机器人上传这张 JPEG 花了多久
        if recv_ms > 300:
            print("[presence] slow upload %dms %dB" % (recv_ms, n), flush=True)
        if len(raw) < 100:
            return self._send(400, {"error": "empty image"})

        t0 = time.time()
        img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return self._send(400, {"error": "bad jpeg"})
        if float(img.mean()) < MIN_LUMA:
            r = PRES.update([])
            r.update({"ok": True, "dark": True, "took_ms": int((time.time() - t0) * 1000)})
            return self._send(200, r)

        faces = PRES.detect(img)
        r = PRES.update(faces)
        r.update({"ok": True, "took_ms": int((time.time() - t0) * 1000)})
        _dump_frame(img, faces, r)
        return self._send(200, r)


def main():
    if not os.path.exists(MODEL):
        raise SystemExit(f"模型不存在: {MODEL}")
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    srv.daemon_threads = True
    print(f"[presence] 0.0.0.0:{PORT} model={MODEL} conf={FACE_CONF} min_px={FACE_MIN_PX}",
          flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
