#!/usr/bin/env python3
"""Stage 0 deterministic F_zero bag derivation via front_replay & 2-pass sensor re-stamping."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import time
import xmlrpc.client
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
import rosbag
import rospy
from sensor_msgs.msg import Image
import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.front_base_r1.evaluate_base import interpolate, rmse, unique_pose, umeyama_ate_with_lever  # noqa: E402
from scripts.front_zero_r2.evaluate_zero_r2 import load_frozen_cross_levers  # noqa: E402
from utils.cred_dynamic import OdomDeSawtoothFilter  # noqa: E402
from utils.tmr_handshake import BagRecord, build_manifest, choose_prefix_end  # noqa: E402

RAW_BAG = Path("/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic02.bag")
RAW_GT = Path("/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic02.txt")
FAST_LIVO_WS = ROOT / "output/graduation/front_zero_r2/ws"
FRONT_REPLAY_BIN = FAST_LIVO_WS / "devel/lib/fast_livo/front_replay"
CFG_MAIN = FAST_LIVO_WS / "src/fast_livo/config/m3dgr_mid360.yaml"
CFG_CAM = FAST_LIVO_WS / "src/fast_livo/config/camera_pinhole_m3dgr.yaml"
GS_PY = Path("/home/zcyf/anaconda3/envs/surfel_splatting/bin/python")
GS_SRV = ROOT / "scripts/front_zero_r2/causal_2dgs_server.py"

DYN_INPUT = ROOT / "output/stage_sota/dyn_v1/input"
DYN_BAG = ROOT / "output/stage_sota/dyn_v1/replay/run/derived_dynamic02.bag"
DYN_GT_DIR = ROOT / "output/stage_sota/dyn_v1/final_eval/gt_export/gt"
DEFAULT_OUT = ROOT / "output/graduation/backend_zero_r1"
JOIN_TOL_NS = 1000


def _alloc_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_roscore(uri: str, timeout_s: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            code, _, _ = xmlrpc.client.ServerProxy(uri).getUri("/derive_fzero")
            if code == 1:
                return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError(f"roscore did not start at {uri}")


def _wait_subs(uri: str, topics: Tuple[str, ...], timeout_s: float = 40.0) -> None:
    srv = xmlrpc.client.ServerProxy(uri)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        code, _, state = srv.getSystemState("/derive_fzero")
        if code == 1:
            sub_map = {t: subs for t, subs in state[1]}
            if all(len(sub_map.get(t, [])) > 0 for t in topics):
                return
        time.sleep(0.15)
    raise RuntimeError(f"timed out waiting for subscribers on {topics}")


def _terminate(proc: Optional[subprocess.Popen], sig: int = signal.SIGINT, wait_s: float = 15.0) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.send_signal(sig)
        proc.wait(timeout=wait_s)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5.0)


def _setup_ros_env(work_dir: Path, port: int) -> Dict[str, str]:
    env = dict(os.environ)
    env.update({
        "ROS_MASTER_URI": f"http://127.0.0.1:{port}",
        "ROS_IP": "127.0.0.1", "ROS_HOSTNAME": "127.0.0.1",
        "ROS_HOME": str(work_dir / "ros_home"), "ROS_LOG_DIR": str(work_dir / "ros_log"),
        "OMP_NUM_THREADS": "4", "PYTHONUNBUFFERED": "1",
    })
    return env


def _load_r2_rosparams(work_dir: Path, sock_path: Path, env: Dict[str, str]) -> None:
    subprocess.run(["rosparam", "set", "/use_sim_time", "false"], env=env, check=True)
    subprocess.run(["rosparam", "load", str(CFG_MAIN), "/"], env=env, check=True)
    subprocess.run(["rosparam", "load", str(CFG_CAM), "/laserMapping"], env=env, check=True)
    for k, v in (("/common/img_en", "1"), ("/vio/outlier_threshold", "150"), ("/laserMapping/scale", "1.0")):
        subprocess.run(["rosparam", "set", k, v], env=env, check=True)
    front_cfg = {
        "publish": True, "visual": False, "laser": False,
        "trace": str(work_dir / "state.txt"), "diag_log": str(work_dir / "diag.txt"),
        "img_bag_topic": "/camera/color/image_raw/compressed",
        "max_duration_sec": 150.0, "zero_vio_robust": True, "zero_vio_delta": 10.0,
        "zero_vio_ncc_thre": 0.5, "zero_lio_robust": False, "zero_lio_cauchy_c": 3.5,
        "zero_lio_map_protect": False, "zero_lio_map_res_m": 0.15,
        "zero_2dgs_socket": str(sock_path), "zero_gs_alpha_thr": 0.65,
        "zero_gs_depth_gap": 0.25, "zero_gs_edge_thr": 0.30, "zero_gs_max_depth_m": 25.0,
    }
    front_path = work_dir / "front_params.yaml"
    front_path.write_text(yaml.safe_dump(front_cfg, sort_keys=True))
    subprocess.run(["rosparam", "load", str(front_path), "/front"], env=env, check=True)


def _record_raw_fzero(work_dir: Path, raw_out: Path) -> Path:
    port = _alloc_port()
    uri = f"http://127.0.0.1:{port}"
    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "ros_home").mkdir(exist_ok=True)
    (work_dir / "ros_log").mkdir(exist_ok=True)
    env = _setup_ros_env(work_dir, port)
    sock = Path(f"/tmp/bzr1_derive_{os.getpid()}.sock")
    ready_file = work_dir / "gs_stats.ready"
    for p in (sock, ready_file, raw_out):
        if p.exists():
            p.unlink()
    procs: List[Optional[subprocess.Popen]] = []
    roscore = subprocess.Popen(["roscore", "-p", str(port)], env=env, stdout=open(work_dir / "roscore.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
    procs.append(roscore)
    try:
        _wait_roscore(uri)
        _load_r2_rosparams(work_dir, sock, env)
        srv = subprocess.Popen(
            [str(GS_PY), str(GS_SRV), "--socket", str(sock), "--profile", "m3dgr", "--stats_out", str(work_dir / "gs_stats.json")],
            env=env, cwd=str(ROOT), stdout=open(work_dir / "gs_srv.log", "w"), stderr=subprocess.STDOUT, start_new_session=True,
        )
        procs.append(srv)
        for _ in range(120):
            if srv.poll() is not None:
                raise RuntimeError("2DGS server died during startup")
            if sock.exists() and ready_file.is_file():
                break
            time.sleep(0.5)
        rec = subprocess.Popen(
            ["rosbag", "record", "-O", str(raw_out), "/rgb_img", "/aft_mapped_to_init", "/cloud_registered"],
            env=env, stdout=open(work_dir / "record.log", "w"), stderr=subprocess.STDOUT, start_new_session=True,
        )
        procs.append(rec)
        _wait_subs(uri, ("/rgb_img", "/aft_mapped_to_init", "/cloud_registered"))
        time.sleep(1.0)
        fr = subprocess.run([str(FRONT_REPLAY_BIN), str(RAW_BAG)], env=env, timeout=300.0,
                            stdout=open(work_dir / "front_replay.log", "w"), stderr=subprocess.STDOUT, check=False)
        if fr.returncode != 0:
            raise RuntimeError(f"front_replay failed rc={fr.returncode}")
        time.sleep(2.0)
        _terminate(rec, signal.SIGINT, 20.0)
    finally:
        for p in reversed(procs):
            _terminate(p, signal.SIGINT, 10.0)
        if sock.exists():
            sock.unlink()
    if not raw_out.is_file() or raw_out.stat().st_size < 10_000_000:
        raise RuntimeError(f"raw recorded bag invalid: {raw_out}")
    return raw_out


def _resize_msg_320(msg: Image) -> Tuple[Image, np.ndarray]:
    arr = np.frombuffer(msg.data, dtype=np.uint8).reshape(int(msg.height), int(msg.width), -1)
    resized = cv2.resize(arr, (320, 240), interpolation=cv2.INTER_LINEAR)
    out = Image()
    out.header = msg.header
    out.height, out.width = 240, 320
    out.encoding, out.is_bigendian = msg.encoding, msg.is_bigendian
    out.step = 320 * int(resized.shape[2])
    out.data = np.ascontiguousarray(resized).tobytes()
    rgb = resized[:, :, ::-1] if str(msg.encoding).lower() == "bgr8" else resized[:, :, :3]
    return out, np.ascontiguousarray(rgb)


def _pass1_vio_brackets(raw_bag: Path) -> Tuple[List[int], List[int]]:
    topics = ["/rgb_img", "/aft_mapped_to_init", "/cloud_registered"]
    meta: List[Tuple[str, int]] = []
    with rosbag.Bag(str(raw_bag), "r") as src:
        for topic, msg, _ in src.read_messages(topics=topics):
            ns = int(msg.header.stamp.to_nsec()) if topic != "/cloud_registered" else 0
            meta.append((topic, ns))
    n = len(meta)
    last_vio, next_vio = [0] * n, [0] * n
    cur = 0
    for i, (tp, ns) in enumerate(meta):
        if tp in ("/rgb_img", "/aft_mapped_to_init"):
            cur = ns
        last_vio[i] = cur
    nxt = 0
    for i in range(n - 1, -1, -1):
        tp, ns = meta[i]
        if tp in ("/rgb_img", "/aft_mapped_to_init"):
            nxt = ns
        next_vio[i] = nxt
    return last_vio, next_vio


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _ns_to_rostime(ns: int) -> rospy.Time:
    return rospy.Time(int(ns // 1_000_000_000), int(ns % 1_000_000_000))


def _resize_and_restamp(raw_bag: Path, final_bag: Path) -> Tuple[List[BagRecord], List[Dict[str, Any]], Dict[int, Dict[str, Any]], str]:
    topics = ["/rgb_img", "/aft_mapped_to_init", "/cloud_registered"]
    last_vio, next_vio = _pass1_vio_brackets(raw_bag)
    tmp_bag = final_bag.with_suffix(".bag.tmp")
    records, rgb_rows, odom_by_ns = [], [], {}
    prev_t_ns = 0
    with rosbag.Bag(str(raw_bag), "r") as src, rosbag.Bag(str(tmp_bag), "w") as dst:
        for idx, (topic, msg, _) in enumerate(src.read_messages(topics=topics)):
            if topic == "/rgb_img":
                h_ns = int(msg.header.stamp.to_nsec())
                t_ns = max(prev_t_ns, h_ns)
                out_msg, rgb = _resize_msg_320(msg)
                md5 = hashlib.md5(rgb.tobytes()).hexdigest()
                rgb_rows.append({"record_index": idx, "source_ns": h_ns, "bag_time_sec": t_ns * 1e-9, "image_md5": md5, "rgb": rgb})
                dst.write(topic, out_msg, _ns_to_rostime(t_ns))
            elif topic == "/aft_mapped_to_init":
                h_ns = int(msg.header.stamp.to_nsec())
                if h_ns in odom_by_ns:
                    raise ValueError(f"duplicate odom source_ns={h_ns}")
                t_ns = max(prev_t_ns, h_ns)
                p, q = msg.pose.pose.position, msg.pose.pose.orientation
                odom_by_ns[h_ns] = {"record_index": idx, "source_ns": h_ns, "pos": [float(p.x), float(p.y), float(p.z)],
                                    "quat_xyzw": [float(q.x), float(q.y), float(q.z), float(q.w)]}
                dst.write(topic, msg, _ns_to_rostime(t_ns))
            else:
                has_rgb = any(f.name == "rgb" for f in msg.fields)
                lv, nv = last_vio[idx], next_vio[idx]
                h_ns = (lv or nv) if has_rgb else (nv or lv)
                bag_target = (lv or nv) if has_rgb else ((lv + nv) // 2 if (lv and nv) else (nv or lv))
                t_ns = max(prev_t_ns, bag_target)
                msg.header.stamp = _ns_to_rostime(h_ns)
                dst.write(topic, msg, _ns_to_rostime(t_ns))
            prev_t_ns = t_ns
            records.append(BagRecord(index=idx, topic=topic, bag_time_sec=t_ns * 1e-9, header_time_sec=h_ns * 1e-9))
    tmp_bag.replace(final_bag)
    return records, rgb_rows, odom_by_ns, _sha256_file(final_bag)


def _w2c_from_odom(odom: Dict[str, Any], T_cl: np.ndarray, T_il: np.ndarray) -> List[List[float]]:
    x, y, z, w = odom["quat_xyzw"]
    px, py, pz = odom["pos"]
    R = np.array([
        [1 - 2*y*y - 2*z*z, 2*x*y - 2*z*w, 2*x*z + 2*y*w],
        [2*x*y + 2*z*w, 1 - 2*x*x - 2*z*z, 2*y*z - 2*x*w],
        [2*x*z - 2*y*w, 2*y*z + 2*x*w, 1 - 2*x*x - 2*y*y],
    ], dtype=np.float64)
    T_wi = np.eye(4, dtype=np.float64)
    T_wi[:3, :3], T_wi[:3, 3] = R, [px, py, pz]
    return (T_cl @ np.linalg.inv(T_il) @ np.linalg.inv(T_wi)).tolist()


def _unique_tol_match(ns: int, sorted_refs: List[Tuple[int, Dict[str, Any]]]) -> Optional[Dict[str, Any]]:
    hits = [row for ref_ns, row in sorted_refs if abs(ns - ref_ns) <= JOIN_TOL_NS]
    if len(hits) > 1:
        raise ValueError(f"ambiguous ref match within {JOIN_TOL_NS}ns for source_ns={ns}")
    return hits[0] if hits else None


def _build_manifests(
    final_bag: Path, inp_dir: Path, records: List[BagRecord], rgb_rows: List[Dict[str, Any]],
    odom_by_ns: Dict[int, Dict[str, Any]], bag_sha256: str, work_dir: Path,
) -> Dict[str, Any]:
    inp_dir.mkdir(parents=True, exist_ok=True)
    ref_split = json.loads((DYN_INPUT / "identity_split.json").read_text(encoding="utf-8"))
    ref_f40 = json.loads((DYN_INPUT / "fixed40_eval_manifest.json").read_text(encoding="utf-8"))
    sorted_refs = sorted((int(r["source_ns"]), r) for r in ref_split["records"])

    seen_src, split_rows, unmatched_ns, f40_join_ns = set(), [], [], []
    by_ref_ns: Dict[int, Dict[str, Any]] = {}
    origin = min(r.bag_time_sec for r in records)
    for r in rgb_rows:
        ns = int(r["source_ns"])
        if ns <= 0 or ns in seen_src or ns not in odom_by_ns:
            raise ValueError(f"invalid/unpaired rgb source_ns={ns}")
        seen_src.add(ns)
        ref = _unique_tol_match(ns, sorted_refs)
        split = str(ref["split"]) if ref is not None else "test"
        if ref is None:
            unmatched_ns.append(ns)
        else:
            ref_k = int(ref["source_ns"])
            if ref_k in by_ref_ns:
                raise ValueError(f"two F_zero frames mapped to ref source_ns={ref_k}")
            by_ref_ns[ref_k] = r
        rec = {
            "record_index": r["record_index"], "topic": "/rgb_img", "source_ns": ns,
            "source_header_sec": ns * 1e-9, "derived_header_ns": ns,
            "bag_progress_sec": r["bag_time_sec"] - origin, "image_md5": r["image_md5"],
            "ambiguous": False, "split": split, "fixed40": bool(ref and ref.get("fixed40")),
        }
        if rec["fixed40"]:
            rec["fixed_ordinal"] = int(ref["fixed_ordinal"])
        split_rows.append(rec)

    T_cl = np.asarray(ref_f40["T_lidar_camera"], dtype=np.float64)
    T_il = np.asarray(ref_f40["T_imu_lidar"], dtype=np.float64)
    cal = ref_f40["calibration"]
    f40_cams, gt_mad = [], []
    for cam_ref in ref_f40["cameras"]:
        ref_ns = int(cam_ref["source_ns"])
        r = by_ref_ns.get(ref_ns)
        if r is None:
            raise RuntimeError(f"fixed40 ordinal={cam_ref['fixed_ordinal']} missing (ref_ns={ref_ns})")
        ns = int(r["source_ns"])
        f40_join_ns.append(abs(ns - ref_ns))
        gt_u8 = np.load(DYN_GT_DIR / f"fixed_{int(cam_ref['fixed_ordinal']):02d}.npy")
        gt_mad.append(float(np.mean(np.abs(r["rgb"].astype(np.float32) - gt_u8.astype(np.float32)))))
        f40_cams.append({
            **{k: cal[k] for k in ("fx", "fy", "cx", "cy", "width", "height")},
            "fixed_ordinal": int(cam_ref["fixed_ordinal"]), "frame_index": int(cam_ref["frame_index"]),
            "record_index": int(r["record_index"]), "source_ns": ns,
            "source_header_sec": ns * 1e-9, "derived_header_sec": ns * 1e-9,
            "odom_header_sec": ns * 1e-9, "odom_record_index": int(odom_by_ns[ns]["record_index"]),
            "bag_progress_sec": r["bag_time_sec"] - origin, "w2c": _w2c_from_odom(odom_by_ns[ns], T_cl, T_il),
        })

    manifest = build_manifest(records, bag_path=str(final_bag), bag_sha256=bag_sha256,
                              bag_size_bytes=final_bag.stat().st_size, targets_sec=(140.0,))
    prefix = choose_prefix_end(records, ceiling_sec=2.0)
    prefix["prefix_end_progress_sec"] = records[prefix["end_record_index"]].bag_time_sec - origin
    manifest["startup_prefix"] = prefix
    (inp_dir / "derived_bag_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    split_payload = {
        "schema": "tmr-v2-identity-split-v1", "bag_path": str(final_bag), "bag_sha256": bag_sha256,
        "counts": {"total_rgb": len(split_rows), "train": sum(1 for x in split_rows if x["split"] == "train"),
                   "test": sum(1 for x in split_rows if x["split"] == "test"), "fixed40": len(f40_cams),
                   "unmatched_heldout": len(unmatched_ns)},
        "unmatched_source_ns": unmatched_ns, "records": split_rows,
    }
    (inp_dir / "identity_split.json").write_text(json.dumps(split_payload, indent=2, sort_keys=True) + "\n")
    (inp_dir / "fixed40_eval_manifest.json").write_text(
        json.dumps({**ref_f40, "bag_path": str(final_bag), "bag_sha256": bag_sha256, "cameras": f40_cams}, indent=2, sort_keys=True) + "\n")
    return _write_derivation_audit(inp_dir, work_dir, rgb_rows, odom_by_ns, unmatched_ns, f40_join_ns, gt_mad, manifest)


def _odom_desawtooth_trace(bag_path: Path) -> Dict[str, int]:
    flt = OdomDeSawtoothFilter(25.0)
    total = 0
    with rosbag.Bag(str(bag_path), "r") as bag:
        for _, msg, _ in bag.read_messages(topics=["/aft_mapped_to_init"]):
            total += 1
            flt.accept(int(msg.header.stamp.to_nsec()))
    return {"total": total, "accepted": flt.accepted_count, "rejected": flt.rejected_count}


def _write_derivation_audit(
    inp_dir: Path, work_dir: Path, rgb_rows: List[Dict[str, Any]], odom_by_ns: Dict[int, Dict[str, Any]],
    unmatched_ns: List[int], f40_join_ns: List[int], gt_mad: List[float], manifest: Dict[str, Any],
) -> Dict[str, Any]:
    levs = load_frozen_cross_levers()
    r2_dir = ROOT / "output/graduation/front_zero_r2/Dynamic02/R2_gs_relaxed"
    gt = unique_pose(np.loadtxt(RAW_GT))
    s_new = unique_pose(np.loadtxt(work_dir / "state.txt", dtype=str, ndmin=2)[:, :8].astype(float))
    s_ref = unique_pose(np.loadtxt(r2_dir / "state.txt", dtype=str, ndmin=2)[:, :8].astype(float))
    ticks = np.arange(int(np.ceil(max(gt[0, 0], s_new[0, 0], s_ref[0, 0]) * 10)),
                      int(np.floor(min(gt[-1, 0], s_new[-1, 0], s_ref[-1, 0]) * 10)) + 1)
    times = ticks / 10.0
    p_gt, _ = interpolate(gt, times)
    y = p_gt - p_gt.mean(axis=0)
    ates, levs_out = {}, {}
    for name, tr in (("derived", s_new), ("r2_gs_relaxed", s_ref)):
        xyz, rot = interpolate(tr, times)
        x = xyz - xyz.mean(axis=0)
        u, _, vt = np.linalg.svd(x.T @ y)
        ates[name] = float(100.0 * rmse(np.linalg.norm(x @ u @ np.diag([1.0, 1.0, np.linalg.det(u @ vt)]) @ vt - y, axis=1)))
        levs_out[name] = float(umeyama_ate_with_lever(xyz, rot, p_gt, levs["Dynamic02"]))
    audit = {
        "schema": "backend-zero-r1-derivation-audit-v2",
        "ate_cm": ates, "ate_lever_cm": levs_out, "ate_diff_cm": abs(ates["derived"] - ates["r2_gs_relaxed"]),
        "rgb_count": len(rgb_rows), "odom_count": len(odom_by_ns),
        "rgb_exact_odom_pairs": sum(1 for r in rgb_rows if int(r["source_ns"]) in odom_by_ns),
        "unmatched_heldout": len(unmatched_ns), "max_abs_f40_join_ns": max(f40_join_ns),
        "gt_export_mad_255_max": max(gt_mad), "gt_export_mad_255_mean": float(np.mean(gt_mad)),
        "last_record_progress_sec": manifest["last_record_progress_sec"],
        "desawtooth_fzero": _odom_desawtooth_trace(Path(manifest["bag_path"])),
        "desawtooth_f0": _odom_desawtooth_trace(DYN_BAG),
    }
    assert audit["rgb_count"] >= 2950 and audit["rgb_count"] == audit["odom_count"] == audit["rgb_exact_odom_pairs"]
    assert audit["ate_diff_cm"] <= 0.15 and audit["gt_export_mad_255_max"] <= 5.0
    (inp_dir / "derivation_audit.json").write_text(json.dumps(audit, indent=2, sort_keys=True) + "\n")
    return audit


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-root", default=str(DEFAULT_OUT))
    ap.add_argument("--postprocess-only", action="store_true")
    args = ap.parse_args()
    out_root = Path(args.out_root).resolve()
    work_dir = out_root / "derive_work"
    raw_bag = work_dir / "raw_fzero.bag"
    final_bag = out_root / "derived_dynamic02_zero_r2.bag"
    if not args.postprocess_only:
        _record_raw_fzero(work_dir, raw_bag)
    records, rgb_rows, odom_by_ns, sha = _resize_and_restamp(raw_bag, final_bag)
    raw_bag.unlink()
    audit = _build_manifests(final_bag, out_root / "input_fzero", records, rgb_rows, odom_by_ns, sha, work_dir)
    print(json.dumps(audit, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
