"""Trajectory ATE/RPE and zero-semantic LIO/VIO residual evaluator for FRONT-BASE-R1."""
import csv
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from scipy.spatial.transform import Rotation, Slerp

ACTIVE_OUT = Path("research/experiments/closed/FRONT-BASE-R1")
OUTPUT_ROOT = Path("output/graduation/front_base_r1")
DATASETS_DIR = Path("/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets")
OXFORD_GT = Path("output/cross_dataset/oxford_spires/assets/downloads/gt-tum.txt")

SEQ_SPECS = {
    "Dynamic01": dict(gt=DATASETS_DIR / "Dynamic01.txt", arms=("A_raw", "B_lio", "C_th150", "D_fullres_th1000", "E_fullres_th150")),
    "Dynamic02": dict(gt=DATASETS_DIR / "Dynamic02.txt", arms=("A_raw", "B_lio", "C_th150", "D_fullres_th1000", "E_fullres_th150")),
    "Dynamic03": dict(gt=DATASETS_DIR / "Dynamic03.txt", arms=("A_raw", "B_lio", "C_th150", "D_fullres_th1000", "E_fullres_th150")),
    "Oxford_keble_04": dict(gt=OXFORD_GT, arms=("A_raw", "B_lio", "C_th150")),
}

D02_R1_PARITY_CM = {"A_raw": 14.1473, "B_lio": 13.7367, "C_th150": 13.8820}


def unique_pose(rows: np.ndarray) -> np.ndarray:
    """Sort timestamps stably and drop exact duplicates, rejecting negative steps."""
    if len(rows) < 2 or not np.isfinite(rows).all():
        raise ValueError("invalid or non-finite poses")
    order = np.argsort(rows[:, 0], kind="stable")
    rows = rows[order]
    diffs = np.diff(rows[:, 0])
    if (diffs < 0).any():
        raise ValueError("out-of-order timestamps")
    return rows[np.r_[diffs > 0, True]]


def brackets(poses: np.ndarray, grid: np.ndarray) -> np.ndarray:
    stamps = poses[:, 0]
    hi = np.searchsorted(stamps, grid).clip(1, len(stamps) - 1)
    return (grid >= stamps[0]) & (grid <= stamps[-1]) & ((stamps[hi] - stamps[hi - 1]) <= 0.25)


def interpolate(poses: np.ndarray, grid: np.ndarray) -> Tuple[np.ndarray, Rotation]:
    stamps = poses[:, 0]
    xyz = np.column_stack([np.interp(grid, stamps, poses[:, i]) for i in (1, 2, 3)])
    rot = Slerp(stamps, Rotation.from_quat(poses[:, 4:8]))(grid)
    return xyz, rot


def has_nondegenerate_rot(poses: np.ndarray) -> bool:
    """Return True unless quaternions are essentially constant (e.g., position-only RTK GT)."""
    q = poses[:, 4:8]
    q_norm = q / np.linalg.norm(q, axis=1, keepdims=True)
    dots = np.abs(q_norm @ q_norm[0])
    return bool(np.min(dots) < 0.9999)


def rmse(vals: np.ndarray) -> float:
    return float(np.sqrt(np.mean(vals ** 2)))


def fit_lever_arm(p_est: np.ndarray, r_est: Rotation, p_gt: np.ndarray) -> np.ndarray:
    """Joint LM estimate of rigid SE(3) alignment and fixed IMU-to-GT body lever arm (meters)."""
    from scipy.optimize import least_squares

    rm_est = r_est.as_matrix()
    y = p_gt - p_gt.mean(axis=0)
    x = p_est - p_est.mean(axis=0)
    u, _, vt = np.linalg.svd(x.T @ y)
    R0 = (u @ np.diag([1.0, 1.0, np.linalg.det(u @ vt)]) @ vt).T
    p0 = np.concatenate([Rotation.from_matrix(R0).as_rotvec(), np.zeros(3)])

    def _res(params: np.ndarray) -> np.ndarray:
        R_w = Rotation.from_rotvec(params[:3]).as_matrix()
        pts = p_est + np.einsum("nij,j->ni", rm_est, params[3:])
        return ((pts - pts.mean(axis=0)) @ R_w.T - y).ravel()

    return least_squares(_res, p0, method="lm").x[3:]


def umeyama_ate_with_lever(p_est: np.ndarray, r_est: Rotation, p_gt: np.ndarray, l_body: np.ndarray) -> float:
    """Compute fixed-scale SE(3) Umeyama ATE RMSE (cm) after applying a fixed body lever arm."""
    pts = p_est + np.einsum("nij,j->ni", r_est.as_matrix(), l_body)
    x, y = pts - pts.mean(axis=0), p_gt - p_gt.mean(axis=0)
    u, _, vt = np.linalg.svd(x.T @ y)
    sign = np.linalg.det(u @ vt)
    aligned = x @ u @ np.diag([1.0, 1.0, sign]) @ vt
    return 100.0 * rmse(np.linalg.norm(aligned - y, axis=1))


def parse_diag_log(diag_path: Path) -> Dict[str, Any]:
    """Parse per-update LIO ptpl and VIO patch photometric error summaries from diag.txt."""
    if not diag_path.exists():
        return {}
    l_rows, v_rows = [], []
    with diag_path.open() as f:
        for line in f:
            parts = line.split()
            if not parts:
                continue
            if parts[0] == "L" and len(parts) >= 10:
                l_rows.append([float(x) for x in parts[2:10]])
            elif parts[0] == "V" and len(parts) >= 12:
                v_rows.append([float(x) for x in parts[2:12]])
    out: Dict[str, Any] = {}
    if l_rows:
        arr = np.array(l_rows, dtype=np.float64)
        pv, ptpl = arr[:, 0], arr[:, 1]
        ratio = np.divide(ptpl, pv, out=np.zeros_like(ptpl), where=pv > 0)
        tot_ptpl = float(ptpl.sum())
        out["lio_diag"] = dict(
            updates=len(arr),
            pv_med=float(np.median(pv)),
            ptpl_med=float(np.median(ptpl)),
            match_ratio_med=float(np.median(ratio)),
            abs_res_mean_m=float(arr[:, 2].mean()),
            abs_res_p90_med_m=float(np.median(arr[:, 3])),
            abs_res_p99_med_m=float(np.median(arr[:, 4])),
            frac_gt_5cm=float(arr[:, 5].sum() / tot_ptpl) if tot_ptpl > 0 else 0.0,
            frac_gt_10cm=float(arr[:, 6].sum() / tot_ptpl) if tot_ptpl > 0 else 0.0,
            frac_gt_20cm=float(arr[:, 7].sum() / tot_ptpl) if tot_ptpl > 0 else 0.0,
        )
    if v_rows:
        arr = np.array(v_rows, dtype=np.float64)
        cand = arr[:, 0]
        tot_cand = float(cand.sum())
        out["vio_diag"] = dict(
            updates=len(arr),
            cand_med=float(np.median(cand)),
            kept_med=float(np.median(arr[:, 1])),
            err_mean=float(arr[:, 3].mean()),
            err_p90_med=float(np.median(arr[:, 4])),
            err_p99_med=float(np.median(arr[:, 5])),
            frac_gt_78=float(arr[:, 6].sum() / tot_cand) if tot_cand > 0 else 0.0,
            frac_gt_150=float(arr[:, 7].sum() / tot_cand) if tot_cand > 0 else 0.0,
            frac_gt_300=float(arr[:, 8].sum() / tot_cand) if tot_cand > 0 else 0.0,
            frac_gt_1000=float(arr[:, 9].sum() / tot_cand) if tot_cand > 0 else 0.0,
        )
    return out


def _state_stats(data: np.ndarray, poses: np.ndarray, gt_start: float, gt_end: float) -> Dict[str, Any]:
    diffs = np.diff(poses[:, 0])
    info: Dict[str, Any] = dict(
        start=float(poses[0, 0]),
        end=float(poses[-1, 0]),
        duration_s=float(poses[-1, 0] - poses[0, 0]),
        gap_max_s=float(diffs.max()) if len(diffs) else 0.0,
        gaps_gt_1s=int((diffs > 1.0).sum()),
        missing_start_s=float(poses[0, 0] - gt_start),
        missing_tail_s=float(gt_end - poses[-1, 0]),
    )
    for mode in ("L", "V"):
        sub = data[data[:, 8] == mode]
        if len(sub) == 0:
            continue
        acc, rem, lat = sub[:, 9:12].astype(float).T
        info[mode] = dict(
            frames=int(len(sub)),
            mean_accepted=float(acc.mean()),
            empty=int((acc == 0).sum()),
            p50_ms=float(np.percentile(lat, 50)),
            p95_ms=float(np.percentile(lat, 95)),
            rejected_by_gate=int(rem.sum()),
        )
    return info


def evaluate_sequence(seq: str, gt_path: Path, seq_dir: Path, arm_names: Tuple[str, ...]) -> Dict[str, Any]:
    """Compute common-clock Umeyama ATE, world-aligned 1s RPE, and zero-semantic residuals."""
    gt = unique_pose(np.loadtxt(gt_path))
    has_6dof_gt = has_nondegenerate_rot(gt)
    trajs: Dict[str, np.ndarray] = {}
    arm_info: Dict[str, Dict[str, Any]] = {}
    valid_arms: List[str] = []
    for arm in arm_names:
        adir = seq_dir / arm
        rc_p = adir / "exit_code.txt"
        rc = int(rc_p.read_text().strip()) if rc_p.exists() else -1
        st_p = adir / "state.txt"
        if rc != 0 or not st_p.exists() or st_p.stat().st_size == 0:
            arm_info[arm] = dict(exit_code=rc, status="failed")
            continue
        data = np.loadtxt(st_p, dtype=str, ndmin=2)
        poses = unique_pose(data[:, :8].astype(float))
        trajs[arm] = poses
        arm_info[arm] = dict(exit_code=rc, status="ok", **_state_stats(data, poses, gt[0, 0], gt[-1, 0]))
        arm_info[arm].update(parse_diag_log(adir / "diag.txt"))
        valid_arms.append(arm)

    t_lo = max(gt[0, 0], max(trajs[a][0, 0] for a in valid_arms))
    t_hi = min(gt[-1, 0], min(trajs[a][-1, 0] for a in valid_arms))
    ticks = np.arange(int(np.ceil(t_lo * 10)), int(np.floor(t_hi * 10)) + 1, dtype=np.int64)
    common = brackets(gt, ticks / 10.0)
    for a in valid_arms:
        common &= brackets(trajs[a], ticks / 10.0)
    times = ticks[common] / 10.0
    target, target_rot = interpolate(gt, times)
    _, left, right = np.intersect1d(ticks[common] + 10, ticks[common], return_indices=True)
    y = target - target.mean(axis=0)
    gt_rel_world = y[right] - y[left]
    gt_rel_rot = (target_rot[left].inv() * target_rot[right]) if has_6dof_gt else None

    for a in valid_arms:
        xyz, rot = interpolate(trajs[a], times)
        x = xyz - xyz.mean(axis=0)
        u, _, vt = np.linalg.svd(x.T @ y)
        sign = np.linalg.det(u @ vt)
        R_align = (u @ np.diag([1.0, 1.0, sign]) @ vt).T  # aligns x column vectors: x @ R_align.T
        aligned = x @ u @ np.diag([1.0, 1.0, sign]) @ vt
        errs_m = np.linalg.norm(aligned - y, axis=1)
        rel_world = aligned[right] - aligned[left]
        rpe_world_cm = 100.0 * rmse(np.linalg.norm(rel_world - gt_rel_world, axis=1))
        rel_rot = rot[left].inv() * rot[right]
        rpe_deg = rmse(np.rad2deg((gt_rel_rot.inv() * rel_rot).magnitude())) if gt_rel_rot is not None else None
        _ = R_align
        arm_info[a].update(
            ate_cm=100.0 * rmse(errs_m),
            ate_med_cm=100.0 * float(np.median(errs_m)),
            ate_p95_cm=100.0 * float(np.percentile(errs_m, 95)),
            rpe_world_1s_cm=rpe_world_cm,
            rpe_1s_deg=rpe_deg,
        )
    if "A_raw" in arm_info and "ate_cm" in arm_info["A_raw"]:
        base_ate = arm_info["A_raw"]["ate_cm"]
        for a in valid_arms:
            arm_info[a]["delta_vs_raw_pct"] = (arm_info[a]["ate_cm"] - base_ate) / base_ate * 100.0
    return dict(
        sequence=seq,
        has_6dof_gt=has_6dof_gt,
        common_10hz=int(len(times)),
        requested_10hz=int(len(ticks)),
        pairs_1s=int(len(left)),
        first_s=float(times[0]),
        last_s=float(times[-1]),
        arms=arm_info,
        _aligned_cache=dict(times=times, p_gt=target, trajs=trajs) if valid_arms else None,
    )


def _attach_lever_diagnostics(results: Dict[str, Any]) -> Dict[str, Any]:
    """Fit fixed B_lio body-to-GT lever arms and evaluate cross-validated true ATE on D01/D02."""
    fitted: Dict[str, np.ndarray] = {}
    cached: Dict[str, Any] = {}
    for seq, res in results.items():
        cache = res.pop("_aligned_cache", None)
        if not cache or "B_lio" not in cache["trajs"]:
            continue
        p_gt, times = cache["p_gt"], cache["times"]
        p_b, r_b = interpolate(cache["trajs"]["B_lio"], times)
        l_est = fit_lever_arm(p_b, r_b, p_gt)
        fitted[seq] = [round(float(v * 100.0), 4) for v in l_est]
        cached[seq] = (times, p_gt, cache["trajs"], l_est)

    cross_map = {"Dynamic01": "Dynamic02", "Dynamic02": "Dynamic01"}
    for seq, (times, p_gt, trajs, l_own) in cached.items():
        donor = cross_map.get(seq)
        l_use = cached[donor][3] if donor in cached else l_own
        mode = f"cross_{donor}" if donor in cached else "own_B_lio"
        res = results[seq]
        raw_v = None
        for arm, poses in trajs.items():
            pe, re = interpolate(poses, times)
            v = umeyama_ate_with_lever(pe, re, p_gt, l_use)
            res["arms"][arm]["ate_lever_cm"] = v
            res["arms"][arm]["lever_mode"] = mode
            if arm == "A_raw":
                raw_v = v
        if raw_v and raw_v > 0:
            for arm in trajs:
                v = res["arms"][arm]["ate_lever_cm"]
                res["arms"][arm]["delta_lever_vs_raw_pct"] = (v - raw_v) / raw_v * 100.0
    return fitted


def run_all(out_dir: Path = ACTIVE_OUT) -> Dict[str, Any]:
    results = {}
    for seq, sp in SEQ_SPECS.items():
        results[seq] = evaluate_sequence(seq, sp["gt"], OUTPUT_ROOT / seq, sp["arms"])
    levers = _attach_lever_diagnostics(results)
    rows: List[Dict[str, Any]] = []
    for seq, sp in SEQ_SPECS.items():
        res = results[seq]
        for arm in sp["arms"]:
            a = res["arms"][arm]
            lio = a.get("L", {})
            vio = a.get("V", {})
            ld = a.get("lio_diag", {})
            vd = a.get("vio_diag", {})
            rows.append(
                dict(
                    sequence=seq,
                    arm=arm,
                    exit_code=a["exit_code"],
                    common_10hz=res["common_10hz"],
                    ate_cm=round(a["ate_cm"], 4) if "ate_cm" in a else None,
                    delta_vs_raw_pct=round(a["delta_vs_raw_pct"], 2) if "delta_vs_raw_pct" in a else None,
                    ate_lever_cm=round(a["ate_lever_cm"], 4) if "ate_lever_cm" in a else None,
                    delta_lever_vs_raw_pct=round(a["delta_lever_vs_raw_pct"], 2) if "delta_lever_vs_raw_pct" in a else None,
                    lever_mode=a.get("lever_mode"),
                    rpe_world_1s_cm=round(a["rpe_world_1s_cm"], 4) if "rpe_world_1s_cm" in a else None,
                    rpe_1s_deg=round(a["rpe_1s_deg"], 4) if a.get("rpe_1s_deg") is not None else None,
                    lio_frames=lio.get("frames"),
                    lio_p50_ms=lio.get("p50_ms"),
                    lio_p95_ms=lio.get("p95_ms"),
                    lio_res_p90_m=ld.get("abs_res_p90_med_m"),
                    lio_frac_gt10cm=ld.get("frac_gt_10cm"),
                    vio_frames=vio.get("frames"),
                    vio_empty=vio.get("empty"),
                    vio_p50_ms=vio.get("p50_ms"),
                    vio_p95_ms=vio.get("p95_ms"),
                    vio_frac_gt150=vd.get("frac_gt_150"),
                    vio_frac_gt1000=vd.get("frac_gt_1000"),
                )
            )
    d02 = results["Dynamic02"]["arms"]
    parity = {}
    for arm, exp in D02_R1_PARITY_CM.items():
        diff = abs(d02[arm]["ate_cm"] - exp)
        assert diff <= 0.05, f"Dynamic02 {arm} parity drift: {d02[arm]['ate_cm']:.4f} vs {exp}"
        parity[arm] = dict(measured_cm=d02[arm]["ate_cm"], front_dyn_r1_cm=exp, abs_diff_cm=diff)

    summary = dict(parity_dynamic02=parity, fitted_b_lio_levers_cm=levers, sequences=results)
    out_dir.mkdir(parents=True, exist_ok=True)
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    text = json.dumps(summary, indent=2) + "\n"
    (out_dir / "summary.json").write_text(text)
    (OUTPUT_ROOT / "summary.json").write_text(text)
    with (out_dir / "summary_table.csv").open("w") as f:
        w = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(
            f"{r['sequence']:16s} {r['arm']:16s} ATE={r['ate_cm']} cm ({r['delta_vs_raw_pct']}%) "
            f"| lever_ATE={r['ate_lever_cm']} cm ({r['delta_lever_vs_raw_pct']}%, {r['lever_mode']}) "
            f"| RPE_w={r['rpe_world_1s_cm']} cm | LIO_gt10cm={r['lio_frac_gt10cm']} VIO_gt150={r['vio_frac_gt150']}"
        )
    return summary


if __name__ == "__main__":
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else ACTIVE_OUT
    run_all(dest)
