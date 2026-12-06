#!/usr/bin/env python3
"""Pure-CPU contract & isolation gate tests for BACKEND-ZERO-R1."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
import rosbag

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.backend_zero_r1.eval_backend_zero_r1 import check_strict_identity_leaks, frontend_inputs  # noqa: E402
from scripts.backend_zero_r1.run_backend_zero_r1 import ARM_SCHEDULE, arm_name, build_arm_commands  # noqa: E402
from scripts.stage2_m3dgr import eval_stage2_m3dgr as s2  # noqa: E402
from utils.source_identity import SourceSplitIndex  # noqa: E402


def test_fzero_bag_and_manifest() -> None:
    inp = frontend_inputs("fzero")
    bm = json.loads(inp["bag_manifest"].read_text(encoding="utf-8"))
    audit = json.loads((inp["identity_split"].parent / "derivation_audit.json").read_text(encoding="utf-8"))
    assert audit["rgb_count"] >= 2950 and audit["rgb_count"] == audit["odom_count"] == audit["rgb_exact_odom_pairs"]
    assert audit["ate_diff_cm"] <= 0.15 and audit["gt_export_mad_255_max"] <= 5.0
    with rosbag.Bag(str(inp["bag"]), "r") as bag:
        topics = set(bag.get_type_and_topic_info().topics.keys())
        assert topics == {"/rgb_img", "/aft_mapped_to_init", "/cloud_registered"}, f"unexpected topics: {topics}"
        prev_t = -1.0
        for _, msg, t in bag.read_messages():
            ts = float(t.to_sec())
            assert ts >= prev_t, "non-monotonic bag record time"
            prev_t = ts
    rgb_h = bm["topics"]["rgb"]
    cld_h = bm["topics"]["cloud"]
    assert abs(cld_h["first_header_sec"] - rgb_h["first_header_sec"]) <= 0.5
    assert abs(cld_h["last_header_sec"] - rgb_h["last_header_sec"]) <= 0.5
    h = hashlib.sha256(inp["bag"].read_bytes()).hexdigest()
    assert h == bm["bag_sha256"], "bag sha256 mismatch in manifest"
    for k in ("rgb", "odom", "cloud"):
        assert bm["last_record_progress_sec"][k] >= 140.0, f"{k} coverage < 140s"
    assert bm["startup_prefix"]["initialization_ok"], "prefix initialization not ok"
    assert all(bm["startup_prefix"]["min_counts"][k] >= 2 for k in ("rgb", "odom", "cloud"))


def test_source_split_and_fixed40() -> None:
    inp = frontend_inputs("fzero")
    split_obj = json.loads(inp["identity_split"].read_text(encoding="utf-8"))
    assert split_obj["schema"] == "tmr-v2-identity-split-v1"
    idx = SourceSplitIndex.load(str(inp["identity_split"]))
    recs = split_obj["records"]
    sample_train = next(r for r in recs if r["split"] == "train")
    sample_test = next(r for r in recs if r.get("fixed40"))
    for row in (sample_train, sample_test):
        resolved, err = idx.resolve(row["image_md5"], {"bag_sha256": split_obj["bag_sha256"], "bag_record_index": row["record_index"]})
        assert err is None and resolved["split"] == row["split"]
    assert idx.resolve("deadbeef", {"bag_sha256": split_obj["bag_sha256"], "bag_record_index": sample_train["record_index"]})[0] is None
    assert idx.resolve(sample_train["image_md5"], {"bag_sha256": "bad", "bag_record_index": sample_train["record_index"]})[0] is None

    dyn_split = json.loads((ROOT / "output/stage_sota/dyn_v1/input/identity_split.json").read_text(encoding="utf-8"))
    dyn_test_ns = sorted(int(r["source_ns"]) for r in dyn_split["records"] if r["split"] == "test")
    fzero_train_ns = [int(r["source_ns"]) for r in recs if r["split"] == "train"]
    dyn_arr = np.asarray(dyn_test_ns, dtype=np.int64)
    min_gap = min(int(np.min(np.abs(dyn_arr - ns))) for ns in fzero_train_ns)
    assert min_gap > 1000, f"fzero train frame within 1000ns of frozen test: {min_gap}"

    f40 = json.loads(inp["fixed40_manifest"].read_text(encoding="utf-8"))
    assert len(f40["cameras"]) == 40
    by_ns = {int(r["source_ns"]): r for r in recs}
    for c in f40["cameras"]:
        r = by_ns[int(c["source_ns"])]
        assert r["split"] == "test" and int(c["record_index"]) == int(r["record_index"])
        w2c = np.asarray(c["w2c"], dtype=np.float64)
        R = w2c[:3, :3]
        assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and abs(np.linalg.det(R) - 1.0) < 1e-6


def test_pf1_and_runner_parity() -> None:
    inp = frontend_inputs("fzero")
    out = subprocess.check_output(
        ["/usr/bin/python3", str(ROOT / "scripts/pf1_handshake.py"),
         "--bag", str(inp["bag"]), "--manifest", str(inp["bag_manifest"]),
         "--run-id", "test_bzr1_cpu", "--plan-only"],
        text=True, cwd=str(ROOT),
    )
    assert "prefix" in out.lower() or "remaining" in out.lower()

    dry = subprocess.check_output([sys.executable, str(ROOT / "scripts/backend_zero_r1/run_backend_zero_r1.py"), "--dry-run"], text=True, cwd=str(ROOT))
    obj = json.loads(dry)
    assert obj["ok"] and len(obj["arms"]) == 12
    assert list(obj["arms"]) == [arm_name(*t) for t in ARM_SCHEDULE]
    c_f0 = build_arm_commands("f0", "bdg", 1, Path("/tmp/w0"), "r0", 200000)
    c_fz = build_arm_commands("fzero", "bdg", 1, Path("/tmp/wz"), "rz", 200000)
    assert c_fz["publisher"][c_fz["publisher"].index("--bag-sha256") + 1] != ""
    assert "--dens_g2_max_gaussians" in c_fz["train_slam_args"] and "--pose_refine_mode" not in c_fz["train_slam_args"]


def _write_clean_fixtures(d: Path, train_rec: dict) -> None:
    (d / "model").mkdir(exist_ok=True)
    (d / "r4").mkdir(exist_ok=True)
    hts = f"{train_rec['source_ns'] * 1e-9:.9f}"
    (d / "model/frame_lifecycle.csv").write_text(
        f"run_id,frame_uid,image_md5,split,header_ts,sync_delta_sec\nr,0,{train_rec['image_md5']},train,{hts},0.0\n"
    )
    (d / "frame_identity_probe.jsonl").write_text(
        json.dumps({"event": "frame", "split": "train", "image_md5": train_rec["image_md5"], "header_ts": float(hts), "recv_ts": 100.0}) + "\n"
        + json.dumps({"event": "drop", "recv_ts": 240.0}) + "\n"
    )
    (d / "r4/events.jsonl").write_text(
        json.dumps({"stage": "rgb_received", "occurrence_id": "a1b2c3d4:rgb:1", "source_time": float(hts)}) + "\n"
        + json.dumps({"stage": "optimizer_completed", "occurrence_id": "a1b2c3d4:rgb:1", "participant_occurrence_ids": ["a1b2c3d4:rgb:1"]}) + "\n"
    )


def test_leak_audit_fails_closed_on_missing_or_leak() -> None:
    inp = frontend_inputs("fzero")
    split_obj = json.loads(inp["identity_split"].read_text(encoding="utf-8"))
    train_recs = [r for r in split_obj["records"] if r["split"] == "train"]
    train_rec, train_rec_b = train_recs[0], train_recs[1]
    f40_rec = next(r for r in split_obj["records"] if r.get("fixed40"))
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        assert check_strict_identity_leaks(d, inp["identity_split"])["status"] == "incomplete_logs"
        _write_clean_fixtures(d, train_rec)
        ok = check_strict_identity_leaks(d, inp["identity_split"])
        assert ok["status"] == "clean" and ok["recv_monotonic"] and ok["recv_span_sec"] == 140.0 and ok["untimed_probe_events"] == 0

        # 1. Explicit test frame in optimizer_completed
        test_ts = float(f40_rec["source_ns"]) * 1e-9
        (d / "r4/events.jsonl").write_text(
            json.dumps({"stage": "rgb_received", "occurrence_id": "a1b2c3d4:rgb:9", "source_time": test_ts}) + "\n"
            + json.dumps({"stage": "optimizer_completed", "occurrence_id": "a1b2c3d4:rgb:9", "participant_occurrence_ids": ["a1b2c3d4:rgb:9"]}) + "\n"
        )
        assert check_strict_identity_leaks(d, inp["identity_split"])["status"] == "leaked"

        # 2. Malformed, unknown, and repeated malformed occurrence IDs
        hts = f"{train_rec['source_ns'] * 1e-9:.9f}"
        for bad_occ in ("a1b2c3d4:rgb:bad", "a1b2c3d4:rgb:9999999", "a1b2c3d4:rgb:1\n"):
            (d / "r4/events.jsonl").write_text(
                json.dumps({"stage": "rgb_received", "occurrence_id": "a1b2c3d4:rgb:1", "source_time": float(hts)}) + "\n"
                + json.dumps({"stage": "optimizer_completed", "occurrence_id": bad_occ, "participant_occurrence_ids": [bad_occ]}) + "\n"
            )
            res = check_strict_identity_leaks(d, inp["identity_split"])
            assert res["status"] == "unresolved_identities" and res["unresolved_count"] >= 1
        for rep_bad in ("bad:rgb:x", "a1b2c3d4:rgb:1\n"):
            (d / "r4/events.jsonl").write_text(
                json.dumps({"stage": "rgb_received", "occurrence_id": rep_bad, "source_time": float(hts)}) + "\n"
                + json.dumps({"stage": "optimizer_completed", "occurrence_id": rep_bad, "participant_occurrence_ids": [rep_bad]}) + "\n"
            )
            assert check_strict_identity_leaks(d, inp["identity_split"])["status"] == "unresolved_identities"

        # 3. Duplicate occurrence_id in rgb_received (test + train under same ID)
        _write_clean_fixtures(d, train_rec)
        (d / "r4/events.jsonl").write_text(
            json.dumps({"stage": "rgb_received", "occurrence_id": "a1b2c3d4:rgb:1", "source_time": test_ts}) + "\n"
            + json.dumps({"stage": "rgb_received", "occurrence_id": "a1b2c3d4:rgb:1", "source_time": float(hts)}) + "\n"
            + json.dumps({"stage": "optimizer_completed", "occurrence_id": "a1b2c3d4:rgb:1", "participant_occurrence_ids": ["a1b2c3d4:rgb:1"]}) + "\n"
        )
        assert check_strict_identity_leaks(d, inp["identity_split"])["status"] == "unresolved_identities"

        # 4. Unknown MD5, crossed-record MD5, and tiny nonzero sync_delta
        _write_clean_fixtures(d, train_rec)
        (d / "model/frame_lifecycle.csv").write_text(f"run_id,frame_uid,image_md5,split,header_ts,sync_delta_sec\nr,0,{'0'*32},train,{hts},0.0\n")
        assert check_strict_identity_leaks(d, inp["identity_split"])["status"] == "unresolved_identities"
        (d / "model/frame_lifecycle.csv").write_text(f"run_id,frame_uid,image_md5,split,header_ts,sync_delta_sec\nr,0,{train_rec_b['image_md5']},train,{hts},0.0\n")
        assert check_strict_identity_leaks(d, inp["identity_split"])["status"] == "unresolved_identities"
        (d / "model/frame_lifecycle.csv").write_text(f"run_id,frame_uid,image_md5,split,header_ts,sync_delta_sec\nr,0,{train_rec['image_md5']},train,{hts},1e-12\n")
        assert check_strict_identity_leaks(d, inp["identity_split"])["max_abs_sync_delta_sec"] > 0.0

        # 5. Non-monotonic, missing, and explicit nonfinite recv_ts on frame/drop
        _write_clean_fixtures(d, train_rec)
        (d / "frame_identity_probe.jsonl").write_text(
            json.dumps({"event": "frame", "split": "train", "image_md5": train_rec["image_md5"], "header_ts": float(hts), "recv_ts": 240.0}) + "\n"
            + json.dumps({"event": "drop", "recv_ts": 100.0}) + "\n"
        )
        assert check_strict_identity_leaks(d, inp["identity_split"])["recv_monotonic"] is False
        (d / "frame_identity_probe.jsonl").write_text(
            json.dumps({"event": "frame", "split": "train", "image_md5": train_rec["image_md5"], "header_ts": float(hts)}) + "\n"
            + json.dumps({"event": "drop", "recv_ts": "NaN"}) + "\n"
        )
        assert check_strict_identity_leaks(d, inp["identity_split"])["untimed_probe_events"] == 2


def main() -> int:
    test_fzero_bag_and_manifest()
    test_source_split_and_fixed40()
    test_pf1_and_runner_parity()
    test_leak_audit_fails_closed_on_missing_or_leak()
    print("ALL_BACKEND_ZERO_R1_CPU_TESTS_PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
