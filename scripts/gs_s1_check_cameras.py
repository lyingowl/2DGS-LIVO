#!/usr/bin/env python3
"""GS-S1 read-only camera-chain check for the frozen fixed-40 evaluation.

Compares, for the same source observations, the evaluation cameras built by
``utils.terminal_eval.build_cameras`` (CPU reconstruction from the reference
manifest) with the cameras the online training system actually built from the
same RGB/odometry pair (``<model>/tmr_r3/cameras/*.npz``).

Only already-stored fields are used.  No ROS, no CUDA, no rendering, no
training.  Differences are reported as concrete per-field numbers.

Usage:
  CUDA_VISIBLE_DEVICES="" python scripts/gs_s1_check_cameras.py --out result.json
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = (ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
            'fixed40_eval_manifest.json')
RUNS = {
    'service_runtime_r1': ROOT / ('output/s6/tmr_preflight/service_runtime_r1/'
                                 'attempts/attempt_20261023T073003Z/ctl_s0'),
    'kf_stop_gate': ROOT / ('output/s6/tmr_preflight/kf_stop_gate/'
                            'attempts/attempt_20261022T143722Z/ctl_s0'),
}
PAIR_LIVE = (ROOT / 'output/s6/tmr_preflight/pair_live_prepare/reference_r1/'
             'pair_live.jsonl')


def load_manifest_cameras(path):
    payload = json.loads(Path(path).read_text())
    rows = {}
    for entry in payload['cameras']:
        w2c = np.asarray(entry['w2c'], dtype=np.float64)
        rows[entry['image_md5']] = dict(entry=entry, w2c=w2c)
    return payload, rows


def load_training_cameras(run_dir):
    """The evaluation-side Camera built by scene._keyframe_to_camera (npz dump)."""
    out = {}
    for path in sorted((run_dir / 'model/tmr_r3/cameras').glob('*.npz')):
        data = np.load(path, allow_pickle=True)
        meta = json.loads(str(data['meta']))
        out[meta['image_md5']] = dict(
            path=path.name, meta=meta,
            R=np.asarray(data['R'], dtype=np.float64),
            T=np.asarray(data['T'], dtype=np.float64),
            image=np.asarray(data['image']))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--manifest', default=str(MANIFEST))
    parser.add_argument('--out', required=True)
    parser.add_argument('--render-check', type=int, default=40,
                        help='images to decode for RGB equality (0 disables)')
    args = parser.parse_args(argv)

    payload, manifest = load_manifest_cameras(args.manifest)
    result = dict(schema='gs-s1-camera-chain-v1', manifest=str(args.manifest),
                  manifest_rgb_watermark_sec=payload.get('rgb_watermark_sec'),
                  manifest_odom_watermark_sec=payload.get('odom_watermark_sec'),
                  n_manifest=len(manifest), runs={})

    # Production ATS pairs recorded during the reference run.  This is the same
    # pose/intrinsic output the online training camera is built from, so the
    # manifest can be compared to it for all 40 identities (CPU, stored data).
    pairs = {}
    if PAIR_LIVE.is_file():
        for line in PAIR_LIVE.read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                if row.get('pair_id') and row.get('odom_asset'):
                    pairs[row['pair_id']] = row
    pair_rows, pair_missing = [], 0
    for md5, ref in sorted(manifest.items(), key=lambda kv: kv[1]['entry']['ordinal']):
        entry = ref['entry']
        pair = pairs.get(entry.get('pair_id'))
        if pair is None:
            pair_missing += 1
            continue
        w2c_manifest = ref['w2c']
        w2c_pair = np.asarray(pair['odom_asset']['w2c'], dtype=np.float64)
        intr = pair['image_asset']['intrinsics']
        odom_src = (pair['odom'].get('source') or {}).get('candidate_records') or [{}]
        rgb_src = (pair['rgb'].get('source') or {}).get('candidate_records') or [{}]
        intrinsic_diffs = {k: float(abs(float(entry[k]) - float(intr[k])))
                           for k in ('fx', 'fy', 'cx', 'cy')}
        pair_rows.append(dict(
            ordinal=int(entry['ordinal']), image_md5=md5,
            pair_id=entry['pair_id'],
            max_abs_w2c_diff=float(np.max(np.abs(w2c_manifest - w2c_pair))),
            intrinsic_diffs=intrinsic_diffs,
            max_abs_intrinsic_4key_diff=float(max(intrinsic_diffs.values())),
            image_md5_equal=(entry['image_md5']
                             == pair['image_asset']['image_md5']),
            rgb_record_index_equal=(int(entry['rgb_record_index'])
                                    == int(rgb_src[0].get('record_index', -1))),
            odom_record_index_equal=(int(entry['odom_record_index'])
                                     == int(odom_src[0].get('record_index', -1))),
            odom_header_ts_diff_sec=float(abs(
                float(entry['odom_header_time_sec'])
                - float(pair['odom']['header_time_sec']))),
            rgb_header_ts_diff_sec=float(abs(
                float(entry['header_time_sec']) - float(pair['rgb']['header_time_sec']))),
            # Sign convention (F1): the manifest stores odom - rgb header time;
            # the training camera stores sync_delta_sec = rgb - odom.
            sync_delta_manifest_sec=float(
                float(entry['odom_header_time_sec']) - float(entry['header_time_sec'])),
            calib_to_scaled_ratio=float(
                float(intr['calib_fx']) / float(intr['fx'])),
            pose_chain=pair['odom_asset'].get('pose_chain'),
        ))
    result['production_pairs'] = dict(
        source=str(PAIR_LIVE),
        n_pairs=len(pair_rows), n_missing=pair_missing,
        max_abs_w2c_diff=(float(max(r['max_abs_w2c_diff'] for r in pair_rows))
                          if pair_rows else None),
        # All four scaled intrinsics enter the maximum; there is no raw-vs-scaled
        # mixing (the calibration values are 2x the image values and must never
        # be differenced directly).
        max_abs_intrinsic_4key_diff=(float(max(
            r['max_abs_intrinsic_4key_diff'] for r in pair_rows))
            if pair_rows else None),
        per_key_intrinsic_max=({
            k: float(max(r['intrinsic_diffs'][k] for r in pair_rows))
            for k in ('fx', 'fy', 'cx', 'cy')} if pair_rows else None),
        n_image_md5_mismatch=sum(1 for r in pair_rows if not r['image_md5_equal']),
        n_rgb_record_mismatch=sum(1 for r in pair_rows if not r['rgb_record_index_equal']),
        n_odom_record_mismatch=sum(1 for r in pair_rows if not r['odom_record_index_equal']),
        pose_chains=sorted({r['pose_chain'] for r in pair_rows}),
        rows=pair_rows)

    for run_id, run_dir in RUNS.items():
        if not run_dir.is_dir():
            result['runs'][run_id] = dict(status='missing_run_dir')
            continue
        train = load_training_cameras(run_dir)
        rows = []
        for md5, ref in sorted(manifest.items(),
                               key=lambda kv: kv[1]['entry']['ordinal']):
            entry = ref['entry']
            cam = train.get(md5)
            row = dict(ordinal=int(entry['ordinal']), image_md5=md5,
                       found_in_training_cameras=cam is not None)
            if cam is None:
                rows.append(row)
                continue
            meta = cam['meta']
            w2c = ref['w2c']
            # Eval-side reconstruction (same code path as build_cameras, no torch)
            R_eval = w2c[:3, :3].T
            T_eval = w2c[:3, 3]
            row.update(
                max_abs_R_diff=float(np.max(np.abs(R_eval - cam['R']))),
                max_abs_T_diff=float(np.max(np.abs(T_eval - cam['T']))),
                max_abs_fx_diff=float(abs(meta['fx'] - float(entry['fx']))),
                max_abs_fy_diff=float(abs(meta['fy'] - float(entry['fy']))),
                max_abs_cx_diff=float(abs(meta['cx'] - float(entry['cx']))),
                max_abs_cy_diff=float(abs(meta['cy'] - float(entry['cy']))),
                width_matches=(int(meta['image_width_input']) == int(entry['width'])
                               and int(meta['image_height_input']) == int(entry['height'])),
                header_ts_diff_sec=float(abs(float(meta['header_ts'])
                                             - float(entry['header_time_sec']))),
                odom_header_ts_diff_sec=float(abs(float(meta['odom_header_ts'])
                                                  - float(entry['odom_header_time_sec']))),
                sync_delta_manifest_sec=float(float(entry['odom_header_time_sec'])
                                              - float(entry['header_time_sec'])),
                sync_delta_training_sec=float(meta.get('sync_delta_sec', float('nan'))),
                fovx_eval=float(2.0 * math.atan(int(entry['width'])
                                                / (2.0 * float(entry['fx'])))),
                fovx_training=float(meta['FoVx']),
                principal_point_unused_x=float(float(entry['cx'])
                                                - 0.5 * int(entry['width'])),
                principal_point_unused_y=float(float(entry['cy'])
                                                - 0.5 * int(entry['height'])),
                image_shape_train=list(cam['image'].shape),
                image_shape_manifest=[int(entry['height']), int(entry['width']), 3],
            )
            if args.render_check and row['ordinal'] < args.render_check:
                with Image.open(entry['_image_path'] if '_image_path' in entry else
                                entry['image_path']) as im:
                    decoded = np.asarray(im.convert('RGB'), dtype=np.uint8)
                row['rgb_equal_to_reference_png'] = bool(
                    decoded.shape == cam['image'].shape
                    and np.array_equal(decoded, cam['image']))
                row['max_abs_rgb_diff'] = (
                    0 if row['rgb_equal_to_reference_png']
                    else int(np.max(np.abs(decoded.astype(np.int16)
                                           - cam['image'].astype(np.int16)))))
            rows.append(row)
        found = [r for r in rows if r['found_in_training_cameras']]
        keeps = ('max_abs_R_diff', 'max_abs_T_diff', 'max_abs_fx_diff',
                 'max_abs_fy_diff', 'max_abs_cx_diff', 'max_abs_cy_diff',
                 'header_ts_diff_sec', 'odom_header_ts_diff_sec')
        summary = dict(n_manifest=len(rows), n_found=len(found),
                       n_missing=len(rows) - len(found),
                       width_mismatch=sum(1 for r in found if not r['width_matches']),
                       rgb_checked=sum(1 for r in found
                                       if 'rgb_equal_to_reference_png' in r),
                       rgb_mismatch=sum(1 for r in found
                                        if r.get('rgb_equal_to_reference_png') is False))
        if found:
            summary['max_abs_field_diff'] = {
                k: float(max(r[k] for r in found)) for k in keeps}
            summary['sync_sign_opposite_all'] = all(
                abs(r['sync_delta_manifest_sec']
                    + r['sync_delta_training_sec']) <= 1e-9
                and (r['sync_delta_manifest_sec'] == 0.0
                     or r['sync_delta_manifest_sec']
                     * r['sync_delta_training_sec'] < 0.0)
                for r in found)
        result['runs'][run_id] = dict(summary=summary, rows=rows)

    result['checks'] = dict(
        production_pairs_four_intrinsic_keys_zero=bool(
            result['production_pairs'].get('max_abs_intrinsic_4key_diff') == 0.0),
        production_pairs_image_md5_all_equal=bool(
            result['production_pairs'].get('n_image_md5_mismatch') == 0),
        production_pairs_record_indices_all_equal=bool(
            result['production_pairs'].get('n_rgb_record_mismatch') == 0
            and result['production_pairs'].get('n_odom_record_mismatch') == 0),
        calib_to_scaled_ratio_is_two=bool(all(
            r['calib_to_scaled_ratio'] == 2.0
            for r in result['production_pairs'].get('rows', []))),
        sync_sign_convention_opposite=bool(all(
            (run.get('summary') or {}).get('sync_sign_opposite_all', True)
            for run in result['runs'].values())),
        note=('production pairs compare the manifest against the recorded ATS '
              'pair using the same scaled intrinsics on both sides; raw 640x480 '
              'calibration is never differenced against 320x240 values'),
    )

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    print(json.dumps(dict(checks=result['checks'],
                          runs={k: v.get('summary') for k, v in result['runs'].items()},
                          production_pairs={k: v for k, v in
                                            result['production_pairs'].items()
                                            if k != 'rows'}),
                     indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
