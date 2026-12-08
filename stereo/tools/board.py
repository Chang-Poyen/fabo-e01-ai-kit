#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成标定棋盘格（A4 横向，10×7 方格 = 9×6 内角点，25mm 方格）。

    python3 board.py            # 输出 board_A4_9x6_25mm.png / .pdf

打印要求：**100% 实际大小，不要缩放**。打完后用尺子量一下方格边长，
不是 25mm 就在标定时用 --square 传实测值（米）。
"""
import os
from PIL import Image, ImageDraw

DPI = 300
PX_PER_MM = DPI / 25.4
COLS, ROWS = 10, 7          # 方格数 → 内角点 9×6
SQUARE_MM = 25.0
A4_W, A4_H = 297, 210       # 横向 mm

out_dir = os.path.dirname(os.path.abspath(__file__))
W, H = int(A4_W * PX_PER_MM), int(A4_H * PX_PER_MM)
sq = int(round(SQUARE_MM * PX_PER_MM))
bw, bh = COLS * sq, ROWS * sq
ox, oy = (W - bw) // 2, (H - bh) // 2

img = Image.new("RGB", (W, H), "white")
d = ImageDraw.Draw(img)
for r in range(ROWS):
    for c in range(COLS):
        if (r + c) % 2 == 0:
            x0, y0 = ox + c * sq, oy + r * sq
            d.rectangle([x0, y0, x0 + sq - 1, y0 + sq - 1], fill="black")

# 页脚说明（在棋盘外，不影响角点检测）
d.text((ox, oy + bh + int(4 * PX_PER_MM)),
       "Bot2 stereo calibration  |  9x6 inner corners  |  25 mm squares  |  print at 100%",
       fill="black")

png = os.path.join(out_dir, "board_A4_9x6_25mm.png")
pdf = os.path.join(out_dir, "board_A4_9x6_25mm.pdf")
img.save(png, dpi=(DPI, DPI))
img.save(pdf, "PDF", resolution=DPI)
print(f"board: {COLS}x{ROWS} squares, {SQUARE_MM}mm -> inner corners {COLS-1}x{ROWS-1}")
print(f"png: {png}  ({W}x{H} @ {DPI}dpi)")
print(f"pdf: {pdf}")
