#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""双目标定：从 cap_pairs 采集的左右图算出内参、外参、基线、深度误差表。

用法：
    # 真实采集（默认 9×6 内角点，25mm 方格）
    python3 calibrate.py --dir ~/stereo/pairs --out ~/stereo/calib.yaml

    # 方格实测不是 25mm 就传实际值（米）
    python3 calibrate.py --dir ~/stereo/pairs --square 0.0248

    # 不接相机也能验证整条链路（合成 12 组已知 K/B 的棋盘图，跑完对答案）
    python3 calibrate.py --selftest

依赖：opencv-python-headless、numpy
"""
import argparse
import glob
import os
import sys
import tempfile

import cv2
import numpy as np


# ---------------------------------------------------------------- 读图 / 找角点
def find_corners(path, cols, rows):
    img = cv2.imread(path)
    if img is None:
        return None, None, None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    base = cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE
    # 先普通模式（FAST_CHECK 在低对比/小棋盘上会误杀有效帧），失败再 EXHAUSTIVE 重试
    ok, corners = cv2.findChessboardCorners(gray, (cols, rows), flags=base)
    if not ok:
        ok, corners = cv2.findChessboardCorners(
            gray, (cols, rows), flags=base | cv2.CALIB_CB_EXHAUSTIVE)
    if not ok:
        return None, None, None
    corners = cv2.cornerSubPix(
        gray, corners, (5, 5), (-1, -1),
        (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001))
    pts = corners.reshape(-1, 2)
    # 相邻角点平均间距 = 一格在图像里的像素尺寸；再算整块板的包围盒
    dx = np.linalg.norm(pts.reshape(rows, cols, 2)[:, 1:] - pts.reshape(rows, cols, 2)[:, :-1], axis=2).mean()
    dy = np.linalg.norm(pts.reshape(rows, cols, 2)[1:] - pts.reshape(rows, cols, 2)[:-1], axis=2).mean()
    w = pts[:, 0].max() - pts[:, 0].min()
    h = pts[:, 1].max() - pts[:, 1].min()
    metrics = {"sq_px": float((dx + dy) / 2.0), "board_w": float(w), "board_h": float(h),
               "area_frac": float(w * h / (gray.shape[0] * gray.shape[1]))}
    return corners, gray, metrics


def collect(pairs_dir, cols, rows, square, min_sq_px=12.0, min_board_w_frac=0.30, verbose=True):
    left = sorted(glob.glob(os.path.join(pairs_dir, "*_L.ppm")) +
                  glob.glob(os.path.join(pairs_dir, "*_L.png")))
    objp = np.zeros((cols * rows, 3), np.float32)
    objp[:, :2] = np.mgrid[0:cols, 0:rows].T.reshape(-1, 2) * square

    obj, ip1, ip2 = [], [], []
    used = 0
    size = None
    skipped = {"no_corners": 0, "too_small": 0, "too_flat": 0, "order_off": 0}
    for lp in left:
        rp = lp.replace("_L.ppm", "_R.ppm").replace("_L.png", "_R.png")
        if not os.path.exists(rp):
            continue
        c1, g1, m1 = find_corners(lp, cols, rows)
        c2, g2, m2 = find_corners(rp, cols, rows)
        if c1 is None or c2 is None:
            skipped["no_corners"] += 1
            if verbose: print(f"  {os.path.basename(lp)}: 角点没找到")
            continue
        # 棋盘在画面里太小 → 角点不可信、焦距约束不住
        img_w = float(g1.shape[1])
        wfrac = min(m1["board_w"], m2["board_w"]) / img_w
        if min(m1["sq_px"], m2["sq_px"]) < min_sq_px or wfrac < min_board_w_frac:
            skipped["too_small"] += 1
            if verbose:
                print(f"  {os.path.basename(lp)}: 棋盘太小 L={m1['board_w']:.0f}x{m1['board_h']:.0f}px "
                      f"格距≈{m1['sq_px']:.1f}px，占宽 {wfrac*100:.0f}%"
                      f"（要求格距≥{min_sq_px:.0f}px、占宽≥{min_board_w_frac*100:.0f}%）")
            continue
        # 注释：不做顺序翻转。同步双目里棋盘朝向一致，检测器返回的顺序本身就一致；
        # 之前按单应/符号挑旋转会引入错误对应（实测 stereo RMS 0.66 → 3.85）。
        obj.append(objp)
        ip1.append(c1)
        ip2.append(c2)
        size = g1.shape[::-1]
        used += 1
    if verbose and any(skipped.values()):
        print(f"跳过统计: {skipped}")
    return obj, ip1, ip2, size, len(left), used


# ---------------------------------------------------------------- 标定
def calibrate(pairs_dir, cols=9, rows=6, square=0.025, out=None, min_sq_px=12.0, min_board_w_frac=0.30):
    obj, ip1, ip2, size, total, used = collect(pairs_dir, cols, rows, square,
                                               min_sq_px=min_sq_px, min_board_w_frac=min_board_w_frac)
    print(f"pairs: {total} total, {used} usable (both sides found {cols}x{rows} corners)")
    if used < 5:
        print("可用帧太少（<5），多采一些：板子要完整、别太斜、别太模糊")
        return None

    r1, K1, D1, _, _ = cv2.calibrateCamera(obj, ip1, size, None, None)
    r2, K2, D2, _, _ = cv2.calibrateCamera(obj, ip2, size, None, None)
    ret, K1, D1, K2, D2, R, T, E, F = cv2.stereoCalibrate(
        obj, ip1, ip2, K1, D1, K2, D2, size,
        flags=cv2.CALIB_FIX_INTRINSIC,
        criteria=(cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 100, 1e-6))

    B = float(np.linalg.norm(T))
    fx = float((K1[0, 0] + K2[0, 0]) / 2.0)
    print(f"\nmono rms: L={r1:.3f}px  R={r2:.3f}px   stereo rms={ret:.3f}px")
    # 姿态多样性：棋盘总正对镜头时 fx 与距离耦合、不可观，标定会解出任意焦距
    persp = []
    for cc in ip1:
        a = cc.reshape(rows, cols, 2)
        top = np.linalg.norm(a[0, -1] - a[0, 0])
        bot = np.linalg.norm(a[-1, -1] - a[-1, 0])
        lef = np.linalg.norm(a[-1, 0] - a[0, 0])
        rig = np.linalg.norm(a[-1, -1] - a[0, -1])
        if min(top, bot, lef, rig) > 1:
            persp.append((top / bot, lef / rig))
    pstd = float(np.array(persp).std()) if len(persp) >= 2 else 0.0
    print(f"姿态多样性: 边缘比 std={pstd:.3f}（>0.05 才有多角度透视）")

    # ---- 合理性判定 ----
    f_ratio = abs(K1[0, 0] - K2[0, 0]) / ((K1[0, 0] + K2[0, 0]) / 2)
    txt = np.array(T).ravel()
    checks = [
        ("两台相机 fx 一致 (<5%)", f_ratio < 0.05, f"{f_ratio*100:.1f}%"),
        ("立体重投影 RMS <1.5px", ret < 1.5, f"{ret:.2f}px"),
        ("基线 20–300mm", 0.02 <= B <= 0.30, f"{B*1000:.0f}mm"),
        ("T 主要沿 X 轴 (|Ty|,|Tz| < 50mm)", abs(txt[1]) < 50 and abs(txt[2]) < 50,
         f"Y={txt[1]:.0f}mm Z={txt[2]:.0f}mm"),
        ("可用帧 ≥ 10", used >= 10, f"{used}"),
        ("姿态多样（边缘比 std ≥0.05）", pstd >= 0.05, f"{pstd:.3f}"),
    ]
    bad = [c for c in checks if not c[1]]
    print("\n合理性判定:")
    for name, ok, val in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}  ({val})")
    print("\n结论:", "PASS — 标定可用" if not bad else
          "FAIL — " + "；".join(n for n, _, _ in bad) + "（数据不合格，按提示重采）")
    print(f"fx≈{fx:.1f}px   baseline B={B*1000:.1f} mm")
    print(f"K1 fx={K1[0,0]:.1f} fy={K1[1,1]:.1f} cx={K1[0,2]:.1f} cy={K1[1,2]:.1f}")
    print(f"K2 fx={K2[0,0]:.1f} fy={K2[1,1]:.1f} cx={K2[0,2]:.1f} cy={K2[1,2]:.1f}")
    print(f"T (mm) = {np.round(T.ravel()*1000, 2)}")

    print("\ndepth error (Z = fx*B/d):")
    print("  Z(m)   disparity(px)   ΔZ@0.5px   ΔZ@1px")
    for z in (0.5, 1.0, 2.0, 3.0, 5.0):
        d = fx * B / z
        dz05 = z * z / (fx * B) * 0.5
        dz1 = z * z / (fx * B) * 1.0
        print(f"  {z:4.1f}   {d:10.1f}      {dz05*100:7.1f}cm  {dz1*100:6.1f}cm")

    # 校正 + 一张视差图
    R1, R2, P1, P2, Q, roi1, roi2 = cv2.stereoRectify(
        K1, D1, K2, D2, size, R, T, alpha=0, flags=cv2.CALIB_ZERO_DISPARITY)
    rect_dir = os.path.join(os.path.dirname(out) if out else pairs_dir, "rectified")
    os.makedirs(rect_dir, exist_ok=True)
    m1x, m1y = cv2.initUndistortRectifyMap(K1, D1, R1, P1, size, cv2.CV_32FC1)
    m2x, m2y = cv2.initUndistortRectifyMap(K2, D2, R2, P2, size, cv2.CV_32FC1)
    lp = sorted(glob.glob(os.path.join(pairs_dir, "*_L.ppm")))[0]
    rp = lp.replace("_L.ppm", "_R.ppm")
    i1 = cv2.remap(cv2.imread(lp), m1x, m1y, cv2.INTER_LINEAR)
    i2 = cv2.remap(cv2.imread(rp), m2x, m2y, cv2.INTER_LINEAR)
    cv2.imwrite(os.path.join(rect_dir, "rect_left.png"), i1)
    cv2.imwrite(os.path.join(rect_dir, "rect_right.png"), i2)
    sgbm = cv2.StereoSGBM_create(0, 64, 5, 8 * 25, 32 * 25, 1, 10, 100, 2)
    disp = sgbm.compute(cv2.cvtColor(i1, cv2.COLOR_BGR2GRAY),
                        cv2.cvtColor(i2, cv2.COLOR_BGR2GRAY)).astype(np.float32) / 16.0
    dv = cv2.normalize(disp, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    cv2.imwrite(os.path.join(rect_dir, "disparity.png"), cv2.applyColorMap(dv, cv2.COLORMAP_JET))

    if out:
        fs = cv2.FileStorage(out, cv2.FILE_STORAGE_WRITE)
        for name, val in (("K1", K1), ("D1", D1), ("K2", K2), ("D2", D2),
                          ("R", R), ("T", T), ("R1", R1), ("P1", P1),
                          ("R2", R2), ("P2", P2), ("Q", Q)):
            fs.write(name, val)
        fs.write("baseline_m", B)
        fs.write("square_m", square)
        fs.write("rms", float(ret))
        fs.release()
        print(f"\nsaved: {out}")
        print(f"rectified preview: {rect_dir}/rect_left.png, disparity.png")
    return {"K1": K1, "K2": K2, "R": R, "T": T, "B": B, "fx": fx, "rms": float(ret),
            "checks_ok": not bad}


# ---------------------------------------------------------------- 合成自检
def render_board(board_px, K, R, t_mm, size, ppm, bg=110):
    """把棋盘图按位姿 (R, t) 投到相机图像上。board_px 的像素坐标 → 板面 mm → 相机像素。"""
    h, w = board_px.shape[:2]
    S = np.array([[1.0 / ppm, 0, 0], [0, 1.0 / ppm, 0], [0, 0, 1]], np.float64)
    H = K @ np.column_stack([R[:, 0], R[:, 1], t_mm]) @ S
    img = np.full((size[1], size[0], 3), bg, np.uint8)
    warped = cv2.warpPerspective(board_px, H, size, flags=cv2.INTER_LINEAR,
                                 borderMode=cv2.BORDER_TRANSPARENT, dst=img)
    noise = np.random.normal(0, 2.0, warped.shape).astype(np.int16)
    return np.clip(warped.astype(np.int16) + noise, 0, 255).astype(np.uint8)


def rot(rx, ry, rz):
    Rx = np.array([[1, 0, 0], [0, np.cos(rx), -np.sin(rx)], [0, np.sin(rx), np.cos(rx)]])
    Ry = np.array([[np.cos(ry), 0, np.sin(ry)], [0, 1, 0], [-np.sin(ry), 0, np.cos(ry)]])
    Rz = np.array([[np.cos(rz), -np.sin(rz), 0], [np.sin(rz), np.cos(rz), 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def selftest(n=16, cols=9, rows=6, square=0.025, B_true=0.120, seed=7):
    rng = np.random.default_rng(seed)
    size = (640, 480)
    fx = 600.0
    K = np.array([[fx, 0, 320.0], [0, fx, 240.0], [0, 0, 1]], np.float64)
    ppm = 8.0
    sq = int(square * 1000 * ppm)
    board = np.full(((rows + 1) * sq, (cols + 1) * sq, 3), 255, np.uint8)
    for r in range(rows + 1):
        for c in range(cols + 1):
            if (r + c) % 2 == 0:
                board[r * sq:(r + 1) * sq, c * sq:(c + 1) * sq] = 0

    R_rel = rot(np.deg2rad(0.2), np.deg2rad(-0.3), np.deg2rad(0.1))
    T_rel = np.array([-B_true * 1000.0, 0.0, 0.0])  # mm

    tmp = tempfile.mkdtemp(prefix="stereo_selftest_")
    made = 0
    tries = 0
    # 板面外角点（含格边），用来判断是否完整落在画面里
    outer = np.array([[c * square * 1000, r * square * 1000, 0]
                      for r in range(rows + 1) for c in range(cols + 1)], np.float64)
    while made < n and tries < n * 200:
        tries += 1
        rx, ry, rz = [np.deg2rad(v) for v in rng.uniform(-22, 22, 3)]
        t = np.array([rng.uniform(-70, 70), rng.uniform(-60, 60), rng.uniform(550, 1100)])
        R = rot(rx, ry, rz)
        pts = (K @ (outer @ R.T + t).T).T
        pts = pts[:, :2] / pts[:, 2:3]
        if pts[:, 0].min() < 15 or pts[:, 0].max() > size[0] - 15:
            continue
        if pts[:, 1].min() < 15 or pts[:, 1].max() > size[1] - 15:
            continue
        # 左目
        img_l = render_board(board, K, R, t, size, ppm)
        # 右目：X_r = R_rel X_l + T_rel
        R_r = R_rel @ R
        t_r = R_rel @ t + T_rel
        img_r = render_board(board, K, R_r, t_r, size, ppm)
        if not cv2.findChessboardCorners(cv2.cvtColor(img_l, cv2.COLOR_BGR2GRAY),
                                         (cols, rows))[0]:
            continue
        if not cv2.findChessboardCorners(cv2.cvtColor(img_r, cv2.COLOR_BGR2GRAY),
                                         (cols, rows))[0]:
            continue
        cv2.imwrite(os.path.join(tmp, f"cap_{made:03d}_L.ppm"), img_l)
        cv2.imwrite(os.path.join(tmp, f"cap_{made:03d}_R.ppm"), img_r)
        made += 1

    print(f"selftest: rendered {made} pairs -> {tmp}")
    print(f"truth: fx={fx:.1f}px  B={B_true*1000:.1f}mm  square={square*1000:.1f}mm")
    got = calibrate(tmp, cols=cols, rows=rows, square=square, out=None)
    if not got:
        print("SELFTEST FAILED: calibration returned nothing")
        return False
    b_err = abs(got["B"] - B_true) / B_true * 100
    fx_err = abs(got["fx"] - fx) / fx * 100
    print(f"\nrecovered: fx={got['fx']:.1f}px ({fx_err:+.1f}%)  B={got['B']*1000:.1f}mm ({b_err:+.1f}%)")
    ok = b_err < 5 and fx_err < 5 and got["rms"] < 1.5
    print("SELFTEST", "PASS" if ok else "FAIL")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", help="cap_pairs 输出目录（*_L.ppm / *_R.ppm）")
    ap.add_argument("--cols", type=int, default=9, help="内角点列数（默认 9）")
    ap.add_argument("--rows", type=int, default=6, help="内角点行数（默认 6）")
    ap.add_argument("--square", type=float, default=0.025, help="方格边长（米，默认 0.025）")
    ap.add_argument("--out", default=None, help="输出 calib.yaml")
    ap.add_argument("--min-sq-px", type=float, default=12.0, help="每格最小像素（默认 12）")
    ap.add_argument("--min-board-w-frac", type=float, default=0.30, help="棋盘最小占画面宽度比例（默认 0.30）")
    ap.add_argument("--selftest", action="store_true", help="合成自检")
    a = ap.parse_args()

    if a.selftest:
        sys.exit(0 if selftest() else 1)
    if not a.dir:
        ap.error("需要 --dir 或 --selftest")
    r = calibrate(a.dir, a.cols, a.rows, a.square, a.out,
                  min_sq_px=a.min_sq_px, min_board_w_frac=a.min_board_w_frac)
    sys.exit(0 if r else 2)


if __name__ == "__main__":
    main()
