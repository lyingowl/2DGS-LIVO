#!/usr/bin/env python3
"""GS-Q4 CPU-only input recovery for the frozen terminal checkpoint.

This script does **not** start ROS, playback, training, CUDA or a renderer.  It
reads the already-frozen derived bag with the CPU ``rosbag`` library (the same
read-only pattern as ``scripts/pf1_bag_manifest.py``: no ROS node, no
``rosbag play``) and writes the exact RGB payloads for the accepted training
identities into a local PNG cache.  Poses/intrinsics come from the run's own
``pair_live.jsonl``; the fixed-40 eval identities and images come from the
existing reference manifest.

The output ``camera_manifest.json`` is the single input to the one authorized
GPU forward job.  Every identity is content-addressed by ``image_md5``; a
missing payload is listed, never silently dropped or replaced by another frame.
"""
import argparse
import csv
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]


def _md5_uint8(image_np):
    arr = np.ascontiguousarray(np.asarray(image_np, dtype=np.uint8))
    return hashlib.md5(arr.tobytes()).hexdigest()


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _ros_image_to_rgb(msg):
    encoding = str(msg.encoding)
    height, width = int(msg.height), int(msg.width)
    channels = {'bgr8': 3, 'rgb8': 3, 'bgra8': 4, 'rgba8': 4}[encoding]
    row_bytes = width * channels
    step = int(getattr(msg, 'step', row_bytes))
    if step != row_bytes:
        raise ValueError('unsupported ROS row stride %d != %d' % (step, row_bytes))
    raw = np.frombuffer(msg.data, dtype=np.uint8)
    if raw.size != height * row_bytes:
        raise ValueError('ROS payload size %d != %d' % (raw.size, height * row_bytes))
    image = raw.reshape(height, width, channels)
    if encoding == 'bgr8':
        image = image[:, :, ::-1]
    elif encoding == 'bgra8':
        image = image[:, :, [2, 1, 0]]
    return np.ascontiguousarray(image.copy())


def _load_pair_live(path):
    """image_md5 -> (w2c, intrinsics, chosen_ts) from the run's own pairing."""
    pairs = {}
    for line in open(path):
        line = line.strip()
        if not line:
            continue
        event = json.loads(line)
        if event.get('schema') != 'tmr-pair-live-pair-v1':
            continue
        asset = event.get('image_asset') or {}
        md5 = asset.get('image_md5')
        if not md5:
            continue
        odom = event.get('odom_asset') or {}
        w2c = odom.get('w2c')
        intrinsics = asset.get('intrinsics')
        if w2c is None or intrinsics is None:
            continue
        rgb = event.get('rgb') or {}
        source = rgb.get('source') or {}
        candidates = source.get('candidate_records') or []
        record = candidates[0] if candidates else {}
        pairs[md5] = dict(w2c=w2c, intrinsics=intrinsics,
                          chosen_ts=event.get('chosen_ts'),
                          pair_id=event.get('pair_id'),
                          rgb_record_index=record.get('record_index'),
                          bag_time_sec=record.get('bag_time_sec'),
                          header_time_sec=rgb.get('header_time_sec'))
    return pairs


def _intrinsics_fields(intrinsics):
    return dict(fx=float(intrinsics['fx']), fy=float(intrinsics['fy']),
                cx=float(intrinsics['cx']), cy=float(intrinsics['cy']),
                width=int(intrinsics['image_width']),
                height=int(intrinsics['image_height']))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', required=True,
                        help='S4 main attempt directory (contains ctl_s0)')
    parser.add_argument('--fixed40-manifest', required=True)
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--bag', default=None)
    parser.add_argument('--bag-origin-sec', type=float, default=None)
    args = parser.parse_args(argv)

    attempt = Path(args.attempt).resolve()
    run_dir = attempt / 'ctl_s0'
    out_dir = Path(args.out_dir).resolve()
    image_dir = out_dir / 'train_images'
    image_dir.mkdir(parents=True, exist_ok=True)

    lifecycle_path = run_dir / 'model/frame_lifecycle.csv'
    pair_path = run_dir / 'pair_live.jsonl'
    lifecycle = list(csv.DictReader(open(lifecycle_path)))
    pairs = _load_pair_live(pair_path)

    # Bag origin from the frozen index; no replay and no header guessing.
    bag_origin = args.bag_origin_sec
    bag_path = args.bag
    if bag_path is None:
        first = json.loads(open(pair_path).readline())
        bag_path = first.get('bag_path')
    index_path = Path('/home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/'
                      'kf_submit_pilot/inputs/bag_index_normalized.json')
    if bag_origin is None and index_path.is_file():
        index = json.loads(index_path.read_text())
        bag_origin = float(index['bag']['start_time_sec'])
    if bag_origin is None:
        raise SystemExit('bag origin missing; pass --bag-origin-sec')

    # ---- eval: fixed-40 list identities, never reduced ----
    fixed = json.loads(Path(args.fixed40_manifest).read_text())
    eval_entries = []
    for cam in fixed['cameras']:
        md5 = cam['image_md5']
        if md5 not in pairs:
            raise SystemExit('fixed-40 identity missing pair_live pose: %s' % md5)
        image_path = Path(cam['image_path'])
        if not image_path.is_file():
            raise SystemExit('fixed-40 image missing: %s' % image_path)
        with Image.open(image_path) as image:
            arr = np.asarray(image.convert('RGB'), dtype=np.uint8)
        if _md5_uint8(arr) != md5:
            raise SystemExit('fixed-40 image_md5 mismatch: %s' % md5)
        eval_entries.append(dict(
            ordinal=int(cam['ordinal']), uid=int(cam['ordinal']),
            image_md5=md5, split='test',
            source_time=float(cam['header_time_sec']),
            source_progress_sec=float(cam['rgb_progress_sec']),
            odom_source_time=float(cam['odom_header_time_sec']),
            image_path=str(image_path),
            w2c=cam['w2c'],
            fx=float(cam['fx']), fy=float(cam['fy']),
            cx=float(cam['cx']), cy=float(cam['cy']),
            width=int(cam['width']), height=int(cam['height']),
            rgb_record_index=int(cam['rgb_record_index']),
            odom_record_index=int(cam['odom_record_index']),
            pair_id=cam.get('pair_id'),
            provider_decision=cam.get('provider_decision'),
            provider_reason=cam.get('provider_reason'),
        ))

    # ---- train: every accepted identity in frame_lifecycle ----
    train_rows = [row for row in lifecycle if row.get('split') == 'train']
    train_entries = []
    missing = []
    needed = {}
    for row in train_rows:
        md5 = row['image_md5']
        uid = int(row['frame_uid'])
        if md5 not in pairs:
            missing.append(dict(uid=uid, image_md5=md5, reason='pair_live pose missing'))
            continue
        pair = pairs[md5]
        intr = _intrinsics_fields(pair['intrinsics'])
        image_path = image_dir / ('%012d.png' % uid)
        source_time = float(row['header_ts'])
        bag_time = pair.get('bag_time_sec')
        entry = dict(
            uid=uid, image_md5=md5, split='train',
            source_time=source_time,
            odom_source_time=float(row['odom_header_ts']),
            source_progress_sec=(float(bag_time) - float(bag_origin)
                                 if bag_time is not None else source_time - float(bag_origin)),
            image_path=str(image_path),
            w2c=pair['w2c'],
            fx=intr['fx'], fy=intr['fy'], cx=intr['cx'], cy=intr['cy'],
            width=intr['width'], height=intr['height'],
            rgb_record_index=pair.get('rgb_record_index'),
            bag_time_sec=bag_time,
            entry_iter=int(row.get('entry_iter') or -1),
            exit_reason=row.get('exit_reason') or '',
            n_selections=int(row.get('n_selections') or 0),
            n_updates=int(row.get('n_updates') or 0),
            pair_id=pair.get('pair_id'),
        )
        train_entries.append(entry)
        cached_ok = False
        if image_path.is_file():
            with Image.open(image_path) as image:
                cached = np.asarray(image.convert('RGB'), dtype=np.uint8)
            cached_ok = _md5_uint8(cached) == md5
        if not cached_ok:
            needed[md5] = entry

    # ---- CPU-only read of the frozen bag for the missing RGB payloads ----
    extracted = {}
    if needed:
        import rosbag
        bag = rosbag.Bag(str(bag_path), 'r')
        try:
            for record_index, (topic, msg, t) in enumerate(
                    bag.read_messages(topics=['/rgb_img'])):
                if not needed:
                    break
                rgb = _ros_image_to_rgb(msg)
                md5 = _md5_uint8(rgb)
                if md5 not in needed:
                    continue
                entry = needed.pop(md5)
                image_path = Path(entry['image_path'])
                Image.fromarray(rgb).save(image_path)
                with Image.open(image_path) as check:
                    saved = np.asarray(check.convert('RGB'), dtype=np.uint8)
                if _md5_uint8(saved) != md5:
                    raise SystemExit('saved PNG md5 mismatch for uid %d' % entry['uid'])
                entry['bag_rgb_ordinal'] = int(record_index)
                entry['bag_time_sec'] = float(t.to_sec())
                entry['source_progress_sec'] = float(t.to_sec()) - float(bag_origin)
                entry['image_sha256'] = _sha256_file(image_path)
                extracted[md5] = dict(uid=entry['uid'],
                                      bag_time_sec=float(t.to_sec()),
                                      header_time_sec=float(msg.header.stamp.to_sec()))
        finally:
            bag.close()
    # Any still-needed payload is a real missing identity.
    for md5, entry in needed.items():
        missing.append(dict(uid=entry['uid'], image_md5=md5,
                            reason='RGB payload not found in frozen bag'))

    # Hash every cached PNG (extracted entries were hashed above).
    for entry in train_entries:
        image_path = Path(entry['image_path'])
        if 'image_sha256' not in entry and image_path.is_file():
            entry['image_sha256'] = _sha256_file(image_path)

    train_entries.sort(key=lambda row: (row['source_time'], row['uid']))
    eval_entries.sort(key=lambda row: row['ordinal'])

    # Online admission is a separate axis from list identity (Q3 review §5).
    # Match on the content-addressed image_md5, never on the list ordinal.
    test_md5s = {row['image_md5'] for row in lifecycle
                 if row.get('split') == 'test'}
    for entry in eval_entries:
        entry['online_admission'] = ('admitted_test'
                                     if entry['image_md5'] in test_md5s
                                     else 'dropped_low_motion')
        entry['online_test_holdout'] = entry['image_md5'] in test_md5s

    manifest = dict(
        schema='gs-q4-camera-manifest-v1',
        generated_utc=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        attempt=str(attempt),
        bag=dict(path=str(Path(bag_path).resolve()),
                 origin_sec=float(bag_origin),
                 sha256=_sha256_file(bag_path)),
        lifecycle=dict(path=str(lifecycle_path),
                       sha256=_sha256_file(lifecycle_path),
                       n_rows=len(lifecycle)),
        pair_live=dict(path=str(pair_path), sha256=_sha256_file(pair_path),
                       n_pairs=len(pairs)),
        fixed40_manifest=dict(path=str(Path(args.fixed40_manifest).resolve()),
                              sha256=_sha256_file(args.fixed40_manifest)),
        eval=eval_entries,
        train=train_entries,
        coverage=dict(
            accepted_train=len(train_rows),
            renderable_train=len(train_entries),
            missing_train=len(missing),
            eval_list=len(eval_entries),
            eval_admitted_test=sum(1 for e in eval_entries if e['online_test_holdout']),
            eval_dropped_low_motion=sum(1 for e in eval_entries
                                        if not e['online_test_holdout']),
            note='list identity is independent of online admission; no frame was '
                 'added, dropped or re-posed to make the denominator pass',
        ),
        missing=missing,
    )
    out_path = out_dir / 'camera_manifest.json'
    out_path.write_text(json.dumps(manifest, indent=2, sort_keys=True,
                                   allow_nan=False) + '\n')
    log = dict(schema='gs-q4-extraction-log-v1',
               extracted_now=len(extracted),
               already_cached=len(train_entries) - len(extracted),
               missing=missing,
               coverage=manifest['coverage'])
    (out_dir / 'extraction_log.json').write_text(
        json.dumps(log, indent=2, sort_keys=True) + '\n')
    print(json.dumps(log, indent=2, sort_keys=True))
    return 0 if not missing else 2


if __name__ == '__main__':
    raise SystemExit(main())
