#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_depth.py — 用"已知距离的棋盘"验证标定后的深度精度。

两种用法：

  1) 离线验证（先自己采好图）
     python3 verify_depth.py --dir ~/stereo/verify_1m --truth 1.00

  2) 一键采集 + 验证（WSL 的 adb 已连上机器人）
     python3 verify_depth.py --capture 5 --truth 1.00 --delay 8

    采集前 8 秒会把棋盘摆到正前方 1.00 m，程序自动：
    rm -rf /sdcard/stereo/verify → 跑 cap_pairs 5 对 → pull 回来 → 算距离。

判定：每帧用两种独立方法算棋盘距离
  - PnP：只用左目内参 + 棋盘物理尺寸
  - 视差：校正后的极线视差 + 基线 fx*B/d
两者一致、且中位数与真值误差 ≤5% → PASS。

依赖：opencv-python-headless、numpy
"""
import argparse
import glob
import os
import shutil
import subprocess
import sys
import time

import cv2
import numpy as np

DEVICE_DEFAULT = "192.168.22.145:5555"
ROBOT_BIN = "/data/local/tmp/cap_pairs"


def load_calib(path):
    fs = cv2.FileStorage(path, cv2.FILE_STORAGE_READ)
    d = {}
    for k in ("K1", "D1", "K2", "D2", "R", "T", "R1", "P1", "R2", "P2", "Q"):
        node = fs.getNode(k)
        if node.empty():
            raise SystemExit(f"calib 缺字段: {k}")
        d[k] = node.mat()
    d["B"] = fs.getNode("baseline_m").real()
    sq = fs.getNode("square_m").real()
    d["square"] = sq if sq and sq > 0 else 0.024
    if not d["B"]:
        raise SystemExit("calib 缺 baseline_m")
    return d


def find_corners(path, cols, rows):
    img = cv2.imread(path)
    if img is None:
        return None
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    base = cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE
    ok, c = cv2.findChessboardCorners(g, (cols, rows), flags=base)
    if not ok:
        ok, c = cv2.findChessboardCorners(g, (cols, rows), flags=base | cv2.CALIB_CB_EXHAUSTIVE)
    if not ok:
        return None
    return cv2.cornerSubPix(g, c, (5, 5), (-1, -1),
                            (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001)).reshape(-1, 2)


def analyze_dir(d, calib, cols, rows, truth, quiet=False):
    objp = np.zeros((cols * rows, 3), np.float32)
    objp[:, :2] = np.mgrid[0:cols, 0:rows].T.reshape(-1, 2) * calib["square"]

    K1, D1 = calib["K1"], calib["D1"]
    K2, D2 = calib["K2"], calib["D2"]
    R1, P1, R2, P2 = calib["R1"], calib["P1"], calib["R2"], calib["P2"]
    B, fx_rect = calib["B"], float(P1[0, 0])

    rows_out = []
    for lp in sorted(glob.glob(os.path.join(d, "*_L.ppm")) +
                   glob.glob(os.path.join(d, "*_L.png")) +
                   glob.glob(os.path.join(d, "*_L.jpg"))):
        rp = (lp.replace("_L.ppm", "_R.ppm").replace("_L.png", "_R.png")
                 .replace("_L.jpg", "_R.jpg"))
        if not os.path.exists(rp):
            continue
        a = find_corners(lp, cols, rows)
        b = find_corners(rp, cols, rows)
        if a is None or b is None:
            continue
        ok, rvec, tvec = cv2.solvePnP(objp, a.reshape(-1, 1, 2), K1, D1)
        if not ok:
            continue
        z_pnp = float(tvec.ravel()[2])

        a1 = cv2.undistortPoints(a.reshape(-1, 1, 2), K1, D1, R=R1, P=P1).reshape(-1, 2)
        b1 = cv2.undistortPoints(b.reshape(-1, 1, 2), K2, D2, R=R2, P=P2).reshape(-1, 2)
        dy = float(np.median(np.abs(a1[:, 1] - b1[:, 1])))
        disp = float(np.median(a1[:, 0] - b1[:, 0]))
        z_disp = fx_rect * B / disp if disp > 1 else float("nan")
        rows_out.append((z_pnp, z_disp, dy, disp))

    if not rows_out:
        print(f"{d}: 没有可用帧（棋盘要完整、别太远、别糊）")
        return None

    r = np.array(rows_out)
    zs = r[:, 0]
    zd = r[:, 1]
    print(f"\n目录: {d}   帧数: {len(r)}")
    print(f"棋盘方格: {calib['square']*1000:.1f} mm   基线 B: {B*1000:.1f} mm   校正 fx: {fx_rect:.1f}px")
    print(f"PnP 距离:  中位 {np.median(zs):.3f} m   离散(σ) {zs.std():.3f} m")
    print(f"视差距离:  中位 {np.median(zd):.3f} m   离散(σ) {zd.std():.3f} m")
    print(f"极线残差 |dy| 中位: {np.median(r[:,2]):.2f} px")
    agree = np.abs(zs - zd) / zs * 100
    print(f"两种方法一致性: 平均差 {agree.mean():.1f}%  最大 {agree.max():.1f}%")

    if truth is None:
        print("\n没给 --truth，只输出估计值；要判定请加 --truth 1.00")
        return {"median": float(np.median(zs)), "pass": None}

    err = abs(np.median(zs) - truth) / truth * 100
    err_d = abs(np.median(zd) - truth) / truth * 100
    print(f"\n真值 {truth:.3f} m  →  PnP 误差 {err:.1f}%   视差误差 {err_d:.1f}%")
    ok = err <= 5.0 and err_d <= 5.0 and agree.mean() <= 8.0
    print("结论:", "PASS — 深度可用" if ok else "FAIL — 误差超标，检查方格尺寸/基线/拍摄距离")
    return {"median": float(np.median(zs)), "pass": ok, "err": err, "err_disp": err_d}


def run_adb(device, *args, check=True):
    cmd = ["adb", "-s", device] + list(args)
    p = subprocess.run(cmd, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise SystemExit(f"adb 失败: {' '.join(cmd)}\n{p.stderr.strip()}")
    return p.stdout


def capture(device, n, out_dir, delay, cols, rows):
    print(f"=== {delay} 秒后开始采集 {n} 对 ===")
    print(f"把棋盘放在正前方、用尺子量好距离（例如 1.00 m），保持不动")
    for i in range(delay, 0, -1):
        print(f"  {i}...", end="", flush=True)
        time.sleep(1)
    print("\n开始")

    # 确保采集器在机器人上
    if not run_adb(device, "shell", f"[ -x {ROBOT_BIN} ] && echo ok", check=False).strip():
        local_bin = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "capture", "cap_pairs")
        local_bin = os.path.abspath(local_bin)
        if not os.path.exists(local_bin):
            raise SystemExit(f"机器人上没有 {ROBOT_BIN}，本机也没有 {local_bin}，先在 WSL 编译 cap_pairs")
        print(f"push {local_bin}")
        run_adb(device, "push", local_bin, ROBOT_BIN)
        run_adb(device, "shell", f"chmod 755 {ROBOT_BIN}")

    run_adb(device, "shell", "rm -rf /sdcard/stereo/verify")
    out = run_adb(device, "shell", f"{ROBOT_BIN} /sdcard/stereo/verify {n} 500")
    print(out.strip().splitlines()[-1] if out.strip() else "")

    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    run_adb(device, "pull", "/sdcard/stereo/verify", out_dir)
    print(f"拉到 {out_dir}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--calib", default=os.path.expanduser("~/stereo/calib.yaml"))
    ap.add_argument("--dir", help="离线：包含 *_L.ppm / *_R.ppm 的目录")
    ap.add_argument("--capture", type=int, metavar="N", help="先采 N 对再验证")
    ap.add_argument("--out", default=os.path.expanduser("~/stereo/verify_run"),
                    help="采集输出目录（默认 ~/stereo/verify_run）")
    ap.add_argument("--truth", type=float, help="棋盘到相机的真实距离（米），如 1.00")
    ap.add_argument("--delay", type=int, default=8, help="采集前等待秒数（默认 8）")
    ap.add_argument("--device", default=DEVICE_DEFAULT, help=f"机器人 adb 地址（默认 {DEVICE_DEFAULT}）")
    ap.add_argument("--cols", type=int, default=9)
    ap.add_argument("--rows", type=int, default=6)
    a = ap.parse_args()

    calib = load_calib(os.path.expanduser(a.calib))
    if a.capture:
        capture(a.device, a.capture, a.out, a.delay, a.cols, a.rows)
        d = a.out
    else:
        d = os.path.expanduser(a.dir) if a.dir else None
        if not d:
            ap.error("需要 --dir 或 --capture N")
    res = analyze_dir(d, calib, a.cols, a.rows, a.truth)
    sys.exit(0 if (res and res.get("pass") is not False) else 1)


if __name__ == "__main__":
    main()
