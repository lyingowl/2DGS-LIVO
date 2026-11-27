#!/usr/bin/env python3
"""Read-only preflight verification for OXF-FULL-B0 (stops before derivation if blocked).

Checks without touching ROS, CUDA, or existing runs:
1. Three-stream bag0.bag header.stamp continuity and non-test train candidates
   after the last official out test UID (exact integer nanoseconds, no rounding).
2. Disk quota: B0 cap (old_replay * 360 / old_sec * 1.5), filesystem free space,
   and global8's 14 GiB OxfordReplayRecorder total_cap_gib headroom.
3. Execution environment availability in the current sandbox (ROS Noetic,
   FAST-LIVO2 workspace, gs_env python, rospy) without bypassing sandbox.
"""
import argparse
import bz2
import json
import multiprocessing as mp
import os
import shutil
import struct
import time

ROOT = "/home/zcyf/Project/2d-gaussian-splatting"
OX = os.path.join(ROOT, "output", "cross_dataset", "oxford_spires")
BAG_PATH = os.path.join(OX, "assets", "downloads", "bag0.bag")
SPLIT_PATH = os.path.join(OX, "integration", "inputs", "official_cam0_split.json")
GLOBAL8_DIR = os.path.join(OX, "runs", "20261113T_oxford_user_entry_global8")
DEFAULT_OUT_DIR = os.path.join(OX, "runs", "20261118T_oxf_full_b0", "preflight")

TARGET_TOPICS = {
    "/alphasense_driver_ros/cam0/debayered/image/compressed",
    "/alphasense_driver_ros/imu",
    "/hesai/pandar",
}


def _parse_fields(buf):
    fields = {}
    pos = 0
    n = len(buf)
    while pos < n:
        (flen,) = struct.unpack_from("<I", buf, pos)
        pos += 4
        item = buf[pos : pos + flen]
        pos += flen
        eq = item.find(b"=")
        if eq != -1:
            fields[item[:eq].decode("ascii", errors="replace")] = item[eq + 1 :]
    return fields


def _read_record(f):
    raw = f.read(4)
    if not raw or len(raw) < 4:
        return None
    (hlen,) = struct.unpack("<I", raw)
    hbytes = f.read(hlen)
    (dlen,) = struct.unpack("<I", f.read(4))
    data = f.read(dlen)
    return _parse_fields(hbytes), data


def _worker_chunk_batch(args):
    batch_offsets, target_cids = args
    results = []
    with open(BAG_PATH, "rb") as f:
        for offset in batch_offsets:
            f.seek(offset)
            hlen = struct.unpack("<I", f.read(4))[0]
            fields = _parse_fields(f.read(hlen))
            dlen = struct.unpack("<I", f.read(4))[0]
            comp = fields.get("compression", b"none").decode("ascii")
            chunk_data = f.read(dlen)
            if comp == "none":
                raw = chunk_data
            elif comp == "bz2":
                raw = bz2.decompress(chunk_data)
            else:
                raise RuntimeError("Unsupported chunk compression: %s" % comp)
            pos = 0
            n = len(raw)
            while pos < n:
                (mhlen,) = struct.unpack_from("<I", raw, pos)
                pos += 4
                mf = _parse_fields(raw[pos : pos + mhlen])
                pos += mhlen
                (mdlen,) = struct.unpack_from("<I", raw, pos)
                pos += 4
                mpos = pos
                pos += mdlen
                mop = mf.get("op", b"")[0] if mf.get("op") else None
                if mop == 0x02:
                    cid = struct.unpack("<I", mf["conn"])[0]
                    if cid in target_cids:
                        bsec, bnsec = struct.unpack("<II", mf["time"])
                        bag_ns = bsec * 10**9 + bnsec
                        _seq, hsec, hnsec = struct.unpack_from("<III", raw, mpos)
                        hdr_ns = hsec * 10**9 + hnsec
                        results.append((cid, bag_ns, hdr_ns))
    return results


def _uid_to_ns(uid):
    sec_str, nsec_str = uid.split(":", 1)[1].split(".", 1)
    return int(sec_str) * 10**9 + int(nsec_str)


def _tree_bytes(path, exclude_prefix=None):
    total = 0
    ex = os.path.realpath(exclude_prefix) if exclude_prefix else None
    for r, _dirs, files in os.walk(path):
        rr = os.path.realpath(r)
        if ex and (rr == ex or rr.startswith(ex + os.sep)):
            continue
        for name in files:
            try:
                total += os.path.getsize(os.path.join(r, name))
            except OSError:
                pass
    return total


def check_bag_headers():
    import numpy as np

    split = json.load(open(SPLIT_PATH))
    in_list = list(split["in"])
    out_list = list(split["out"])
    in_set = set(in_list)
    out_set = set(out_list)

    g8_replay = os.path.join(GLOBAL8_DIR, "replay")
    rows = [json.loads(l) for l in open(os.path.join(g8_replay, "manifest.jsonl"))]
    kfs = [r for r in rows if r["type"] == "keyframe"]
    with np.load(os.path.join(g8_replay, kfs[0]["path"])) as d:
        first_kf_uid = str(d["oxford_source_uid"])
        first_kf_ns = int(d["oxford_source_header_ns"])
    with np.load(os.path.join(g8_replay, kfs[-1]["path"])) as d:
        last_kf_uid = str(d["oxford_source_uid"])
        last_kf_ns = int(d["oxford_source_header_ns"])

    last_out_uid = out_list[-1]
    last_out_ns = _uid_to_ns(last_out_uid)
    target_360_ns = first_kf_ns + 360 * 10**9

    conns = {}
    chunk_offsets = []
    with open(BAG_PATH, "rb") as f:
        magic = f.read(13)
        if magic != b"#ROSBAG V2.0\n":
            raise RuntimeError("Unexpected bag magic: %r" % (magic,))
        fields, _ = _read_record(f)
        index_pos = struct.unpack("<Q", fields["index_pos"])[0]
        f.seek(index_pos)
        while True:
            rec = _read_record(f)
            if rec is None:
                break
            rf, rdata = rec
            op = rf["op"][0]
            if op == 0x07:
                cid = struct.unpack("<I", rf["conn"])[0]
                conns[cid] = rf["topic"].decode("ascii", errors="replace")
            elif op == 0x06:
                cpos = struct.unpack("<Q", rf["chunk_pos"])[0]
                cnt = struct.unpack("<I", rf["count"])[0]
                cids = set()
                for i in range(cnt):
                    ccid, _ccnt = struct.unpack_from("<II", rdata, i * 8)
                    cids.add(ccid)
                chunk_offsets.append((cpos, cids))

    target_cids = {cid for cid, t in conns.items() if t in TARGET_TOPICS}
    offsets = [cpos for cpos, cids in chunk_offsets if cids & target_cids]
    n_workers = min(16, os.cpu_count() or 4)
    batch_size = max(1, (len(offsets) + n_workers - 1) // n_workers)
    batches = [(offsets[i : i + batch_size], target_cids) for i in range(0, len(offsets), batch_size)]

    per_cid = {cid: [] for cid in target_cids}
    with mp.Pool(n_workers) as pool:
        for res in pool.map(_worker_chunk_batch, batches):
            for cid, bag_ns, hdr_ns in res:
                per_cid[cid].append((bag_ns, hdr_ns))

    topics_out = {}
    cam0_uid_set = set()
    for cid, msgs in per_cid.items():
        topic = conns[cid]
        msgs.sort(key=lambda x: x[0])
        bags = [x[0] for x in msgs]
        hdrs = [x[1] for x in msgs]
        non_mono = sum(1 for i in range(1, len(hdrs)) if hdrs[i] < hdrs[i - 1])
        gaps_gt_05 = [
            {"idx": i, "prev_ns": hdrs[i - 1], "cur_ns": hdrs[i], "gap_sec": (hdrs[i] - hdrs[i - 1]) / 1e9}
            for i in range(1, len(hdrs))
            if hdrs[i] - hdrs[i - 1] > 500_000_000
        ]
        max_gap_ns = max((hdrs[i] - hdrs[i - 1] for i in range(1, len(hdrs))), default=0)
        entry = {
            "count": len(msgs),
            "first_bag_ns": bags[0],
            "last_bag_ns": bags[-1],
            "bag_span_sec": (bags[-1] - bags[0]) / 1e9,
            "first_hdr_ns": hdrs[0],
            "last_hdr_ns": hdrs[-1],
            "hdr_span_sec": (hdrs[-1] - hdrs[0]) / 1e9,
            "max_gap_sec": max_gap_ns / 1e9,
            "gaps_gt_0.5s_count": len(gaps_gt_05),
            "non_monotone_hdr": non_mono,
        }
        if topic == "/alphasense_driver_ros/cam0/debayered/image/compressed":
            after_total = []
            after_within_360 = []
            for bns, hns in msgs:
                hsec, hnsec = divmod(hns, 10**9)
                uid = "cam0:%d.%09d" % (hsec, hnsec)
                cam0_uid_set.add(uid)
                if hns > last_out_ns:
                    cls = "in" if uid in in_set else ("out" if uid in out_set else "train")
                    rec_item = {"uid": uid, "hdr_ns": hns, "bag_ns": bns, "split": cls}
                    after_total.append(rec_item)
                    if hns <= target_360_ns and cls == "train":
                        after_within_360.append(rec_item)
            trains = [x for x in after_total if x["split"] == "train"]
            missing_in = [u for u in in_list if u not in cam0_uid_set]
            missing_out = [u for u in out_list if u not in cam0_uid_set]
            entry.update({
                "first_kf_in_bag": first_kf_uid in cam0_uid_set,
                "in_present": len(in_list) - len(missing_in),
                "in_missing": missing_in,
                "out_present": len(out_list) - len(missing_out),
                "out_missing": missing_out,
                "after_last_out_total": len(after_total),
                "after_last_out_train_count": len(trains),
                "after_last_out_first_train": trains[0] if trains else None,
                "after_last_out_last_train": trains[-1] if trains else None,
                "after_last_out_within_360s_train_count": len(after_within_360),
                "after_last_out_within_360s_last_train": after_within_360[-1] if after_within_360 else None,
            })
        topics_out[topic] = entry

    return {
        "bag_path": BAG_PATH,
        "bag_size_bytes": os.path.getsize(BAG_PATH),
        "total_chunks": len(chunk_offsets),
        "first_kf_uid": first_kf_uid,
        "first_kf_ns": first_kf_ns,
        "global8_last_kf_uid": last_kf_uid,
        "global8_last_kf_ns": last_kf_ns,
        "global8_kf_span_sec": (last_kf_ns - first_kf_ns) / 1e9,
        "last_out_uid": last_out_uid,
        "last_out_ns": last_out_ns,
        "first_kf_to_last_out_ns": last_out_ns - first_kf_ns,
        "first_kf_to_last_out_sec": (last_out_ns - first_kf_ns) / 1e9,
        "target_360_ns": target_360_ns,
        "topics": topics_out,
        "gate_pass": (
            topics_out["/alphasense_driver_ros/cam0/debayered/image/compressed"]["after_last_out_within_360s_train_count"] > 0
            and all(t["non_monotone_hdr"] == 0 and t["gaps_gt_0.5s_count"] == 0 for t in topics_out.values())
        ),
    }


def check_budget(run_root):
    g8_replay = os.path.join(GLOBAL8_DIR, "replay")
    g8_status = json.load(open(os.path.join(GLOBAL8_DIR, "bridge_status.json")))
    old_replay_tree_bytes = _tree_bytes(g8_replay)
    old_replay_written_bytes = int(g8_status["bridge"]["replay"]["bytes_written"])
    old_manifest_bytes = int(g8_status["bridge"]["replay"]["manifest_bytes"])
    old_source_elapsed_sec = float(g8_status["source_elapsed"])

    b0_cap_from_tree = int(old_replay_tree_bytes * 360.0 / old_source_elapsed_sec * 1.5)
    b0_expected_360 = int(old_replay_tree_bytes * 360.0 / old_source_elapsed_sec)

    ox_used_bytes = _tree_bytes(OX, exclude_prefix=run_root)
    free_bytes = int(shutil.disk_usage(OX).free)
    total_cap_bytes = 14 * (1 << 30)
    reserve_bytes = 512 * (1 << 20)
    log_reserve_bytes = 64 * (1 << 20)
    min_free_bytes = 4 * (1 << 30)

    total_cap_headroom = total_cap_bytes - ox_used_bytes - reserve_bytes - log_reserve_bytes
    fs_headroom = free_bytes - reserve_bytes - log_reserve_bytes

    return {
        "budget_root": OX,
        "old_replay_dir": g8_replay,
        "old_replay_tree_bytes": old_replay_tree_bytes,
        "old_replay_bytes_written": old_replay_written_bytes,
        "old_replay_manifest_bytes": old_manifest_bytes,
        "old_source_elapsed_sec": old_source_elapsed_sec,
        "b0_expected_360_bytes": b0_expected_360,
        "b0_prereg_cap_bytes": b0_cap_from_tree,
        "b0_prereg_cap_gib": b0_cap_from_tree / (1 << 30),
        "oxford_spires_used_bytes": ox_used_bytes,
        "oxford_spires_used_gib": ox_used_bytes / (1 << 30),
        "global8_total_cap_bytes": total_cap_bytes,
        "global8_total_cap_gib": 14.0,
        "reserve_bytes": reserve_bytes,
        "log_reserve_bytes": log_reserve_bytes,
        "min_free_bytes": min_free_bytes,
        "filesystem_free_bytes": free_bytes,
        "filesystem_free_gib": free_bytes / (1 << 30),
        "filesystem_headroom_bytes": fs_headroom,
        "filesystem_fits_b0_cap": (free_bytes >= min_free_bytes and fs_headroom >= b0_cap_from_tree),
        "global8_total_cap_headroom_bytes": total_cap_headroom,
        "global8_total_cap_headroom_mib": total_cap_headroom / (1 << 20),
        "global8_total_cap_fits_b0": total_cap_headroom >= b0_cap_from_tree,
    }


def check_env():
    paths = {
        "ros_noetic_setup": "/opt/ros/noetic/setup.bash",
        "fast_livo2_setup": "/home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash",
        "fast_livo2_launch": "/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/launch/mapping_oxford_spires.launch",
        "gs_env_python": "/home/zcyf/anaconda3/envs/gs_env/bin/python",
        "roscore_bin": "/opt/ros/noetic/bin/roscore",
        "roslaunch_bin": "/opt/ros/noetic/bin/roslaunch",
        "rosbag_bin": "/opt/ros/noetic/bin/rosbag",
    }
    path_status = {k: {"path": p, "exists": os.path.exists(p)} for k, p in paths.items()}
    imports = {}
    for mod in ("rospy", "torch", "cv2", "yaml", "numpy"):
        try:
            __import__(mod)
            imports[mod] = {"ok": True, "error": None}
        except Exception as exc:
            imports[mod] = {"ok": False, "error": str(exc)}
    env_ok = all(v["exists"] for v in path_status.values()) and imports["rospy"]["ok"]
    return {
        "paths": path_status,
        "imports": imports,
        "sandbox_ros_fastlivo_reachable": env_ok,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=DEFAULT_OUT_DIR)
    args = ap.parse_args()

    t0 = time.monotonic()
    started_utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    run_root = os.path.dirname(os.path.abspath(args.out_dir))

    bag_report = check_bag_headers()
    budget_report = check_budget(run_root)
    env_report = check_env()

    os.makedirs(args.out_dir, exist_ok=True)
    with open(os.path.join(args.out_dir, "preflight_bag_headers.json"), "w") as f:
        json.dump(bag_report, f, indent=2)
    with open(os.path.join(args.out_dir, "preflight_budget.json"), "w") as f:
        json.dump(budget_report, f, indent=2)
    with open(os.path.join(args.out_dir, "preflight_env.json"), "w") as f:
        json.dump(env_report, f, indent=2)

    summary = {
        "schema": "oxf-full-b0-preflight-v1",
        "started_utc": started_utc,
        "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "wall_sec": round(time.monotonic() - t0, 3),
        "derivation_started": False,
        "derivation_reachable": bool(
            bag_report["gate_pass"]
            and budget_report["filesystem_fits_b0_cap"]
            and budget_report["global8_total_cap_fits_b0"]
            and env_report["sandbox_ros_fastlivo_reachable"]
        ),
        "gates": {
            "preflight_bag_three_streams_and_post_test_train": "PASS" if bag_report["gate_pass"] else "FAILED",
            "preflight_filesystem_free": "PASS" if budget_report["filesystem_fits_b0_cap"] else "FAILED",
            "preflight_global8_14gib_total_cap": "PASS" if budget_report["global8_total_cap_fits_b0"] else "FAILED",
            "preflight_ros_fastlivo_sandbox_access": "PASS" if env_report["sandbox_ros_fastlivo_reachable"] else "FAILED",
            "b0_derivation": "not_measured",
            "b0_legacy_vs_gate_trace": "not_measured",
            "b0_isolation_audit": "not_measured",
            "b0_exploratory_appendix": "not_measured",
        },
        "out_dir": args.out_dir,
    }
    with open(os.path.join(args.out_dir, "preflight_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
