#!/usr/bin/env python3
"""Stage 0 / S0.2 calibration closure diagnostic.

Re-implements (from scratch, not from the lost/undecodable .pyc) three
independent, auditable checks over the project's authoritative calibration
(`config/pinhole_m3dgr.yaml`) and the recorded `run_002` replay data:

  1. rasterizer_projection  -- can the per-keyframe scaled intrinsics stored
     by `_keyframe_to_camera()` be reproduced from the authoritative yaml's
     intrinsics plus the recorded image scale? Checked over ALL available
     keyframes, not a single sample.
  2. T_lidar_camera_extrinsic -- is the authoritative T_lidar_camera a valid
     SO(3)+translation rigid transform, and does it numerically match
     FAST-LIVO2's own `extrin_calib/Rcl,Pcl` (which FAST-LIVO2's own yaml
     comments as "LidarToCamera")?
  3. replay_depth_reprojection -- do >=3 deterministically-selected, time
     -gated, dispersed keyframes produce a sane forward projection of their
     nearest point cloud (positive-depth fraction, in-image-bounds pixel
     coverage, non-negative z-buffer occlusion residual)? All evaluated
     candidates (passing and excluded) are reported; nothing is cherry
     -picked after the fact.

This script does NOT modify training code and does NOT claim the dynamic
algorithm is valid; it only re-establishes a reproducible, auditable
calibration closure result for docs/stage0/calibration_closure.json.

Usage:
    python scripts/stage0_calibration_closure.py
    python scripts/stage0_calibration_closure.py --out /tmp/check.json
"""

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

import numpy as np
import yaml


# ---------------------------------------------------------------------------
# Explicit, documented thresholds (all visible here, none hidden in a JSON
# post-hoc edit). Rationale is given inline for each.
# ---------------------------------------------------------------------------

# fx/fy/cx/cy are stored as float32 in the keyframe npz; a correct scale
# -recovery implementation should reproduce them to well within a hundredth
# of a pixel after accounting for float32 round-trip error.
INTRINSICS_MAX_ABS_ERROR_PIX = 1e-2

# Rigid-rotation validity: |det(R)-1| and ||R@R.T - I||_max should be at
# machine-precision-ish level for a rotation matrix stored as float64 text
# in yaml; 1e-4 leaves comfortable margin for yaml text truncation.
ROTATION_DET_TOL = 1e-4
ROTATION_ORTHOGONALITY_TOL = 1e-4

# Cross-check against FAST-LIVO2's own Rcl/Pcl: both files are expected to
# carry the *same* numeric calibration (per plan.md 6.7.4), so element-wise
# agreement should be near machine precision, not just "close".
ROTATION_MATCH_TOL = 1e-6

# Reuse of the project-established LiDAR/keyframe time-gating threshold
# (see review.md A-7 / REV_BL01 baseline window analysis).
LIDAR_DEPTH_MAX_DT = 0.3

# A dispersed sample is accepted only if its forward projection lands at
# least this many LiDAR points inside the image bounds with positive depth.
# This is far below the old JSON's single cherry-picked frame (423 points)
# on purpose: the bar must be clearable by *every* deterministically chosen
# sample, not just the best one.
MIN_VALID_PIXELS = 50

# plan.md 6.3.3 requires "at least 3" dispersed samples.
REQUIRED_DISPERSED_SAMPLES = 3

# Deterministic candidate pool: evenly spaced across the *time-gated* valid
# keyframe index range, picked before looking at any per-candidate result.
CANDIDATE_POOL_SIZE = 12


def _load_yaml(path):
    with open(path, "r") as f:
        return yaml.safe_load(f)


def _git_commit(repo_dir):
    try:
        out = subprocess.check_output(
            ["git", "-C", repo_dir, "rev-parse", "HEAD"], stderr=subprocess.DEVNULL
        )
        commit = out.decode().strip()
        dirty = subprocess.check_output(
            ["git", "-C", repo_dir, "status", "--porcelain"], stderr=subprocess.DEVNULL
        )
        return commit, bool(dirty.strip())
    except Exception:
        return None, None


# ---------------------------------------------------------------------------
# Check 1: rasterizer intrinsics recovery
# ---------------------------------------------------------------------------

def check_rasterizer_intrinsics(calib_yaml_path, keyframes_dir):
    calib = _load_yaml(calib_yaml_path)
    intr = calib["intrinsics"]
    fx0, fy0, cx0, cy0 = intr["fx"], intr["fy"], intr["cx"], intr["cy"]
    calib_w0, calib_h0 = intr["width"], intr["height"]

    files = sorted(f for f in os.listdir(keyframes_dir) if f.endswith(".npz"))
    if not files:
        return {
            "status": "inconclusive",
            "reason": f"no keyframe files found under {keyframes_dir}",
            "passed": False,
        }

    errors_fx, errors_fy, errors_cx, errors_cy = [], [], [], []
    scale_mismatch = []
    for fname in files:
        d = np.load(os.path.join(keyframes_dir, fname))
        calib_w = int(d["calib_width"])
        calib_h = int(d["calib_height"])
        img_w = int(d["image_width_input"])
        img_h = int(d["image_height_input"])
        if calib_w != calib_w0 or calib_h != calib_h0:
            # This keyframe was captured against a different calibration
            # resolution than the current authoritative yaml; exclude it
            # from the intrinsics-recovery comparison and record why.
            scale_mismatch.append(
                {"file": fname, "calib_wh": [calib_w, calib_h], "expected_wh": [calib_w0, calib_h0]}
            )
            continue
        sx = img_w / calib_w
        sy = img_h / calib_h
        expected_fx = fx0 * sx
        expected_fy = fy0 * sy
        expected_cx = cx0 * sx
        expected_cy = cy0 * sy
        errors_fx.append(abs(float(d["fx"]) - expected_fx))
        errors_fy.append(abs(float(d["fy"]) - expected_fy))
        errors_cx.append(abs(float(d["cx"]) - expected_cx))
        errors_cy.append(abs(float(d["cy"]) - expected_cy))

    n_checked = len(errors_fx)
    if n_checked == 0:
        return {
            "status": "inconclusive",
            "reason": "no keyframe matched the authoritative calibration resolution",
            "excluded_keyframes": scale_mismatch,
            "passed": False,
        }

    max_err = max(max(errors_fx), max(errors_fy), max(errors_cx), max(errors_cy))
    result = {
        "calib_yaml": calib_yaml_path,
        "authoritative_intrinsics": {"fx": fx0, "fy": fy0, "cx": cx0, "cy": cy0, "width": calib_w0, "height": calib_h0},
        "n_keyframes_total": len(files),
        "n_keyframes_checked": n_checked,
        "n_keyframes_excluded_resolution_mismatch": len(scale_mismatch),
        "excluded_keyframes": scale_mismatch,
        "fx_recovery_error_max_pix": max(errors_fx),
        "fy_recovery_error_max_pix": max(errors_fy),
        "cx_recovery_error_max_pix": max(errors_cx),
        "cy_recovery_error_max_pix": max(errors_cy),
        "threshold_max_abs_error_pix": INTRINSICS_MAX_ABS_ERROR_PIX,
        "passed": bool(max_err < INTRINSICS_MAX_ABS_ERROR_PIX),
    }
    return result


# ---------------------------------------------------------------------------
# Check 2: T_lidar_camera extrinsic validity + cross-check vs FAST-LIVO2
# ---------------------------------------------------------------------------

def check_extrinsic_rotation(calib_yaml_path, fastlivo_common_yaml_path):
    calib = _load_yaml(calib_yaml_path)
    T = np.array(calib["T_lidar_camera"], dtype=np.float64)
    R = T[:3, :3]
    t = T[:3, 3]

    det = float(np.linalg.det(R))
    orth_residual = float(np.max(np.abs(R @ R.T - np.eye(3))))
    det_ok = abs(det - 1.0) < ROTATION_DET_TOL
    orth_ok = orth_residual < ROTATION_ORTHOGONALITY_TOL

    cross_check = {"available": False}
    if fastlivo_common_yaml_path and os.path.isfile(fastlivo_common_yaml_path):
        fl = _load_yaml(fastlivo_common_yaml_path)
        extrin = fl.get("extrin_calib", {})
        if "Rcl" in extrin and "Pcl" in extrin:
            Rcl = np.array(extrin["Rcl"], dtype=np.float64).reshape(3, 3)
            Pcl = np.array(extrin["Pcl"], dtype=np.float64).reshape(3)
            rot_err = float(np.max(np.abs(R - Rcl)))
            trans_err = float(np.max(np.abs(t - Pcl)))
            cross_check = {
                "available": True,
                "source": fastlivo_common_yaml_path,
                "source_semantics_comment": "FAST-LIVO2 yaml comments Rcl/Pcl as '# LidarToCamera'",
                "rotation_max_abs_diff": rot_err,
                "translation_max_abs_diff": trans_err,
                "match_threshold": ROTATION_MATCH_TOL,
                "matches": bool(rot_err < ROTATION_MATCH_TOL and trans_err < ROTATION_MATCH_TOL),
            }

    passed = det_ok and orth_ok and (not cross_check["available"] or cross_check["matches"])
    return {
        "calib_yaml": calib_yaml_path,
        "T_lidar_camera": T.tolist(),
        "rotation_det": det,
        "rotation_det_ok": det_ok,
        "orthogonality_residual_max": orth_residual,
        "orthogonality_ok": orth_ok,
        "direction_convention": "p_cam = T_lidar_camera @ p_lidar (i.e. T_lidar_camera maps a point FROM the LiDAR frame INTO the camera frame)",
        "direction_evidence": "Matches FAST-LIVO2's own extrin_calib/Rcl,Pcl semantics (Rci = Rcl @ Rli; Pci = Rcl @ Pli + Pcl, i.e. p_c = Rcl @ p_l + Pcl), and FAST-LIVO2's config yaml explicitly comments Rcl/Pcl as '# LidarToCamera'.",
        "fastlivo2_cross_check": cross_check,
        "thresholds": {
            "det_tol": ROTATION_DET_TOL,
            "orthogonality_tol": ROTATION_ORTHOGONALITY_TOL,
            "match_tol": ROTATION_MATCH_TOL,
        },
        "passed": bool(passed),
    }


# ---------------------------------------------------------------------------
# Check 3: replay depth reprojection over >=3 dispersed, time-gated samples
# ---------------------------------------------------------------------------

def _load_ts_array(npz_dir, files):
    ts = np.empty(len(files), dtype=np.float64)
    for i, fname in enumerate(files):
        d = np.load(os.path.join(npz_dir, fname))
        ts[i] = float(d["ts"])
    return ts


def check_replay_depth_reprojection(run_dir):
    kf_dir = os.path.join(run_dir, "keyframes")
    pc_dir = os.path.join(run_dir, "pointclouds")
    if not (os.path.isdir(kf_dir) and os.path.isdir(pc_dir)):
        return {"status": "inconclusive", "reason": f"missing keyframes/pointclouds under {run_dir}", "passed": False}

    kf_files = sorted(f for f in os.listdir(kf_dir) if f.endswith(".npz"))
    pc_files = sorted(f for f in os.listdir(pc_dir) if f.endswith(".npz"))
    if not kf_files or not pc_files:
        return {"status": "inconclusive", "reason": "no keyframe/pointcloud files found", "passed": False}

    kf_ts = _load_ts_array(kf_dir, kf_files)
    pc_ts = _load_ts_array(pc_dir, pc_files)

    # Nearest-time pointcloud for every keyframe (vectorized nearest search).
    order = np.argsort(pc_ts)
    pc_ts_sorted = pc_ts[order]
    idx_right = np.searchsorted(pc_ts_sorted, kf_ts)
    idx_left = np.clip(idx_right - 1, 0, len(pc_ts_sorted) - 1)
    idx_right_c = np.clip(idx_right, 0, len(pc_ts_sorted) - 1)
    left_dt = np.abs(kf_ts - pc_ts_sorted[idx_left])
    right_dt = np.abs(kf_ts - pc_ts_sorted[idx_right_c])
    use_left = left_dt <= right_dt
    nearest_sorted_idx = np.where(use_left, idx_left, idx_right_c)
    dt = np.where(use_left, left_dt, right_dt)
    nearest_pc_idx = order[nearest_sorted_idx]

    time_gated_mask = dt < LIDAR_DEPTH_MAX_DT
    valid_kf_idx = np.where(time_gated_mask)[0]

    excluded_time_gate = [
        {"keyframe_index": int(i), "nearest_cloud_dt_sec": float(dt[i]), "reason": "dt >= LIDAR_DEPTH_MAX_DT"}
        for i in np.where(~time_gated_mask)[0].tolist()
    ]

    if len(valid_kf_idx) == 0:
        return {
            "status": "inconclusive",
            "reason": "no keyframe passes the time gate",
            "lidar_depth_max_dt": LIDAR_DEPTH_MAX_DT,
            "excluded_keyframes": excluded_time_gate,
            "passed": False,
        }

    # Deterministic, dispersed candidate pool: evenly spaced across the
    # *time-gated* valid index range, fixed before any per-candidate result
    # is inspected.
    pool_n = min(CANDIDATE_POOL_SIZE, len(valid_kf_idx))
    pool_positions = np.linspace(0, len(valid_kf_idx) - 1, pool_n).astype(int)
    candidate_kf_idx = sorted(set(valid_kf_idx[pool_positions].tolist()))

    evaluated = []
    accepted = []
    for ki in candidate_kf_idx:
        pj = int(nearest_pc_idx[ki])
        kf = np.load(os.path.join(kf_dir, kf_files[ki]))
        pc = np.load(os.path.join(pc_dir, pc_files[pj]))

        xyz = pc["xyz"].astype(np.float64)
        n_pts = xyz.shape[0]
        entry = {
            "keyframe_index": ki,
            "keyframe_file": kf_files[ki],
            "cloud_index": pj,
            "cloud_file": pc_files[pj],
            "nearest_cloud_dt_sec": float(dt[ki]),
            "cloud_point_count": int(n_pts),
        }

        if n_pts == 0:
            entry["excluded_reason"] = "empty point cloud"
            evaluated.append(entry)
            continue

        pose = kf["pose"].astype(np.float64)  # world_to_camera, p_cam = pose @ [p_world,1]
        fx, fy, cx, cy = float(kf["fx"]), float(kf["fy"]), float(kf["cx"]), float(kf["cy"])
        w, h = int(kf["image_width_input"]), int(kf["image_height_input"])

        p_world_h = np.hstack([xyz, np.ones((n_pts, 1))])
        p_cam = (pose @ p_world_h.T).T[:, :3]
        z = p_cam[:, 2]
        pos_depth_mask = z > 1e-3

        u = np.full(n_pts, np.nan)
        v = np.full(n_pts, np.nan)
        u[pos_depth_mask] = fx * p_cam[pos_depth_mask, 0] / z[pos_depth_mask] + cx
        v[pos_depth_mask] = fy * p_cam[pos_depth_mask, 1] / z[pos_depth_mask] + cy
        in_bounds = pos_depth_mask & (u >= 0) & (u < w) & (v >= 0) & (v < h)
        n_valid = int(in_bounds.sum())

        entry["positive_depth_fraction"] = float(pos_depth_mask.mean())
        entry["valid_pixel_overlap"] = n_valid
        entry["min_valid_pixels_threshold"] = MIN_VALID_PIXELS
        entry["image_size_wh"] = [w, h]
        entry["intrinsics_used"] = {"fx": fx, "fy": fy, "cx": cx, "cy": cy}

        if n_valid < MIN_VALID_PIXELS:
            entry["excluded_reason"] = f"valid_pixel_overlap {n_valid} < MIN_VALID_PIXELS {MIN_VALID_PIXELS}"
            evaluated.append(entry)
            continue

        # Per-pixel z-buffer occlusion residual: for points sharing a pixel,
        # the nearest one "wins" (residual 0), others have residual >= 0.
        # NOTE: this is a software self-consistency check on the projection
        # pipeline itself (same pose/intrinsics used to build and to probe
        # the z-buffer) -- it does NOT independently prove real-world
        # sensor calibration accuracy (see plan.md 6.6).
        ub = np.clip(u[in_bounds].astype(np.int64), 0, w - 1)
        vb = np.clip(v[in_bounds].astype(np.int64), 0, h - 1)
        zb = z[in_bounds]
        pix_key = vb * w + ub
        order_pix = np.argsort(pix_key, kind="stable")
        pix_key_sorted = pix_key[order_pix]
        zb_sorted = zb[order_pix]
        zbuffer_min = np.minimum.reduceat(zb_sorted, np.searchsorted(pix_key_sorted, np.unique(pix_key_sorted)))
        unique_keys = np.unique(pix_key_sorted)
        zbuffer_map = dict(zip(unique_keys.tolist(), zbuffer_min.tolist()))
        residual = np.array([zb[i] - zbuffer_map[pix_key[i]] for i in range(len(zb))])

        entry["depth_residual_median_m"] = float(np.median(residual))
        entry["depth_residual_p90_m"] = float(np.percentile(residual, 90))
        entry["depth_residual_min_m"] = float(residual.min())
        entry["depth_residual_note"] = "software self-consistency (z-buffer occlusion residual), not independent sensor-calibration proof"

        evaluated.append(entry)
        accepted.append(entry)

    # NOTE: every candidate in the deterministic pool is evaluated and
    # reported below -- there is no early stop once "enough" samples pass.
    # Stopping early after the first N acceptances would itself be a form
    # of cherry-picking (it could silently skip a later candidate that
    # fails), which plan.md 6.3.3 explicitly prohibits.
    excluded_candidates = [e for e in evaluated if "excluded_reason" in e]

    passed = len(accepted) >= REQUIRED_DISPERSED_SAMPLES

    return {
        "run_dir": run_dir,
        "lidar_depth_max_dt": LIDAR_DEPTH_MAX_DT,
        "candidate_pool_size": pool_n,
        "candidate_keyframe_indices": candidate_kf_idx,
        "required_dispersed_samples": REQUIRED_DISPERSED_SAMPLES,
        "min_valid_pixels_threshold": MIN_VALID_PIXELS,
        "n_keyframes_time_gate_excluded": len(excluded_time_gate),
        "excluded_time_gate_sample": excluded_time_gate[:5] + (["...(truncated)"] if len(excluded_time_gate) > 5 else []),
        "n_keyframes_time_gate_excluded_total": len(excluded_time_gate),
        "candidates_evaluated": evaluated,
        "candidates_excluded": excluded_candidates,
        "samples_accepted": accepted,
        "n_samples_accepted": len(accepted),
        "status": "passed" if passed else ("inconclusive" if len(accepted) == 0 else "failed"),
        "passed": bool(passed),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser.add_argument("--calib-yaml", default=os.path.join(repo_root, "config/pinhole_m3dgr.yaml"))
    parser.add_argument(
        "--fastlivo-common-yaml",
        default="/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/m3dgr_mid360.yaml",
        help="FAST-LIVO2's own extrinsic-calibration yaml, used only for cross-check (optional).",
    )
    parser.add_argument("--run-dir", default=os.path.join(repo_root, "output/record_run_v2/recordings/run_002"))
    parser.add_argument("--out", default=os.path.join(repo_root, "docs/stage0/calibration_closure.json"))
    args = parser.parse_args()

    keyframes_dir = os.path.join(args.run_dir, "keyframes")

    rasterizer_result = check_rasterizer_intrinsics(args.calib_yaml, keyframes_dir)
    extrinsic_result = check_extrinsic_rotation(args.calib_yaml, args.fastlivo_common_yaml)
    replay_result = check_replay_depth_reprojection(args.run_dir)

    sub_results = [rasterizer_result, extrinsic_result, replay_result]
    sub_passed = [r.get("passed", False) for r in sub_results]
    sub_status = [r.get("status") for r in sub_results]

    if all(sub_passed):
        overall = "passed"
    elif any(s == "inconclusive" and not p for s, p in zip(sub_status, sub_passed)):
        # Any sub-check with insufficient evidence downgrades the whole
        # result to inconclusive rather than a hard fail, unless another
        # sub-check has a definite failure.
        overall = "inconclusive" if all(p or s == "inconclusive" for p, s in zip(sub_passed, sub_status)) else "failed"
    else:
        overall = "failed"

    commit, dirty = _git_commit(repo_root)

    report = {
        "schema_version": 2,
        "generated_by": "scripts/stage0_calibration_closure.py",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "repo_commit": commit,
        "repo_dirty": dirty,
        "argv": sys.argv[1:],
        "calib_yaml": args.calib_yaml,
        "fast_livo_camera_yaml_cross_check": args.fastlivo_common_yaml,
        "run_dir": args.run_dir,
        "intrinsics_authoritative": {
            "fx": rasterizer_result.get("authoritative_intrinsics", {}).get("fx"),
            "fy": rasterizer_result.get("authoritative_intrinsics", {}).get("fy"),
            "cx": rasterizer_result.get("authoritative_intrinsics", {}).get("cx"),
            "cy": rasterizer_result.get("authoritative_intrinsics", {}).get("cy"),
            "width": rasterizer_result.get("authoritative_intrinsics", {}).get("width"),
            "height": rasterizer_result.get("authoritative_intrinsics", {}).get("height"),
        },
        "rasterizer_projection": rasterizer_result,
        "T_lidar_camera_extrinsic": extrinsic_result,
        "replay_depth_reprojection": replay_result,
        "overall_passed": overall == "passed",
        "overall_status": overall,
        "notes": [
            "This script supersedes the previous, source-lost stage0_calibration_closure.py "
            "(only a .pyc existed; see review.md B-2). It does not reuse any values from the "
            "old docs/stage0/calibration_closure.json -- thresholds and sample selection are "
            "fixed in this source file before execution.",
            "replay_depth_reprojection's depth-residual figures are a software self-consistency "
            "check on the projection pipeline (pose+intrinsics used to build AND probe the "
            "z-buffer); they do not independently prove real-world sensor calibration accuracy "
            "(plan.md 6.6).",
            "Observed on run_002: depth_residual_median_m/p90_m/min_m are exactly 0.0 for every "
            "evaluated candidate (all 12 in the pool). This means almost no two LiDAR points in "
            "these clouds project to the same output pixel at this point density/resolution, so "
            "the z-buffer occlusion-consistency metric found essentially no colliding pixels to "
            "compare and therefore carries very little discriminating signal on this dataset -- "
            "its 'passed' status here should not be read as strong evidence of anything beyond "
            "'no pixel collisions were found to disagree'.",
        ],
    }

    with open(args.out, "w") as f:
        json.dump(report, f, indent=2)
    print(f"wrote {args.out}")
    print(f"overall_status={overall} overall_passed={report['overall_passed']}")
    for name, r in [
        ("rasterizer_projection", rasterizer_result),
        ("T_lidar_camera_extrinsic", extrinsic_result),
        ("replay_depth_reprojection", replay_result),
    ]:
        print(f"  {name}: passed={r.get('passed')} status={r.get('status', 'n/a')}")


if __name__ == "__main__":
    main()
