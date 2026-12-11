#!/usr/bin/env python3
"""Pure-CPU, read-only verifier for AUDIT-RECONCILE-20261209 (Errata E1-E3).

Uses ONLY Python stdlib + NumPy + PIL (no torch, no CUDA, no scipy).
Reads existing repo/output artifacts and prints JSON to stdout (or writes
--output <path> when explicitly requested). Missing inputs yield status="unavailable".
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
VW, VH = 320, 240
VFX, VFY, VCX, VCY = 160.0, 160.0, 159.5, 119.5


def _git_head() -> str:
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(ROOT), capture_output=True, text=True, check=False,
        )
        return res.stdout.strip() if res.returncode == 0 else "unknown"
    except Exception:
        return "unknown"


def _missing(paths: List[Path]) -> List[str]:
    return [str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p) for p in paths if not p.exists()]


def _parse_zf_chunks(diag_path: Path, chunk_size: int = 500) -> Dict[str, Any]:
    zf_rows: List[List[int]] = []
    with diag_path.open(encoding="utf-8") as fh:
        for line in fh:
            parts = line.split()
            if parts and parts[0] == "ZF" and len(parts) >= 12:
                zf_rows.append([int(float(x)) for x in parts[2:12]])
    if not zf_rows:
        return {"zf_frames": 0}
    arr = np.asarray(zf_rows, dtype=np.int64)
    c_alpha_sum = arr[:, 1] + arr[:, 6]
    nz_idx = np.flatnonzero(c_alpha_sum > 0)
    last_nz = int(nz_idx[-1]) if nz_idx.size > 0 else -1
    chunks = []
    for start in range(0, len(arr), chunk_size):
        end = min(start + chunk_size, len(arr))
        chunks.append({
            "range": f"{start}:{end}",
            "lio_c_alpha": int(arr[start:end, 1].sum()),
            "vio_c_alpha": int(arr[start:end, 6].sum()),
        })
    dead_frames = len(arr) - (last_nz + 1)
    return {
        "zf_frames": int(len(arr)),
        "lio_cand_total": int(arr[:, 0].sum()),
        "lio_c_alpha_total": int(arr[:, 1].sum()),
        "lio_gap_veto_total": int(arr[:, 4].sum()),
        "vio_cand_total": int(arr[:, 5].sum()),
        "vio_c_alpha_total": int(arr[:, 6].sum()),
        "vio_gap_veto_total": int(arr[:, 9].sum()),
        "last_nonzero_frame": last_nz,
        "dead_tail_frames": int(dead_frames),
        "dead_tail_pct": round(100.0 * dead_frames / len(arr), 2),
        "chunks_500": chunks,
    }


def _reproduce_kthvalue_deadlock() -> Dict[str, Any]:
    n_cur, max_gs, n_untouched = 120896, 120000, 120500
    opac = np.empty(n_cur, dtype=np.float64)
    opac[:n_untouched] = 0.40
    opac[n_untouched:] = np.linspace(0.45, 0.95, n_cur - n_untouched)
    k_drop = n_cur - int(max_gs * 0.9)
    kth_idx = min(k_drop, n_cur - 1) - 1  # 1-indexed kthvalue -> 0-indexed
    thresh = float(np.partition(opac, kth_idx)[kth_idx])
    mask = opac <= thresh
    kept = int((~mask).sum())
    prune_executed = bool(mask.any()) and kept >= 500
    extend_allowed = (n_cur if not prune_executed else kept) < max_gs
    return {
        "n_cur": n_cur,
        "max_gaussians": max_gs,
        "n_untouched_at_040": n_untouched,
        "k_drop": k_drop,
        "thresh": thresh,
        "kept_after_mask": kept,
        "prune_executed": prune_executed,
        "extend_allowed": extend_allowed,
    }


def verify_e1_causal_2dgs() -> Dict[str, Any]:
    seqs = ("Dynamic01", "Dynamic02", "Dynamic03", "Oxford_keble_04")
    r1_srv = ROOT / "scripts/front_zero_r1/causal_2dgs_server.py"
    r2_srv = ROOT / "scripts/front_zero_r2/causal_2dgs_server.py"
    oxf_yaml = ROOT / "config/pinhole_oxford.yaml"
    req: List[Path] = [r1_srv, r2_srv, oxf_yaml]
    for s in seqs:
        req.append(ROOT / f"output/graduation/front_zero_r1/{s}/Z3_2dgs_prior/gs_stats.json")
        req.append(ROOT / f"output/graduation/front_zero_r2/{s}/R2_gs_relaxed/gs_stats.json")
        req.append(ROOT / f"output/graduation/front_zero_r2/{s}/R2_gs_relaxed/diag.txt")
    miss = _missing(req)
    if miss:
        return {"status": "unavailable", "missing_paths": miss}

    r2_txt = r2_srv.read_text(encoding="utf-8")
    r1_txt = r1_srv.read_text(encoding="utf-8")
    code_checks = {
        "r1_extend_init_opacity_040": "slam_extend_init_opacity=0.40" in r1_txt,
        "r2_extend_init_opacity_040": "slam_extend_init_opacity=0.40" in r2_txt,
        "r2_kthvalue_prune": "torch.kthvalue(opac" in r2_txt and "int((~mask).sum()) >= 500" in r2_txt,
        "r2_normals_zero": "normals=np.zeros_like(new_pts)" in r2_txt,
        "r2_cap_block": "if int(self.gaussians.get_xyz.shape[0]) < self.max_gaussians:" in r2_txt,
    }
    r1_stats, r2_stats, zf_summaries = {}, {}, {}
    for s in seqs:
        r1_stats[s] = json.loads((ROOT / f"output/graduation/front_zero_r1/{s}/Z3_2dgs_prior/gs_stats.json").read_text())
        r2_stats[s] = json.loads((ROOT / f"output/graduation/front_zero_r2/{s}/R2_gs_relaxed/gs_stats.json").read_text())
        zf_summaries[s] = _parse_zf_chunks(ROOT / f"output/graduation/front_zero_r2/{s}/R2_gs_relaxed/diag.txt")

    deadlock = _reproduce_kthvalue_deadlock()
    ok = (
        all(code_checks.values())
        and not deadlock["prune_executed"]
        and not deadlock["extend_allowed"]
        and r2_stats["Dynamic03"]["num_gaussians"] == 121441
        and r2_stats["Oxford_keble_04"]["num_gaussians"] == 120896
        and r1_stats["Oxford_keble_04"]["num_gaussians"] == 120896
        and zf_summaries["Dynamic03"]["last_nonzero_frame"] == 1626
        and zf_summaries["Oxford_keble_04"]["lio_c_alpha_total"] == 0
        and zf_summaries["Oxford_keble_04"]["vio_c_alpha_total"] == 0
    )
    return {
        "status": "verified" if ok else "disputed",
        "inputs": {"sequences": list(seqs), "server_paths": ["scripts/front_zero_r1/causal_2dgs_server.py", "scripts/front_zero_r2/causal_2dgs_server.py"]},
        "method": "Direct parse of gs_stats.json, ZF lines in diag.txt, server source predicates, plus synthetic NumPy tie-deadlock check (bootstrap=0.1 in gaussian_model.py, extend=0.40 in server; per-iter runtime opacities not persisted)",
        "results": {
            "code_checks": code_checks,
            "r1_gs_stats": r1_stats,
            "r2_gs_stats": r2_stats,
            "r2_zf_funnel": zf_summaries,
            "numpy_deadlock_repro": deadlock,
        },
    }


def _unique_pose(rows: np.ndarray) -> np.ndarray:
    order = np.argsort(rows[:, 0], kind="stable")
    rows = rows[order]
    diffs = np.diff(rows[:, 0])
    if (diffs < 0).any():
        raise ValueError("negative timestamp step")
    return rows[np.r_[diffs > 0, True]]


def _quat_xyzw_to_rotmat(q: np.ndarray) -> np.ndarray:
    q = q / np.linalg.norm(q, axis=1, keepdims=True)
    x, y, z, w = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    r = np.empty((len(q), 3, 3), dtype=np.float64)
    r[:, 0, 0] = 1.0 - 2.0 * (y * y + z * z)
    r[:, 0, 1] = 2.0 * (x * y - w * z)
    r[:, 0, 2] = 2.0 * (x * z + w * y)
    r[:, 1, 0] = 2.0 * (x * y + w * z)
    r[:, 1, 1] = 1.0 - 2.0 * (x * x + z * z)
    r[:, 1, 2] = 2.0 * (y * z - w * x)
    r[:, 2, 0] = 2.0 * (x * z - w * y)
    r[:, 2, 1] = 2.0 * (y * z + w * x)
    r[:, 2, 2] = 1.0 - 2.0 * (x * x + y * y)
    return r


def _umeyama_ate(p_est: np.ndarray, r_est: np.ndarray, p_gt: np.ndarray, lever_m: np.ndarray) -> float:
    pts = p_est + np.einsum("nij,j->ni", r_est, lever_m)
    x = pts - pts.mean(axis=0)
    y = p_gt - p_gt.mean(axis=0)
    u, _, vt = np.linalg.svd(x.T @ y)
    sign = np.linalg.det(u @ vt)
    aligned = x @ u @ np.diag([1.0, 1.0, sign]) @ vt
    return float(100.0 * np.sqrt(np.mean(np.sum((aligned - y) ** 2, axis=1))))


def _eval_tum_shift(gt: np.ndarray, tr: np.ndarray, shift_s: float, lever_m: np.ndarray) -> Dict[str, Any]:
    tr_t = tr[:, 0] + shift_s
    valid = (tr_t >= gt[0, 0]) & (tr_t <= gt[-1, 0])
    t_sub = tr_t[valid]
    p_gt = np.column_stack([np.interp(t_sub, gt[:, 0], gt[:, i]) for i in (1, 2, 3)])
    xyz = tr[valid, 1:4]
    rot = _quat_xyzw_to_rotmat(tr[valid, 4:8])
    return {
        "n_matched": int(valid.sum()),
        "t_span_sec": round(float(t_sub[-1] - t_sub[0]), 3) if valid.sum() >= 2 else 0.0,
        "raw_cm": round(_umeyama_ate(xyz, rot, p_gt, np.zeros(3)), 4),
        "lev_cm": round(_umeyama_ate(xyz, rot, p_gt, lever_m), 4),
    }


def verify_e2_backend_zero_timeshift() -> Dict[str, Any]:
    analyze_py = ROOT / "scripts/backend_zero_r1/analyze_backend_zero_r1.py"
    gt_path = ROOT / "output/stage_sota/dyn_v1/ate/D02_GT.tum"
    base_sum = ROOT / "research/experiments/closed/FRONT-BASE-R1/summary.json"
    arms = [(fe, k, s) for fe in ("f0", "fzero") for k in ("b0", "bdg") for s in (1, 2, 3)]
    tum_paths = {f"{fe}_{k}_s{s}": ROOT / f"output/graduation/backend_zero_r1/{fe}_{k}_s{s}/model/trajectory_raw_odom.tum" for fe, k, s in arms}
    miss = _missing([analyze_py, gt_path, base_sum, *tum_paths.values()])
    if miss:
        return {"status": "unavailable", "missing_paths": miss}

    asymmetric_line = 'shift = 0.100 if frontend == "fzero" else 0.0' in analyze_py.read_text(encoding="utf-8")
    gt = _unique_pose(np.loadtxt(gt_path))
    lev_d01_cm = json.loads(base_sum.read_text(encoding="utf-8"))["fitted_b_lio_levers_cm"]["Dynamic01"]
    lever_m = np.asarray(lev_d01_cm, dtype=np.float64) / 100.0
    dts = np.round(np.arange(-0.30, 0.3001, 0.005), 3)

    arm_out: Dict[str, Any] = {}
    for name, tpath in tum_paths.items():
        tr = _unique_pose(np.loadtxt(tpath))
        at_zero = _eval_tum_shift(gt, tr, 0.0, lever_m)
        best_dt, best_res = 0.0, at_zero
        for dt_s in dts:
            res = _eval_tum_shift(gt, tr, float(dt_s), lever_m)
            if res["lev_cm"] < best_res["lev_cm"]:
                best_dt, best_res = float(dt_s), res
        entry = {"dt0": at_zero, "best_dt_sec": best_dt, "best": best_res}
        if name.startswith("fzero_"):
            entry["dt_plus_100ms"] = _eval_tum_shift(gt, tr, 0.100, lever_m)
        arm_out[name] = entry

    cells: Dict[str, Any] = {}
    for fe in ("f0", "fzero"):
        for k in ("b0", "bdg"):
            cell = f"{fe}_{k}"
            vals_0 = [arm_out[f"{cell}_s{s}"]["dt0"]["lev_cm"] for s in (1, 2, 3)]
            vals_b = [arm_out[f"{cell}_s{s}"]["best"]["lev_cm"] for s in (1, 2, 3)]
            dts_b = [arm_out[f"{cell}_s{s}"]["best_dt_sec"] for s in (1, 2, 3)]
            cells[cell] = {
                "dt0_lev_mean_cm": round(float(np.mean(vals_0)), 4),
                "dt0_lev_sd_cm": round(float(np.std(vals_0, ddof=1)), 4),
                "best_lev_mean_cm": round(float(np.mean(vals_b)), 4),
                "best_lev_sd_cm": round(float(np.std(vals_b, ddof=1)), 4),
                "best_dt_sec_list": dts_b,
            }
    ok = (
        asymmetric_line
        and all(math.isfinite(cells[c]["best_lev_mean_cm"]) and cells[c]["best_lev_mean_cm"] > 0.0 for c in cells)
        and abs(cells["f0_b0"]["dt0_lev_mean_cm"] - 5.41) < 0.05
        and abs(cells["f0_bdg"]["dt0_lev_mean_cm"] - 6.2771) < 0.05
        and abs(cells["f0_b0"]["best_lev_mean_cm"] - 1.478) < 0.05
        and abs(cells["f0_bdg"]["best_lev_mean_cm"] - 0.8377) < 0.05
        and abs(arm_out["fzero_b0_s1"]["dt_plus_100ms"]["lev_cm"] - 0.6652) < 0.01
        and cells["fzero_b0"]["best_lev_mean_cm"] < cells["f0_bdg"]["best_lev_mean_cm"] < cells["f0_b0"]["best_lev_mean_cm"]
    )
    return {
        "status": "verified" if ok else "disputed",
        "inputs": {"n_arms": len(tum_paths), "gt_path": str(gt_path.relative_to(ROOT)), "lever_cm_d01": lev_d01_cm},
        "method": "Pure-NumPy Umeyama ATE + frozen Dynamic01->Dynamic02 lever arm across symmetric dt in [-0.30, +0.30] s (step 0.005 s)",
        "results": {"asymmetric_shift_in_script": asymmetric_line, "cells": cells, "arms": arm_out},
    }


def _resample_official(entry: Dict[str, Any]) -> np.ndarray:
    rgb = np.asarray(Image.open(entry["image_path"]).convert("RGB"), dtype=np.float64)
    uu, vv = np.meshgrid(np.arange(VW, dtype=np.float64), np.arange(VH, dtype=np.float64))
    uo = float(entry["fx"]) * ((uu - VCX) / VFX) + float(entry["cx"])
    vo = float(entry["fy"]) * ((vv - VCY) / VFY) + float(entry["cy"])
    u0 = np.floor(uo).astype(np.int64)
    v0 = np.floor(vo).astype(np.int64)
    u1, v1 = np.minimum(u0 + 1, rgb.shape[1] - 1), np.minimum(v0 + 1, rgb.shape[0] - 1)
    du, dv = (uo - u0)[..., None], (vo - v0)[..., None]
    out = (1 - du) * (1 - dv) * rgb[v0, u0] + du * (1 - dv) * rgb[v0, u1] + (1 - du) * dv * rgb[v1, u0] + du * dv * rgb[v1, u1]
    return out / 255.0


def _shift_padded_view(padded: np.ndarray, h: int, w: int, dx: float, dy: float) -> np.ndarray:
    ix, iy = math.floor(dx), math.floor(dy)
    fx, fy = dx - ix, dy - iy
    x0, y0 = 2 + ix, 2 + iy
    v00 = padded[:, y0:y0 + h, x0:x0 + w]
    if fx == 0.0 and fy == 0.0:
        return v00
    if fy == 0.0:
        return (1.0 - fx) * v00 + fx * padded[:, y0:y0 + h, x0 + 1:x0 + 1 + w]
    if fx == 0.0:
        return (1.0 - fy) * v00 + fy * padded[:, y0 + 1:y0 + 1 + h, x0:x0 + w]
    v10 = padded[:, y0:y0 + h, x0 + 1:x0 + 1 + w]
    v01 = padded[:, y0 + 1:y0 + 1 + h, x0:x0 + w]
    v11 = padded[:, y0 + 1:y0 + 1 + h, x0 + 1:x0 + 1 + w]
    return (1.0 - fx) * (1.0 - fy) * v00 + fx * (1.0 - fy) * v10 + (1.0 - fx) * fy * v01 + fx * fy * v11


def _eval_shift_grids(
    raw_ccm: np.ndarray, s1_b0: np.ndarray, raw_stack: np.ndarray, off_stack: np.ndarray,
    dxs: List[float], dys: List[float], chunk: int = 16,
) -> Tuple[Dict[str, float], Dict[str, float], Dict[str, float]]:
    _, h, w, _ = raw_ccm.shape
    keys = [(dx, dy, f"({dx:+.1f},{dy:+.1f})") for dx in dxs for dy in dys]
    acc_ro: Dict[str, List[np.ndarray]] = {k: [] for _, _, k in keys}
    acc_br: Dict[str, List[np.ndarray]] = {k: [] for _, _, k in keys}
    acc_bo: Dict[str, List[np.ndarray]] = {k: [] for _, _, k in keys}
    pad_spec = ((0, 0), (2, 2), (2, 2), (0, 0))
    for i in range(0, len(raw_ccm), chunk):
        sl_raw = np.pad(raw_ccm[i:i + chunk], pad_spec, mode="edge")
        sl_b0 = np.pad(s1_b0[i:i + chunk], pad_spec, mode="edge")
        t_raw, t_off = raw_stack[i:i + chunk], off_stack[i:i + chunk]
        for dx, dy, k in keys:
            sr = _shift_padded_view(sl_raw, h, w, dx, dy)
            sb = _shift_padded_view(sl_b0, h, w, dx, dy)
            m_ro = np.mean((sr - t_off) ** 2, axis=(1, 2, 3))
            m_br = np.mean((sb - t_raw) ** 2, axis=(1, 2, 3))
            m_bo = np.mean((sb - t_off) ** 2, axis=(1, 2, 3))
            acc_ro[k].append(10.0 * np.log10(1.0 / np.maximum(m_ro, 1e-18)))
            acc_br[k].append(10.0 * np.log10(1.0 / np.maximum(m_br, 1e-18)))
            acc_bo[k].append(10.0 * np.log10(1.0 / np.maximum(m_bo, 1e-18)))
    return (
        {k: round(float(np.mean(np.concatenate(v))), 4) for k, v in acc_ro.items()},
        {k: round(float(np.mean(np.concatenate(v))), 4) for k, v in acc_br.items()},
        {k: round(float(np.mean(np.concatenate(v))), 4) for k, v in acc_bo.items()},
    )


def _fit_ccm(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    x = np.concatenate([src.reshape(-1, 3), np.ones((src.size // 3, 1))], axis=1)
    y = dst.reshape(-1, 3)
    return np.linalg.solve(x.T @ x, x.T @ y)


def _psnr_mean(preds: List[np.ndarray], targets: List[np.ndarray]) -> Tuple[float, float]:
    psnrs, mses = [], []
    for p, t in zip(preds, targets):
        mse = float(np.mean((p - t) ** 2))
        mses.append(mse)
        psnrs.append(10.0 * math.log10(1.0 / mse) if mse > 0.0 else float("inf"))
    return float(np.mean(psnrs)), float(np.mean(mses))


def _fit_apply_isp(raw_in: np.ndarray, off_in: np.ndarray, preds_out: List[np.ndarray], off_out: List[np.ndarray]) -> Dict[str, Any]:
    _, base_mse = _psnr_mean(preds_out, off_out)
    base_psnr, _ = _psnr_mean(preds_out, off_out)
    xr, yr = raw_in.reshape(-1), off_in.reshape(-1)
    xm, ym = float(xr.mean()), float(yr.mean())
    a = float(np.mean((xr - xm) * (yr - ym)) / np.mean((xr - xm) ** 2))
    b = ym - a * xm
    sc_psnr, sc_mse = _psnr_mean([np.clip(a * p + b, 0.0, 1.0) for p in preds_out], off_out)

    ch_preds = []
    ch_ab = []
    for c in range(3):
        xc, yc = raw_in[..., c].reshape(-1), off_in[..., c].reshape(-1)
        xcm, ycm = float(xc.mean()), float(yc.mean())
        ac = float(np.mean((xc - xcm) * (yc - ycm)) / np.mean((xc - xcm) ** 2))
        ch_ab.append((ac, ycm - ac * xcm))
    for p in preds_out:
        out = np.empty_like(p)
        for c, (ac, bc) in enumerate(ch_ab):
            out[..., c] = np.clip(ac * p[..., c] + bc, 0.0, 1.0)
        ch_preds.append(out)
    ch_psnr, ch_mse = _psnr_mean(ch_preds, off_out)

    w_ccm = _fit_ccm(raw_in, off_in)
    ccm_preds = [np.clip((np.concatenate([p.reshape(-1, 3), np.ones((p.shape[0] * p.shape[1], 1))], axis=1) @ w_ccm).reshape(p.shape), 0.0, 1.0) for p in preds_out]
    ccm_psnr, ccm_mse = _psnr_mean(ccm_preds, off_out)
    return {
        "uncorrected_psnr": round(base_psnr, 4),
        "scalar_psnr": round(sc_psnr, 4), "scalar_mse_red_pct": round(100.0 * (1.0 - sc_mse / base_mse), 2),
        "channel_psnr": round(ch_psnr, 4), "channel_mse_red_pct": round(100.0 * (1.0 - ch_mse / base_mse), 2),
        "ccm_psnr": round(ccm_psnr, 4), "ccm_mse_red_pct": round(100.0 * (1.0 - ccm_mse / base_mse), 2),
    }


def verify_e3_oxford_shift_and_isp() -> Dict[str, Any]:
    mf_path = ROOT / "output/cross_dataset/oxford_spires/eval/o2/manifest_official_cam0_128.json"
    rv_dir = ROOT / "output/cross_dataset/oxford_spires/diagnostics/oxf_domain/raw_virtual"
    oxf_root = ROOT / "output/graduation/seed_oxf_r1"
    miss = _missing([mf_path, rv_dir, oxf_root / "oxf_b0_s1/eval_seed_oxf_r1/nvs_and_depth/renders"])
    if miss:
        return {"status": "unavailable", "missing_paths": miss}

    entries = json.loads(mf_path.read_text(encoding="utf-8"))["entries"]
    off_gts, raw_gts, splits, uids = [], [], [], []
    for e in entries:
        rv = rv_dir / f"{e['uid'].replace(':', '_')}.npz"
        if not rv.is_file():
            continue
        off_img = Path(e["image_path"])
        if not off_img.is_file():
            return {"status": "unavailable", "missing_paths": [str(off_img)]}
        off_gts.append(_resample_official(e))
        with np.load(str(rv), allow_pickle=True) as d:
            raw_gts.append(np.asarray(d["virtual"], dtype=np.float64)[:, :, ::-1] / 255.0)
        splits.append(e["split"])
        uids.append(e["uid"])

    splits_arr = np.asarray(splits)
    in_idx, out_idx = np.flatnonzero(splits_arr == "in"), np.flatnonzero(splits_arr == "out")
    off_stack, raw_stack = np.stack(off_gts), np.stack(raw_gts)

    isp_3seed: Dict[str, Any] = {}
    s1_b0_preds: List[np.ndarray] = []
    for kind in ("b0", "bdg"):
        arm_isp = []
        for seed in (1, 2, 3):
            rdir = oxf_root / f"oxf_{kind}_s{seed}/eval_seed_oxf_r1/nvs_and_depth/renders"
            preds = [np.asarray(Image.open(rdir / f"{sp}_{uid}.png").convert("RGB"), dtype=np.float64) / 255.0 for sp, uid in zip(splits, uids)]
            if kind == "b0" and seed == 1:
                s1_b0_preds = preds
            arm_isp.append(_fit_apply_isp(raw_stack[in_idx], off_stack[in_idx], [preds[i] for i in out_idx], [off_gts[i] for i in out_idx]))
        isp_3seed[kind] = {k: round(float(np.mean([a[k] for a in arm_isp])), 4) for k in arm_isp[0]}

    w_all = _fit_ccm(raw_stack, off_stack)
    x_all = np.concatenate([raw_stack.reshape(-1, 3), np.ones((raw_stack.size // 3, 1))], axis=1)
    raw_ccm = np.clip((x_all @ w_all).reshape(raw_stack.shape), 0.0, 1.0)
    s1_b0_stack = np.stack(s1_b0_preds)

    dxs = [-1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0]
    dys = [-1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0]
    grid_raw_off, grid_b0_raw, grid_b0_off = _eval_shift_grids(raw_ccm, s1_b0_stack, raw_stack, off_stack, dxs, dys)

    peak_raw_off = max(grid_raw_off.items(), key=lambda kv: kv[1])
    peak_b0_raw = max(grid_b0_raw.items(), key=lambda kv: kv[1])
    peak_b0_off = max(grid_b0_off.items(), key=lambda kv: kv[1])
    ok = (
        len(uids) == 127
        and len(in_idx) == 23
        and len(out_idx) == 104
        and all(math.isfinite(v) and v > 0.0 for v in (
            isp_3seed["b0"]["ccm_psnr"], isp_3seed["bdg"]["ccm_psnr"],
            peak_raw_off[1], peak_b0_raw[1], peak_b0_off[1],
        ))
        and peak_raw_off[0] == "(+0.0,-1.0)"
        and grid_b0_raw["(+0.0,+1.0)"] > grid_b0_raw["(+0.0,+0.5)"] > grid_b0_raw["(+0.0,+0.0)"]
        and grid_b0_raw["(+1.0,+1.5)"] > grid_b0_raw["(+0.5,+1.5)"] > grid_b0_raw["(+0.0,+1.0)"]
        and grid_b0_off["(+1.0,+0.0)"] > grid_b0_off["(+0.5,+0.0)"] > grid_b0_off["(+0.0,+0.0)"]
    )
    return {
        "status": "verified" if ok else "disputed",
        "inputs": {
            "n_matched": len(uids),
            "n_in": int(len(in_idx)),
            "n_out": int(len(out_idx)),
            "in23_is_primary_test_split": bool(len(in_idx) == 23 and len(out_idx) == 104),
        },
        "method": "Bilinear edge-padded slice shift (dx in [-1.0,+2.0], dy in [-1.5,+2.0], step 0.5), per-frame mean PSNR, RGB in [0,1]; ISP 3x3 CCM fit on in23 evaluated on out104; raw_ccm->off_gt grid fits CCM on all 127 matched frames solely to separate geometry from global color mismatch",
        "results": {
            "isp_in23_to_out104_3seed": isp_3seed,
            "shift_highlights": {
                "raw_ccm_to_off_gt": {"(0,0)": grid_raw_off["(+0.0,+0.0)"], "(0,-0.5)": grid_raw_off["(+0.0,-0.5)"], "(0,-1.0)": grid_raw_off["(+0.0,-1.0)"], "peak": list(peak_raw_off)},
                "oxf_b0_s1_to_raw_virtual": {"(0,0)": grid_b0_raw["(+0.0,+0.0)"], "(0,+0.5)": grid_b0_raw["(+0.0,+0.5)"], "(0,+1.0)": grid_b0_raw["(+0.0,+1.0)"], "(+0.5,+1.5)": grid_b0_raw["(+0.5,+1.5)"], "(+1.0,+1.5)": grid_b0_raw["(+1.0,+1.5)"], "peak": list(peak_b0_raw)},
                "oxf_b0_s1_to_off_gt": {"(0,0)": grid_b0_off["(+0.0,+0.0)"], "(+0.5,0)": grid_b0_off["(+0.5,+0.0)"], "(+1.0,0)": grid_b0_off["(+1.0,+0.0)"], "peak": list(peak_b0_off)},
            },
            "grid_raw_ccm_to_off_gt": grid_raw_off,
            "grid_oxf_b0_s1_to_raw_virtual": grid_b0_raw,
            "grid_oxf_b0_s1_to_off_gt": grid_b0_off,
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Pure-CPU verifier for AUDIT-RECONCILE-20261209 errata E1-E3.")
    ap.add_argument("--output", default=None, help="Optional output JSON path (read-only stdout if omitted).")
    args = ap.parse_args()
    payload = {
        "schema": "audit-reconcile-20261209-v1",
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "python_executable": sys.executable,
        "python_version": platform.python_version(),
        "numpy_version": np.__version__,
        "pillow_version": Image.__version__,
        "git_head": _git_head(),
        "e1_causal_2dgs_deadlock": verify_e1_causal_2dgs(),
        "e2_backend_zero_timeshift": verify_e2_backend_zero_timeshift(),
        "e3_oxford_shift_and_isp": verify_e3_oxford_shift_and_isp(),
    }
    text = json.dumps(payload, indent=2) + "\n"
    if args.output:
        out_p = Path(args.output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    statuses = [payload[k]["status"] for k in ("e1_causal_2dgs_deadlock", "e2_backend_zero_timeshift", "e3_oxford_shift_and_isp")]
    return 0 if all(s == "verified" for s in statuses) else 1


if __name__ == "__main__":
    raise SystemExit(main())
