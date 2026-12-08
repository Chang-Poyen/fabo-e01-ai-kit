#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bench.py — 离线标定 presence 的检出率/耗时。

用法：
  ./venv/bin/python bench.py test/*.png
  ./venv/bin/python bench.py --loop test/*.png   # 每张连跑 5 次测状态机
"""
import glob
import os
import sys
import time

import cv2

from presence_server import Presence


def main(argv):
    loop = "--loop" in argv
    paths = [a for a in argv if not a.startswith("--")]
    if not paths:
        paths = sorted(glob.glob("test/*.png")) + sorted(glob.glob("test/*.jpg"))
    if not paths:
        print("没有测试图片")
        return 1
    p = Presence()
    for path in paths:
        img = cv2.imread(path)
        if img is None:
            print(f"{os.path.basename(path):<28} 读不了")
            continue
        n = 5 if loop else 1
        t0 = time.time()
        r = None
        for _ in range(n):
            faces = p.detect(img)
            r = p.update(faces)
        dt = (time.time() - t0) * 1000 / n
        print(f"{os.path.basename(path):<28} {img.shape[1]}x{img.shape[0]}  "
              f"faces={r['faces']} px={r['px']} present={r['present']} "
              f"greet={r['greet']} {dt:.1f}ms")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
