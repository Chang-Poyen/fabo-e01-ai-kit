#!/usr/bin/env python3
"""生成「形象包」（avatar pack）：绿色小黄龙占位 + 自定义图导入。

    # 画一只原创小黄龙（8 表情 × 睁/闭眼），产出 packs/nailong/1.0.0/
    python3 gen_avatar.py <outdir> --id nailong --ver 1.0.0 --name 奶龙

    # 用自己的图（不要官方素材，版权原因）：<src>/<face>.png，可再给 <face>.closed.png
    python3 gen_avatar.py <outdir> --id nailong --ver 1.0.0 --src ./my_art

产出：
    <outdir>/pack.json
    <outdir>/faces/<face>.png          睁眼
    <outdir>/faces/<face>.closed.png   闭眼（眨眼帧）

画布 640×800、透明底、角色贴底居中，和 deepseek_chan 包同一规格，
AvatarView 直接能播（呼吸/眨眼/淡入由端上补）。
"""
import argparse
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFilter

W, H = 640, 800
S = 3                      # 超采样倍数，最后缩回去抗锯齿
FACES = ["neutral", "happy", "sad", "angry", "surprised", "thinking", "love", "sleepy"]

# ---- 配色（原创小黄龙，和任何具体卡通角色无关）----
YELLOW = (255, 206, 64, 255)
YELLOW_DARK = (232, 168, 28, 255)
CREAM = (255, 244, 214, 255)
ORANGE = (255, 150, 60, 255)
INK = (74, 54, 28, 255)
BLUSH = (255, 138, 150, 120)
MOUTH = (120, 62, 52, 255)
TONGUE = (255, 128, 138, 255)
HEART = (255, 86, 116, 255)


def s(v):
    return int(round(v * S))


def ell(d, cx, cy, rx, ry, fill=None, outline=None, width=0):
    d.ellipse([s(cx - rx), s(cy - ry), s(cx + rx), s(cy + ry)],
              fill=fill, outline=outline, width=max(1, s(width)) if width else 0)


def arc(d, cx, cy, rx, ry, start, end, fill, width):
    d.arc([s(cx - rx), s(cy - ry), s(cx + rx), s(cy + ry)],
          start=start, end=end, fill=fill, width=max(1, s(width)))


def line(d, pts, fill, width):
    d.line([(s(x), s(y)) for x, y in pts], fill=fill, width=max(1, s(width)), joint="curve")


def heart(d, cx, cy, r, fill):
    ell(d, cx - r * 0.55, cy - r * 0.35, r * 0.55, r * 0.55, fill=fill)
    ell(d, cx + r * 0.55, cy - r * 0.35, r * 0.55, r * 0.55, fill=fill)
    d.polygon([(s(cx - r * 1.05), s(cy - r * 0.12)), (s(cx + r * 1.05), s(cy - r * 0.12)),
               (s(cx), s(cy + r * 1.05))], fill=fill)


def base_body(d):
    """身体 + 头 + 手脚，所有表情共用；头压住身体顶部，不留缝。"""
    # 翅膀：先画，圆一点、只露一小截
    ell(d, 186, 545, 62, 46, fill=(255, 238, 170, 255))
    ell(d, 454, 545, 62, 46, fill=(255, 238, 170, 255))
    # 脚
    ell(d, 268, 726, 50, 26, fill=YELLOW, outline=YELLOW_DARK, width=4)
    ell(d, 372, 726, 50, 26, fill=YELLOW, outline=YELLOW_DARK, width=4)
    # 身体（顶部插进头里，避免"悬浮头"）
    ell(d, 320, 590, 138, 132, fill=YELLOW, outline=YELLOW_DARK, width=5)
    # 肚皮
    ell(d, 320, 606, 84, 84, fill=CREAM)
    # 手
    ell(d, 192, 592, 34, 46, fill=YELLOW, outline=YELLOW_DARK, width=4)
    ell(d, 448, 592, 34, 46, fill=YELLOW, outline=YELLOW_DARK, width=4)
    # 角
    d.polygon([(s(200), s(182)), (s(236), s(92)), (s(262), s(176))],
              fill=ORANGE, outline=(214, 116, 40, 255))
    d.polygon([(s(378), s(176)), (s(404), s(92)), (s(440), s(182))],
              fill=ORANGE, outline=(214, 116, 40, 255))
    # 头
    ell(d, 320, 300, 168, 160, fill=YELLOW, outline=YELLOW_DARK, width=5)
    # 嘴部浅色区
    ell(d, 320, 368, 104, 72, fill=CREAM)
    # 腮红
    ell(d, 202, 350, 30, 17, fill=BLUSH)
    ell(d, 438, 350, 30, 17, fill=BLUSH)


def draw_face(face, closed=False):
    img = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    base_body(d)

    ex_l, ex_r, ey = 250, 390, 286
    # ---- 眼睛 ----
    if closed:
        arc(d, ex_l, ey, 30, 22, 20, 160, INK, 7)
        arc(d, ex_r, ey, 30, 22, 20, 160, INK, 7)
    elif face == "happy":
        arc(d, ex_l, ey + 8, 30, 26, 200, 340, INK, 8)
        arc(d, ex_r, ey + 8, 30, 26, 200, 340, INK, 8)
    elif face == "sleepy":
        arc(d, ex_l, ey, 30, 18, 200, 340, INK, 7)
        arc(d, ex_r, ey, 30, 18, 200, 340, INK, 7)
    elif face == "love":
        heart(d, ex_l, ey, 34, HEART)
        heart(d, ex_r, ey, 34, HEART)
    elif face == "thinking":
        ell(d, ex_l, ey, 27, 27, fill=INK)
        ell(d, ex_l + 10, ey - 10, 8, 8, fill=(255, 255, 255, 255))
        line(d, [(ex_r - 32, ey - 4), (ex_r + 30, ey - 4)], INK, 7)
        line(d, [(ex_r - 34, ey + 14), (ex_r + 24, ey + 14)], INK, 7)
    elif face == "surprised":
        for cx in (ex_l, ex_r):
            ell(d, cx, ey, 38, 38, fill=(255, 255, 255, 255), outline=INK, width=4)
            ell(d, cx, ey + 4, 16, 16, fill=INK)
            ell(d, cx + 6, ey - 6, 6, 6, fill=(255, 255, 255, 255))
    else:
        for cx in (ex_l, ex_r):
            ell(d, cx, ey, 29, 31, fill=INK)
            ell(d, cx + 9, ey - 11, 8, 8, fill=(255, 255, 255, 255))
    # 眉毛（生气/难过）
    if face == "angry":
        line(d, [(ex_l - 30, ey - 62), (ex_l + 26, ey - 44)], INK, 8)
        line(d, [(ex_r + 30, ey - 62), (ex_r - 26, ey - 44)], INK, 8)
    if face == "sad":
        line(d, [(ex_l - 28, ey - 50), (ex_l + 24, ey - 64)], INK, 7)
        line(d, [(ex_r + 28, ey - 50), (ex_r - 24, ey - 64)], INK, 7)
    # ---- 鼻子 ----
    ell(d, 320, 352, 16, 11, fill=INK)
    # ---- 嘴 ----
    if face == "happy":
        arc(d, 320, 386, 54, 40, 10, 170, MOUTH, 7)
        ell(d, 320, 410, 24, 12, fill=TONGUE)
    elif face == "sad":
        arc(d, 320, 424, 44, 30, 200, 340, MOUTH, 7)
    elif face == "angry":
        line(d, [(272, 414), (320, 402), (368, 414)], MOUTH, 7)
    elif face == "surprised":
        ell(d, 320, 402, 22, 26, fill=MOUTH)
    elif face == "sleepy":
        line(d, [(300, 404), (340, 404)], MOUTH, 6)
    elif face == "love":
        arc(d, 320, 386, 46, 34, 10, 170, MOUTH, 7)
    elif face == "thinking":
        line(d, [(292, 404), (348, 396)], MOUTH, 6)
    else:
        arc(d, 320, 388, 40, 28, 20, 160, MOUTH, 7)

    return img.resize((W, H), Image.LANCZOS)


def fit_on_canvas(src: Image.Image) -> Image.Image:
    """用户自己的图：等比缩放、贴底居中、透明画布。"""
    src = src.convert("RGBA")
    scale = min(W / src.width, H / src.height)
    nw, nh = max(1, int(src.width * scale)), max(1, int(src.height * scale))
    src = src.resize((nw, nh), Image.LANCZOS)
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    canvas.alpha_composite(src, ((W - nw) // 2, H - nh))
    return canvas


def build(outdir, pack_id, ver, name, src_dir=None, author="dsh.ai", license_="原创占位，可自由替换"):
    faces_dir = os.path.join(outdir, "faces")
    os.makedirs(faces_dir, exist_ok=True)

    faces = {}
    for face in FACES:
        custom = None
        if src_dir:
            for ext in (".png", ".webp", ".jpg", ".jpeg"):
                p = os.path.join(src_dir, face + ext)
                if os.path.isfile(p):
                    custom = Image.open(p)
                    break
        if custom is not None:
            open_img = fit_on_canvas(custom)
            closed_path = os.path.join(src_dir, face + ".closed.png")
            closed_img = fit_on_canvas(Image.open(closed_path)) if os.path.isfile(closed_path) else open_img
        else:
            open_img = draw_face(face, closed=False)
            closed_img = draw_face(face, closed=True)

        op = os.path.join(faces_dir, face + ".png")
        cp = os.path.join(faces_dir, face + ".closed.png")
        open_img.save(op)
        closed_img.save(cp)
        faces[face] = {"open": "faces/%s.png" % face, "closed": "faces/%s.closed.png" % face}

    pack = {
        "id": pack_id,
        "ver": ver,
        "kind": "avatar",
        "name": name,
        "author": author,
        "license": license_,
        "source": "backend/avatar/bake/gen_avatar.py",
        "note": "640×800 透明底，贴底居中；faces 里每个表情给 open/closed 两帧（眨眼用）",
        "canvas": {"w": W, "h": H},
        "anchor": "bottom",
        "default": "neutral",
        "faces": faces,
    }
    with open(os.path.join(outdir, "pack.json"), "w", encoding="utf-8") as f:
        json.dump(pack, f, ensure_ascii=False, indent=2)
    return pack


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir")
    ap.add_argument("--id", default="nailong")
    ap.add_argument("--ver", default="1.0.0")
    ap.add_argument("--name", default="小黄龙")
    ap.add_argument("--src", default=None,
                    help="用自己的图：<src>/<face>.png，可另给 <face>.closed.png")
    ap.add_argument("--author", default="dsh.ai")
    ap.add_argument("--license", default="原创占位，可自由替换")
    a = ap.parse_args()

    pack = build(a.outdir, a.id, a.ver, a.name, a.src, a.author, a.license)
    print("pack %s@%s -> %s (%d faces)" % (pack["id"], pack["ver"], a.outdir, len(pack["faces"])))


if __name__ == "__main__":
    main()
