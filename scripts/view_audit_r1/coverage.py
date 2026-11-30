"""CPU audit of terminal held-out quality against archived camera poses."""
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output"
OXFORD = OUTPUT / "cross_dataset/oxford_spires"
GRADUATION = OUTPUT / "graduation"
DOCS = ROOT / "docs/graduation"
sys.path.insert(0, str(ROOT))
from cross_dataset.oxford_spires.oxford_eval_run import _pose_w2c


def read_json(path):
    return json.loads(path.read_text())


def read_jsonl(path):
    with path.open() as file:
        return [json.loads(line) for line in file if line.strip()]


def read_csv(path):
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def unique_index(rows, key):
    index = {key(row): row for row in rows}
    if len(index) != len(rows):
        raise ValueError("Nonunique source identity")
    return index


def lifecycle(run):
    rows = read_csv(run / "model/frame_lifecycle.csv")
    return {int(row["frame_uid"]): row for row in rows}


def pose_rows(run, filename, by_time, camera_from_body):
    trajectory = np.loadtxt(run / "model" / filename, ndmin=2)
    body = np.repeat(np.eye(4)[None], len(trajectory), axis=0)
    body[:, :3, :3] = Rotation.from_quat(trajectory[:, 4:]).as_matrix()
    body[:, :3, 3] = trajectory[:, 1:4]
    poses = body @ np.linalg.inv(camera_from_body)
    assert len(poses) == len(by_time) and set(trajectory[:, 0]) == by_time.keys()
    return {ts: pose for ts, pose in zip(trajectory[:, 0], poses)}


def probe(run, records_by_time, life):
    observed = Counter()
    identities = {}
    for row in read_jsonl(run / "frame_identity_probe.jsonl"):
        event = row["event"]
        if event not in {"frame", "drop", "flush"}:
            continue
        times = row["header_ts"] if event == "flush" else [row["header_ts"]]
        for ts in times:
            assert ts not in identities
            split = records_by_time[ts]["split"]
            observed[split, row.get("reason", event)] += 1
            identities[ts] = event
        if event == "frame":
            saved = life[int(row["uid"])]
            assert row["split"] == split == saved["split"]
            assert row["image_md5"] == saved["image_md5"]
            assert row["header_ts"] == float(saved["header_ts"])
    assert sum(n for (_, kind), n in observed.items() if kind == "frame") == len(life)
    for split in sorted({r["split"] for r in records_by_time.values()}):
        missing = sum(r["split"] == split and ts not in identities
                      for ts, r in records_by_time.items())
        print(run.name, split, {k: n for (s, k), n in observed.items() if s == split},
              "unclassified", missing)
    return identities


def d02():
    run = GRADUATION / "edge_map_r1/d02_base"
    source = OUTPUT / "stage_sota/dyn_v1"
    frozen = read_json(source / "input/identity_split.json")["records"]
    by_time = unique_index(frozen, lambda row: row["derived_header_sec"])
    by_record = unique_index(frozen, lambda row: row["record_index"])
    unique_index(frozen, lambda row: row["source_ns"])
    provenance = unique_index(
        [r for r in read_jsonl(run / "bag_provenance.jsonl") if r["topic_key"] == "rgb"],
        lambda row: row["bag_record_index"],
    )
    cutoff = read_json(run / "release_plan.json")["target_progress_sec"]
    assert by_record.keys() == provenance.keys()
    for record, row in by_record.items():
        assert provenance[record]["header_time_sec"] == row["derived_header_sec"]
        assert provenance[record]["bag_progress_sec"] == row["bag_progress_sec"] <= cutoff

    life = lifecycle(run)
    observed = probe(run, by_time, life)
    trained = unique_index([r for r in life.values() if int(r["n_updates"]) > 0],
                           lambda row: float(row["header_ts"]))
    assert all(r["split"] == by_time[ts]["split"] == "train" for ts, r in trained.items())
    manifest = read_json(source / "input/fixed40_eval_manifest.json")
    camera_from_imu = np.asarray(manifest["T_lidar_camera"]) @ np.linalg.inv(manifest["T_imu_lidar"])
    poses = pose_rows(run, "trajectory_raw_odom.tum", trained, camera_from_imu)
    assert (run / "model/trajectory_raw_odom.tum").read_bytes() == (
        run / "model/trajectory_refined.tum").read_bytes()
    snapshots = read_jsonl(run / "model/sched_b2_leave_snapshots.jsonl")
    for camera in snapshots:
        ts = camera["source_ts"]
        assert trained[ts]["image_md5"] == camera["image_md5"]
        restored = np.eye(4)
        restored[:3, :3] = np.asarray(camera["R"]).T
        restored[:3, 3] = camera["T"]
        assert np.allclose(np.linalg.inv(restored), poses[ts], atol=1e-4, rtol=0)
    print("D02 raw pose matches archived leave cameras", len(snapshots))

    eval_rows = read_csv(run / "eval_stage2_m3dgr/per_image.csv")
    score = unique_index(eval_rows, lambda row: int(row["fixed_ordinal"]))
    heldout = []
    train_hashes = {r["image_md5"] for r in trained.values()}
    views = unique_index(manifest["cameras"], lambda row: row["fixed_ordinal"])
    assert len(views) == 40 and views.keys() == score.keys()
    for ordinal, view in sorted(views.items()):
        ts = view["derived_header_sec"]
        rec = by_record[view["record_index"]]
        assert rec is by_time[ts] and rec["split"] == "test" and rec["fixed40"]
        assert all(rec[k] == view[k] for k in ("source_ns", "frame_index", "w2c", "fixed_ordinal"))
        score_row = score[ordinal]
        assert all(int(score_row[k]) == view[k] for k in ("frame_index", "record_index"))
        image = np.load(source / f"final_eval/gt_export/gt/fixed_{ordinal:02d}.npy")
        md5 = hashlib.md5(image.tobytes()).hexdigest()
        assert ts not in trained and md5 not in train_hashes
        assert hashlib.md5(image[:, :, ::-1].tobytes()).hexdigest() not in train_hashes
        heldout.append((dict(scene="D02", split="fixed40", source_id=rec["source_ns"],
                             ordinal=ordinal, record_index=rec["record_index"],
                             time_sec=ts, progress_sec=rec["bag_progress_sec"], rgb_md5=md5,
                             psnr_db=score_row["psnr"], background_psnr_db=score_row["psnr_outside_box"],
                             ssim=score_row["ssim"], lpips=score_row["lpips"]),
                        np.linalg.inv(view["w2c"])))
    available = [(str(r["source_ns"]), ts, np.linalg.inv(r["w2c"])) for ts, r in by_time.items()
                 if r["split"] == "train"]
    actual = [(str(by_time[ts]["source_ns"]), ts, pose) for ts, pose in poses.items()]
    frozen_actual = [cam for cam in available if cam[1] in trained]
    odom_mismatches = [row["frame_uid"] for ts, row in trained.items()
                       if float(row["odom_header_ts"]) != by_time[ts]["odom_header_sec"]]
    frozen_centers = {ts: pose[:3, 3] for _, ts, pose in frozen_actual}
    center_shift = [np.linalg.norm(pose[:3, 3] - frozen_centers[ts]) for _, ts, pose in actual]
    print("D02 actual vs frozen center shift median/max m", np.median(center_shift), max(center_shift),
          "changed odometry timestamp UIDs", odom_mismatches)
    return heldout, {"trained": actual,
                     "trained_frozen": frozen_actual,
                     "released_eligible": available,
                     "probe_eligible": [cam for cam in available if cam[1] in observed]}


def oxford():
    run = GRADUATION / "slam_pose_r1/oxf_fix_bdg_pose"
    evaluation = run / "eval_oxf_pose_r1"
    replay = OXFORD / "runs/20261119T_oxf_ram_fix/replay"
    source_rows = [r for r in read_jsonl(replay / "manifest.jsonl") if r["type"] == "keyframe"]
    by_time = unique_index(source_rows, lambda row: float(row["source_uid"].split(":")[1]))
    by_uid = unique_index(source_rows, lambda row: row["source_uid"])
    flow = read_json(run / "model/causal_replay_summary.json")
    assert flow["keyframe_enqueued"] == flow["keyframes"] == len(by_uid)
    assert flow["keyframe_dropped_full"] == 0 and flow["provider_scan_done"]
    assert all(row["split"] == "train" for row in by_uid.values())
    split = read_json(OXFORD / "integration/inputs/official_cam0_split.json")
    assert not (set(split["in"]) & set(split["out"]))
    assert not ((set(split["in"]) | set(split["out"])) & by_uid.keys())
    life = lifecycle(run)
    observed = probe(run, by_time, life)
    roster = read_json(evaluation / "gradient_roster.json")["entries"]
    assert {r["frame_uid"] for r in roster} == {uid for uid, r in life.items() if int(r["n_updates"]) > 0}
    gradient = unique_index(roster, lambda row: row["source_time"])
    references = read_json(evaluation / "references_360s.json")
    extrinsics = references["extrinsics_camera_from_imu"]
    assert references["gates"]["official_test_used_for_fit"] is False
    raw = pose_rows(run, "trajectory_raw_odom.tum", gradient, extrinsics)
    refined = pose_rows(run, "trajectory_refined.tum", gradient, extrinsics)
    update_count_differences = Counter()
    for ts, entry in gradient.items():
        row = life[entry["frame_uid"]]
        assert by_time[ts]["source_uid"] == entry["source_uid"]
        assert row["image_md5"] == entry["image_md5"] and float(row["header_ts"]) == ts
        update_count_differences[int(row["n_updates"]) - entry["gradient_updates"]] += 1
        assert row["split"] == "train" and entry["gradient_updates"] > 0
        assert np.allclose(raw[ts], np.linalg.inv(entry["w2c"]), atol=1e-4, rtol=0)

    print("Oxford lifecycle updates minus gradient-ledger updates", dict(update_count_differences))

    available = []
    for ts, row in by_time.items():
        with np.load(replay / row["path"]) as data:
            assert str(data["oxford_source_uid"]) == row["source_uid"]
            assert float(data["header_ts"]) == ts
            available.append((row["source_uid"], ts, np.linalg.inv(data["pose"])))
    actual = [(gradient[ts]["source_uid"], ts, pose) for ts, pose in refined.items()]
    actual_raw = [(gradient[ts]["source_uid"], ts, pose) for ts, pose in raw.items()]
    origin = min(by_time)
    nominal = [cam for cam in available if cam[1] - origin <= 360.0]
    stop_gate = read_json(run / "model/stop_gate/stop_gate.json")
    assert flow["span_sec"] <= (stop_gate["cutoff_ns"] - stop_gate["ready_ns"]) / 1e9
    print("Oxford first/last source time, nominal ≤360 s, actually released",
          origin, max(by_time), len(nominal), len(available))

    views = read_json(OXFORD / "eval/o2/manifest_official_cam0_128.json")["entries"]
    scores = unique_index(read_jsonl(evaluation / "nvs_and_depth/per_image.jsonl"), lambda row: row["uid"])
    assert len(views) == len(scores) == 128
    assert {v["uid"] for v in views} == scores.keys()
    for group in ("in", "out"):
        assert {v["uid"] for v in views if v["split"] == group} == set(split[group])
    heldout = []
    for idx, view in enumerate(views):
        uid = view["uid"]
        score = scores[uid]
        ts = view["source_time"]
        assert score["split"] == view["split"] and score["source_time"] == ts
        assert ts not in by_time
        heldout.append((dict(scene="Oxford", split=view["split"], source_id=uid, ordinal=idx,
                             time_sec=ts, progress_sec=ts - origin, psnr_db=score["psnr_db"],
                             ssim=score["strict_ssim_full_window"], lpips=score["lpips_vgg"]),
                        np.linalg.inv(_pose_w2c(view["c2w_official_cv"], references))))
    return heldout, {"trained": actual, "trained_raw": actual_raw, "released_eligible": available,
                     "nominal_eligible": nominal,
                     "probe_eligible": [cam for cam in available if cam[1] in observed]}


def summarize_neighbors(target, ts, pool, source_prefix=False):
    ids, times, poses = pool
    if source_prefix:
        earlier = times < ts
        ids, times, poses = ids[earlier], times[earlier], poses[earlier]
    if len(times) == 0:
        return dict(candidates=0)
    distances = np.linalg.norm(poses[:, :3, 3] - target[:3, 3], axis=1)
    cosines = np.clip((poses[:, :3, :3] * target[:3, :3]).sum(axis=(1, 2)) * 0.5 - 0.5, -1, 1)
    angles = np.degrees(np.arccos(cosines))
    nearest = int(np.argmin(distances))
    nearest_time = int(np.argmin(np.abs(times - ts)))
    return dict(candidates=len(times), nearest_source_id=ids[nearest],
                nearest_m=distances[nearest], nearest_deg=angles[nearest],
                nearest_pose_dt_s=abs(times[nearest] - ts),
                nearest_time_source_id=ids[nearest_time], nearest_time_dt_s=abs(times[nearest_time] - ts),
                nearest_time_m=distances[nearest_time], nearest_time_deg=angles[nearest_time],
                nearby_1m_15deg=int(((distances <= 1.0) & (angles <= 15.0)).sum()))


def rows_for_scene(inputs):
    targets, canonical_pools = inputs
    pools = {}
    for name, pool in canonical_pools.items():
        ids, times, poses = zip(*sorted(pool, key=lambda item: (item[1], item[0])))
        pools[name] = np.array(ids), np.array(times), np.array(poses)
    rows = []
    for item, target in targets:
        row = dict(item)
        for name, pool in pools.items():
            estimates = summarize_neighbors(target, row["time_sec"], pool)
            row.update({f"{name}_{key}": value for key, value in estimates.items()})
            if name in {"trained", "released_eligible"}:
                estimates = summarize_neighbors(target, row["time_sec"], pool, source_prefix=True)
                row.update({f"prior_source_{name}_{key}": value for key, value in estimates.items()})
        rows.append(row)
    return rows


def summarize(rows):
    for scene, split in sorted({(row["scene"], row["split"]) for row in rows}):
        group = [row for row in rows if (row["scene"], row["split"]) == (scene, split)]
        psnr = [float(row["psnr_db"]) for row in group]
        print(scene, split, "n", len(group), "mean PSNR", round(np.mean(psnr), 3))
        for prefix in ("trained", "trained_frozen", "trained_raw", "released_eligible", "nominal_eligible",
                       "probe_eligible", "prior_source_trained", "prior_source_released_eligible"):
            selected = [row for row in group if prefix + "_nearest_m" in row]
            if not selected:
                continue
            values = np.array([[row[prefix + f"_{key}"] for key in
                                ("nearest_m", "nearest_deg", "nearest_time_dt_s", "nearby_1m_15deg")]
                               for row in selected])
            quality = [float(row["psnr_db"]) for row in selected]
            rho = [spearmanr(values[:, i], quality).correlation
                   if np.unique(values[:, i]).size > 1 else np.nan for i in range(4)]
            print(prefix, len(selected), "median", np.round(np.median(values, axis=0), 3),
                  "rho", np.round(rho, 3), "nearby", np.count_nonzero(values[:, 3]))


if __name__ == "__main__":
    result = rows_for_scene(d02()) + rows_for_scene(oxford())
    fields = list(dict.fromkeys(key for row in result for key in row))
    with (DOCS / "view_audit_r1_coverage.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(result)
    summarize(result)
