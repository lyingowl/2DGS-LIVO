#!/usr/bin/env python3
"""SVC-D5 post-run analysis: latency, ROI detection, static false positives,
source/time integrity, pause/revocation evidence and post-hoc RGB overlays.

All detection decisions were made by the detector node.  This script only joins
its JSONL with the pre-run fixed ROIs and the original bag.  RGB is used only
for the post-hoc overlays, never as detector input.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def quant(values, p):
    vals = sorted(float(v) for v in values if v is not None and math.isfinite(float(v)))
    if not vals:
        return None
    if len(vals) == 1:
        return vals[0]
    k = (len(vals) - 1) * p
    lo = int(math.floor(k)); hi = min(lo + 1, len(vals) - 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (k - lo)


def stage(values):
    vals = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    return dict(n=len(vals), p50_ms=quant(vals, .5), p95_ms=quant(vals, .95),
                max_ms=(max(vals) if vals else None), mean_ms=(sum(vals) / len(vals) if vals else None))


def quat_R(q):
    x, y, z, w = [float(v) for v in q]
    n = math.sqrt(x * x + y * y + z * z + w * w)
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([
        [1 - 2 * y * y - 2 * z * z, 2 * x * y - 2 * z * w, 2 * x * z + 2 * y * w],
        [2 * x * y + 2 * z * w, 1 - 2 * x * x - 2 * z * z, 2 * y * z - 2 * x * w],
        [2 * x * z - 2 * y * w, 2 * y * z + 2 * x * w, 1 - 2 * x * x - 2 * y * y],
    ])


def parse_cloud(msg):
    n = int(msg.width) * int(msg.height)
    raw = np.frombuffer(msg.data, dtype=np.uint8)
    rows = raw[:n * msg.point_step].reshape(n, msg.point_step)
    off = {f.name: f.offset for f in msg.fields}
    xyz = np.stack([np.ascontiguousarray(rows[:, off[k]:off[k] + 4]).view('<f4').reshape(-1)
                    for k in ('x', 'y', 'z')], 1)
    return xyz[np.isfinite(xyz).all(1)]


def box_mask(xyz, box):
    return ((xyz[:, 0] >= box[0][0]) & (xyz[:, 0] <= box[0][1]) &
            (xyz[:, 1] >= box[1][0]) & (xyz[:, 1] <= box[1][1]) &
            (xyz[:, 2] >= box[2][0]) & (xyz[:, 2] <= box[2][1]))


def sphere_mask(xyz, center, radius):
    return np.linalg.norm(xyz - center, axis=1) <= radius


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-dir', required=True)
    ap.add_argument('--rois', required=True)
    ap.add_argument('--bag', required=True)
    ap.add_argument('--out-dir', required=True)
    args = ap.parse_args()
    run = Path(args.run_dir)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'overlays').mkdir(parents=True, exist_ok=True)
    rois = json.loads(Path(args.rois).read_text())
    moving = rois['moving_rois']
    static_box = rois['static_roi']['box']
    window = rois['replay_window_bag_sec']

    rows = [json.loads(line) for line in (run / 'node_frames.jsonl').read_text().splitlines()
            if line.strip()]
    frames = [r for r in rows if r.get('kind') == 'frame']
    rejects = [r for r in rows if r.get('kind') == 'reject']
    stale = [r for r in rows if r.get('kind') == 'stale_clear']
    replay_rows = [json.loads(line) for line in (run / 'replay_publish_log.jsonl').read_text().splitlines()
                   if line.strip()]
    replay_cloud = {int(r['bag_record_index']): r for r in replay_rows
                    if r.get('topic') == '/cloud_registered'}

    # ---- read the original bag once for denominators / overlays ----
    import rosbag
    import yaml
    calib = yaml.safe_load(open(ROOT / 'config/pinhole_m3dgr.yaml'))
    K = calib['intrinsics']
    T_lc = np.asarray(calib['T_lidar_camera'], dtype=np.float64)
    ext = yaml.safe_load(open('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/m3dgr_mid360.yaml'))['extrin_calib']
    T_il = np.eye(4)
    T_il[:3, :3] = np.asarray(ext['extrinsic_R'], dtype=np.float64).reshape(3, 3)
    T_il[:3, 3] = np.asarray(ext['extrinsic_T'], dtype=np.float64).reshape(3)

    frame_indices = {int(r['source']['bag_record_index']) for r in frames}
    per_index = {}
    label_points = {}
    label_images = {}
    odom = []
    label_ts = {r['uid']: r['label_header_ts'] for r in moving}
    label_cloud_ts = {r['uid']: r['cloud_header_ts'] for r in moving}
    for index, (topic, msg, t) in enumerate(rosbag.Bag(args.bag, 'r').read_messages()):
        tb = t.to_sec()
        if tb > window[1] + 2.0:
            break
        if topic == '/aft_mapped_to_init':
            p = msg.pose.pose.position
            q = msg.pose.pose.orientation
            odom.append((msg.header.stamp.to_sec(), np.array([p.x, p.y, p.z]),
                         np.array([q.x, q.y, q.z, q.w])))
        elif topic == '/rgb_img':
            hts = msg.header.stamp.to_sec()
            for uid, ts in label_ts.items():
                if abs(hts - ts) < 0.05 and uid not in label_images:
                    label_images[uid] = msg
        elif topic == '/cloud_registered':
            names = {f.name for f in msg.fields}
            if not ('intensity' in names and 'curvature' in names and 'rgb' not in names):
                continue
            xyz = parse_cloud(msg)
            for uid, cts in label_cloud_ts.items():
                if abs(msg.header.stamp.to_sec() - cts) < 1e-6 and uid not in label_points:
                    label_points[uid] = xyz.copy()
            if index not in frame_indices:
                continue
            entry = dict(n_points=int(len(xyz)),
                         static_total=int(box_mask(xyz, static_box).sum()),
                         moving_total={}, moving_centroid={})
            for roi in moving:
                m = sphere_mask(xyz, np.asarray(roi['center']), roi['radius'])
                entry['moving_total'][str(roi['uid'])] = int(m.sum())
                if int(m.sum()) >= 5:
                    entry['moving_centroid'][str(roi['uid'])] = np.median(xyz[m], axis=0).tolist()
                else:
                    entry['moving_centroid'][str(roi['uid'])] = None
            per_index[index] = entry
    odom.sort(key=lambda row: row[0])
    odom_t = np.array([row[0] for row in odom])

    def pose_at(t):
        i = int(np.searchsorted(odom_t, t))
        a = max(0, min(i - 1, len(odom) - 1))
        b = min(len(odom) - 1, max(1, i))
        alpha = 0.0 if odom_t[b] - odom_t[a] < 1e-12 else float(np.clip(
            (t - odom_t[a]) / (odom_t[b] - odom_t[a]), 0, 1))
        p = (1 - alpha) * odom[a][1] + alpha * odom[b][1]
        q = (1 - alpha) * odom[a][2] + alpha * odom[b][2]
        q = q / max(1e-12, np.linalg.norm(q))
        return quat_R(q), p

    # ---- source/time integrity ----
    source_checks = dict(n_frames=len(frames), unique_indices=len(frame_indices),
                         all_layout_lio=True, all_source_valid=True,
                         seq_mismatch=0, stamp_mismatch=0, bag_time_mismatch=0,
                         replay_missing=0, rejected_vio=sum(1 for r in rejects if r.get('layout') == 'vio'),
                         rejected_other=sum(1 for r in rejects if r.get('layout') != 'vio'),
                         stale_clears=len(stale))
    for r in frames:
        if r.get('source', {}).get('valid') is not True:
            source_checks['all_source_valid'] = False
        idx = int(r['source']['bag_record_index'])
        rep = replay_cloud.get(idx)
        if rep is None:
            source_checks['replay_missing'] += 1
            continue
        if int(r['source']['header_seq']) != int(rep['header_seq']):
            source_checks['seq_mismatch'] += 1
        if abs(float(r['source']['header_ts']) - float(rep['header_ts'])) > 1e-6:
            source_checks['stamp_mismatch'] += 1
        if abs(float(r['source']['bag_time_sec']) - float(rep['bag_time_sec'])) > 1e-6:
            source_checks['bag_time_mismatch'] += 1
    source_checks['ok'] = (source_checks['all_source_valid'] and source_checks['all_layout_lio']
                           and source_checks['seq_mismatch'] == 0
                           and source_checks['stamp_mismatch'] == 0
                           and source_checks['bag_time_mismatch'] == 0
                           and source_checks['replay_missing'] == 0)
    (out / 'source_check.json').write_text(json.dumps(source_checks, indent=2, sort_keys=True) + '\n')

    # ---- latency / stages ----
    lat = [r['latency_ms'] for r in frames]
    total = [r['timings']['total_ms'] for r in frames]
    queue = []
    for r in frames:
        t = r['timings']
        queue.append(t['total_ms'] - (t['parse_ms'] + t['pose_ms'] + t['core_ms'] + t['publish_ms']))
    confirmed_frames = [r for r in frames if r['counts']['n_confirmed_cells'] > 0]
    latency = dict(
        schema='tmr-d5-latency-v1',
        n_processed=len(frames),
        recv_to_publish=stage(lat),
        timely=sum(1 for r in frames if r['timely']),
        timely_rate=(sum(1 for r in frames if r['timely']) / len(frames) if frames else None),
        target_100ms_rate=0.95,
        confirmed_nonempty=len(confirmed_frames),
        confirmed_nonempty_timely=sum(1 for r in confirmed_frames if r['timely']),
        confirmed_nonempty_timely_rate=(sum(1 for r in confirmed_frames if r['timely'])
                                        / len(confirmed_frames) if confirmed_frames else None),
        late=sum(1 for r in frames if not r['timely']),
        stale_clears=len(stale),
        stages={k: stage([r['timings'][k] for r in frames])
                for k in ('parse_ms', 'pose_ms', 'core_ms', 'ray_ms', 'candidate_ms',
                          'confirm_ms', 'publish_ms', 'total_ms')},
        queue_wait=stage(queue),
        design_target_ms=40.0,
        design_target_note='p50/total from real run, not a claimed measured guarantee',
    )
    # stage shares of total
    for k in ('parse_ms', 'pose_ms', 'core_ms', 'ray_ms', 'candidate_ms',
              'confirm_ms', 'publish_ms'):
        vals = latency['stages'][k]
        latency['stages'][k]['share_of_total_mean'] = (
            vals['mean_ms'] / latency['stages']['total_ms']['mean_ms']
            if latency['stages']['total_ms']['mean_ms'] else None)
    (out / 'latency.json').write_text(json.dumps(latency, indent=2, sort_keys=True) + '\n')

    # ---- moving ROI ----
    moving_out = []
    for roi in moving:
        c = np.asarray(roi['center']); rad = float(roi['radius']); tw = roi['time_window']
        inw = [r for r in frames if tw[0] <= r['source']['header_ts'] <= tw[1]]
        conf_counts = []
        cand_counts = []
        raw_counts = []
        for r in inw:
            idx = int(r['source']['bag_record_index'])
            raw_counts.append(per_index.get(idx, {}).get('moving_total', {}).get(str(roi['uid']), 0))
            cp = np.asarray(r['confirmed_points']) if r['confirmed_points'] else np.zeros((0, 3))
            pp = np.asarray(r['candidate_points']) if r['candidate_points'] else np.zeros((0, 3))
            conf_counts.append(int((np.linalg.norm(cp - c, axis=1) <= rad).sum()) if len(cp) else 0)
            cand_counts.append(int((np.linalg.norm(pp - c, axis=1) <= rad).sum()) if len(pp) else 0)
        first_c = next((i for i, v in enumerate(cand_counts) if v > 0), None)
        first_f = next((i for i, v in enumerate(conf_counts) if v > 0), None)
        latency_cf = None
        if first_c is not None and first_f is not None and first_f >= first_c:
            latency_cf = (inw[first_f]['recv_unix'] - inw[first_c]['recv_unix']) * 1e3
        moving_out.append(dict(
            uid=roi['uid'], label_header_ts=roi['label_header_ts'],
            time_window=tw, center=roi['center'], radius=roi['radius'],
            n_frames=len(inw),
            frames_with_raw_person=sum(1 for v in raw_counts if v > 0),
            raw_points_total=int(sum(raw_counts)),
            confirmed_nonempty_frames=sum(1 for v in conf_counts if v > 0),
            candidate_nonempty_frames=sum(1 for v in cand_counts if v > 0),
            confirmed_points_total=int(sum(conf_counts)),
            candidate_points_total=int(sum(cand_counts)),
            max_confirmed_points=int(max(conf_counts)) if conf_counts else 0,
            first_candidate_index=first_c, first_confirm_index=first_f,
            candidate_to_first_confirm_ms=latency_cf,
            confirmed_nonempty=any(v > 0 for v in conf_counts),
        ))
    moving_payload = dict(schema='tmr-d5-moving-roi-v1', rois=moving_out,
                          all_rois_confirmed=all(r['confirmed_nonempty'] for r in moving_out))
    (out / 'moving_roi.json').write_text(json.dumps(moving_payload, indent=2, sort_keys=True) + '\n')

    # ---- static ROI false positives ----
    total_static = 0
    confirmed_static = 0
    candidate_static = 0
    per_frame_ratio = []
    frames_with_static = 0
    for r in frames:
        idx = int(r['source']['bag_record_index'])
        entry = per_index.get(idx)
        if not entry:
            continue
        denom = entry['static_total']
        if denom <= 0:
            continue
        frames_with_static += 1
        total_static += denom
        cp = np.asarray(r['confirmed_points']) if r['confirmed_points'] else np.zeros((0, 3))
        pp = np.asarray(r['candidate_points']) if r['candidate_points'] else np.zeros((0, 3))
        cf = int(box_mask(cp, static_box).sum()) if len(cp) else 0
        cd = int(box_mask(pp, static_box).sum()) if len(pp) else 0
        confirmed_static += cf
        candidate_static += cd
        per_frame_ratio.append(cf / denom)
    static_payload = dict(
        schema='tmr-d5-static-roi-v1', box=static_box,
        frames_with_static_points=frames_with_static,
        total_current_points_in_roi=total_static,
        confirmed_points_in_roi=confirmed_static,
        candidate_points_in_roi=candidate_static,
        confirmed_false_positive_ratio=(confirmed_static / total_static if total_static else None),
        candidate_false_positive_ratio=(candidate_static / total_static if total_static else None),
        per_frame_confirmed_ratio_median=quant(per_frame_ratio, .5),
        per_frame_confirmed_ratio_p95=quant(per_frame_ratio, .95),
        reference_ratio=0.01,
        reference_note='1% is a reference only, not a pass/fail threshold for this first version',
    )
    (out / 'static_roi.json').write_text(json.dumps(static_payload, indent=2, sort_keys=True) + '\n')

    # ---- pause / revocation evidence ----
    # Extend each fixed ROI by +/-2 s and use the raw cloud centroid only for
    # post-hoc evaluation of whether the person was stable while confirmed output
    # cleared.  The detector never sees this.
    pause_rows = []
    for roi in moving:
        c = np.asarray(roi['center']); rad = float(roi['radius'])
        ext = [roi['label_header_ts'] - 2.0, roi['label_header_ts'] + 3.0]
        seq = []
        for r in frames:
            ts = r['source']['header_ts']
            if ts < ext[0] or ts > ext[1]:
                continue
            idx = int(r['source']['bag_record_index'])
            entry = per_index.get(idx, {})
            raw_n = entry.get('moving_total', {}).get(str(roi['uid']), 0)
            cen = entry.get('moving_centroid', {}).get(str(roi['uid']))
            cp = np.asarray(r['confirmed_points']) if r['confirmed_points'] else np.zeros((0, 3))
            cf = int((np.linalg.norm(cp - c, axis=1) <= rad).sum()) if len(cp) else 0
            seq.append(dict(ts=ts, raw_n=raw_n, centroid=cen, confirmed=cf,
                            revoked=int(r['core'].get('n_revoked_frame', 0))))
        # Stable = raw person visible and centroid moved < 0.15 m over 1 s.
        pause_frames = []
        for i in range(len(seq)):
            if seq[i]['raw_n'] < 10 or seq[i]['centroid'] is None:
                continue
            j = max(0, i - int(round(1.0 / 0.05)))
            if seq[j]['centroid'] is None or seq[j]['raw_n'] < 10:
                continue
            if np.linalg.norm(np.asarray(seq[i]['centroid']) - np.asarray(seq[j]['centroid'])) < 0.15:
                pause_frames.append(i)
        groups = []
        for i in pause_frames:
            if groups and i == groups[-1][-1] + 1:
                groups[-1].append(i)
            else:
                groups.append([i])
        pauses = []
        for g in groups:
            if len(g) < 3:
                continue
            before = [seq[i]['confirmed'] for i in range(max(0, g[0] - 5), g[0])]
            during = [seq[i]['confirmed'] for i in g]
            after = [seq[i]['confirmed'] for i in range(g[-1] + 1, min(len(seq), g[-1] + 6))]
            pauses.append(dict(
                start_ts=seq[g[0]]['ts'], end_ts=seq[g[-1]]['ts'],
                duration_sec=seq[g[-1]]['ts'] - seq[g[0]]['ts'],
                raw_points_min=min(seq[i]['raw_n'] for i in g),
                centroid_span_m=float(np.linalg.norm(
                    np.asarray(seq[g[-1]]['centroid']) - np.asarray(seq[g[0]]['centroid']))),
                confirmed_before_max=(max(before) if before else 0),
                confirmed_during_max=max(during) if during else 0,
                confirmed_after_max=(max(after) if after else 0),
                revoked_during=int(sum(seq[i]['revoked'] for i in g)),
                confirmed_cleared=((max(before) if before else 0) > 0 and
                                   (max(after) if after else 0) == 0),
            ))
        pause_rows.append(dict(uid=roi['uid'], pauses=pauses))
    pause_payload = dict(
        schema='tmr-d5-pause-v1',
        note=('post-hoc stability check on the pre-fixed ROI; the bag has no '
              'pre-fixed labelled pause interval, so no pause is inferred if the '
              'raw person centroid keeps moving'),
        rois=pause_rows,
        synthetic_pause=json.loads((ROOT / 'output/s6/tmr_preflight/dynamic_cloud_d5/tests/core_synthetic.json').read_text())['checks']['pause_revokes'],
    )
    (out / 'pause.json').write_text(json.dumps(pause_payload, indent=2, sort_keys=True) + '\n')

    # ---- post-hoc overlays at each fixed label time ----
    import cv2
    overlay_rows = []
    for roi in moving:
        uid = roi['uid']
        pts = label_points.get(uid)
        img_msg = label_images.get(uid)
        if pts is None or img_msg is None:
            continue
        # representative detector frame in the fixed window: prefer the frame
        # with the most confirmed points inside the fixed ROI sphere, then the
        # closest in time.  This is presentation only, not metric selection.
        tw = roi['time_window']
        cand = [r for r in frames if tw[0] <= r['source']['header_ts'] <= tw[1]]
        if not cand:
            cand = sorted(frames, key=lambda r: abs(r['source']['header_ts'] - roi['label_header_ts']))[:1]
        def _in_roi(r):
            cp = np.asarray(r['confirmed_points']) if r['confirmed_points'] else np.zeros((0, 3))
            return int((np.linalg.norm(cp - np.asarray(roi['center']), axis=1) <= roi['radius']).sum()) if len(cp) else 0
        r = max(cand, key=lambda r: (_in_roi(r), -abs(r['source']['header_ts'] - roi['label_header_ts'])))
        conf = np.asarray(r['confirmed_points']) if r['confirmed_points'] else np.zeros((0, 3))
        raw = np.frombuffer(img_msg.data, dtype=np.uint8)
        if img_msg.encoding == 'rgb8':
            img = raw.reshape(img_msg.height, img_msg.step)[:, :img_msg.width * 3].reshape(
                img_msg.height, img_msg.width, 3)
        else:
            img = raw.reshape(img_msg.height, img_msg.step)[:, :img_msg.width * 3].reshape(
                img_msg.height, img_msg.width, 3)[:, :, ::-1]
        img = cv2.resize(img, (320, 240))
        R, t = pose_at(roi['label_header_ts'])
        Tw = np.eye(4); Tw[:3, :3] = R; Tw[:3, 3] = t
        w2c = T_lc @ np.linalg.inv(T_il) @ np.linalg.inv(Tw)
        pc = (w2c[:3, :3] @ pts.T + w2c[:3, 3:4]).T
        uv = np.stack([K['fx'] * pc[:, 0] / pc[:, 2] + K['cx'],
                       K['fy'] * pc[:, 1] / pc[:, 2] + K['cy']], 1) * 0.5
        for (u, v), z in zip(uv, pc[:, 2]):
            if 0 <= u < 320 and 0 <= v < 240 and z > 0:
                cv2.circle(img, (int(round(u)), int(round(v))), 1, (255, 120, 0), -1)
        if len(conf):
            pc2 = (w2c[:3, :3] @ conf.T + w2c[:3, 3:4]).T
            uv2 = np.stack([K['fx'] * pc2[:, 0] / pc2[:, 2] + K['cx'],
                            K['fy'] * pc2[:, 1] / pc2[:, 2] + K['cy']], 1) * 0.5
            for (u, v), z in zip(uv2, pc2[:, 2]):
                if 0 <= u < 320 and 0 <= v < 240 and z > 0:
                    cv2.circle(img, (int(round(u)), int(round(v))), 2, (0, 0, 255), -1)
        path = out / 'overlays' / ('kf%06d.jpg' % uid)
        cv2.imwrite(str(path), img)
        overlay_rows.append(dict(uid=uid, path=str(path), frame_index=int(r['source']['bag_record_index']),
                                 frame_header_ts=r['source']['header_ts'],
                                 confirmed_points=int(len(conf)),
                                 confirmed_in_roi=int((np.linalg.norm(conf - np.asarray(roi['center']), axis=1) <= roi['radius']).sum()) if len(conf) else 0,
                                 image_sha256=sha(path)))
    (out / 'overlays.json').write_text(json.dumps(dict(
        schema='tmr-d5-overlays-v1', overlays=overlay_rows,
        note='RGB used only post-hoc; blue=raw LIO cloud, red=detector confirmed points'), indent=2, sort_keys=True) + '\n')

    run_result = json.loads((run / 'run_result.json').read_text())
    metrics = dict(
        schema='tmr-d5-metrics-v1', run_id=run_result.get('run_id'),
        latency=latency, source=source_checks, moving=moving_payload,
        static=static_payload, pause=pause_payload,
        overlays=dict(n=len(overlay_rows)),
        run_result=run_result,
        rois_sha256=sha(args.rois), frames_sha256=sha(run / 'node_frames.jsonl'),
        replay_log_sha256=sha(run / 'replay_publish_log.jsonl'),
    )
    (out / 'metrics.json').write_text(json.dumps(metrics, indent=2, sort_keys=True) + '\n')
    print(json.dumps(dict(
        latency={k: latency[k] for k in ('recv_to_publish', 'timely', 'n_processed',
                                         'confirmed_nonempty', 'confirmed_nonempty_timely',
                                         'confirmed_nonempty_timely_rate', 'late', 'stale_clears')},
        moving=[(r['uid'], r['confirmed_nonempty_frames'], r['n_frames'],
                 r['candidate_to_first_confirm_ms']) for r in moving_out],
        static={k: static_payload[k] for k in ('confirmed_false_positive_ratio',
                                               'candidate_false_positive_ratio',
                                               'total_current_points_in_roi',
                                               'confirmed_points_in_roi')},
        source=source_checks,
        pause=[(p['uid'], len(p['pauses']), sum(1 for q in p['pauses'] if q['confirmed_cleared'])) for p in pause_rows],
        overlays=len(overlay_rows),
    ), indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
