#!/usr/bin/env python3
"""GS-B2/D2-A' step 1: recover the S4 per-train-camera LiDAR cloud binding.

S4 did not save per-pixel depth maps, but the run did record, for every frame,
the exact cloud it bound (``model/frame_identity_probe.jsonl``:
``lidar_cloud_ts`` / ``lidar_depth_dt``) and the exact w2c used at binding
(``pair_live.jsonl`` ``odom_asset.w2c``).  This script freezes that binding
identity for the 394 Q4 train cameras and checks it against the Q4 manifest
pose/intrinsics.  It is CPU-only and does not touch the bag.

It never substitutes a nearest cloud by guess: only the recorded cloud
timestamp is used.  The depth values themselves are recomputed in
``gs_b2_build_depth.py`` with the production projection function.
"""
import argparse
import hashlib
import json
import math
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

S4_ATTEMPT = ROOT / ('output/s6/gs_service_s4/main/package/attempts/'
                     'attempt_20261031T141012Z')
S4_RUN = S4_ATTEMPT / 'ctl_s0'
Q4_MANIFEST = ROOT / 'output/s6/gs_quality_q4/inputs/camera_manifest.json'


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _frames(path):
    frames = {}
    for line in open(path):
        row = json.loads(line)
        if row.get('event') == 'frame':
            frames.setdefault(row['image_md5'], []).append(row)
    return frames


def _pairs(path):
    out = {}
    for line in open(path):
        row = json.loads(line)
        if row.get('schema') != 'tmr-pair-live-pair-v1':
            continue
        md5 = row['image_asset'].get('image_md5')
        asset = row.get('odom_asset') or {}
        if md5 and asset.get('w2c') is not None:
            out.setdefault(md5, dict(w2c=asset['w2c'],
                                     odom_header_ts=row['odom']['header_time_sec']))
    return out


def _decisions(path):
    out = {}
    for line in open(path):
        row = json.loads(line)
        if row.get('schema') != 'tmr-pair-live-decision-v1':
            continue
        md5 = row.get('camera_image_md5')
        if md5:
            out.setdefault(md5, row)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--probe', default=str(S4_RUN / 'model/frame_identity_probe.jsonl'))
    parser.add_argument('--pair-live', default=str(S4_RUN / 'pair_live.jsonl'))
    parser.add_argument('--manifest', default=str(Q4_MANIFEST))
    parser.add_argument('--out-dir', required=True)
    args = parser.parse_args(argv)

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    frames = _frames(args.probe)
    pairs = _pairs(args.pair_live)
    decisions = _decisions(args.pair_live)
    manifest = json.loads(Path(args.manifest).read_text())
    train = manifest['train']

    rows = []
    problems = []
    pose_diff = 0.0
    dt_values = []
    cloud_keys = set()
    for entry in train:
        md5 = entry['image_md5']
        cands = frames.get(md5, [])
        if not cands:
            problems.append(dict(uid=entry['uid'], reason='no frame probe record'))
            continue
        rec = cands[0]
        if rec.get('split') != 'train':
            problems.append(dict(uid=entry['uid'], reason='probe split %s' % rec.get('split')))
        if not rec.get('lidar_depth_bound'):
            problems.append(dict(uid=entry['uid'], reason='probe lidar_depth_bound false'))
            continue
        cloud_ts = rec.get('lidar_cloud_ts')
        dt = rec.get('lidar_depth_dt')
        if cloud_ts is None or not math.isfinite(float(cloud_ts)):
            problems.append(dict(uid=entry['uid'], reason='invalid lidar_cloud_ts'))
            continue
        pair = pairs.get(md5)
        if pair is None:
            problems.append(dict(uid=entry['uid'], reason='no pair_live odom_asset w2c'))
            continue
        for i in range(4):
            for j in range(4):
                pose_diff = max(pose_diff, abs(float(pair['w2c'][i][j])
                                               - float(entry['w2c'][i][j])))
        decision = decisions.get(md5)
        if decision is None:
            problems.append(dict(uid=entry['uid'], reason='no pair_live decision record'))
        elif not (abs(float(decision['camera_fx']) - float(entry['fx'])) <= 1e-9
                  and abs(float(decision['camera_fy']) - float(entry['fy'])) <= 1e-9
                  and abs(float(decision['camera_cx']) - float(entry['cx'])) <= 1e-9
                  and abs(float(decision['camera_cy']) - float(entry['cy'])) <= 1e-9
                  and int(decision['camera_image_height']) == int(entry['height'])
                  and int(decision['camera_image_width']) == int(entry['width'])):
            problems.append(dict(uid=entry['uid'],
                                 reason='pair_live decision intrinsics/size mismatch'))
        dt_values.append(float(dt))
        cloud_keys.add(int(round(float(cloud_ts) * 1e9)))
        rows.append(dict(
            uid=int(entry['uid']), train_index=int(train.index(entry)),
            image_md5=md5, source_time=float(entry['source_time']),
            source_progress_sec=float(entry['source_progress_sec']),
            image_path=str(entry['image_path']),
            lidar_cloud_ts=float(cloud_ts),
            lidar_cloud_ts_ns=int(round(float(cloud_ts) * 1e9)),
            lidar_depth_dt=float(dt),
            probe_odom_header_ts=float(pair['odom_header_ts']),
            camera=dict(fx=float(entry['fx']), fy=float(entry['fy']),
                        cx=float(entry['cx']), cy=float(entry['cy']),
                        width=int(entry['width']), height=int(entry['height'])),
            w2c=entry['w2c'],
            binding_source='S4 frame_identity_probe.jsonl lidar_cloud_ts (recorded binding)',
        ))

    summary = dict(
        schema='gs-b2-depth-binding-v1',
        generated_from=dict(
            probe=str(args.probe), probe_sha256=_sha256(args.probe),
            pair_live=str(args.pair_live), pair_live_sha256=_sha256(args.pair_live),
            manifest=str(args.manifest), manifest_sha256=_sha256(args.manifest),
        ),
        train_frames=len(train),
        bound=len(rows),
        unique_clouds=len(cloud_keys),
        max_abs_w2c_diff_probe_vs_manifest=pose_diff,
        dt_sec=dict(n=len(dt_values),
                    min=min(dt_values) if dt_values else None,
                    max=max(dt_values) if dt_values else None,
                    median=statistics.median(dt_values) if dt_values else None,
                    mean=statistics.mean(dt_values) if dt_values else None),
        max_dt_gate_sec=0.1,
        max_dt_source="S4 slam_cfg.json lidar_depth_max_dt",
        depth_dt_violations=int(sum(1 for v in dt_values if v > 0.1 + 1e-12)),
        problems=problems,
        note=('Binding identity and pose are the recorded S4 values.  Per-pixel depth '
              'was not saved; gs_b2_build_depth.py recomputes it from the same bag cloud, '
              'the recorded w2c and the production projection function.  This is an '
              'exact-binding replay, not a nearest-cloud reconstruction, but it is not '
              'the original saved depth tensor either.'),
    )
    (out / 'bindings.jsonl').write_text(
        ''.join(json.dumps(r, sort_keys=True) + '\n' for r in rows))
    (out / 'clouds_needed.json').write_text(json.dumps(
        dict(schema='gs-b2-clouds-needed-v1',
             clouds=sorted(cloud_keys),
             count=len(cloud_keys)), indent=2) + '\n')
    (out / 'binding_summary.json').write_text(
        json.dumps(summary, indent=2, sort_keys=True) + '\n')
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == '__main__':
    raise SystemExit(main())
