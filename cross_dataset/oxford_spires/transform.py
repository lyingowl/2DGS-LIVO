"""Small similarity-transform utilities used by the CROSS-D1 coordinate gate."""
from __future__ import annotations

import numpy as np


def umeyama(src: np.ndarray, dst: np.ndarray, with_scale: bool = True):
    """Least-squares similarity mapping src -> dst (Umeyama 1991).

    Returns (s, R, t) with dst ~= s*R@src + t.
    """
    src = np.asarray(src, dtype=np.float64)
    dst = np.asarray(dst, dtype=np.float64)
    assert src.shape == dst.shape and src.shape[1] == 3
    n = len(src)
    mu_s = src.mean(0)
    mu_d = dst.mean(0)
    xs = src - mu_s
    xd = dst - mu_d
    cov = (xd.T @ xs) / n
    U, D, Vt = np.linalg.svd(cov)
    S = np.eye(3)
    if np.linalg.det(U) * np.linalg.det(Vt) < 0:
        S[2, 2] = -1
    R = U @ S @ Vt
    var_s = (xs ** 2).sum() / n
    s = float(np.trace(np.diag(D) @ S) / var_s) if with_scale else 1.0
    t = mu_d - s * R @ mu_s
    return s, R, t


def apply_sim3(s, R, t, p):
    p = np.asarray(p, dtype=np.float64)
    return s * (p @ R.T) + t


def pose_centers(T):
    T = np.asarray(T, dtype=np.float64)
    return T[..., :3, 3]


def align_poses(T_src, T_dst, with_scale: bool = True):
    """Fit s,R,t from source camera poses to destination poses.

    Translation uses camera centres; rotation uses the mean relative rotation
    ``R_dst @ R_src.T`` (robust only when the rotation is genuinely common).
    """
    T_src = np.asarray(T_src, dtype=np.float64)
    T_dst = np.asarray(T_dst, dtype=np.float64)
    s, R, t = umeyama(pose_centers(T_src), pose_centers(T_dst), with_scale=with_scale)
    rel = np.einsum("nij,nkj->nik", T_dst[:, :3, :3], T_src[:, :3, :3])
    # project the mean relative rotation back onto SO(3)
    U, _, Vt = np.linalg.svd(rel.mean(0))
    Rr = U @ Vt
    if np.linalg.det(Rr) < 0:
        U[:, -1] *= -1
        Rr = U @ Vt
    return {"scale": s, "R_translation": R, "t": t, "R_rotation_mean": Rr}


def transform_pose(T_src, s, R, t):
    """Apply the similarity to camera-to-world poses."""
    T_src = np.asarray(T_src, dtype=np.float64)
    out = np.tile(np.eye(4), (len(T_src), 1, 1))
    out[:, :3, :3] = np.einsum("ij,njk->nik", R, T_src[:, :3, :3])
    out[:, :3, 3] = s * (T_src[:, :3, 3] @ R.T) + t
    return out
