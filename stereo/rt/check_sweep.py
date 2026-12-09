#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_sweep.py — P1 验收：棋盘在 1/2/3m 扫一遍，比"PnP 参考距离"和"立体视差距离"。

采集时不用精确摆位、不用记时间：只要举着棋盘从 1m 慢慢移到 3m，
脚本按每帧 PnP 距离自动分桶（1.0/2.0/3.0 ±0.3m），比两种方法的差。

    python3 check_sweep.py --dir ~/stereo/sweep
"""
import argparse
import glob
import os
import sys

import cv2
import numpy as np


def load_calib(path):
    fs = cv2.FileStorage(path, cv2.FILE_STORAGE_READ)
    d = {k: fs.getNode(k).mat() for k in ("K1", "D1", "K2", "D2", "R1", "P1", "R2", "P2")}
    d["B"] = fs.getNode("baseline_m").real()
    sq = fs.getNode("square_m").real()
    d["square"] = sq if sq and sq > 0 else 0.024
    return d


def corners(path, cols, rows):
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--calib", default=os.path.expanduser("~/stereo/calib.yaml"))
    ap.add_argument("--cols", type=int, default=9)
    ap.add_argument("--rows", type=int, default=6)
    a = ap.parse_args()

    cal = load_calib(os.path.expanduser(a.calib))
    K1, D1, K2, D2 = cal["K1"], cal["D1"], cal["K2"], cal["D2"]
    R1, P1, R2, P2 = cal["R1"], cal["P1"], cal["R2"], cal["P2"]
    B, fx = cal["B"], float(cal["P1"][0, 0])
    objp = np.zeros((a.cols * a.rows, 3), np.float32)
    objp[:, :2] = np.mgrid[0:a.cols, 0:a.rows].T.reshape(-1, 2) * cal["square"]

    rows_out = []
    files = sorted(glob.glob(os.path.join(a.dir, "*_L.ppm")) +
                   glob.glob(os.path.join(a.dir, "*_L.jpg")))
    for lp in files:
        rp = lp.replace("_L.ppm", "_R.ppm").replace("_L.jpg", "_R.jpg")
        if not os.path.exists(rp):
            continue
        c1, c2 = corners(lp, a.cols, a.rows), corners(rp, a.cols, a.rows)
        if c1 is None or c2 is None:
            continue
        ok, _, tv = cv2.solvePnP(objp, c1.reshape(-1, 1, 2), K1, D1)
        if not ok:
            continue
        zpnp = float(tv.ravel()[2])
        a1 = cv2.undistortPoints(c1.reshape(-1, 1, 2), K1, D1, R=R1, P=P1).reshape(-1, 2)
        b1 = cv2.undistortPoints(c2.reshape(-1, 1, 2), K2, D2, R=R2, P=P2).reshape(-1, 2)
        disp = float(np.median(a1[:, 0] - b1[:, 0]))
        if disp <= 1:
            continue
        zst = fx * B / disp
        rows_out.append((os.path.basename(lp), zpnp, zst))

    if not rows_out:
        print(f"{a.dir}: 没有可用帧（棋盘要完整、别太远/太糊）")
        return 2

    print(f"帧数: {len(rows_out)}   方格: {cal['square']*1000:.1f}mm   基线: {B*1000:.1f}mm")
    print(f"{'文件':<18}{'PnP(m)':>9}{'视差(m)':>10}{'误差':>9}")
    for name, zp, zs in rows_out:
        print(f"{name:<18}{zp:9.3f}{zs:10.3f}{(zs-zp)/zp*100:8.1f}%")

    print("\n按距离分桶：")
    ok_all = True
    for target in (1.0, 2.0, 3.0):
        sel = [(zp, zs) for _, zp, zs in rows_out if abs(zp - target) <= 0.3]
        if not sel:
            print(f"  {target:.1f}m: 没有样本（举到该距离附近再采）")
            ok_all = False
            continue
        zp = float(np.median([s[0] for s in sel]))
        zs = float(np.median([s[1] for s in sel]))
        err = (zs - zp) / zp * 100
        flag = "PASS" if abs(err) <= 10 else "FAIL"
        if abs(err) > 10:
            ok_all = False
        print(f"  {target:.1f}m: n={len(sel):2d}  PnP={zp:.3f}  视差={zs:.3f}  误差={err:+.1f}%  [{flag}]")

    print("\n结论:", "PASS — 1-3m 误差都在 10% 内" if ok_all else "FAIL — 有距离段没样本或误差超标")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
