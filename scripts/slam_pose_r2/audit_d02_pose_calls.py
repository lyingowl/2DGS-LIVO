"""Audit archived D02 pose calls and reproduce sparse LiDAR loss handling on CPU."""
import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
import yaml
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from utils.pose_refiner import PoseRefiner
from utils.slam_health import SlamPoseRuntime, _should_refine_cam
from utils.traj_bridge import w2c_to_world_body


def tum_rows(path):
    rows = {}
    for line in path.read_text().splitlines():
        stamp, *pose = line.split()
        if stamp in rows:
            raise ValueError(f"duplicate timestamp {stamp} in {path}")
        rows[stamp] = np.asarray(pose, dtype=float)
    return rows


def movement(before, after, body_in_camera):
    # World camera centre C = p_body - R_camera * offset. The norm of a
    # left-multiplied W2C translation equals the displacement of this centre.
    def camera_centre(pose):
        body_rot = Rotation.from_quat(pose[3:]).as_matrix()
        camera_rot = body_rot @ np.linalg.inv(body_in_camera[:3, :3])
        return pose[:3] - camera_rot @ body_in_camera[:3, 3]

    rotation = Rotation.from_quat(before[3:]).inv() * Rotation.from_quat(after[3:])
    return {"body_m": float(np.linalg.norm(after[:3] - before[:3])),
            "camera_m": float(np.linalg.norm(camera_centre(after) - camera_centre(before))),
            "rotation_deg": float(np.degrees(rotation.magnitude()))}


def audit(model):
    cfg = json.loads((model / "slam_cfg.json").read_text())
    stats = json.loads((model / "pose_refine_summary.json").read_text())
    rt = SlamPoseRuntime(pose_refine_mode=cfg["pose_refine_mode"],
                         pose_refine_from_iter=cfg["pose_refine_from_iter"], refiner=object())
    calls = defaultdict(list)
    with (model / "frame_lifecycle_events.csv").open() as f:
        for row in csv.DictReader(f):
            if row["event"] != "selected":
                continue
            assert row["split"] == "train"
            uid, it = int(row["frame_uid"]), int(row["iteration"])
            if _should_refine_cam(rt, uid, it):
                calls[uid].append(it)
                rt.refined_last_iter[uid] = it
    n_calls = sum(map(len, calls.values()))
    assert n_calls == stats["refine_calls"]
    raw = tum_rows(model / "trajectory_raw_odom.tum")
    final = tum_rows(model / "trajectory_refined.tum")
    assert raw.keys() == final.keys()
    with (model / "frame_lifecycle.csv").open() as f:
        identities = [row for row in csv.DictReader(f) if row["split"] == "train"]
    stamp_to_uid = {format(float(r["header_ts"]), ".9f"): int(r["frame_uid"]) for r in identities}
    assert len(stamp_to_uid) == len(identities) and set(raw) == set(stamp_to_uid)
    changed = {stamp for stamp in raw if not np.array_equal(raw[stamp], final[stamp])}

    lc = np.array(yaml.safe_load(Path(cfg["calib_yaml"]).read_text())["T_lidar_camera"])
    il = np.array(cfg["pose_chain_T_imu_lidar"])
    body_in_camera = lc @ np.linalg.inv(il)
    snapshots = [json.loads(line) for line in (model / "sched_b2_leave_snapshots.jsonl").read_text().splitlines()]
    changes = []
    max_other_leave_m = 0.0
    max_other_leave_deg = 0.0
    for snap in snapshots:
        uid, leave = snap["uid"], snap["leave_iteration"]
        stamp = format(snap["source_ts"], ".9f")
        assert stamp_to_uid[stamp] == uid
        p, q = w2c_to_world_body(snap["R"], snap["T"], lc, cfg["pose_chain"], il)
        at_leave = np.r_[p, q]
        segments = [movement(raw[stamp], at_leave, body_in_camera),
                    movement(at_leave, final[stamp], body_in_camera)]
        if stamp not in changed:
            max_other_leave_m = max(max_other_leave_m, segments[0]["body_m"])
            max_other_leave_deg = max(max_other_leave_deg, segments[0]["rotation_deg"])
            continue
        # Use only lower bounds that survive float/TUM serialization noise.
        minimum = [max(0, math.ceil((seg["camera_m"] - 1e-6) / stats["delta_trans_m"]["max"]),
                       math.ceil((seg["rotation_deg"] - 1e-4) / stats["delta_rot_deg"]["max"]))
                   for seg in segments]
        changes.append(dict(uid=uid, stamp=stamp, calls=calls[uid], leave_iteration=leave,
                            segments=segments, min_accepts=minimum,
                            net=movement(raw[stamp], final[stamp], body_in_camera)))
    depth = defaultdict(list)
    with (model / "loss_log.csv").open() as f:
        for row in csv.DictReader(f):
            depth[int(row["view_uid"])].append(int(row["lidar_valid_pixels"]))
    return dict(frames=len(raw), changed_frames=sorted(stamp_to_uid[s] for s in changed),
                calls=n_calls, accepts=stats["accepted_count"], leave_snapshots=len(snapshots),
                changed_frame_snapshots=changes, other_leave_max_m=max_other_leave_m,
                other_leave_max_deg=max_other_leave_deg, sampled_depth_frames=len(depth),
                frames_with_counts_below_eight={uid: v for uid, v in depth.items() if min(v) < 8})


def sparse_loss_probe():
    refiner = PoseRefiner()
    alpha = torch.ones(1, 32, 32)
    image = torch.zeros(3, 32, 32)
    package = {"render": image, "rend_alpha": alpha, "surf_depth": torch.ones_like(alpha)}
    probes = []
    for count in (3, 7, 8, 100, 1024):
        lidar = torch.full_like(alpha, float("inf"))
        lidar.flatten()[:count] = 2.0
        loss, rgb, _ = refiner._compute_loss(package, torch.ones_like(image), None, lidar,
                                              torch.zeros(3), torch.zeros(3), 0.05, 0.1, refiner.cfg.min_valid_alpha)
        probes.append(dict(finite_depth_pixels=count, finite_loss=bool(torch.isfinite(loss)),
                           finite_rgb_loss=bool(torch.isfinite(rgb))))
    return probes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, default=ROOT / "output/graduation/slam_pose_r2", nargs="?")
    args = parser.parse_args()
    result = {name: audit(args.root / name / "model") for name in ("d02_keyframe10", "d02_window10")}
    result["sparse_loss_probe"] = sparse_loss_probe()
    print(json.dumps(result, indent=2, allow_nan=False))
