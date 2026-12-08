#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rt_stereo.py — P1 实时双目：MJPEG 流 → 校正 → SGBM → 障碍距离。

机器人侧运行 stereo_stream（MJPEG 直通到 stdout），这边通过 adb exec-out 读流：

    python3 rt_stereo.py --rate 5 --seconds 10

输出每帧一行 JSON：帧号、视差有效像素率、处理耗时、最近障碍距离、左中右三档距离。
每 --save-every 帧存一张调试图（校正左图 + 伪彩视差）。
"""
import argparse
import json
import os
import socket
import struct
import subprocess
import sys
import time

import cv2
import numpy as np

HDR = struct.Struct("<4sQQII")
MAGIC = b"STP1"


def load_calib(path):
    fs = cv2.FileStorage(path, cv2.FILE_STORAGE_READ)
    d = {k: fs.getNode(k).mat() for k in ("K1", "D1", "K2", "D2", "R", "T", "P1", "P2")}
    d["B"] = fs.getNode("baseline_m").real()
    return d


def read_exact(f, n):
    buf = b""
    while len(buf) < n:
        chunk = f.read(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return buf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--calib", default=os.path.expanduser("~/stereo/calib.yaml"))
    ap.add_argument("--device", default="192.168.22.145:5555")
    ap.add_argument("--rate", type=int, default=5, help="请求帧率 Hz")
    ap.add_argument("--seconds", type=float, default=10.0, help="跑多久")
    ap.add_argument("--scale", type=float, default=1.0, help="SGBM 分辨率倍率（1.0=640x480）")
    ap.add_argument("--zmin", type=float, default=0.45, help="最小可测距离（决定视差范围）")
    ap.add_argument("--port", type=int, default=6000, help="TCP 端口")
    ap.add_argument("--direct", action="store_true", help="机器人直连 WSL TCP（绕过 adb forward）")
    ap.add_argument("--local-port", type=int, default=16000, help="本机 forward 端口")
    ap.add_argument("--save-every", type=int, default=0, help="每 N 帧存调试图")
    ap.add_argument("--outdir", default="/tmp/rt_stereo")
    a = ap.parse_args()

    calib = load_calib(os.path.expanduser(a.calib))
    K1, D1, K2, D2 = calib["K1"], calib["D1"], calib["K2"], calib["D2"]
    R, T, B = calib["R"], calib["T"], calib["B"]
    size = (640, 480)
    R1, R2, P1, P2, Q, _, _ = cv2.stereoRectify(K1, D1, K2, D2, size, R, T, alpha=-1)
    m1x, m1y = cv2.initUndistortRectifyMap(K1, D1, R1, P1, size, cv2.CV_32FC1)
    m2x, m2y = cv2.initUndistortRectifyMap(K2, D2, R2, P2, size, cv2.CV_32FC1)

    scale = a.scale
    w, h = int(size[0] * scale), int(size[1] * scale)
    fx = P1[0, 0] * scale
    nd = int(round(fx * B / a.zmin / 16.0) * 16)
    nd = max(32, min(nd, (w // 16) * 16 - 16))
    sgbm = cv2.StereoSGBM_create(
        minDisparity=0, numDisparities=nd, blockSize=5,
        P1=8 * 25, P2=32 * 25, disp12MaxDiff=1, preFilterCap=31,
        uniquenessRatio=10, speckleWindowSize=100, speckleRange=2,
        mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY)

    robot_ip = a.device.split(":")[0]
    if a.direct:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", a.port))
        srv.listen(1)
        srv.settimeout(20)
        tmp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        tmp.connect((robot_ip, 5555))
        local_ip = tmp.getsockname()[0]
        tmp.close()
        print(f"[rt] direct: robot -> {local_ip}:{a.port}")
        p = subprocess.Popen(
            ["adb", "-s", a.device, "shell",
             f"/data/local/tmp/stereo_stream {a.rate} 33 {a.port} {local_ip}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            sock, _ = srv.accept()
        except socket.timeout:
            p.kill()
            raise SystemExit("机器人没连过来（检查 WSL 防火墙/IP）")
    else:
        local_port = a.local_port
        if not a.direct:
            subprocess.run(["adb", "-s", a.device, "forward", "--remove", f"tcp:{local_port}"],
                           capture_output=True)
        subprocess.run(["adb", "-s", a.device, "forward", f"tcp:{local_port}", f"tcp:{a.port}"],
                       check=True, capture_output=True)
        p = subprocess.Popen(
            ["adb", "-s", a.device, "shell", f"/data/local/tmp/stereo_stream {a.rate} 33 {a.port}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        time.sleep(2.5)   # 等机器人侧 listen + 相机启动；否则 adb forward 会秒关连接
        sock = None
        for _ in range(60):
            try:
                sock = socket.create_connection(("127.0.0.1", local_port), timeout=0.5)
                break
            except OSError:
                time.sleep(0.1)
        if sock is None:
            p.kill()
            raise SystemExit("连不上 forward 端口（机器人上 stereo_stream 没起来？）")
    sock.settimeout(15.0)   # 相机首次启动可能要几秒，别用连接时的 0.5s 超时
    print(f"[rt] nd={nd} fx={fx:.1f} {w}x{h}")
    rfile = sock.makefile("rb")

    if a.save_every:
        os.makedirs(a.outdir, exist_ok=True)

    t_end = time.time() + a.seconds
    n = 0
    t0 = time.time()
    try:
        while time.time() < t_end:
            try:
                hdr = read_exact(rfile, HDR.size)
            except socket.timeout:
                print("[rt] 等待首帧超时（相机启动慢？）", file=sys.stderr)
                continue
            if hdr is None:
                print("[rt] 流结束", file=sys.stderr)
                break
            if n == 0:
                print(f"[rt] 首帧到达，用时 {time.time()-t0:.1f}s", file=sys.stderr)
            magic, ts_l, ts_r, len_l, len_r = HDR.unpack(hdr)
            if magic != MAGIC:
                print(f"[rt] bad magic {magic!r}", file=sys.stderr)
                break
            jl = read_exact(rfile, len_l)
            jr = read_exact(rfile, len_r)
            if jl is None or jr is None:
                break

            t1 = time.time()
            il = cv2.imdecode(np.frombuffer(jl, np.uint8), cv2.IMREAD_COLOR)
            ir = cv2.imdecode(np.frombuffer(jr, np.uint8), cv2.IMREAD_COLOR)
            if il is None or ir is None:
                continue
            if scale != 1.0:
                il = cv2.resize(il, (w, h), interpolation=cv2.INTER_AREA)
                ir = cv2.resize(ir, (w, h), interpolation=cv2.INTER_AREA)
            rl = cv2.remap(il, m1x, m1y, cv2.INTER_LINEAR)
            rr = cv2.remap(ir, m2x, m2y, cv2.INTER_LINEAR)
            gl = cv2.cvtColor(rl, cv2.COLOR_BGR2GRAY)
            gr = cv2.cvtColor(rr, cv2.COLOR_BGR2GRAY)
            disp = sgbm.compute(gl, gr)
            dt = (time.time() - t1) * 1000

            d = disp.astype(np.float32) / 16.0
            valid = (d > 1) & (d < nd - 1)
            z = np.where(valid, fx * B / np.maximum(d, 1e-3), 0)

            # 地面滤除：用下半幅点云拟合地平面，保留高出地面 >12cm 的点
            pts = cv2.reprojectImageTo3D(d, Q)
            floor_mask = np.zeros_like(valid)
            floor_mask[int(h * 0.62):, :] = True
            fp = pts[floor_mask & valid]
            plane = None
            if fp.shape[0] > 200:
                P = fp[np.random.choice(fp.shape[0], min(3000, fp.shape[0]), replace=False)]
                nvec = None
                for _ in range(3):
                    A = np.hstack([P, np.ones((P.shape[0], 1))])
                    b = np.zeros(P.shape[0])
                    # 最小二乘拟合 ax+by+cz+d=0，加约束 |n|=1 的近似：用 SVD
                    _, _, Vt = np.linalg.svd(A, full_matrices=False)
                    nvec = Vt[-1]
                    dist = (np.hstack([P, np.ones((P.shape[0], 1))]) @ nvec) / np.linalg.norm(nvec[:3])
                    inl = np.abs(dist) < 0.05
                    if inl.sum() < 50:
                        break
                    P = P[inl]
                if nvec is not None:
                    if nvec[1] > 0:   # 法向朝上（相机系 Y 向下，地面法向应为负 Y）
                        nvec = -nvec
                    plane = nvec

            if plane is not None:
                dd = (pts @ plane[:3] + plane[3]) / np.linalg.norm(plane[:3])
                obst = valid & (dd > 0.12) & (z > 0.25) & (z < 4.0)
            else:
                obst = valid & (z > 0.25) & (z < 4.0)

            roi_z = z[int(h * 0.30):int(h * 0.90), int(w * 0.05):int(w * 0.95)]
            roi_v = obst[int(h * 0.30):int(h * 0.90), int(w * 0.05):int(w * 0.95)]
            if roi_v.any():
                vals = roi_z[roi_v]
                near = float(np.percentile(vals, 5))
                med = float(np.median(vals))
            else:
                near = med = float("nan")
            third = roi_z.shape[1] // 3
            bins = []
            for i in range(3):
                part = roi_z[:, i * third:(i + 1) * third]
                pv = roi_v[:, i * third:(i + 1) * third]
                bins.append(float(np.percentile(part[pv], 5)) if pv.any() else float("nan"))

            n += 1
            fps = n / max(1e-3, time.time() - t0)
            rec = {"n": n, "fps": round(fps, 2), "proc_ms": round(dt, 1),
                   "valid_pct": round(float(valid.mean()) * 100, 1),
                   "obst_pct": round(float(obst.mean()) * 100, 1),
                   "ground": bool(plane is not None),
                   "near_m": None if np.isnan(near) else round(near, 2),
                   "med_m": None if np.isnan(med) else round(med, 2),
                   "bins": [None if np.isnan(b) else round(b, 2) for b in bins],
                   "skew_ms": round(abs(ts_l - ts_r) / 1000.0, 1),
                   "bytes": len_l + len_r}
            print(json.dumps(rec, ensure_ascii=False), flush=True)

            if a.save_every and n % a.save_every == 0:
                dv = cv2.normalize(disp, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
                cv2.imwrite(os.path.join(a.outdir, f"disp_{n:04d}.png"),
                            cv2.applyColorMap(dv, cv2.COLORMAP_JET))
                cv2.imwrite(os.path.join(a.outdir, f"rect_{n:04d}.png"), rl)
    finally:
        try:
            sock.close()
        except Exception:
            pass
        try:
            p.kill()
        except Exception:
            pass
        if not a.direct:
            subprocess.run(["adb", "-s", a.device, "forward", "--remove", f"tcp:{local_port}"],
                           capture_output=True)
    print(f"[rt] frames={n} avg_fps={n/max(1e-3,(time.time()-t0)):.2f}")


if __name__ == "__main__":
    main()
