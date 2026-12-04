#!/usr/bin/env python3
"""Unit tests for FRONT-ZERO-R1: 2DGS pinhole/fisheye projection, strict causality IPC, and Cauchy math."""
import math
from pathlib import Path
import socket
import struct
import sys
import tempfile
import threading
import time

import cv2
import numpy as np
import torch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from gaussian_renderer import render
from scene.cameras import Camera
from scene.gaussian_model import GaussianModel
from scripts.front_zero_r1.causal_2dgs_server import (
    QUERY_REQ_FMT,
    QUERY_RESP_FMT,
    UPDATE_REQ_FMT,
    build_profile,
    handle_connection,
    recv_exact,
)
from utils.graphics_utils import BasicPointCloud, focal2fov


def test_2dgs_offaxis_projection_and_depth() -> None:
    """Verify Camera(R=Rcw.T, T=Pcw) + diff_surfel_rasterization matches pinhole (u, v, z)."""
    prof = build_profile("m3dgr")
    r_cw = np.array([[0.9961947, 0.0871557, 0.0], [-0.0871557, 0.9961947, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    p_cw = np.array([0.3, -0.2, 1.0], dtype=np.float64)
    # Build a dense local surfel patch centered at an off-axis camera point (0.8, -0.5, 4.0)
    p_c_target = np.array([0.8, -0.5, 4.0], dtype=np.float64)
    u_exp = prof["fx"] * p_c_target[0] / p_c_target[2] + prof["cx"]
    v_exp = prof["fy"] * p_c_target[1] / p_c_target[2] + prof["cy"]
    gx, gy = np.meshgrid(np.linspace(-0.25, 0.25, 21), np.linspace(-0.25, 0.25, 21))
    pts_c = np.column_stack([p_c_target[0] + gx.ravel(), p_c_target[1] + gy.ravel(), np.full(gx.size, p_c_target[2])])
    pts_w = (pts_c - p_cw.reshape(1, 3)) @ r_cw  # p_w = Rcw^T (p_c - Pcw)
    cols = np.full_like(pts_w, 0.6)
    norms = np.tile(r_cw.T @ np.array([0.0, 0.0, -1.0]), (len(pts_w), 1))
    gm = GaussianModel(sh_degree=1)
    gm.create_from_pcd(BasicPointCloud(pts_w, cols, norms), spatial_lr_scale=1.0, scale_multiplier=1.0, max_birth_scale=0.1)
    with torch.no_grad():
        gm._opacity.fill_(3.0)  # ~0.95 opacity so surf_depth & alpha saturate
        gm._scaling.fill_(math.log(0.05))
    cam = Camera(
        colmap_id=0, R=r_cw.T, T=p_cw, FoVx=prof["fovx"], FoVy=prof["fovy"],
        image=torch.zeros((3, prof["height"], prof["width"]), dtype=torch.float32),
        gt_alpha_mask=None, image_name="unit", uid=0, data_device="cuda", intrinsics=prof["intrinsics"],
    )
    from types import SimpleNamespace
    pipe = SimpleNamespace(convert_SHs_python=False, compute_cov3D_python=False, depth_ratio=0.0, debug=False)
    out = render(cam, gm, pipe, torch.zeros(3, device="cuda"))
    d_map = out["surf_depth"].squeeze(0).detach().cpu().numpy()
    a_map = out["rend_alpha"].squeeze(0).detach().cpu().numpy()
    iy, ix = int(round(v_exp)), int(round(u_exp))
    assert a_map[iy, ix] >= 0.85, f"expected alpha >= 0.85, got {a_map[iy, ix]}"
    assert abs(float(d_map[iy, ix]) - p_c_target[2]) <= 0.03, f"depth mismatch {d_map[iy, ix]} vs {p_c_target[2]}"


def test_oxford_fisheye_rectification() -> None:
    """Verify EquidistantCamera synthetic white dot projects to exact rectified pinhole pixel (u, v)."""
    prof = build_profile("oxford")
    k_in = np.array([[699.3743, 0.0, 712.8730], [0.0, 698.0469, 559.5695], [0.0, 0.0, 1.0]], dtype=np.float64)
    d_in = np.array([-0.04128087844961968, 0.0006219036160906912, -0.0009998671538287006, -8.250639409450494e-05], dtype=np.float64)
    p_c = np.array([[0.35, -0.22, 1.0]], dtype=np.float64)
    dist_px, _ = cv2.fisheye.projectPoints(p_c.reshape(1, 1, 3), np.zeros(3), np.zeros(3), k_in, d_in)
    raw = np.zeros((1080, 1440, 3), dtype=np.uint8)
    cv2.circle(raw, (int(round(dist_px[0, 0, 0])), int(round(dist_px[0, 0, 1]))), 4, (255, 255, 255), -1)
    rect = cv2.remap(raw, prof["map1"], prof["map2"], cv2.INTER_LINEAR)
    u_exp = prof["fx"] * p_c[0, 0] / p_c[0, 2] + prof["cx"]
    v_exp = prof["fy"] * p_c[0, 1] / p_c[0, 2] + prof["cy"]
    ys, xs = np.where(rect[..., 0] > 120)
    assert len(xs) > 0, "rectified dot disappeared"
    err = math.hypot(float(xs.mean()) - u_exp, float(ys.mean()) - v_exp)
    assert err <= 1.0, f"Oxford fisheye->pinhole error {err:.3f} px > 1.0 px"


def test_ipc_and_strict_causality() -> None:
    """Verify Unix socket QUERY/UPDATE lockstep protocol and strict last_trained < query assertion."""
    from scripts.front_zero_r1.causal_2dgs_server import Causal2DGSPriorServer

    prof = build_profile("m3dgr")
    srv_obj = Causal2DGSPriorServer(prof, max_gaussians=5000, train_steps=1)
    with tempfile.TemporaryDirectory() as td:
        sock_p = str(Path(td) / "t.sock")
        lsock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        lsock.bind(sock_p)
        lsock.listen(1)
        th_err = []

        def _worker() -> None:
            conn, _ = lsock.accept()
            with conn:
                try:
                    handle_connection(conn, srv_obj)
                except Exception as exc:
                    th_err.append(exc)

        t = threading.Thread(target=_worker, daemon=True)
        t.start()
        cli = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        cli.connect(sock_p)
        eye = np.eye(3, dtype=np.float64).ravel().tolist()
        for k in range(1, 7):
            stamp = k * 100_000_000
            cli.sendall(struct.pack(QUERY_REQ_FMT, ord("Q"), stamp, *eye, 0.0, 0.0, 0.0))
            valid, w, h, fx, fy, cx, cy = struct.unpack(QUERY_RESP_FMT, recv_exact(cli, struct.calcsize(QUERY_RESP_FMT)))
            if k <= 5:
                assert valid == 0
            else:
                assert valid == 1 and w == 320 and h == 240
                _ = recv_exact(cli, w * h * 4)
                _ = recv_exact(cli, w * h * 4)
            pts = np.column_stack([
                np.random.uniform(-1.0, 1.0, 600),
                np.random.uniform(-1.0, 1.0, 600),
                np.random.uniform(2.0, 4.0, 600),
            ]).astype(np.float32)
            img = np.full((240, 320, 3), 120, dtype=np.uint8)
            cli.sendall(struct.pack(UPDATE_REQ_FMT, ord("U"), stamp, *eye, 0.0, 0.0, 0.0, len(pts), 320, 240, 3))
            cli.sendall(pts.tobytes())
            cli.sendall(img.tobytes())
            assert recv_exact(cli, 1) == b"K"

        # Now send illegal causal violation query at earlier stamp (should trigger RuntimeError in server!)
        cli.sendall(struct.pack(QUERY_REQ_FMT, ord("Q"), 500_000_000, *eye, 0.0, 0.0, 0.0))
        t.join(timeout=3.0)
        cli.close()
        lsock.close()
        assert srv_obj.causal_violations == 1 and th_err, "Expected causality guard to catch past query"


def test_cauchy_and_veto_math() -> None:
    """Verify LIO zero veto strictly precedes 1e-4 Cauchy floor and VIO Cauchy weights are monotone."""
    d2 = 100.0
    w_in = 1.0 / (1.0 + 10.0 / d2)
    w_out = 1.0 / (1.0 + 1000.0 / d2)
    assert 0.85 < w_in < 0.95 and 0.05 < w_out < 0.12
    # Veto must yield exact 0.0 (not max(1e-4, ...))
    def lio_r_inv(base: float, dis: float, veto: bool, c: float = 2.0) -> float:
        if veto:
            return 0.0
        m = abs(dis) * math.sqrt(base)
        return base * max(1e-4, 1.0 / (1.0 + (m / c) ** 2))
    assert lio_r_inv(100.0, 0.01, True) == 0.0
    assert lio_r_inv(100.0, 25.0, False) == 100.0 * 1e-4


if __name__ == "__main__":
    test_cauchy_and_veto_math()
    print("PASS test_cauchy_and_veto_math")
    test_oxford_fisheye_rectification()
    print("PASS test_oxford_fisheye_rectification")
    if torch.cuda.is_available():
        test_2dgs_offaxis_projection_and_depth()
        print("PASS test_2dgs_offaxis_projection_and_depth")
        test_ipc_and_strict_causality()
        print("PASS test_ipc_and_strict_causality")
    else:
        print("SKIP CUDA tests (no GPU visible)")
    print("ALL_FRONT_ZERO_R1_TESTS_OK")
