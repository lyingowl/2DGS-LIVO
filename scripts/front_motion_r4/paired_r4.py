"""FRONT-MOTION-R4 dual-horizon, unblocked-2D, z^2-scaled, adaptive-background frontend gate."""
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from scripts.front_motion_r1.motion import K, gray, tracks
from scripts.front_motion_r2.paired import pairs as _pairs_r2
from scripts.front_motion_r3.paired_compare import local_depth_ptp, spatial_stats


@dataclass(frozen=True)
class R4Config:
    """Four binary preregistered toggles for factorial evaluation."""

    U: bool = True  # Unblock two=True when axial falls back
    A: bool = True  # Adaptive 20x20 -> 10x10 -> spaced PnP bg + cells_8x6 >= 3 guard
    Z: bool = True  # Physics z^2 axial threshold + dt-scaled fg censoring
    H: bool = True  # Causal H2 (dk=9, 3-hop chain + endpoint PnP) OR R4

    @property
    def tag(self) -> str:
        return f"U{int(self.U)}A{int(self.A)}Z{int(self.Z)}H{int(self.H)}"


def _lookup_depth_pts(
    pts_cur: np.ndarray, pts_dest: np.ndarray, depth: np.ndarray
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Attach median 5x5 current depth in 0.3..12.0 m to tracked 2D pairs."""
    orig, dest, cloud = [], [], []
    h, w = depth.shape[:2]
    for (u, v), (x, y) in zip(pts_cur, pts_dest):
        if not (0 <= x < 320 and 0 <= y < 240):
            continue
        a, b = int(2 * u), int(2 * v)
        patch = depth[max(0, b - 2) : min(h, b + 3), max(0, a - 2) : min(w, a + 3)]
        valid = patch[(patch >= 300) & (patch <= 12000)]
        if valid.size < 5:
            continue
        z = float(np.median(valid)) * 0.001
        orig.append((float(u), float(v)))
        dest.append((float(x), float(y)))
        cloud.append(((u - K[0, 2]) * z / K[0, 0], (v - K[1, 2]) * z / K[1, 1], z))
    if not orig:
        return np.empty((0, 2)), np.empty((0, 2)), np.empty((0, 3))
    return (
        np.array(orig, dtype=np.float64),
        np.array(dest, dtype=np.float64),
        np.array(cloud, dtype=np.float64),
    )


def _forward_fb_hop(
    img_a: np.ndarray, img_b: np.ndarray, pts: np.ndarray, fb_max: float = 1.0
) -> Tuple[np.ndarray, np.ndarray]:
    lk = dict(winSize=(21, 21), maxLevel=3)
    nxt, ok1, _ = cv2.calcOpticalFlowPyrLK(img_a, img_b, pts, None, **lk)
    bak, ok2, _ = cv2.calcOpticalFlowPyrLK(img_b, img_a, nxt, None, **lk)
    inb = (nxt[:, 0, 0] >= 0) & (nxt[:, 0, 0] < 320) & (nxt[:, 0, 1] >= 0) & (nxt[:, 0, 1] < 240)
    fb = np.linalg.norm((bak - pts)[:, 0], axis=1)
    keep = (ok1.ravel() > 0) & (ok2.ravel() > 0) & inb & (fb <= fb_max)
    return nxt, keep


def _reverse_lk_hop(img_a: np.ndarray, img_b: np.ndarray, pts: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    lk = dict(winSize=(21, 21), maxLevel=3)
    nxt, ok, _ = cv2.calcOpticalFlowPyrLK(img_a, img_b, pts, None, **lk)
    inb = (nxt[:, 0, 0] >= 0) & (nxt[:, 0, 0] < 320) & (nxt[:, 0, 1] >= 0) & (nxt[:, 0, 1] < 240)
    return nxt, (ok.ravel() > 0) & inb


def chain_track_pixels(
    imgs: List[np.ndarray], seed_xy: np.ndarray, fb_hop: float = 1.0, rt_max: float = 1.5
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, Dict[str, int]]:
    """Run 3-hop forward LK with per-hop FB check plus 3-hop reverse closed-loop check."""
    if len(imgs) < 4 or seed_xy.size == 0:
        return np.empty((0, 2)), np.empty((0, 2)), np.empty((0,), dtype=int), dict(
            seeds=int(len(seed_xy)), survived_fwd=0, survived_rt=0
        )
    idx_alive = np.arange(len(seed_xy), dtype=int)
    pts = seed_xy.reshape(-1, 1, 2).astype(np.float32)
    cur0 = pts.copy()
    for a, b in ((imgs[0], imgs[1]), (imgs[1], imgs[2]), (imgs[2], imgs[3])):
        if len(pts) == 0:
            break
        nxt, keep = _forward_fb_hop(a, b, pts, fb_max=fb_hop)
        pts = nxt[keep]
        idx_alive = idx_alive[keep]
    survived_fwd = int(len(pts))
    end_pts = pts.copy()
    back_pts = pts.copy()
    for a, b in ((imgs[3], imgs[2]), (imgs[2], imgs[1]), (imgs[1], imgs[0])):
        if len(back_pts) == 0:
            break
        nxt, keep = _reverse_lk_hop(a, b, back_pts)
        back_pts = nxt[keep]
        end_pts = end_pts[keep]
        idx_alive = idx_alive[keep]
    if len(back_pts) > 0:
        rt = np.linalg.norm((back_pts - cur0[idx_alive])[:, 0], axis=1)
        keep_rt = rt <= rt_max
        end_pts = end_pts[keep_rt]
        idx_alive = idx_alive[keep_rt]
    survived_rt = int(len(idx_alive))
    orig_uv = cur0[idx_alive, 0].astype(np.float64) if survived_rt else np.empty((0, 2))
    dest_xy = end_pts[:, 0].astype(np.float64) if survived_rt else np.empty((0, 2))
    return orig_uv, dest_xy, idx_alive, dict(
        seeds=int(len(seed_xy)), survived_fwd=survived_fwd, survived_rt=survived_rt
    )


def chain_tracks(
    imgs: List[np.ndarray], depth: np.ndarray, mask: np.ndarray, fb_hop: float = 1.0, rt_max: float = 1.5
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, Dict[str, int]]:
    """Detect goodFeaturesToTrack in cur, chain-track to t-9, and attach valid current depth."""
    feats = cv2.goodFeaturesToTrack(imgs[0], 600, 0.008, 3, mask=mask)
    empty = (
        np.empty((0, 2)),
        np.empty((0, 2)),
        np.empty((0, 3)),
        dict(seeds=0, survived_fwd=0, survived_rt=0, valid_depth=0),
    )
    if feats is None:
        return empty
    orig_uv, dest_xy, _, cstats = chain_track_pixels(imgs, feats[:, 0], fb_hop=fb_hop, rt_max=rt_max)
    if len(orig_uv) == 0:
        cstats["valid_depth"] = 0
        return np.empty((0, 2)), np.empty((0, 2)), np.empty((0, 3)), cstats
    p, q, xyz = _lookup_depth_pts(orig_uv, dest_xy, depth)
    cstats["valid_depth"] = int(len(p))
    return p, q, xyz, cstats


def _track_grid_candidates(
    imgs: List[np.ndarray], z1: np.ndarray, bg_mask: np.ndarray, step: int, is_chain: bool
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, Dict[str, int]]:
    ys, xs = np.mgrid[4:236:step, 4:316:step]
    pts = np.stack([xs.ravel(), ys.ravel()], axis=1)
    pts = pts[bg_mask[pts[:, 1], pts[:, 0]] > 0]
    cand = []
    rej: Counter = Counter()
    for u, v in pts:
        z, ptp, why = local_depth_ptp(z1, np.array([u, v], dtype=np.float64))
        if z is None:
            rej["cur_grid_" + why] += 1
        else:
            cand.append((u, v, z, ptp))
    if not cand:
        empty = np.empty((0, 4)), np.empty((0, 2)), np.empty((0, 2)), np.empty((0,), dtype=bool), dict(rej)
        return empty
    arr = np.array(cand, dtype=np.float64)
    p0 = arr[:, :2].reshape(-1, 1, 2).astype(np.float32)
    if is_chain:
        orig_uv, dest_xy, alive, _ = chain_track_pixels(imgs, arr[:, :2], fb_hop=1.0, rt_max=1.5)
        lk_ok = np.zeros(len(arr), dtype=bool)
        lk_ok[alive] = True
        p1_xy = np.full((len(arr), 2), -1.0, dtype=np.float64)
        p1_xy[alive] = dest_xy
    else:
        nxt, keep = _forward_fb_hop(imgs[0], imgs[1], p0, fb_max=1.0)
        p1_xy = nxt[:, 0].astype(np.float64)
        lk_ok = keep
    rej["lk_fail"] += int((~lk_ok).sum())
    return arr, arr[:, :2], p1_xy, lk_ok, dict(rej)


def _bg_pair_delta(
    uv: np.ndarray, xy: np.ndarray, z: float, z0: np.ndarray, R: np.ndarray, t_flat: np.ndarray
) -> Tuple[Optional[np.ndarray], Optional[str]]:
    pz, _, why = local_depth_ptp(z0, xy)
    if pz is None:
        return None, "past_" + why
    ray_u = np.array([(uv[0] - K[0, 2]) / K[0, 0], (uv[1] - K[1, 2]) / K[1, 1], 1.0])
    ray_x = np.array([(xy[0] - K[0, 2]) / K[0, 0], (xy[1] - K[1, 2]) / K[1, 1], 1.0])
    pr = R @ (ray_u * z) + t_flat
    delta = ray_x * pz - pr
    if pr[2] <= 0 or abs(delta[2]) > 0.50:
        return None, "inconsistent"
    return delta, None


def collect_bg_candidates(
    imgs: List[np.ndarray],
    z1: np.ndarray,
    z0: Optional[np.ndarray],
    bg_mask: np.ndarray,
    p_in: np.ndarray,
    q_in: np.ndarray,
    r: np.ndarray,
    tvec: np.ndarray,
    R: np.ndarray,
    step: int = 4,
    is_chain: bool = False,
) -> Tuple[List[Tuple[float, float, float, float, np.ndarray, float, np.ndarray]], List[Tuple[float, float, float, np.ndarray, float, np.ndarray]], Dict[str, int]]:
    """Collect smooth grid candidates and depth-consistent PnP inlier candidates."""
    if z0 is None:
        return [], [], {}
    t_flat = tvec.ravel()
    arr, uv_arr, xy_arr, lk_ok, rej_dict = _track_grid_candidates(imgs, z1, bg_mask, step, is_chain)
    rej = Counter(rej_dict)
    smooth_cands = []
    if len(arr) > 0:
        xyz = np.stack(
            [
                (arr[:, 0] - K[0, 2]) * arr[:, 2] / K[0, 0],
                (arr[:, 1] - K[1, 2]) * arr[:, 2] / K[1, 1],
                arr[:, 2],
            ],
            axis=1,
        )
        pred = cv2.projectPoints(xyz, r, tvec, K, None)[0][:, 0]
        reproj = np.linalg.norm(xy_arr - pred, axis=1)
        rej["reproj_fail"] += int((lk_ok & (reproj > 2.0)).sum())
        for k in np.where(lk_ok & (reproj <= 2.0))[0]:
            uv, xy = uv_arr[k], xy_arr[k]
            z, ptp1 = float(arr[k, 2]), float(arr[k, 3])
            delta, err = _bg_pair_delta(uv, xy, z, z0, R, t_flat)
            if delta is None:
                rej[err] += 1
            else:
                smooth_cands.append((ptp1, float(reproj[k]), float(uv[0]), float(uv[1]), delta, z, uv))

    pnp_cands = []
    if len(p_in) > 0:
        # Re-use measured depth from z1 directly to keep local_depth_ptp contract
        inlier_entries = []
        for uv, xy in zip(p_in, q_in):
            z, _, _ = local_depth_ptp(z1, uv)
            if z is None:
                continue
            delta, err = _bg_pair_delta(uv, xy, z, z0, R, t_flat)
            if delta is None:
                continue
            pt3 = np.array([[(uv[0] - K[0, 2]) * z / K[0, 0], (uv[1] - K[1, 2]) * z / K[1, 1], z]])
            pr2 = cv2.projectPoints(pt3, r, tvec, K, None)[0][0, 0]
            rep = float(np.linalg.norm(xy - pr2))
            inlier_entries.append((rep, float(uv[0]), float(uv[1]), delta, z, uv))
        inlier_entries.sort(key=lambda x: (x[0], x[1], x[2]))
        pnp_cands = inlier_entries
    return smooth_cands, pnp_cands, dict(rej)


def _pick_by_cell(smooth_cands: list, cell_sz: int, tie_xy: bool) -> list:
    by_cell: Dict[Tuple[int, int], list] = {}
    for item in smooth_cands:
        _, _, u, v, _, _, _ = item
        by_cell.setdefault((int(v // cell_sz), int(u // cell_sz)), []).append(item)
    picked = []
    for _, items in sorted(by_cell.items()):
        items.sort(key=(lambda x: (x[0], x[1], x[2], x[3])) if tie_xy else (lambda x: (x[0], x[1])))
        picked.append(items[0])
    return picked


def select_bg_adaptive(
    smooth_cands: list, pnp_cands: list, adaptive: bool
) -> Tuple[np.ndarray, List[float], np.ndarray, Dict[str, Any]]:
    """Select background reference pairs under R3 (grid20) or R4 adaptive Tier1->Tier2->Tier3."""
    tier1 = _pick_by_cell(smooth_cands, 20, tie_xy=adaptive)
    selected = [(it[4], it[5], it[6]) for it in tier1]
    meta = dict(tier="grid20", n_grid20=len(tier1), n_grid10=0, n_pnp_added=0)
    if adaptive and len(selected) < 15:
        tier2 = _pick_by_cell(smooth_cands, 10, tie_xy=True)
        selected = [(it[4], it[5], it[6]) for it in tier2]
        meta["tier"] = "grid10"
        meta["n_grid10"] = len(tier2)
    if adaptive and len(selected) < 15:
        existing_uv = [it[2] for it in selected]
        added = 0
        for _, _, _, delta, z, uv in pnp_cands:
            if len(selected) >= 15:
                break
            if existing_uv and min(float(np.linalg.norm(uv - e)) for e in existing_uv) < 5.0:
                continue
            selected.append((delta, z, uv))
            existing_uv.append(uv)
            added += 1
        if added > 0:
            meta["tier"] = f"{meta['tier']}+pnp"
            meta["n_pnp_added"] = added
    if not selected:
        return np.empty((0, 3)), [], np.empty((0, 2)), meta
    res = np.array([s[0] for s in selected], dtype=np.float64).reshape(-1, 3)
    depths = [float(s[1]) for s in selected]
    uvs = np.array([s[2] for s in selected], dtype=np.float64).reshape(-1, 2)
    return res, depths, uvs, meta


def compute_bg_noise(bg: np.ndarray, depths: List[float], z_scale: bool) -> Optional[Dict[str, float]]:
    if len(bg) < 15:
        return None
    dz = bg[:, 2]
    bias = float(np.median(dz))
    sigma_glob = float(1.4826 * np.median(np.abs(dz - bias)))
    out = dict(bias=bias, sigma_glob=sigma_glob, sigma_rel=None)
    if z_scale:
        z_arr = np.maximum(np.asarray(depths, dtype=np.float64), 1.0)
        u = (dz - bias) / (z_arr ** 2)
        out["sigma_rel"] = float(1.4826 * np.median(np.abs(u - np.median(u))))
    return out


def foreground_pairs_r4(
    p: np.ndarray, q: np.ndarray, cur: np.ndarray, past: np.ndarray, R: np.ndarray, t: np.ndarray, dz_cap: float
) -> Tuple[np.ndarray, List[float], Dict[str, int], int, int]:
    """Run paired foreground depth check with configurable consistency cap."""
    if abs(dz_cap - 0.50) < 1e-12:
        delta, reg_z, rej = _pairs_r2(p, q, cur, past, R, t)
        raw_cnt = len(reg_z) + rej.get("inconsistent", 0)
        return delta, reg_z, rej, raw_cnt, len(reg_z)
    residuals, depths, rej = [], [], Counter()
    for uv, xy in zip(p, q):
        z, _, why = local_depth_ptp(cur, uv)
        if z is None:
            rej["current_" + why] += 1
            continue
        pz, _, why = local_depth_ptp(past, xy)
        if pz is None:
            rej["past_" + why] += 1
            continue
        ray_u = np.array([(uv[0] - K[0, 2]) / K[0, 0], (uv[1] - K[1, 2]) / K[1, 1], 1.0])
        ray_x = np.array([(xy[0] - K[0, 2]) / K[0, 0], (xy[1] - K[1, 2]) / K[1, 1], 1.0])
        pr = R @ (ray_u * z) + t
        delta = ray_x * pz - pr
        if pr[2] <= 0 or abs(delta[2]) > dz_cap:
            rej["inconsistent"] += 1
            continue
        residuals.append(delta)
        depths.append(z)
    raw_cnt = len(depths) + rej.get("inconsistent", 0)
    return np.array(residuals).reshape(-1, 3), depths, dict(rej), raw_cnt, len(depths)


def decide_region_r4(
    two: bool,
    has_past_depth: bool,
    bg_valid: bool,
    noise: Optional[Dict[str, float]],
    delta: np.ndarray,
    reg_z: List[float],
    reg_reasons: Dict[str, int],
    cfg: R4Config,
) -> Dict[str, Any]:
    """Apply U and Z preregistered rules on a candidate mask component."""
    if not has_past_depth:
        reason = "no_past_depth"
        return dict(
            two=two,
            axial=False,
            joint=bool(two) if cfg.U else False,
            reason=reason,
            support=len(reg_z),
            rejects=reg_reasons,
        )
    if not bg_valid or noise is None:
        return dict(
            two=two,
            axial=False,
            joint=bool(two) if cfg.U else False,
            reason="background_depth",
            support=len(reg_z),
            rejects=reg_reasons,
        )
    if len(reg_z) < 3:
        return dict(
            two=two,
            axial=False,
            joint=bool(two) if cfg.U else False,
            reason="region_depth",
            support=len(reg_z),
            rejects=reg_reasons,
        )
    vec = np.median(delta, axis=0)
    z_med = float(np.median(reg_z))
    terms = {
        "floor_0.04": 0.04,
        "baseline_z2": 0.002 * (z_med ** 2),
        "3_sigma_glob": 3.0 * noise["sigma_glob"],
    }
    if cfg.Z and noise["sigma_rel"] is not None:
        terms["3_sigma_rel_z2"] = 3.0 * noise["sigma_rel"] * (max(z_med, 1.0) ** 2)
    dom_term = max(terms, key=terms.get)
    thresh = float(terms[dom_term])
    dz = float(vec[2] - noise["bias"])
    axial = bool(abs(dz) > thresh)
    return dict(
        two=two,
        axial=axial,
        joint=bool(two or axial),
        reason="measured",
        support=len(reg_z),
        rejects=reg_reasons,
        dz=dz,
        threshold=thresh,
        dominant_term=dom_term,
        z_reg_med=z_med,
        median_xyz=vec.tolist(),
    )


def _holdout_reproj_med(p: np.ndarray, q: np.ndarray, xyz: np.ndarray) -> Optional[float]:
    if len(q) < 20:
        return None
    val_mask = np.zeros(len(q), dtype=bool)
    val_mask[::5] = True
    tr_idx = np.where(~val_mask)[0]
    va_idx = np.where(val_mask)[0]
    if len(tr_idx) < 15 or len(va_idx) < 3:
        return None
    ok, r, t, idx = cv2.solvePnPRansac(
        xyz[tr_idx], q[tr_idx], K, None, iterationsCount=150, reprojectionError=2.0, confidence=0.995, flags=cv2.SOLVEPNP_EPNP
    )
    if not ok or idx is None or len(idx) < 8:
        return None
    i = tr_idx[idx[:, 0]]
    r, t = cv2.solvePnPRefineLM(xyz[i], q[i], K, None, r, t)
    pred = cv2.projectPoints(xyz[va_idx], r, t, K, None)[0][:, 0]
    return float(np.median(np.linalg.norm(q[va_idx] - pred, axis=1)))


def extract_horizon_geometry(
    imgs: List[np.ndarray], z1: Optional[np.ndarray], z0: Optional[np.ndarray], mask: np.ndarray, is_chain: bool
) -> Dict[str, Any]:
    """Compute pose, region tracks, and background smooth+PnP candidates once per frame & horizon."""
    t_start = time.perf_counter()
    n, components = cv2.connectedComponents(mask)
    if n == 1 or z1 is None:
        return dict(pose=False, n_comp=n, regions=[], runtime_ms=(time.perf_counter() - t_start) * 1000.0)
    bg_mask = 255 - cv2.dilate(mask, np.ones((9, 9), np.uint8))
    if is_chain:
        p, q, xyz, cstats = chain_tracks(imgs, z1, bg_mask)
    else:
        p, q, xyz = tracks(imgs[0], imgs[1], z1, bg_mask)
        cstats = dict(seeds=len(p), survived_fwd=len(p), survived_rt=len(p), valid_depth=len(p))
    if len(p) < 15:
        return dict(pose=False, n_comp=n, chain_stats=cstats, regions=[], runtime_ms=(time.perf_counter() - t_start) * 1000.0)
    ok, r, t, idx = cv2.solvePnPRansac(
        xyz, q, K, None, iterationsCount=150, reprojectionError=2.0, confidence=0.995, flags=cv2.SOLVEPNP_EPNP
    )
    if not ok or idx is None or len(idx) < max(15, len(q) / 2):
        return dict(pose=False, n_comp=n, chain_stats=cstats, regions=[], runtime_ms=(time.perf_counter() - t_start) * 1000.0)
    i = idx[:, 0]
    inlier_cells = spatial_stats(p[i], xyz[i, 2])["cells_8x6"]
    if is_chain and inlier_cells < 4:
        return dict(
            pose=False,
            pose_reject="cells_8x6_lt_4",
            inliers=len(i),
            inlier_cells_8x6=inlier_cells,
            n_comp=n,
            chain_stats=cstats,
            regions=[],
            runtime_ms=(time.perf_counter() - t_start) * 1000.0,
        )
    r, t = cv2.solvePnPRefineLM(xyz[i], q[i], K, None, r, t)
    R = cv2.Rodrigues(r)[0]
    holdout_px = _holdout_reproj_med(p, q, xyz) if is_chain else None
    smooth_cands, pnp_cands, bg_rej = collect_bg_candidates(
        imgs, z1, z0, bg_mask, p[i], q[i], r, t, R, step=4, is_chain=is_chain
    )
    regions_geom = []
    for j in range(1, n):
        rmask = (components == j).astype(np.uint8) * 255
        if is_chain:
            rp, rq, rxyz, rc = chain_tracks(imgs, z1, rmask)
        else:
            rp, rq, rxyz = tracks(imgs[0], imgs[1], z1, rmask)
            rc = None
        if len(rq) < 3:
            regions_geom.append(dict(valid=False, tracks=len(rq), chain_stats=rc))
            continue
        pred = cv2.projectPoints(rxyz, r, t, K, None)[0][:, 0]
        pix = float(np.median(np.linalg.norm(rq - pred, axis=1)))
        regions_geom.append(dict(valid=True, tracks=len(rq), pix=pix, rp=rp, rq=rq, chain_stats=rc))
    return dict(
        pose=True,
        inliers=len(i),
        inlier_cells_8x6=inlier_cells,
        holdout_reproj_med=holdout_px,
        n_comp=n,
        chain_stats=cstats,
        R=R,
        t=t,
        smooth_cands=smooth_cands,
        pnp_cands=pnp_cands,
        bg_rej=bg_rej,
        regions=regions_geom,
        runtime_ms=(time.perf_counter() - t_start) * 1000.0,
    )


def score_horizon_from_geom(
    geom: Dict[str, Any],
    z1: Optional[np.ndarray],
    z0: Optional[np.ndarray],
    dt_sec: float,
    cfg: R4Config,
) -> Dict[str, Any]:
    """Apply (U, A, Z) config rules cleanly on extracted horizon geometry."""
    n = geom["n_comp"]
    if not geom["pose"]:
        return dict(
            pose=False,
            bg_pairs=0,
            bg_valid=False,
            bg_meta=dict(tier="none", n_grid20=0, n_grid10=0, n_pnp_added=0),
            spatial=spatial_stats(np.empty((0, 2)), []),
            bias=None,
            sigma_glob=None,
            sigma_rel=None,
            chain_stats=geom.get("chain_stats"),
            holdout_reproj_med=geom.get("holdout_reproj_med"),
            runtime_ms=geom.get("runtime_ms", 0.0),
            regions=[dict(two=False, two_3px=False, axial=False, joint=False, reason="pose") for _ in range(n - 1)],
        )
    if z0 is not None:
        bg, depths, uvs, bg_meta = select_bg_adaptive(geom["smooth_cands"], geom["pnp_cands"], adaptive=cfg.A)
    else:
        bg, depths, uvs, bg_meta = (
            np.empty((0, 3)),
            [],
            np.empty((0, 2)),
            dict(tier="none", n_grid20=0, n_grid10=0, n_pnp_added=0),
        )
    sp = spatial_stats(uvs, depths)
    bg_valid = len(bg) >= 15 and (sp["cells_8x6"] >= 3 if cfg.A else True)
    noise = compute_bg_noise(bg, depths, z_scale=cfg.Z)
    dz_cap = max(0.50, 5.0 * dt_sec) if cfg.Z else 0.50
    R, t_flat = geom["R"], geom["t"].ravel()
    rows = []
    for rg in geom["regions"]:
        if not rg["valid"]:
            rows.append(dict(two=False, two_3px=False, axial=False, joint=False, reason="tracks", tracks=rg["tracks"]))
            continue
        pix = rg["pix"]
        two = bool(pix > 2.5)
        two_3px = bool(pix > 3.0)
        if z0 is not None:
            delta, reg_z, reg_rej, raw_cnt, filt_cnt = foreground_pairs_r4(
                rg["rp"], rg["rq"], z1, z0, R, t_flat, dz_cap=dz_cap
            )
        else:
            delta, reg_z, reg_rej, raw_cnt, filt_cnt = np.empty((0, 3)), [], {}, 0, 0
        row = decide_region_r4(two, z0 is not None, bg_valid, noise, delta, reg_z, reg_rej, cfg)
        row.update(
            two_3px=two_3px,
            tracks=rg["tracks"],
            pix=pix,
            fg_pairs_raw=raw_cnt,
            fg_pairs_filt=filt_cnt,
            dz_cap=dz_cap,
        )
        rows.append(row)
    return dict(
        pose=True,
        inliers=geom["inliers"],
        inlier_cells_8x6=geom["inlier_cells_8x6"],
        holdout_reproj_med=geom.get("holdout_reproj_med"),
        chain_stats=geom.get("chain_stats"),
        bg_pairs=len(bg),
        bg_valid=bg_valid,
        bg_meta=bg_meta,
        spatial=sp,
        bias=noise["bias"] if noise else None,
        sigma_glob=noise["sigma_glob"] if noise else None,
        sigma_rel=noise["sigma_rel"] if noise else None,
        runtime_ms=geom.get("runtime_ms", 0.0),
        regions=rows,
    )


def run_frame_r4(
    imgs: List[np.ndarray],
    z1: Optional[np.ndarray],
    z0: Optional[np.ndarray],
    z9: Optional[np.ndarray],
    mask: np.ndarray,
    dt_h1: float,
    dt_h2: float,
    cfg: R4Config,
) -> Dict[str, Any]:
    """Run full single-frame R4 estimation directly without external cache."""
    g1 = extract_horizon_geometry(imgs[:2], z1, z0, mask, is_chain=False)
    h1 = score_horizon_from_geom(g1, z1, z0, dt_h1, cfg)
    if cfg.H:
        g2 = extract_horizon_geometry(imgs, z1, z9, mask, is_chain=True)
        h2 = score_horizon_from_geom(g2, z1, z9, dt_h2, cfg)
    else:
        n = g1["n_comp"]
        h2 = dict(pose=False, bg_pairs=0, bg_valid=False, regions=[dict(two=False, axial=False, joint=False) for _ in range(n - 1)])
    combined = []
    for r1, r2 in zip(h1["regions"], h2["regions"]):
        row = dict(r1)
        row["joint_h1"] = bool(r1["joint"])
        row["two_h2"] = bool(r2.get("two", False))
        row["two_h2_3px"] = bool(r2.get("two_3px", False))
        row["axial_h2"] = bool(r2.get("axial", False))
        row["joint_h2"] = bool(r2.get("joint", False))
        row["joint"] = bool(r1["joint"] or (cfg.H and r2.get("joint", False)))
        combined.append(row)
    return dict(h1=h1, h2=h2, regions=combined)


def resolve_hop_paths(root: Path, stamp: str, hops_root: Optional[Path]) -> Dict[str, Optional[Path]]:
    """Resolve H1 (frames/history) and H2 (hops or known_hops) asset paths for one epoch."""
    f, h = root / "frames", root / "history"
    hdir = hops_root if hops_root is not None else (root / "hops")
    h3 = (hdir / f"{stamp}_h3.jpg") if (hdir / f"{stamp}_h3.jpg").exists() else (h / f"{stamp}.jpg")
    z3 = (hdir / f"{stamp}_h3.png") if (hdir / f"{stamp}_h3.png").exists() else (h / f"{stamp}.png")
    h6 = hdir / f"{stamp}_h6.jpg"
    h9 = hdir / f"{stamp}_h9.jpg"
    z9 = hdir / f"{stamp}_h9.png"
    return {
        "cur": f / f"{stamp}.jpg",
        "z1": f / f"{stamp}.png",
        "h3": h3 if h3.exists() else None,
        "z3": z3 if z3.exists() else None,
        "h6": h6 if h6.exists() else None,
        "h9": h9 if h9.exists() else None,
        "z9": z9 if z9.exists() else None,
    }


def precompute_dataset_geom(root: Path, maskdir: Path, hops_root: Optional[Path] = None) -> Dict[str, Any]:
    """Extract H1 and H2 geometry in two separate RNG-isolated passes across samples."""
    samples = json.loads((root / "samples.json").read_text())
    known_meta = {}
    if hops_root is not None and (hops_root / "hops.json").exists():
        known_meta = {str(s["stamp"]): s for s in json.loads((hops_root / "hops.json").read_text())}
    loaded = []
    cv2.setRNGSeed(19)
    out = {}
    for s in samples:
        t = str(s["stamp"])
        km = known_meta.get(t, {})
        paths = resolve_hop_paths(root, t, hops_root)
        z1 = cv2.imread(str(paths["z1"]), -1) if "depth_stamp" in s and paths["z1"].exists() else None
        has_h1_d = ("past_depth_stamp" in s or "hop3_depth_stamp" in km) and paths["z3"] is not None
        z0 = cv2.imread(str(paths["z3"]), -1) if has_h1_d else None
        has_h2_d = ("hop9_depth_stamp" in s or "hop9_depth_stamp" in km) and paths["z9"] is not None
        z9 = cv2.imread(str(paths["z9"]), -1) if has_h2_d else None
        mask = cv2.imread(str(maskdir / f"{t}.png"), 0)
        cur_img = gray(paths["cur"])
        h3_img = gray(paths["h3"])
        g1 = extract_horizon_geometry([cur_img, h3_img], z1, z0, mask, is_chain=False)
        raw_dt1 = s["dt_h1_sec"] if "dt_h1_sec" in s else km.get("dt_h1_sec")
        raw_dt2 = s["dt_h2_sec"] if "dt_h2_sec" in s else km.get("dt_h2_sec")
        dt_h1 = 0.10 if raw_dt1 is None else float(raw_dt1)
        dt_h2 = 0.30 if raw_dt2 is None else float(raw_dt2)
        if dt_h1 <= 0 or dt_h2 <= 0:
            raise ValueError(f"Non-positive horizon dt for {t}: dt_h1={dt_h1}, dt_h2={dt_h2}")
        out[t] = dict(stamp=t, id=s["id"], dt_h1=dt_h1, dt_h2=dt_h2, z1=z1, z0=z0, z9=z9, g1=g1, g2=None)
        loaded.append((t, paths, cur_img, h3_img, z1, z9, mask, g1["n_comp"]))
    cv2.setRNGSeed(19)
    for t, paths, cur_img, h3_img, z1, z9, mask, n_comp in loaded:
        if paths["h6"] is not None and paths["h9"] is not None:
            imgs_h2 = [cur_img, h3_img, gray(paths["h6"]), gray(paths["h9"])]
            g2 = extract_horizon_geometry(imgs_h2, z1, z9, mask, is_chain=True)
        else:
            g2 = dict(pose=False, n_comp=n_comp, regions=[], runtime_ms=0.0)
        out[t]["g2"] = g2
    return out


def score_dataset_geom(geom_map: Dict[str, Any], cfg: R4Config) -> Dict[str, Any]:
    """Score precomputed H1/H2 dataset geometry under one R4Config."""
    logs = {}
    for t, entry in geom_map.items():
        h1 = score_horizon_from_geom(entry["g1"], entry["z1"], entry["z0"], entry["dt_h1"], cfg)
        if cfg.H:
            h2 = score_horizon_from_geom(entry["g2"], entry["z1"], entry["z9"], entry["dt_h2"], cfg)
        else:
            n = entry["g1"]["n_comp"]
            h2 = dict(pose=False, bg_pairs=0, bg_valid=False, regions=[dict(two=False, two_3px=False, axial=False, joint=False) for _ in range(n - 1)])
        combined = []
        for r1, r2 in zip(h1["regions"], h2["regions"]):
            row = dict(r1)
            row["joint_h1"] = bool(r1["joint"])
            row["two_h2"] = bool(r2.get("two", False))
            row["two_h2_3px"] = bool(r2.get("two_3px", False))
            row["axial_h2"] = bool(r2.get("axial", False))
            row["joint_h2"] = bool(r2.get("joint", False))
            row["pix_h2"] = r2.get("pix")
            row["dz_h2"] = r2.get("dz")
            row["threshold_h2"] = r2.get("threshold")
            row["dominant_term_h2"] = r2.get("dominant_term")
            row["fg_pairs_raw_h2"] = r2.get("fg_pairs_raw", 0)
            row["fg_pairs_filt_h2"] = r2.get("fg_pairs_filt", 0)
            row["joint"] = bool(r1["joint"] or (cfg.H and r2.get("joint", False)))
            combined.append(row)
        logs[t] = dict(h1=h1, h2=h2, regions=combined)
    return logs
