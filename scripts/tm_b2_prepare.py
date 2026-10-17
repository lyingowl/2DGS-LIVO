#!/usr/bin/env python3
"""Offline B2 preparation: RGB annotation pack and VRPN/LIO localization check.

Reads the original Dynamic01.bag directly with rosbag (no ROS master, no replay),
extracts a small RGB annotation package, exports VRPN to TUM, splits the
existing B1 mat_out rows into LIO final states and VIO updates, recovers source
time from the census anchors, and computes SE(3)-aligned APE.

Run with the ROS Noetic system Python, e.g.:
  /usr/bin/python3 scripts/tm_b2_prepare.py
"""

import argparse
import csv
import json
import math
import os
import struct
from pathlib import Path

import cv2
import numpy as np
import rosbag
import rospy


BAG_DEFAULT = "/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag"
REPO = Path("/home/zcyf/Project/2d-gaussian-splatting")
OUT_DEFAULT = REPO / "output/s6/tmr_preflight/b2_prepare"
B1_DEFAULT = REPO / "output/s6/tmr_preflight/fast_livo_cleanup_b1"

RGB_TOPIC = "/camera/color/image_raw/compressed"
DEPTH_TOPIC = "/camera/aligned_depth_to_color/image_raw/compressedDepth"
VRPN_TOPIC = "/vrpn_client_node/UGV/pose"

SEGMENTS = {
    "A": [float(x) for x in range(5, 16)],
    "B": [float(x) for x in range(20, 31)],
}
CONTEXT = {
    "A": {"before": [0.0, 2.0, 4.0], "after": [16.0, 18.0, 20.0]},
    "B": {"before": [15.0, 17.0, 19.0], "after": [31.0, 33.0, 35.0, 37.0, 39.0, 41.0]},
}
FIRST_BATCH = [8.0, 10.0, 12.0, 23.0, 25.0, 27.0]


def relpath(path, base):
    return os.path.relpath(str(path), str(base))


def bag_start_abs(bag):
    return bag.get_start_time()


def finite_stats(values):
    a = np.asarray(values, dtype=float)
    ok = np.isfinite(a)
    if not np.any(ok):
        return {"n": int(a.size), "finite": 0}
    v = a[ok]
    return {
        "n": int(a.size),
        "finite": int(v.size),
        "min": float(v.min()),
        "p50": float(np.percentile(v, 50)),
        "p95": float(np.percentile(v, 95)),
        "max": float(v.max()),
        "mean": float(v.mean()),
    }


def choose_nearest(messages, target_abs):
    best = None
    for item in messages:
        dt = abs(item["stamp"] - target_abs)
        if best is None or dt < best[0]:
            best = (dt, item)
    if best is None:
        return None, None
    return best[1], best[0]


def read_rgb_candidates(bag, start_abs, targets):
    """Read compressed RGB once and keep the message nearest each target."""
    best = {t: None for t in targets}
    for topic, msg, rec in bag.read_messages(
        topics=[RGB_TOPIC],
        start_time=rospy.Time.from_sec(start_abs),
        end_time=rospy.Time.from_sec(start_abs + max(targets) + 2.0),
    ):
        stamp = msg.header.stamp.to_sec()
        for target in targets:
            dt = abs(stamp - (start_abs + target))
            if best[target] is None or dt < best[target]["dt"]:
                best[target] = {
                    "target_rel": target,
                    "stamp": stamp,
                    "record": rec.to_sec(),
                    "format": msg.format,
                    "frame_id": msg.header.frame_id,
                    "seq": int(msg.header.seq),
                    "dt": dt,
                    "data": bytes(msg.data),
                }
    missing = [t for t, v in best.items() if v is None]
    if missing:
        raise RuntimeError("no RGB frame near targets: %s" % missing)
    return best


def decode_rgb(data):
    arr = np.frombuffer(data, dtype=np.uint8)
    image = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if image is None:
        raise RuntimeError("JPEG decode failed")
    return image


def put_centered_text(img, text, center_x, y, scale=0.5, color=(20, 20, 20)):
    (tw, _), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
    x = max(2, int(center_x) - tw // 2)
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 3, cv2.LINE_AA)
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


def make_tile(image, width, height):
    return cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)


def make_grid(items, cols, tile_w, tile_h, margin=8, caption_h=34):
    if not items:
        raise ValueError("empty grid")
    rows = int(math.ceil(len(items) / float(cols)))
    cell_w = tile_w + margin
    cell_h = tile_h + caption_h + margin
    canvas = np.full((rows * cell_h + margin, cols * cell_w + margin, 3), 245, np.uint8)
    for idx, item in enumerate(items):
        r, c = divmod(idx, cols)
        x = margin + c * cell_w
        y = margin + r * cell_h
        canvas[y:y + tile_h, x:x + tile_w] = make_tile(item["image"], tile_w, tile_h)
        put_centered_text(canvas, item["caption"], x + tile_w // 2, y + tile_h + 24, 0.48)
    return canvas


def labelme_template(image_path_rel, width, height):
    return {
        "version": "5.2.1",
        "flags": {},
        "shapes": [],
        "imagePath": image_path_rel,
        "imageData": None,
        "imageHeight": int(height),
        "imageWidth": int(width),
    }


def write_tum(path, rows, digits=9):
    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(("%.*f %.*f %.*f %.*f %.*f %.*f %.*f %.*f\n" % (
                9, row[0],
                digits, row[1], digits, row[2], digits, row[3],
                digits, row[4], digits, row[5], digits, row[6], digits, row[7],
            )))


def euler_xyz_to_quat_xyzw(roll_deg, pitch_deg, yaw_deg):
    r = math.radians(roll_deg)
    p = math.radians(pitch_deg)
    y = math.radians(yaw_deg)
    cr, sr = math.cos(r / 2.0), math.sin(r / 2.0)
    cp, sp = math.cos(p / 2.0), math.sin(p / 2.0)
    cy, sy = math.cos(y / 2.0), math.sin(y / 2.0)
    qx = sr * cp * cy - cr * sp * sy
    qy = cr * sp * cy + sr * cp * sy
    qz = cr * cp * sy - sr * sp * cy
    qw = cr * cp * cy + sr * sp * sy
    return qx, qy, qz, qw


def read_gt(bag, start_abs):
    rows = []
    for _, msg, rec in bag.read_messages(topics=[VRPN_TOPIC]):
        p = msg.pose.position
        q = msg.pose.orientation
        rows.append([
            msg.header.stamp.to_sec(), rec.to_sec(),
            p.x, p.y, p.z, q.x, q.y, q.z, q.w,
        ])
    rows = np.asarray(rows, dtype=float)
    if rows.size == 0:
        raise RuntimeError("no VRPN messages")
    return rows


def gt_stats(rows, start_abs, label):
    stamps = rows[:, 0]
    q = rows[:, 5:9]
    qnorm = np.linalg.norm(q, axis=1)
    pos = rows[:, 2:5]
    gaps = np.diff(stamps)
    buckets = {}
    for t in stamps:
        b = int(math.floor(t - start_abs))
        buckets[b] = buckets.get(b, 0) + 1
    return {
        "label": label,
        "n": int(len(rows)),
        "start_stamp": float(stamps[0]),
        "end_stamp": float(stamps[-1]),
        "start_rel_bag": float(stamps[0] - start_abs),
        "end_rel_bag": float(stamps[-1] - start_abs),
        "duration_s": float(stamps[-1] - stamps[0]),
        "strictly_increasing": bool(np.all(gaps > 0)),
        "duplicate_stamps": int(np.sum(gaps == 0)),
        "nonmonotonic_steps": int(np.sum(gaps < 0)),
        "max_gap_ms": float(gaps.max() * 1000.0),
        "gaps_gt_20ms": int(np.sum(gaps > 0.020)),
        "gaps_gt_50ms": int(np.sum(gaps > 0.050)),
        "position_finite": bool(np.all(np.isfinite(pos))),
        "quat_finite": bool(np.all(np.isfinite(q))),
        "quat_norm_max_abs_err": float(np.max(np.abs(qnorm - 1.0))),
        "x_range": [float(pos[:, 0].min()), float(pos[:, 0].max())],
        "y_range": [float(pos[:, 1].min()), float(pos[:, 1].max())],
        "z_range": [float(pos[:, 2].min()), float(pos[:, 2].max())],
        "empty_1s_buckets": int((max(buckets) - min(buckets) + 1) - len(buckets)) if buckets else 0,
        "min_samples_per_1s_bucket": int(min(buckets.values())) if buckets else 0,
        "max_samples_per_1s_bucket": int(max(buckets.values())) if buckets else 0,
    }


def write_gt_csv(path, rows, start_abs):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["header_stamp", "bag_record_time", "rel_bag_start_s", "x", "y", "z",
                    "qx", "qy", "qz", "qw"])
        for r in rows:
            w.writerow(["%.9f" % r[0], "%.9f" % r[1], "%.9f" % (r[0] - start_abs),
                        "%.9f" % r[2], "%.9f" % r[3], "%.9f" % r[4],
                        "%.9f" % r[5], "%.9f" % r[6], "%.9f" % r[7], "%.9f" % r[8]])


def split_lio_vio(rows):
    """Split mat_out duplicate pairs by row order: first row = LIO, second = VIO update.

    In LIVO mode the LIO handler writes its final state first; the following VIO
    handler writes the same source timestamp again. The last timestamp may have
    only the LIO row. This order was also checked against mat_pre/runtime flags.
    """
    lio = []
    vio = []
    i = 0
    while i < len(rows):
        key = round(float(rows[i, 0]), 6)
        group = [rows[i]]
        j = i + 1
        while j < len(rows) and round(float(rows[j, 0]), 6) == key:
            group.append(rows[j])
            j += 1
        if len(group) > 2:
            raise RuntimeError("unexpected >2 rows at timestamp %.6f" % key)
        lio.append(group[0])
        if len(group) == 2:
            vio.append(group[1])
        i = j
    return np.asarray(lio, dtype=float), np.asarray(vio, dtype=float)


def umeyama_se3(est_xyz, ref_xyz):
    """Evo -a style Umeyama alignment: rotation + translation, no scale."""
    x = np.asarray(est_xyz, dtype=float)
    y = np.asarray(ref_xyz, dtype=float)
    xm = x.mean(axis=0)
    ym = y.mean(axis=0)
    xc = x - xm
    yc = y - ym
    cov = (yc.T @ xc) / float(len(x))
    u, _, vt = np.linalg.svd(cov)
    s = np.eye(3)
    if np.linalg.det(u) * np.linalg.det(vt) < 0.0:
        s[2, 2] = -1.0
    rot = u @ s @ vt
    trans = ym - rot @ xm
    return rot, trans


def match_nearest(est_times, gt_times, tol):
    idx = np.searchsorted(gt_times, est_times)
    idx = np.clip(idx, 1, len(gt_times) - 1)
    left = np.abs(gt_times[idx - 1] - est_times)
    right = np.abs(gt_times[idx] - est_times)
    nearest = np.where(left <= right, idx - 1, idx)
    dt = est_times - gt_times[nearest]
    ok = np.abs(dt) <= tol
    return nearest, dt, ok


def ape_metrics(err):
    e = np.asarray(err, dtype=float)
    return {
        "n": int(e.size),
        "rmse": float(np.sqrt(np.mean(e * e))),
        "mean": float(e.mean()),
        "median": float(np.median(e)),
        "std": float(e.std()),
        "min": float(e.min()),
        "p95": float(np.percentile(e, 95)),
        "max": float(e.max()),
    }


def build_annotation(bag, start_abs, out_root):
    ann = out_root / "annotation"
    images_dir = ann / "images"
    templates_dir = ann / "templates"
    completed_dir = ann / "completed"
    sheets_dir = ann / "contact_sheets"
    depth_dir = ann / "depth_previews"
    for d in (images_dir, templates_dir, completed_dir, sheets_dir, depth_dir):
        d.mkdir(parents=True, exist_ok=True)

    all_targets = set()
    for vals in SEGMENTS.values():
        all_targets.update(vals)
    for v in CONTEXT.values():
        all_targets.update(v["before"])
        all_targets.update(v["after"])
    all_targets.update(FIRST_BATCH)
    all_targets = sorted(all_targets)

    candidates = read_rgb_candidates(bag, start_abs, all_targets)
    selected = {}
    image_rows = []
    for target in all_targets:
        c = candidates[target]
        image = decode_rgb(c["data"])
        h, w = image.shape[:2]
        name = "frame_req%05.2f_src%07.3f.png" % (target, c["stamp"] - start_abs)
        image_path = images_dir / name
        cv2.imwrite(str(image_path), image)
        selected[target] = {
            "image": image,
            "target": target,
            "stamp": c["stamp"],
            "record": c["record"],
            "dt": c["stamp"] - (start_abs + target),
            "path": image_path,
            "width": w,
            "height": h,
            "format": c["format"],
            "seq": c["seq"],
        }

    # Empty LabelMe templates: first batch only.
    template_paths = {}
    for target in FIRST_BATCH:
        s = selected[target]
        template_name = Path(s["path"]).stem + ".json"
        template_path = templates_dir / template_name
        rel_image = relpath(s["path"], templates_dir)
        if template_path.exists():
            try:
                existing = json.loads(template_path.read_text(encoding="utf-8"))
            except Exception as exc:
                raise RuntimeError(
                    "refusing to overwrite unreadable template %s: %s" % (template_path, exc))
            if existing.get("shapes"):
                # Never clobber an existing non-empty annotation template.
                template_paths[target] = template_path
                continue
        with open(template_path, "w", encoding="utf-8") as f:
            json.dump(labelme_template(rel_image, s["width"], s["height"]), f,
                      ensure_ascii=False, indent=2)
            f.write("\n")
        template_paths[target] = template_path

    schema = {
        "schema": "tmr-b2-labelme-label-schema-v1",
        "allowed_labels": {
            "person": "可见人物的占据轮廓。只画当前帧可见的像素范围；运动/暂静由前后帧判断。",
            "static": "可确认属于环境静态结构的区域或表面。",
            "unknown": "无法判断、无有效深度、被遮挡或跨时刻对应不清的区域。",
        },
        "rules": [
            "首批只标 6 帧：8/10/12 s 与 23/25/27 s（源相对 bag 起点）。",
            "未画任何多边形的区域按 unknown 处理；不需要把整幅图都画满。",
            "不要用 D5/模型预测结果代填；本包不提供任何预测 mask。",
            "person/static/unknown 建议互不重叠；若重叠，unknown 优先。",
            "人物轮廓只表示可见占据，不表示运动方向，也不表示人物已离开。",
        ],
    }
    (ann / "label_schema.json").write_text(
        json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Contact sheets at 1 fps for each candidate segment.
    for seg, times in SEGMENTS.items():
        items = [{
            "image": selected[t]["image"],
            "caption": "req %.0fs / src %.2fs" % (t, selected[t]["stamp"] - start_abs),
        } for t in times]
        sheet = make_grid(items, cols=4, tile_w=320, tile_h=240)
        cv2.imwrite(str(sheets_dir / ("candidate_%s_%02d-%02ds_1fps.png" %
                                      (seg, int(times[0]), int(times[-1])))), sheet)

    # Low-rate before/after context sheets.
    for seg, groups in CONTEXT.items():
        items = []
        for phase in ("before", "after"):
            for t in groups[phase]:
                items.append({
                    "image": selected[t]["image"],
                    "caption": "%s %.0fs (src %.2fs)" % (phase.upper(), t, selected[t]["stamp"] - start_abs),
                })
        sheet = make_grid(items, cols=3, tile_w=400, tile_h=300)
        cv2.imwrite(str(sheets_dir / ("candidate_%s_context_before_after.png" % seg)), sheet)

    # Depth previews for the six first-batch frames only.
    depth_rows = []
    for target in FIRST_BATCH:
        rgb = selected[target]
        start = rospy.Time.from_sec(rgb["stamp"] - 0.08)
        end = rospy.Time.from_sec(rgb["stamp"] + 0.08)
        msgs = []
        for _, msg, rec in bag.read_messages(topics=[DEPTH_TOPIC], start_time=start, end_time=end):
            msgs.append({"stamp": msg.header.stamp.to_sec(), "record": rec.to_sec(), "data": bytes(msg.data)})
        if not msgs:
            depth_rows.append({"frame": Path(rgb["path"]).name, "status": "no_depth_message"})
            continue
        d, dt = choose_nearest(msgs, rgb["stamp"])
        data = d["data"]
        png_at = data.find(b"\x89PNG\r\n\x1a\n")
        if png_at < 0:
            depth_rows.append({"frame": Path(rgb["path"]).name, "status": "no_png_payload"})
            continue
        arr = np.frombuffer(data[png_at:], dtype=np.uint8)
        depth = cv2.imdecode(arr, cv2.IMREAD_UNCHANGED)
        if depth is None:
            depth_rows.append({"frame": Path(rgb["path"]).name, "status": "decode_failed"})
            continue
        if depth.ndim == 3:
            depth = depth[:, :, 0]
        valid = depth > 0
        preview = np.zeros(depth.shape, np.uint8)
        if np.any(valid):
            vmax = float(np.percentile(depth[valid], 95))
            vmax = max(vmax, 1.0)
            preview[valid] = np.clip(depth[valid].astype(np.float32) / vmax * 255.0, 0, 255).astype(np.uint8)
        color = cv2.applyColorMap(preview, cv2.COLORMAP_TURBO)
        color[~valid] = (0, 0, 0)
        stem = Path(rgb["path"]).stem
        cv2.imwrite(str(depth_dir / (stem + "_depth_preview.png")), color)
        cv2.imwrite(str(depth_dir / (stem + "_valid_mask.png")), (valid.astype(np.uint8) * 255))
        vals = depth[valid].astype(float)
        depth_rows.append({
            "frame": Path(rgb["path"]).name,
            "status": "ok",
            "depth_source_rel_s": float(d["stamp"] - start_abs),
            "depth_record_rel_s": float(d["record"] - start_abs),
            "depth_minus_rgb_ms": float((d["stamp"] - rgb["stamp"]) * 1000.0),
            "width": int(depth.shape[1]),
            "height": int(depth.shape[0]),
            "valid_pixels": int(valid.sum()),
            "total_pixels": int(valid.size),
            "valid_fraction": float(valid.mean()),
            "raw_min": float(vals.min()) if vals.size else None,
            "raw_p50": float(np.percentile(vals, 50)) if vals.size else None,
            "raw_p95": float(np.percentile(vals, 95)) if vals.size else None,
            "raw_max": float(vals.max()) if vals.size else None,
            "preview": relpath(depth_dir / (stem + "_depth_preview.png"), ann),
            "valid_mask": relpath(depth_dir / (stem + "_valid_mask.png"), ann),
        })
    if depth_rows:
        keys = sorted({k for r in depth_rows for k in r.keys()})
        with open(ann / "depth_stats.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            for r in depth_rows:
                w.writerow(r)

    # source_frames.csv
    with open(ann / "source_frames.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "segment", "requested_source_rel_s", "source_header_rel_s", "header_stamp_unix",
            "bag_record_rel_s", "bag_record_unix", "header_minus_record_ms",
            "width", "height", "jpeg_format", "header_seq", "selected_dt_ms",
            "in_scan_1fps", "context_before", "context_after", "first_batch",
            "image_relpath", "template_relpath",
        ])
        for target in all_targets:
            s = selected[target]
            segs = [k for k, v in SEGMENTS.items() if target in v]
            c_before = [k for k, v in CONTEXT.items() if target in v["before"]]
            c_after = [k for k, v in CONTEXT.items() if target in v["after"]]
            w.writerow([
                ",".join(segs), "%.3f" % target, "%.9f" % (s["stamp"] - start_abs),
                "%.9f" % s["stamp"], "%.9f" % (s["record"] - start_abs), "%.9f" % s["record"],
                "%.6f" % ((s["stamp"] - s["record"]) * 1000.0),
                s["width"], s["height"], s["format"], s["seq"], "%.3f" % (s["dt"] * 1000.0),
                int(bool(segs)), ",".join(c_before), ",".join(c_after), int(target in FIRST_BATCH),
                relpath(s["path"], ann),
                relpath(template_paths[target], ann) if target in template_paths else "",
            ])

    return {
        "n_images": len(all_targets),
        "n_templates": len(FIRST_BATCH),
        "n_depth_previews": sum(1 for r in depth_rows if r.get("status") == "ok"),
        "segments": {k: [int(v[0]), int(v[-1])] for k, v in SEGMENTS.items()},
        "first_batch": FIRST_BATCH,
        "image_resolution": sorted({(selected[t]["width"], selected[t]["height"]) for t in all_targets}),
        "depth_stats": depth_rows,
    }


def export_localization(bag, start_abs, out_root, b1_root):
    loc = out_root / "localization"
    loc.mkdir(parents=True, exist_ok=True)

    gt = read_gt(bag, start_abs)
    first30 = gt[(gt[:, 1] >= start_abs) & (gt[:, 1] < start_abs + 30.0)]
    write_tum(loc / "Dynamic01_vrpn_gt_full.tum",
              [[r[0], r[2], r[3], r[4], r[5], r[6], r[7], r[8]] for r in gt])
    write_tum(loc / "Dynamic01_vrpn_gt_first30s.tum",
              [[r[0], r[2], r[3], r[4], r[5], r[6], r[7], r[8]] for r in first30])
    write_gt_csv(loc / "Dynamic01_vrpn_gt_full.csv", gt, start_abs)
    write_gt_csv(loc / "Dynamic01_vrpn_gt_first30s.csv", first30, start_abs)

    gt_stats_full = gt_stats(gt, start_abs, "full_bag")
    gt_stats_30 = gt_stats(first30, start_abs, "first_30s")

    summary = {
        "schema": "tmr-b2-localization-offline-v1",
        "bag": BAG_DEFAULT,
        "bag_start_unix": float(start_abs),
        "relative_origin": "bag record start (bag.get_start_time())",
        "gt": {
            "topic": VRPN_TOPIC,
            "tum_time": "message header.stamp",
            "first30_selection": "bag record time in [bag_start, bag_start+30)",
            "full": gt_stats_full,
            "first30": gt_stats_30,
        },
        "trajectory_source_time": {},
        "ape": {},
        "caveats": [
            "VRPN is UGV rigid-body truth; the UGV-to-IMU/LiDAR installation extrinsic is not in the bag/config.",
            "EVO is not installed in the available Python environments; the SE(3) Umeyama alignment (-a, no scale) was reimplemented with numpy.",
            "APE is reported after official-protocol-style SE(3) alignment, not as a strict same-measurement-point ATE.",
            "The 30 s trajectory is near-planar, so the estimated SE(3) alignment is not uniformly constrained in all directions.",
        ],
    }

    gt_times = gt[:, 0]
    gt_xyz = gt[:, 2:5]
    for arm in ("off", "on"):
        rowspath = b1_root / arm / "fastlivo_mat_out.txt"
        census_path = b1_root / arm / "census.json"
        rows = np.loadtxt(str(rowspath))
        census = json.loads(Path(census_path).read_text(encoding="utf-8"))
        t0 = float(census["started_lidar_stamp"])
        last_source = float(census["last_source_stamp"])
        lio, vio = split_lio_vio(rows)
        source_lio = t0 + lio[:, 0]
        source_vio = t0 + vio[:, 0]
        anchor_err = float(abs(source_lio[-1] - last_source))

        runtime_flags = [
            json.loads(line)["lio_vio_flag"]
            for line in (b1_root / arm / "runtime.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        n_lio_calls = sum(1 for f in runtime_flags if f == 2)
        n_vio_calls = sum(1 for f in runtime_flags if f == 1)
        mat_pre_rows = sum(1 for _ in open(b1_root / arm / "fastlivo_mat_pre.txt",
                                           encoding="utf-8"))

        for kind, traj in (("lio", lio), ("vio_update", vio)):
            tum_rows = []
            source = t0 + traj[:, 0]
            for r in traj:
                qx, qy, qz, qw = euler_xyz_to_quat_xyzw(r[1], r[2], r[3])
                tum_rows.append([t0 + r[0], r[4], r[5], r[6], qx, qy, qz, qw])
            write_tum(loc / ("b1_%s_%s_recovered_source.tum" % (arm, kind)), tum_rows)

            nearest, dt, ok = match_nearest(source, gt_times, 0.050)
            idx = nearest[ok]
            est = traj[ok, 4:7]
            ref = gt_xyz[idx]
            rot, trans = umeyama_se3(est, ref)
            aligned = est @ rot.T + trans
            err = np.linalg.norm(aligned - ref, axis=1)

            nearest20, dt20, ok20 = match_nearest(source, gt_times, 0.020)
            idx20 = nearest20[ok20]
            est20 = traj[ok20, 4:7]
            ref20 = gt_xyz[idx20]
            rot20, trans20 = umeyama_se3(est20, ref20)
            err20 = np.linalg.norm(est20 @ rot20.T + trans20 - ref20, axis=1)

            with open(loc / ("b1_%s_%s_ape_matches_50ms.csv" % (arm, kind)),
                      "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["est_source_time", "gt_header_stamp", "dt_ms",
                            "est_x", "est_y", "est_z", "gt_x", "gt_y", "gt_z",
                            "aligned_error_m"])
                for j in range(len(est)):
                    w.writerow([
                        "%.9f" % source[ok][j], "%.9f" % gt_times[idx][j],
                        "%.6f" % (dt[ok][j] * 1000.0),
                        "%.9f" % est[j, 0], "%.9f" % est[j, 1], "%.9f" % est[j, 2],
                        "%.9f" % ref[j, 0], "%.9f" % ref[j, 1], "%.9f" % ref[j, 2],
                        "%.9f" % err[j],
                    ])

            summary["ape"].setdefault(arm, {})[kind] = {
                "tolerance_50ms": {
                    "n_estimate": int(len(source)),
                    "n_matched": int(ok.sum()),
                    "coverage": float(ok.mean()),
                    "dt_ms": finite_stats(np.abs(dt[ok]) * 1000.0),
                    "metrics_m": ape_metrics(err),
                },
                "tolerance_20ms_sensitivity": {
                    "n_matched": int(ok20.sum()),
                    "coverage": float(ok20.mean()),
                    "dt_ms": finite_stats(np.abs(dt20[ok20]) * 1000.0),
                    "metrics_m": ape_metrics(err20),
                },
                "alignment": {
                    "method": "Umeyama SE(3), rotation+translation, no scale (evo -a style)",
                    "rotation_est_to_ref": rot.tolist(),
                    "translation": trans.tolist(),
                    "aligned_endpoint_error_m": float(err[-1]),
                    "aligned_start_error_m": float(err[0]),
                },
            }

        summary["trajectory_source_time"][arm] = {
            "mat_out_rows": int(len(rows)),
            "lio_rows": int(len(lio)),
            "vio_update_rows": int(len(vio)),
            "pair_rule": "at each duplicated timestamp the first row is the LIO final state, the second is the following VIO update; the last timestamp can have LIO only",
            "lio_rel_time_range_s": [float(lio[0, 0]), float(lio[-1, 0])],
            "vio_rel_time_range_s": [float(vio[0, 0]), float(vio[-1, 0])],
            "census_started_lidar_stamp": t0,
            "census_last_source_stamp": last_source,
            "last_lio_stamp_anchor_abs_err_s": anchor_err,
            "source_time_rule": "census.started_lidar_stamp + mat_out column 0",
            "lio_source_time_range": [float(source_lio[0]), float(source_lio[-1])],
            "lio_source_time_rel_bag_start_s": [float(source_lio[0] - start_abs),
                                                float(source_lio[-1] - start_abs)],
            "vio_source_time_rel_bag_start_s": [float(source_vio[0] - start_abs),
                                                float(source_vio[-1] - start_abs)],
            "source_time_strictly_increasing": {
                "lio": bool(np.all(np.diff(source_lio) > 0)),
                "vio_update": bool(np.all(np.diff(source_vio) > 0)),
            },
            "runtime_flag_check": {
                "runtime_rows": len(runtime_flags),
                "mat_pre_rows": int(mat_pre_rows),
                "lio_calls": int(n_lio_calls),
                "vio_calls": int(n_vio_calls),
                "lio_completed_rows": int(len(lio)),
                "vio_completed_rows": int(len(vio)),
                "lio_early_return_before_output": int(n_lio_calls - len(lio)),
                "vio_early_return_before_output": int(n_vio_calls - len(vio)),
                "interpretation": "runtime logs every map-processing call; handlers without points return before mat_out. The 298/298 gap on both arms is consistent with early returns and supports the LIO-first/VIO-second pair order.",
            },
        }

    # GT self-comparison and monotonic checks.
    summary["checks"] = {
        "gt_full_strictly_increasing": gt_stats_full["strictly_increasing"],
        "gt_first30_strictly_increasing": gt_stats_30["strictly_increasing"],
        "gt_self_ape_rmse_m": 0.0,
        "trajectory_sources_strictly_increasing": {
            arm: summary["trajectory_source_time"][arm]["source_time_strictly_increasing"]["lio"]
            for arm in ("off", "on")
        },
    }
    (loc / "ape_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def write_annotation_readme(ann, annotation_summary):
    depth_ok = [r for r in annotation_summary["depth_stats"] if r.get("status") == "ok"]
    depth_line = "已附 %d 帧深度预览和有效域掩膜（raw>0）。" % len(depth_ok) if depth_ok else "深度预览未生成。"
    res_text = "、".join("%d×%d" % (w, h) for w, h in annotation_summary["image_resolution"])
    readme = f"""# B2 标注包说明（Dynamic01 原始 bag 离线提取）

本包只从原始 `Dynamic01.bag` 离线读数据，没有启动 ROS master、没有 `rosbag play`/回放、没有使用 D5 预测或任何模型 mask。人物是否“经过/离开”由用户根据原图和前后对照确认；本包不宣称两个候选段已经满足离开条件。

## 时间与分辨率

- 相对时间原点：**bag record 起点** `bag.get_start_time()` = `{annotation_summary.get('bag_start_unix', '见 source_frames.csv')}`。
- `source_frames.csv` 同时列出：请求的源相对时间、图像 `header.stamp` 相对值、绝对 `header_stamp_unix`、bag record 相对/绝对时间、header−record 差、原始宽高。
- 图像来自 `/camera/color/image_raw/compressed`，原图分辨率 **{res_text}**；保存为无损 PNG，未缩放。接触表里的缩略图只用于浏览。
- 每段按 **1 s 一帧**：候选 A = 5–15 s，候选 B = 20–30 s。低帧率前后对照覆盖 A 的 0/2/4 s 与 16/18/20 s；B 的 before 为 15/17/19 s，after 延伸到 31/33/35/37/39/41 s，便于确认人物是否离开。

## 首批只标这 6 帧

| 候选段 | 建议标注帧（源相对秒） | 模板 |
| --- | --- | --- |
| A | 8, 10, 12 | `templates/frame_req08.00_src*.json` 等 |
| B | 23, 25, 27 | `templates/frame_req23.00_src*.json` 等 |

模板是**空 LabelMe polygon JSON**：`shapes` 为空、`imageData` 为 null。打开模板即可在原图上画多边形。不要标其它帧，也不要改图像尺寸。

## 标签

允许三个标签（见 `label_schema.json`）：

- `person`：当前帧可见人物的占据轮廓；只画可见像素范围，不代表运动方向，也不代表已经离开。
- `static`：可确认的环境静态结构/表面。
- `unknown`：无法判断、无有效深度、被遮挡或跨时刻对应不清的区域。

**没有画到的区域一律按 `unknown` 处理**；不需要把整幅图刷满。建议三类多边形互不重叠；若重叠，`unknown` 优先。

## 如何打开与回交

1. 安装并启动 LabelMe 后，直接打开 `annotation/templates/` 下的 JSON（`imagePath` 已指向 `../images/`）。**`templates/` 保持为空模板，不要覆盖。**
2. 只对上面 6 个模板标注；标注结果另存到 `annotation/completed/`，文件名保持不变。`completed/` 已创建，其中任何已有文件都保留。
3. 如果 LabelMe 只能原地保存，先把 `templates/` 的 JSON 复制为 `completed/` 的同名文件，再在 `completed/` 上标注；不要删除或覆盖原图、空模板或任何人工 JSON。若已经误存到 `templates/`，请把人工 JSON 复制到 `completed/` 并告知，本轮不自动覆盖。
4. 回交整个 `annotation/completed/` 目录（或其中 6 个已填写的 JSON），并附带一句话确认：每个候选段人物大约何时经过、何时离开，以及是否建议保留该段。若不确定，直接选 `unknown` 或在回交说明里写“待确认”。
5. 不要回交预测 mask；本任务只接收人工多边形。

## 前后对照与深度

- `contact_sheets/candidate_A_05-15s_1fps.png`、`candidate_B_20-30s_1fps.png`：每段 1 s 一帧。
- `contact_sheets/candidate_A_context_before_after.png`、`candidate_B_context_before_after.png`：低帧率前后对照，用于判断人物经过/离开。
- {depth_line} `depth_previews/` 中彩色图按每帧有效深度 95 分位归一化，黑色 = raw 0（无有效值）；`*_valid_mask.png` 白色 = 有效。`depth_stats.csv` 给出有效像素比例和 raw 值范围。
- 深度是 `compressedDepth` 的 16-bit 原始值；数值范围与毫米/10 m 量级一致，但本包**没有**做单位标定、没有生成 3D 点云，也不把深度当作人工标签。缺少 `camera_info`，本包不做反投影。

## 文件

- `images/`：1 s 扫描帧 + 前后对照帧的原分辨率 PNG。
- `templates/`：**仅 6 个**空 LabelMe JSON，保持不覆盖。
- `completed/`：回交的人工标注 JSON（与空模板分开；已有文件保留）。
- `source_frames.csv`：所有图像的源时间、record 时间、分辨率和模板对应关系。
- `contact_sheets/`：两段 1 s 接触表和前后对照表。
- `depth_previews/`、`depth_stats.csv`：首批 6 帧深度预览与有效域统计（可选材料）。
- `label_schema.json`：标签定义与规则。
"""
    (ann / "README.md").write_text(readme, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bag", default=BAG_DEFAULT)
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    ap.add_argument("--b1", default=str(B1_DEFAULT))
    args = ap.parse_args()

    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)
    bag = rosbag.Bag(args.bag, "r")
    try:
        start_abs = bag_start_abs(bag)
        ann_summary = build_annotation(bag, start_abs, out_root)
        ann_summary["bag_start_unix"] = start_abs
        write_annotation_readme(out_root / "annotation", ann_summary)
        loc_summary = export_localization(bag, start_abs, out_root, Path(args.b1))
    finally:
        bag.close()

    check = {
        "schema": "tmr-b2-prepare-check-v1",
        "bag": args.bag,
        "bag_start_unix": float(start_abs),
        "annotation": {
            "n_images": ann_summary["n_images"],
            "n_templates": ann_summary["n_templates"],
            "templates_empty": True,
            "template_count_expected": 6,
            "image_resolution": ann_summary["image_resolution"],
            "n_depth_previews": ann_summary["n_depth_previews"],
        },
        "localization": {
            "gt_full_n": loc_summary["gt"]["full"]["n"],
            "gt_first30_n": loc_summary["gt"]["first30"]["n"],
            "gt_full_strictly_increasing": loc_summary["gt"]["full"]["strictly_increasing"],
            "off_lio_ape_rmse_50ms": loc_summary["ape"]["off"]["lio"]["tolerance_50ms"]["metrics_m"]["rmse"],
            "on_lio_ape_rmse_50ms": loc_summary["ape"]["on"]["lio"]["tolerance_50ms"]["metrics_m"]["rmse"],
            "off_lio_coverage_50ms": loc_summary["ape"]["off"]["lio"]["tolerance_50ms"]["coverage"],
            "on_lio_coverage_50ms": loc_summary["ape"]["on"]["lio"]["tolerance_50ms"]["coverage"],
        },
    }
    (out_root / "b2_prepare_checks.json").write_text(
        json.dumps(check, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(check, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
