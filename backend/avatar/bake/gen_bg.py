#!/usr/bin/env python3
"""生成「可爱科技风·蓝色调」背景包（1280×800）。

    python3 gen_bg.py <输出目录> [--id blue_tech] [--ver 1.0.0]

产出：
    <输出目录>/bg.png      背景图（1280×800）
    <输出目录>/pack.json   包描述（kind=background）
纯 PIL，无第三方依赖（除了 Pillow 本身）。
"""
import json
import os
import random
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter

W, H = 1280, 800


def vgrad(top, bottom):
    img = Image.new("RGB", (1, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / (H - 1)
        d.point((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    return img.resize((W, H))


def glow(canvas, cx, cy, r, color, strength):
    """一团柔光（加色混合）。"""
    layer = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)
    layer = layer.filter(ImageFilter.GaussianBlur(r * 0.55))
    layer = layer.point(lambda v: int(v * strength))
    return ImageChops.add(canvas, layer)


def stars(d, rnd, n):
    """小四角星。"""
    for _ in range(n):
        x, y = rnd.randrange(40, W - 40), rnd.randrange(30, H - 200)
        s = rnd.choice([3, 4, 5, 7])
        a = rnd.choice([60, 90, 120])
        col = (170, 230, 255, a)
        d.line([x - s, y, x + s, y], fill=col, width=1)
        d.line([x, y - s, x, y + s], fill=col, width=1)


def bubbles(d, rnd, n):
    """漂浮的小圆点 / 泡泡。"""
    for _ in range(n):
        x, y = rnd.randrange(30, W - 30), rnd.randrange(40, H - 120)
        r = rnd.choice([2, 3, 4, 6, 9])
        a = rnd.choice([25, 40, 60, 90])
        d.ellipse([x - r, y - r, x + r, y + r], fill=(120, 200, 255, a))


def circuits(d, rnd, n):
    """电路走线：折线 + 端点方块。"""
    for _ in range(n):
        x, y = rnd.randrange(0, W), rnd.randrange(0, H)
        a = rnd.choice([16, 24, 34])
        col = (110, 190, 255, a)
        segs = rnd.randrange(2, 5)
        cur = (x, y)
        for _ in range(segs):
            dx = rnd.choice([-160, -110, -70, 70, 110, 160])
            dy = rnd.choice([-90, -60, 60, 90])
            nxt = (max(10, min(W - 10, cur[0] + dx)), max(10, min(H - 10, cur[1] + dy)))
            d.line([cur, nxt], fill=col, width=1)
            cur = nxt
        s = rnd.choice([3, 4])
        d.rectangle([cur[0] - s, cur[1] - s, cur[0] + s, cur[1] + s], fill=(140, 215, 255, a + 20))


def ring(d, cx, cy, r, color, width=2):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=width)


def capsules(d, rnd, n):
    """圆角小胶囊：比纯圆点更“界面感”。"""
    for _ in range(n):
        x, y = rnd.randrange(40, W - 40), rnd.randrange(40, H - 120)
        w = rnd.choice([10, 14, 18, 24])
        h = rnd.choice([4, 5, 6])
        a = rnd.choice([22, 34, 50])
        d.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=(130, 205, 255, a))


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    pid = "blue_tech"
    ver = "1.0.0"
    for i, a in enumerate(sys.argv):
        if a == "--id" and i + 1 < len(sys.argv):
            pid = sys.argv[i + 1]
        if a == "--ver" and i + 1 < len(sys.argv):
            ver = sys.argv[i + 1]

    rnd = random.Random(20261202)

    # 1) 深空底：上深、中亮、下暗
    base = vgrad((3, 7, 18), (10, 26, 55))
    tail = vgrad((10, 26, 55), (3, 7, 17))
    base.paste(tail.crop((0, int(H * 0.58), W, H)), (0, int(H * 0.58)))

    # 2) 顶部聚光 + 青色极光带
    base = glow(base, int(W * 0.50), int(-H * 0.42), 520, (30, 120, 220), 0.55)
    aurora = Image.new("RGB", (W, H), (0, 0, 0))
    ad = ImageDraw.Draw(aurora)
    ad.ellipse([-int(W * 0.30), int(H * 0.03), int(W * 1.30), int(H * 0.32)],
               fill=(24, 168, 250))
    aurora = aurora.filter(ImageFilter.GaussianBlur(96)).point(lambda v: int(v * 0.55))
    base = ImageChops.add(base, aurora)

    # 3) 底部冷光，把对话框托起来
    base = glow(base, int(W * 0.50), int(H * 1.16), 470, (16, 72, 165), 0.55)
    base = glow(base, int(W * 0.92), int(H * 1.02), 300, (88, 60, 200), 0.28)

    rgba = base.convert("RGBA")

    # 4) 网格（上亮下淡）+ 地平线
    grid = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    step = 64
    for x in range(0, W + step, step):
        gd.line([(x, 0), (x, H)], fill=(120, 205, 255, 14), width=1)
    for y in range(0, H + step, step):
        a = max(6, 22 - int(abs(y - H * 0.30) / H * 26))
        gd.line([(0, y), (W, y)], fill=(120, 205, 255, a), width=1)
    gd.line([(0, int(H * 0.635)), (W, int(H * 0.635))], fill=(120, 225, 255, 34), width=2)
    rgba = Image.alpha_composite(rgba, grid)

    # 5) 右上角科技圆环（可爱感来源）
    rings = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rings)
    cx, cy = int(W * 0.80), int(H * 0.20)
    ring(rd, cx, cy, 118, (140, 225, 255, 40), 1)
    ring(rd, cx, cy, 158, (140, 225, 255, 28), 1)
    ring(rd, cx, cy, 206, (140, 225, 255, 18), 1)
    rd.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], fill=(190, 240, 255, 90))
    # 左上角一小串
    cx2, cy2 = int(W * 0.13), int(H * 0.62)
    ring(rd, cx2, cy2, 74, (140, 225, 255, 26), 1)
    ring(rd, cx2, cy2, 104, (140, 225, 255, 16), 1)
    rings = rings.filter(ImageFilter.GaussianBlur(0.6))
    rgba = Image.alpha_composite(rgba, rings)

    # 6) 电路 / 泡泡 / 星星 / 胶囊
    fx = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(fx)
    circuits(d, rnd, 14)
    bubbles(d, rnd, 70)
    stars(d, rnd, 40)
    capsules(d, rnd, 26)
    fx = fx.filter(ImageFilter.GaussianBlur(0.4))
    rgba = Image.alpha_composite(rgba, fx)

    # 7) 大颗柔光球（虚化 bokeh，圆润可爱）
    bok = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bok)
    for _ in range(9):
        x, y = rnd.randrange(60, W - 60), rnd.randrange(60, H - 160)
        r = rnd.randrange(18, 46)
        bd.ellipse([x - r, y - r, x + r, y + r], fill=(120, 205, 255, rnd.choice([14, 20, 26])))
    bok = bok.filter(ImageFilter.GaussianBlur(10))
    rgba = Image.alpha_composite(rgba, bok)

    # 8) 暗角
    vig = Image.new("L", (W, H), 0)
    vd = ImageDraw.Draw(vig)
    vd.ellipse([-int(W * 0.22), -int(H * 0.32), int(W * 1.22), int(H * 1.32)], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(170))
    dark = Image.new("RGBA", (W, H), (0, 3, 12, 255))
    dark.putalpha(Image.eval(vig, lambda v: int((255 - v) * 0.78)))
    rgba = Image.alpha_composite(rgba, dark)

    final = rgba.convert("RGB")
    os.makedirs(out, exist_ok=True)
    final.save(os.path.join(out, "bg.png"), optimize=True)

    pack = {
        "id": pid,
        "ver": ver,
        "kind": "background",
        "name": "可爱科技风 · 蓝色",
        "author": "dsh.ai（程序生成，无第三方素材）",
        "license": "随项目使用",
        "canvas": {"w": W, "h": H},
        "image": "bg.png",
    }
    with open(os.path.join(out, "pack.json"), "w", encoding="utf-8") as f:
        json.dump(pack, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("wrote", os.path.join(out, "bg.png"), final.size)


if __name__ == "__main__":
    main()
