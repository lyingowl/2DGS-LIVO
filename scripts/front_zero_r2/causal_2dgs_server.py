#!/usr/bin/env python3
"""Lockstep causal 2DGS depth/alpha prior server for FRONT-ZERO-R2 (`<= 120` lines/fn)."""
from __future__ import annotations

import argparse
from collections import deque
import json
from pathlib import Path
import signal
import socket
import struct
import sys
import time
from types import SimpleNamespace
from typing import Any, Dict, Optional, Set, Tuple

import cv2
import numpy as np
import torch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from gaussian_renderer import render
from scene.cameras import Camera
from scene.gaussian_model import GaussianModel
from utils.cred_dynamic import CredibilityConfig, DynamicCredibilityEstimator
from utils.graphics_utils import BasicPointCloud, focal2fov

QUERY_REQ_FMT = "<BQ9d3d"
QUERY_RESP_FMT = "<Bii4d"
UPDATE_REQ_FMT = "<BQ9d3dIiii"


def recv_exact(conn: socket.socket, n: int) -> bytes:
    """Receive exact byte count or raise EOFError."""
    buf = bytearray()
    while len(buf) < n:
        chunk = conn.recv(n - len(buf))
        if not chunk:
            raise EOFError("socket closed during recv")
        buf.extend(chunk)
    return bytes(buf)


def build_profile(profile: str) -> Dict[str, Any]:
    """Return target pinhole intrinsics and optional fisheye rectification maps."""
    if profile == "m3dgr":
        w, h = 320, 240
        fx, fy, cx, cy = 303.89886474609, 303.917633066405, 164.39886474609, 122.76660919189
        map1, map2 = None, None
    elif profile == "oxford":
        w, h = 360, 270
        k_in = np.array([[699.3743, 0.0, 712.8730], [0.0, 698.0469, 559.5695], [0.0, 0.0, 1.0]], dtype=np.float64)
        d_in = np.array([-0.04128087844961968, 0.0006219036160906912, -0.0009998671538287006, -8.250639409450494e-05], dtype=np.float64)
        fx, fy, cx, cy = 699.3743 / 4.0, 698.0469 / 4.0, 180.0, 135.0
        k_out = np.array([[fx, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]], dtype=np.float64)
        map1, map2 = cv2.fisheye.initUndistortRectifyMap(k_in, d_in, np.eye(3), k_out, (w, h), cv2.CV_32FC1)
    else:
        raise ValueError(f"Unsupported profile: {profile!r}")
    k_mat = np.array([[fx, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]], dtype=np.float64)
    return dict(
        profile=profile, width=w, height=h, fx=fx, fy=fy, cx=cx, cy=cy, K=k_mat,
        fovx=float(focal2fov(fx, w)), fovy=float(focal2fov(fy, h)),
        intrinsics=dict(fx=fx, fy=fy, cx=cx, cy=cy, width=w, height=h),
        map1=map1, map2=map2,
    )


def make_opt_args() -> SimpleNamespace:
    return SimpleNamespace(
        position_lr_init=0.00016, position_lr_final=0.000016, position_lr_delay_mult=0.01,
        position_lr_max_steps=30000, feature_lr=0.0025, opacity_lr=0.05, scaling_lr=0.005,
        rotation_lr=0.001, percent_dense=0.01, slam_scale_clamp=True, slam_scale_clamp_max_m=0.15,
        slam_extend_init_opacity=0.40,
    )


def project_sparse_depth_and_colors(
    pts_w: np.ndarray, r_cw: np.ndarray, p_cw: np.ndarray, rgb_u8: np.ndarray, prof: Dict[str, Any]
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Project world points into target pinhole camera to produce depth map, pixel coords, and colors."""
    h, w = prof["height"], prof["width"]
    depth = np.zeros((h, w), dtype=np.float32)
    if len(pts_w) == 0:
        return depth, np.empty((0,), dtype=bool), np.empty((0, 2), dtype=np.int64), np.empty((0, 3), dtype=np.float32)
    pts_c = pts_w.astype(np.float64) @ r_cw.T + p_cw.reshape(1, 3)
    z = pts_c[:, 2]
    u = np.rint(prof["fx"] * pts_c[:, 0] / np.maximum(z, 1e-6) + prof["cx"]).astype(np.int64)
    v = np.rint(prof["fy"] * pts_c[:, 1] / np.maximum(z, 1e-6) + prof["cy"]).astype(np.int64)
    valid = (z > 0.25) & (z < 60.0) & (u >= 0) & (u < w) & (v >= 0) & (v < h)
    colors = np.full((len(pts_w), 3), 0.5, dtype=np.float32)
    if valid.any():
        uv_idx = np.flatnonzero(valid)
        order = np.argsort(z[uv_idx], kind="stable")
        for idx in uv_idx[order[::-1]]:
            depth[v[idx], u[idx]] = float(z[idx])
        colors[valid] = rgb_u8[v[valid], u[valid]].astype(np.float32) / 255.0
    uv = np.column_stack([u, v])
    return depth, valid, uv, colors


class Causal2DGSPriorServer:
    """Strictly causal incremental 2DGS mapper and renderer under 6 GB VRAM."""

    def __init__(self, prof: Dict[str, Any], max_gaussians: int = 120000, train_steps: int = 8) -> None:
        self.prof = prof
        self.max_gaussians = int(max_gaussians)
        self.train_steps = int(train_steps)
        self.pipe = SimpleNamespace(convert_SHs_python=False, compute_cov3D_python=False, depth_ratio=0.0, debug=False)
        self.opt = make_opt_args()
        self.bg = torch.zeros(3, dtype=torch.float32, device="cuda")
        self.gaussians = GaussianModel(sh_degree=1)
        self.bootstrapped = False
        self.occupied_voxels: Set[Tuple[int, int, int]] = set()
        self.kf_pool: deque = deque(maxlen=24)
        self.anchor_kfs: list = []
        self.cred = DynamicCredibilityEstimator(CredibilityConfig(flow_backend="dis_ultrafast", flow_scale=0.5))
        self.prev_kf_rgb: Optional[np.ndarray] = None
        self.prev_kf_w2c: Optional[np.ndarray] = None
        self.prev_kf_ns: Optional[int] = None
        self.last_trained_stamp_ns: int = -1
        self.causal_violations: int = 0
        self.query_count: int = 0
        self.query_valid_count: int = 0
        self.update_count: int = 0
        self.kf_admitted_count: int = 0
        self.query_ms_list: list = []
        self.update_ms_list: list = []
        self.alpha_p50_list: list = []
        self.alpha_p90_list: list = []
        self.opt_step_idx: int = 0
        self._buf_pts: list = []
        self._buf_cols: list = []

    def _preprocess_bgr(self, img_bgr: np.ndarray) -> np.ndarray:
        if self.prof["map1"] is not None:
            rect = cv2.remap(img_bgr, self.prof["map1"], self.prof["map2"], cv2.INTER_LINEAR)
        elif img_bgr.shape[1] != self.prof["width"] or img_bgr.shape[0] != self.prof["height"]:
            rect = cv2.resize(img_bgr, (self.prof["width"], self.prof["height"]), interpolation=cv2.INTER_AREA)
        else:
            rect = img_bgr
        return cv2.cvtColor(rect, cv2.COLOR_BGR2RGB)

    def _make_camera(self, r_cw: np.ndarray, p_cw: np.ndarray, rgb_u8: Optional[np.ndarray], uid: int) -> Camera:
        if rgb_u8 is None:
            img_t = torch.zeros((3, self.prof["height"], self.prof["width"]), dtype=torch.float32)
        else:
            img_t = torch.from_numpy(rgb_u8.astype(np.float32) / 255.0).permute(2, 0, 1).contiguous()
        return Camera(
            colmap_id=uid, R=r_cw.T, T=p_cw, FoVx=self.prof["fovx"], FoVy=self.prof["fovy"],
            image=img_t, gt_alpha_mask=None, image_name=f"kf_{uid}", uid=uid,
            data_device="cuda", intrinsics=self.prof["intrinsics"],
        )

    def query(self, stamp_ns: int, r_cw: np.ndarray, p_cw: np.ndarray) -> Tuple[int, Optional[np.ndarray], Optional[np.ndarray]]:
        t0 = time.perf_counter()
        self.query_count += 1
        if stamp_ns <= self.last_trained_stamp_ns:
            self.causal_violations += 1
            raise RuntimeError(f"Causality violation: query {stamp_ns} <= last_trained {self.last_trained_stamp_ns}")
        if (not self.bootstrapped) or self.kf_admitted_count < 5 or int(self.gaussians.get_xyz.shape[0]) < 500:
            self.query_ms_list.append((time.perf_counter() - t0) * 1e3)
            return 0, None, None
        cam = self._make_camera(r_cw, p_cw, None, self.query_count)
        with torch.no_grad():
            out = render(cam, self.gaussians, self.pipe, self.bg)
            depth = out["surf_depth"].squeeze(0).detach().cpu().numpy().astype(np.float32)
            alpha = out["rend_alpha"].squeeze(0).detach().cpu().numpy().astype(np.float32)
        self.query_valid_count += 1
        self.alpha_p50_list.append(float(np.percentile(alpha, 50)))
        self.alpha_p90_list.append(float(np.percentile(alpha, 90)))
        self.query_ms_list.append((time.perf_counter() - t0) * 1e3)
        return 1, np.ascontiguousarray(depth), np.ascontiguousarray(alpha)

    def _should_admit_kf(self, stamp_ns: int, w2c: np.ndarray) -> bool:
        if self.prev_kf_w2c is None or self.kf_admitted_count < 8:
            return True
        dt_s = float(stamp_ns - int(self.prev_kf_ns or 0)) / 1e9
        if dt_s >= 0.35:
            return True
        c_prev = -self.prev_kf_w2c[:3, :3].T @ self.prev_kf_w2c[:3, 3]
        c_cur = -w2c[:3, :3].T @ w2c[:3, 3]
        if float(np.linalg.norm(c_cur - c_prev)) >= 0.20:
            return True
        d_rot = self.prev_kf_w2c[:3, :3] @ w2c[:3, :3].T
        cos_a = max(-1.0, min(1.0, 0.5 * (float(np.trace(d_rot)) - 1.0)))
        return bool(np.degrees(np.arccos(cos_a)) >= 6.0)

    def _filter_novel_static_points(
        self, pts_w: np.ndarray, valid: np.ndarray, uv: np.ndarray, colors: np.ndarray, q_hat: Optional[np.ndarray]
    ) -> Tuple[np.ndarray, np.ndarray]:
        if len(pts_w) == 0:
            return pts_w, colors
        keep_idx = []
        vox = np.floor(pts_w / 0.08).astype(np.int64)
        for i in range(len(pts_w)):
            if q_hat is not None and valid[i]:
                if float(q_hat[uv[i, 1], uv[i, 0]]) < 0.45:
                    continue
            key = (int(vox[i, 0]), int(vox[i, 1]), int(vox[i, 2]))
            if key not in self.occupied_voxels:
                self.occupied_voxels.add(key)
                keep_idx.append(i)
                if len(keep_idx) >= 1500:
                    break
        if not keep_idx:
            return np.empty((0, 3), dtype=np.float32), np.empty((0, 3), dtype=np.float32)
        idx = np.asarray(keep_idx, dtype=np.int64)
        return pts_w[idx], colors[idx]

    def _maybe_prune_to_budget(self) -> None:
        if not self.bootstrapped:
            return
        n_cur = int(self.gaussians.get_xyz.shape[0])
        if n_cur <= self.max_gaussians:
            return
        with torch.no_grad():
            opac = self.gaussians.get_opacity.squeeze(-1)
            k_drop = n_cur - int(self.max_gaussians * 0.9)
            thresh = torch.kthvalue(opac, min(k_drop, n_cur - 1)).values
            mask = opac <= thresh
            if bool(mask.any()) and int((~mask).sum()) >= 500:
                self.gaussians.prune_points(mask)

    def _train_steps(self) -> None:
        if not self.bootstrapped or not self.kf_pool:
            return
        pool = list(self.kf_pool)
        rng = np.random.default_rng(self.kf_admitted_count)
        for _ in range(self.train_steps):
            if self.anchor_kfs and len(pool) > 4 and rng.random() < 0.25:
                cam, w_t = self.anchor_kfs[int(rng.integers(0, len(self.anchor_kfs)))]
            else:
                cam, w_t = pool[int(rng.integers(0, len(pool)))]
            gt = cam.original_image.to("cuda", non_blocking=True)
            out = render(cam, self.gaussians, self.pipe, self.bg)
            l1_map = torch.abs(out["render"] - gt).mean(dim=0)
            loss = (l1_map * w_t).mean() + 0.02 * out["rend_dist"].mean()
            loss.backward()
            with torch.no_grad():
                self.opt_step_idx += 1
                self.gaussians.update_learning_rate(min(self.opt_step_idx, 30000))
                self.gaussians.optimizer.step()
                self.gaussians.optimizer.zero_grad(set_to_none=True)

    def update(self, stamp_ns: int, r_cw: np.ndarray, p_cw: np.ndarray, pts_w: np.ndarray, img_bgr: np.ndarray) -> None:
        t0 = time.perf_counter()
        self.update_count += 1
        w2c = np.eye(4, dtype=np.float64)
        w2c[:3, :3] = r_cw
        w2c[:3, 3] = p_cw
        if not self._should_admit_kf(stamp_ns, w2c):
            self.last_trained_stamp_ns = max(self.last_trained_stamp_ns, int(stamp_ns))
            self.update_ms_list.append((time.perf_counter() - t0) * 1e3)
            return
        rgb_u8 = self._preprocess_bgr(img_bgr)
        depth_sp, valid, uv, colors = project_sparse_depth_and_colors(pts_w, r_cw, p_cw, rgb_u8, self.prof)
        q_hat = None
        if self.prev_kf_rgb is not None and self.prev_kf_w2c is not None:
            dt_ms = max(10.0, float(stamp_ns - int(self.prev_kf_ns or 0)) / 1e6)
            res = self.cred.process_frame(rgb_u8, self.prev_kf_rgb, depth_sp, w2c, self.prev_kf_w2c, self.prof["K"], dt_prev_ms=dt_ms, curr_ns=stamp_ns, record_timing=False)
            q_hat = res["q_static"]
        new_pts, new_cols = self._filter_novel_static_points(pts_w, valid, uv, colors, q_hat)
        if not self.bootstrapped:
            if len(new_pts):
                self._buf_pts.append(new_pts)
                self._buf_cols.append(new_cols)
            tot_pts = sum(len(x) for x in self._buf_pts)
            if tot_pts >= 500:
                all_p = np.concatenate(self._buf_pts, axis=0)
                all_c = np.concatenate(self._buf_cols, axis=0)
                self._buf_pts.clear()
                self._buf_cols.clear()
                pcd = BasicPointCloud(points=all_p, colors=all_c, normals=np.zeros_like(all_p))
                self.gaussians.create_from_pcd(pcd, spatial_lr_scale=5.0, scale_multiplier=1.0, max_birth_scale=0.15)
                self.gaussians.training_setup(self.opt)
                self.gaussians.active_sh_degree = 1
                self.bootstrapped = True
        elif len(new_pts):
            self._maybe_prune_to_budget()
            if int(self.gaussians.get_xyz.shape[0]) < self.max_gaussians:
                pcd = BasicPointCloud(points=new_pts, colors=new_cols, normals=np.zeros_like(new_pts))
                self.gaussians.extend_xyz(pcd, spatial_lr_scale=5.0, training_args=self.opt)
        w_np = np.ones((self.prof["height"], self.prof["width"]), dtype=np.float32) if q_hat is None else np.clip(q_hat, 0.05, 1.0).astype(np.float32)
        w_t = torch.from_numpy(w_np).to("cuda")
        cam = self._make_camera(r_cw, p_cw, rgb_u8, self.kf_admitted_count)
        self.kf_pool.append((cam, w_t))
        if len(self.anchor_kfs) < 8 and self.kf_admitted_count % 3 == 0:
            self.anchor_kfs.append((cam, w_t))
        self.kf_admitted_count += 1
        self._train_steps()
        self.prev_kf_rgb = rgb_u8
        self.prev_kf_w2c = w2c
        self.prev_kf_ns = int(stamp_ns)
        self.last_trained_stamp_ns = max(self.last_trained_stamp_ns, int(stamp_ns))
        self.update_ms_list.append((time.perf_counter() - t0) * 1e3)

    def stats(self) -> Dict[str, Any]:
        peak_mib = float(torch.cuda.max_memory_allocated() / 1048576.0) if torch.cuda.is_available() else 0.0
        n_gs = int(self.gaussians.get_xyz.shape[0]) if self.bootstrapped else 0
        return dict(
            profile=self.prof["profile"],
            bootstrapped=self.bootstrapped,
            num_gaussians=n_gs,
            peak_vram_mib=round(peak_mib, 2),
            causal_violations=int(self.causal_violations),
            query_count=int(self.query_count),
            query_valid_count=int(self.query_valid_count),
            update_count=int(self.update_count),
            kf_admitted_count=int(self.kf_admitted_count),
            query_p50_ms=float(np.percentile(self.query_ms_list, 50)) if self.query_ms_list else 0.0,
            query_p95_ms=float(np.percentile(self.query_ms_list, 95)) if self.query_ms_list else 0.0,
            update_p50_ms=float(np.percentile(self.update_ms_list, 50)) if self.update_ms_list else 0.0,
            update_p95_ms=float(np.percentile(self.update_ms_list, 95)) if self.update_ms_list else 0.0,
            alpha_p50=float(np.median(self.alpha_p50_list)) if self.alpha_p50_list else 0.0,
            alpha_p90=float(np.median(self.alpha_p90_list)) if self.alpha_p90_list else 0.0,
        )


def handle_connection(conn: socket.socket, server: Causal2DGSPriorServer) -> None:
    """Serve lockstep QUERY / UPDATE frames until client disconnects."""
    while True:
        hdr1 = conn.recv(1)
        if not hdr1:
            return
        op = hdr1.decode("ascii", errors="ignore")
        if op == "Q":
            rest = recv_exact(conn, struct.calcsize(QUERY_REQ_FMT) - 1)
            _, stamp_ns, *vals = struct.unpack(QUERY_REQ_FMT, hdr1 + rest)
            r_cw = np.array(vals[:9], dtype=np.float64).reshape(3, 3)
            p_cw = np.array(vals[9:], dtype=np.float64)
            valid, depth, alpha = server.query(int(stamp_ns), r_cw, p_cw)
            prof = server.prof
            meta = struct.pack(QUERY_RESP_FMT, valid, prof["width"], prof["height"], prof["fx"], prof["fy"], prof["cx"], prof["cy"])
            conn.sendall(meta)
            if valid:
                conn.sendall(depth.tobytes())
                conn.sendall(alpha.tobytes())
        elif op == "U":
            rest = recv_exact(conn, struct.calcsize(UPDATE_REQ_FMT) - 1)
            unpacked = struct.unpack(UPDATE_REQ_FMT, hdr1 + rest)
            stamp_ns = int(unpacked[1])
            r_cw = np.array(unpacked[2:11], dtype=np.float64).reshape(3, 3)
            p_cw = np.array(unpacked[11:14], dtype=np.float64)
            n_pts, w, h, c = int(unpacked[14]), int(unpacked[15]), int(unpacked[16]), int(unpacked[17])
            pts_raw = recv_exact(conn, n_pts * 3 * 4) if n_pts > 0 else b""
            img_raw = recv_exact(conn, w * h * c) if (w * h * c) > 0 else b""
            pts_w = np.frombuffer(pts_raw, dtype=np.float32).reshape(n_pts, 3).copy() if n_pts > 0 else np.empty((0, 3), dtype=np.float32)
            img_bgr = np.frombuffer(img_raw, dtype=np.uint8).reshape(h, w, c).copy() if (w * h * c) > 0 else np.zeros((h, w, 3), dtype=np.uint8)
            server.update(stamp_ns, r_cw, p_cw, pts_w, img_bgr)
            conn.sendall(b"K")
        else:
            raise ValueError(f"Unknown opcode {hdr1!r}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Causal lockstep 2DGS prior server for FRONT-ZERO-R2")
    parser.add_argument("--socket", required=True)
    parser.add_argument("--profile", choices=("m3dgr", "oxford"), required=True)
    parser.add_argument("--stats_out", required=True)
    parser.add_argument("--max_gaussians", type=int, default=120000)
    parser.add_argument("--train_steps", type=int, default=8)
    args = parser.parse_args()

    def _on_term(_signum: int, _frame: Any) -> None:
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, _on_term)

    sock_path = Path(args.socket)
    sock_path.parent.mkdir(parents=True, exist_ok=True)
    if sock_path.exists():
        sock_path.unlink()
    torch.cuda.reset_peak_memory_stats()
    server = Causal2DGSPriorServer(build_profile(args.profile), max_gaussians=args.max_gaussians, train_steps=args.train_steps)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(sock_path))
    srv.listen(1)
    srv.settimeout(1.0)
    Path(args.stats_out).with_suffix(".ready").write_text("ready\n")
    try:
        while True:
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            with conn:
                handle_connection(conn, server)
            break
    finally:
        srv.close()
        if sock_path.exists():
            sock_path.unlink()
        Path(args.stats_out).write_text(json.dumps(server.stats(), indent=2) + "\n")


if __name__ == "__main__":
    main()
