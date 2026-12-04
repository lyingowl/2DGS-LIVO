#!/usr/bin/env python3
"""Unified 10 Hz ATE/RPE, cross-lever, and zero-semantic telemetry evaluator for FRONT-ZERO-R1."""
import argparse
import csv
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.front_base_r1.evaluate_base import (
    DATASETS_DIR,
    OXFORD_GT,
    _state_stats,
    brackets,
    has_nondegenerate_rot,
    interpolate,
    parse_diag_log,
    rmse,
    umeyama_ate_with_lever,
    unique_pose,
)

BASE_OUT = Path("output/graduation/front_base_r1")
ZERO_OUT = Path("output/graduation/front_zero_r1")
BASE_SUMMARY = Path("research/experiments/closed/FRONT-BASE-R1/summary.json")
ACTIVE_OUT = Path("research/experiments/active/FRONT-ZERO-R1")

CPU_ARMS_M3DGR = ("A_raw", "B_lio", "E_fullres_th150", "Z1_vio_robust", "Z2_lio_vio_robust")
ALL_ARMS_M3DGR = ("A_raw", "B_lio", "E_fullres_th150", "Z1_vio_robust", "Z2_lio_vio_robust", "Z3_2dgs_prior")
CPU_ARMS_OXF = ("A_raw", "B_lio", "C_th150", "Z1_vio_robust", "Z2_lio_vio_robust")
ALL_ARMS_OXF = ("A_raw", "B_lio", "C_th150", "Z1_vio_robust", "Z2_lio_vio_robust", "Z3_2dgs_prior")


def parse_zero_diag(diag_path: Path) -> Dict[str, Any]:
    """Parse Z telemetry lines written by zero_semantic.patch."""
    if not diag_path.exists():
        return {}
    z_rows = []
    with diag_path.open() as f:
        for line in f:
            parts = line.split()
            if parts and parts[0] == "Z" and len(parts) >= 12:
                z_rows.append([float(x) for x in parts[2:12]])
    if not z_rows:
        return {}
    arr = np.array(z_rows, dtype=np.float64)
    return dict(
        zero_updates=int(len(arr)),
        vio_ncc_rej_total=int(arr[:, 0].sum()),
        vio_prior_rej_total=int(arr[:, 1].sum()),
        vio_rollback_total=int(arr[:, 2].sum()),
        vio_map_skip_total=int(arr[:, 3].sum()),
        vio_eff_w_mean=float(arr[:, 4].mean()),
        lio_prior_veto_total=int(arr[:, 5].sum()),
        lio_map_skip_total=int(arr[:, 6].sum()),
        lio_eff_w_mean=float(arr[:, 7].mean()),
        gs_query_p50_ms=float(np.percentile(arr[:, 8], 50)),
        gs_update_p50_ms=float(np.percentile(arr[:, 9], 50)),
    )


def arm_dir_for(seq: str, arm: str) -> Path:
    base_dir = BASE_OUT / seq / arm
    if arm in ("A_raw", "B_lio", "C_th150", "D_fullres_th1000", "E_fullres_th150"):
        return base_dir
    return ZERO_OUT / seq / arm


def evaluate_sequence(
    seq: str, gt_path: Path, arm_names: Tuple[str, ...], frozen_lever_m: Optional[np.ndarray]
) -> Dict[str, Any]:
    """Evaluate all requested arms on a common 10 Hz state clock."""
    gt = unique_pose(np.loadtxt(gt_path))
    has_6dof = has_nondegenerate_rot(gt)
    trajs: Dict[str, np.ndarray] = {}
    arm_info: Dict[str, Dict[str, Any]] = {}
    valid_arms: List[str] = []
    for arm in arm_names:
        adir = arm_dir_for(seq, arm)
        rc_p = adir / "exit_code.txt"
        st_p = adir / "state.txt"
        rc = int(rc_p.read_text().strip()) if rc_p.exists() else -1
        if rc != 0 or not st_p.exists() or st_p.stat().st_size == 0:
            arm_info[arm] = dict(exit_code=rc, status="failed")
            continue
        data = np.loadtxt(st_p, dtype=str, ndmin=2)
        poses = unique_pose(data[:, :8].astype(float))
        trajs[arm] = poses
        info = dict(exit_code=rc, status="ok", **_state_stats(data, poses, gt[0, 0], gt[-1, 0]))
        info.update(parse_diag_log(adir / "diag.txt"))
        z_diag = parse_zero_diag(adir / "diag.txt")
        if z_diag:
            info["zero_diag"] = z_diag
        gs_p = adir / "gs_stats.json"
        if gs_p.exists():
            info["gs_stats"] = json.loads(gs_p.read_text())
        arm_info[arm] = info
        valid_arms.append(arm)

    t_lo = max(gt[0, 0], max(trajs[a][0, 0] for a in valid_arms))
    t_hi = min(gt[-1, 0], min(trajs[a][-1, 0] for a in valid_arms))
    ticks = np.arange(int(np.ceil(t_lo * 10)), int(np.floor(t_hi * 10)) + 1, dtype=np.int64)
    common = brackets(gt, ticks / 10.0)
    for a in valid_arms:
        common &= brackets(trajs[a], ticks / 10.0)
    times = ticks[common] / 10.0
    p_gt, r_gt = interpolate(gt, times)
    _, left, right = np.intersect1d(ticks[common] + 10, ticks[common], return_indices=True)
    y = p_gt - p_gt.mean(axis=0)
    gt_rel = y[right] - y[left]
    gt_rel_rot = (r_gt[left].inv() * r_gt[right]) if has_6dof else None

    for a in valid_arms:
        xyz, rot = interpolate(trajs[a], times)
        x = xyz - xyz.mean(axis=0)
        u, _, vt = np.linalg.svd(x.T @ y)
        aligned = x @ u @ np.diag([1.0, 1.0, np.linalg.det(u @ vt)]) @ vt
        errs = np.linalg.norm(aligned - y, axis=1)
        rpe_w = 100.0 * rmse(np.linalg.norm((aligned[right] - aligned[left]) - gt_rel, axis=1))
        rpe_deg = rmse(np.rad2deg((gt_rel_rot.inv() * (rot[left].inv() * rot[right])).magnitude())) if gt_rel_rot is not None else None
        arm_info[a].update(ate_cm=100.0 * rmse(errs), ate_med_cm=100.0 * float(np.median(errs)), rpe_world_1s_cm=rpe_w, rpe_1s_deg=rpe_deg)
        if frozen_lever_m is not None:
            arm_info[a]["ate_lever_cm"] = umeyama_ate_with_lever(xyz, rot, p_gt, frozen_lever_m)
    if "A_raw" in arm_info and "ate_cm" in arm_info["A_raw"]:
        b_raw = arm_info["A_raw"]["ate_cm"]
        b_lev = arm_info["A_raw"].get("ate_lever_cm")
        for a in valid_arms:
            arm_info[a]["delta_vs_raw_pct"] = (arm_info[a]["ate_cm"] - b_raw) / b_raw * 100.0
            if b_lev and "ate_lever_cm" in arm_info[a]:
                arm_info[a]["delta_lever_vs_raw_pct"] = (arm_info[a]["ate_lever_cm"] - b_lev) / b_lev * 100.0
    return dict(sequence=seq, has_6dof_gt=has_6dof, common_10hz=int(len(times)), pairs_1s=int(len(left)), arms=arm_info)


def load_frozen_cross_levers() -> Dict[str, Optional[np.ndarray]]:
    """Return frozen FRONT-BASE-R1 cross-sequence B_lio lever arms (meters) for D01/D02 only."""
    if not BASE_SUMMARY.exists():
        return {}
    levs = json.loads(BASE_SUMMARY.read_text()).get("fitted_b_lio_levers_cm", {})
    out: Dict[str, Optional[np.ndarray]] = {}
    if "Dynamic02" in levs:
        out["Dynamic01"] = np.array(levs["Dynamic02"], dtype=np.float64) / 100.0
    if "Dynamic01" in levs:
        out["Dynamic02"] = np.array(levs["Dynamic01"], dtype=np.float64) / 100.0
    return out


def check_z0_parity() -> Dict[str, Any]:
    """Verify Dynamic02 Z0_parity matches FRONT-BASE-R1 A_raw within 0.05 cm."""
    gt = unique_pose(np.loadtxt(DATASETS_DIR / "Dynamic02.txt"))
    base_p = unique_pose(np.loadtxt(BASE_OUT / "Dynamic02/A_raw/state.txt", dtype=str, ndmin=2)[:, :8].astype(float))
    z0_p = unique_pose(np.loadtxt(ZERO_OUT / "Dynamic02/Z0_parity/state.txt", dtype=str, ndmin=2)[:, :8].astype(float))
    ticks = np.arange(int(np.ceil(max(gt[0, 0], base_p[0, 0], z0_p[0, 0]) * 10)), int(np.floor(min(gt[-1, 0], base_p[-1, 0], z0_p[-1, 0]) * 10)) + 1)
    g = ticks[brackets(gt, ticks / 10.0) & brackets(base_p, ticks / 10.0) & brackets(z0_p, ticks / 10.0)] / 10.0
    p_gt, _ = interpolate(gt, g)
    y = p_gt - p_gt.mean(axis=0)
    ates = {}
    for name, arr in (("A_raw", base_p), ("Z0_parity", z0_p)):
        xyz, _ = interpolate(arr, g)
        x = xyz - xyz.mean(axis=0)
        u, _, vt = np.linalg.svd(x.T @ y)
        ates[name] = 100.0 * rmse(np.linalg.norm(x @ u @ np.diag([1.0, 1.0, np.linalg.det(u @ vt)]) @ vt - y, axis=1))
    diff = abs(ates["Z0_parity"] - ates["A_raw"])
    assert diff <= 0.05, f"Z0_parity drift {diff:.4f} cm > 0.05 cm"
    return dict(A_raw_cm=ates["A_raw"], Z0_parity_cm=ates["Z0_parity"], abs_diff_cm=diff)


def run_eval(stage: str, out_dir: Path) -> Dict[str, Any]:
    m3_arms = CPU_ARMS_M3DGR if stage == "cpu" else ALL_ARMS_M3DGR
    ox_arms = CPU_ARMS_OXF if stage == "cpu" else ALL_ARMS_OXF
    specs = {
        "Dynamic01": (DATASETS_DIR / "Dynamic01.txt", m3_arms),
        "Dynamic02": (DATASETS_DIR / "Dynamic02.txt", m3_arms),
        "Dynamic03": (DATASETS_DIR / "Dynamic03.txt", m3_arms),
        "Oxford_keble_04": (OXFORD_GT, ox_arms),
    }
    levers = load_frozen_cross_levers()
    results = {s: evaluate_sequence(s, gt, arms, levers.get(s)) for s, (gt, arms) in specs.items()}
    rows: List[Dict[str, Any]] = []
    for s, (_, arms) in specs.items():
        res = results[s]
        for arm in arms:
            a = res["arms"][arm]
            zd = a.get("zero_diag", {})
            gs = a.get("gs_stats", {})
            vio = a.get("V", {})
            lio = a.get("L", {})
            rows.append(dict(
                sequence=s, arm=arm, exit_code=a["exit_code"], common_10hz=res["common_10hz"],
                ate_cm=round(a["ate_cm"], 4) if "ate_cm" in a else None,
                delta_raw_pct=round(a["delta_vs_raw_pct"], 2) if "delta_vs_raw_pct" in a else None,
                ate_lever_cm=round(a["ate_lever_cm"], 4) if "ate_lever_cm" in a else None,
                delta_lever_pct=round(a["delta_lever_vs_raw_pct"], 2) if "delta_lever_vs_raw_pct" in a else None,
                rpe_w_cm=round(a["rpe_world_1s_cm"], 4) if "rpe_world_1s_cm" in a else None,
                rpe_deg=round(a["rpe_1s_deg"], 4) if a.get("rpe_1s_deg") is not None else None,
                lio_p50_ms=round(lio["p50_ms"], 2) if "p50_ms" in lio else None,
                vio_p50_ms=round(vio["p50_ms"], 2) if "p50_ms" in vio else None,
                vio_eff_w=round(zd["vio_eff_w_mean"], 2) if "vio_eff_w_mean" in zd else None,
                vio_ncc_rej=zd.get("vio_ncc_rej_total"),
                vio_prior_rej=zd.get("vio_prior_rej_total"),
                lio_veto=zd.get("lio_prior_veto_total"),
                lio_skip=zd.get("lio_map_skip_total"),
                gs_vram_mib=gs.get("peak_vram_mib"),
                gs_causal_viol=gs.get("causal_violations"),
            ))
    parity = check_z0_parity() if (ZERO_OUT / "Dynamic02/Z0_parity/state.txt").exists() else None
    payload = dict(stage=stage, parity_z0=parity, sequences=results)
    out_dir.mkdir(parents=True, exist_ok=True)
    ZERO_OUT.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(json.dumps(payload, indent=2) + "\n")
    (ZERO_OUT / "summary.json").write_text(json.dumps(payload, indent=2) + "\n")
    with (out_dir / "summary_table.csv").open("w") as f:
        w = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(
            f"{r['sequence']:16s} {r['arm']:18s} ATE={r['ate_cm']} ({r['delta_raw_pct']}%) "
            f"| lev={r['ate_lever_cm']} ({r['delta_lever_pct']}%) | RPEw={r['rpe_w_cm']} "
            f"| Vw={r['vio_eff_w']} veto={r['lio_veto']} lskip={r['lio_skip']} vram={r['gs_vram_mib']}"
        )
    return payload


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--stage", choices=("cpu", "all", "parity"), default="all")
    p.add_argument("--out", default=str(ACTIVE_OUT))
    a = p.parse_args()
    if a.stage == "parity":
        print(json.dumps(check_z0_parity(), indent=2))
    else:
        run_eval(a.stage, Path(a.out))
