#!/usr/bin/env python3
"""Post-run verification summary for OXF-RAM-FIX.

Combines:
1. 1 Hz /proc RAM analysis (from cross_dataset/oxford_spires/oxf_ram_obs/analyze_ram_obs.py)
2. B0 endpoint, legacy-vs-GATE trace, and replay metadata isolation (from analyze_b0_r1.py)
3. FAST-LIVO2 visual map prune statistics from launch.log
4. Matched-UID camera trajectory consistency vs OXF-RAM-OBS (0-287 s overlap)
"""
import argparse
import json
import os
import re
import numpy as np


PRUNE_RE = re.compile(
    r"\[ VIO \] Pruned visual map \(cutoff_id=(\d+)\): features=(\d+) points=(\d+) voxels=(\d+) remaining_voxels=(\d+)"
)


def parse_prune_stats(launch_log):
    cycles = 0
    tot_f = 0
    tot_p = 0
    tot_v = 0
    rem = []
    first_cutoff = None
    last_cutoff = None
    if os.path.exists(launch_log):
        with open(launch_log, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                m = PRUNE_RE.search(line)
                if not m:
                    continue
                cid, f, p, v, rv = (int(x) for x in m.groups())
                if first_cutoff is None:
                    first_cutoff = cid
                last_cutoff = cid
                cycles += 1
                tot_f += f
                tot_p += p
                tot_v += v
                rem.append(rv)
    return {
        "prune_cycles": cycles,
        "first_cutoff_id": first_cutoff,
        "last_cutoff_id": last_cutoff,
        "total_pruned_features": tot_f,
        "total_pruned_points": tot_p,
        "total_pruned_voxels": tot_v,
        "remaining_voxels_min": min(rem) if rem else None,
        "remaining_voxels_max": max(rem) if rem else None,
        "remaining_voxels_last": rem[-1] if rem else None,
    }


def load_uid_centers(run_dir):
    replay_dir = os.path.join(run_dir, "replay")
    manifest = os.path.join(replay_dir, "manifest.jsonl")
    out = {}
    if not os.path.exists(manifest):
        return out
    with open(manifest, "r", encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            if row.get("type") != "keyframe":
                continue
            uid = row.get("source_uid")
            p = os.path.join(replay_dir, row["path"])
            with np.load(p, allow_pickle=False) as d:
                T_cw = np.asarray(d["pose"], dtype=np.float64)
                R = T_cw[:3, :3]
                t = T_cw[:3, 3]
                c = -R.T @ t
                out[uid] = c
    return out


def align_se3_rmse(A, B):
    """Rigid Kabsch alignment R*A + t ~= B."""
    mu_a = A.mean(axis=0)
    mu_b = B.mean(axis=0)
    Ac = A - mu_a
    Bc = B - mu_b
    H = Ac.T @ Bc
    U, _, Vt = np.linalg.svd(H)
    R = Vt.T @ U.T
    if np.linalg.det(R) < 0:
        Vt[-1, :] *= -1
        R = Vt.T @ U.T
    t = mu_b - R @ mu_a
    pred = (A @ R.T) + t
    errs = np.linalg.norm(pred - B, axis=1)
    return {
        "rmse_m": float(np.sqrt(np.mean(errs ** 2))),
        "median_m": float(np.median(errs)),
        "p95_m": float(np.percentile(errs, 95)),
        "max_m": float(np.max(errs)),
        "rot_deg": float(np.degrees(np.arccos(np.clip((np.trace(R) - 1.0) / 2.0, -1.0, 1.0)))),
        "trans_norm_m": float(np.linalg.norm(t)),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fix-run-dir", default="/home/zcyf/Project/2d-gaussian-splatting/output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix")
    ap.add_argument("--obs-run-dir", default="/home/zcyf/Project/2d-gaussian-splatting/output/cross_dataset/oxford_spires/runs/20261118T_oxf_ram_obs")
    args = ap.parse_args()

    fix_dir = args.fix_run_dir
    out_dir = os.path.join(fix_dir, "fix_verification")
    os.makedirs(out_dir, exist_ok=True)

    ram_fix = json.load(open(os.path.join(fix_dir, "ram_analysis", "ram_obs_analysis.json"), encoding="utf-8"))
    ram_obs = json.load(open(os.path.join(args.obs_run_dir, "ram_analysis", "ram_obs_analysis.json"), encoding="utf-8"))
    b0_fix = json.load(open(os.path.join(fix_dir, "b0_analysis", "b0_r1_summary.json"), encoding="utf-8"))
    prune_stats = parse_prune_stats(os.path.join(fix_dir, "launch.log"))

    fix_centers = load_uid_centers(fix_dir)
    obs_centers = load_uid_centers(args.obs_run_dir)
    common_uids = sorted(set(fix_centers.keys()) & set(obs_centers.keys()))
    traj_cmp = {"common_uid_count": len(common_uids)}
    if len(common_uids) >= 3:
        A = np.stack([fix_centers[u] for u in common_uids], axis=0)
        B = np.stack([obs_centers[u] for u in common_uids], axis=0)
        raw_errs = np.linalg.norm(A - B, axis=1)
        traj_cmp["raw_world_diff"] = {
            "rmse_m": float(np.sqrt(np.mean(raw_errs ** 2))),
            "median_m": float(np.median(raw_errs)),
            "p95_m": float(np.percentile(raw_errs, 95)),
            "max_m": float(np.max(raw_errs)),
        }
        traj_cmp["se3_aligned_diff"] = align_se3_rmse(A, B)

    summary = {
        "schema": "oxf-ram-fix-verification-v1",
        "fix_run_dir": fix_dir,
        "obs_run_dir": args.obs_run_dir,
        "ram_comparison_mib": {
            "obs_peak_fast_livo_pss": ram_obs["role_peaks_and_trigger_mib"]["fast_livo"]["peak_pss_mib"],
            "fix_peak_fast_livo_pss": ram_fix["role_peaks_and_trigger_mib"]["fast_livo"]["peak_pss_mib"],
            "obs_peak_fast_livo_anon": ram_obs["role_peaks_and_trigger_mib"]["fast_livo"]["peak_anon_mib"],
            "fix_peak_fast_livo_anon": ram_fix["role_peaks_and_trigger_mib"]["fast_livo"]["peak_anon_mib"],
            "obs_min_mem_available": ram_obs["extrema"]["trigger_min_mem_available"]["MemAvailable_mib"],
            "fix_min_mem_available": ram_fix["extrema"]["trigger_min_mem_available"]["MemAvailable_mib"],
            "obs_late_fast_livo_pss_slope_wall": ram_obs["stages_active_only"]["late_150s_plus"]["wall_slopes_per_s"]["fast_livo_Pss_mib"],
            "fix_late_fast_livo_pss_slope_wall": ram_fix["stages_active_only"]["late_150s_plus"]["wall_slopes_per_s"]["fast_livo_Pss_mib"],
            "obs_source_elapsed_sec": ram_obs["source_elapsed_sec"],
            "fix_source_elapsed_sec": ram_fix["source_elapsed_sec"],
            "obs_exit_code": ram_obs["observer_meta"]["controller_exit_code"],
            "fix_exit_code": ram_fix["observer_meta"]["controller_exit_code"],
        },
        "prune_stats": prune_stats,
        "b0_gates": b0_fix["gates"],
        "b0_endpoints": b0_fix["derivation_and_endpoints"],
        "b0_two_arm_trace": b0_fix["two_arm_trace"],
        "b0_isolation_summary": {
            "partial_or_full_replay_zero_test_metadata": b0_fix["isolation_audit"]["training_replay_isolation"]["zero_test_in_replay_metadata"],
            "counterexample_fixture_passed": b0_fix["isolation_audit"]["counterexample_fixture"]["fixture_passed"],
            "keyframes_total": b0_fix["isolation_audit"]["independent_denominators"]["committed_replay_on_disk"]["keyframes_total"],
            "clouds_total": b0_fix["isolation_audit"]["independent_denominators"]["committed_replay_on_disk"]["clouds_total"],
            "in_in_span": b0_fix["isolation_audit"]["independent_denominators"]["official_test_uids_within_partial_replay_span"]["in_in_span"],
            "out_in_span": b0_fix["isolation_audit"]["independent_denominators"]["official_test_uids_within_partial_replay_span"]["out_in_span"],
        },
        "trajectory_consistency_vs_obs": traj_cmp,
    }
    out_path = os.path.join(out_dir, "fix_verification_summary.json")
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
