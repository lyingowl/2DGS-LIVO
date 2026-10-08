#!/usr/bin/env python3
"""T-S6-R3-Q1: convert M-detector .label files to the frozen npz contract.

With ``cluster_coupled=false`` M-detector writes the per-point origin labels to
the ``out_file`` stream (``labels_frame/{idx:06d}.label``): int32 per input
point, 251 = moving, 9 = static, in input-cloud order.  The relay archived the
matching body clouds (``body_clouds/clouds/{idx:06d}.npz``).

This converter:
  * pairs label i with cloud i (prefix), asserting 4*N_labels == N_points;
  * truncates trailing empty label files (shutdown tail) and records how many;
  * applies the frozen validity filter (finite, ||p|| >= blind_dis, <= max_range)
    by DROPPING invalid points -- they become unknown pixels downstream, never
    static;
  * writes ``frames/{idx:06d}.npz`` with ``{stamp, xyz(body), labels(0/1)}``,
    the input contract of ``scripts/s6_mdetector_mask_pack.py``.

Usage:
  python3 scripts/s6_mdetector_convert_labels.py \
      --clouds output/s6/r3q1_mdetector/body_clouds/clouds \
      --labels output/s6/r3q1_mdetector/labels_frame \
      --out    output/s6/r3q1_mdetector/frames
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

MOVING = 251
STATIC = 9


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--clouds', required=True)
    ap.add_argument('--labels', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--blind-dis', type=float, default=0.3)
    ap.add_argument('--max-range', type=float, default=100.0)
    args = ap.parse_args()

    clouds = sorted(Path(args.clouds).glob('*.npz'))
    labels = sorted(Path(args.labels).glob('*.label'))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    n_pairs = 0
    n_trailing_empty = 0
    n_invalid_dropped = 0
    n_dynamic = 0
    n_static = 0
    records = []

    # T-Q1R-2: real source-identity check.  The upstream cloud stream and label
    # stream are separate files; a tautological loop counter cannot prove they
    # pair 1:1.  Build the actual index sets by filename stem and report the
    # set difference, then pair on the COMMON indices only.
    cloud_idx = {int(p.stem): p for p in clouds if p.stem.isdigit()}
    label_idx = {int(p.stem): p for p in labels if p.stem.isdigit()}
    cloud_only = sorted(set(cloud_idx) - set(label_idx))
    label_only = sorted(set(label_idx) - set(cloud_idx))
    common = sorted(set(cloud_idx) & set(label_idx))

    for i in common:
        cloud_path = cloud_idx[i]
        lab_path = label_idx[i]
        if lab_path.stat().st_size == 0:
            n_trailing_empty += 1
            continue
        with np.load(cloud_path, allow_pickle=False) as d:
            xyz = np.asarray(d['xyz'], dtype=np.float64)
            stamp = float(d['stamp'])
        lab = np.fromfile(lab_path, dtype=np.int32)
        if len(lab) != len(xyz):
            raise SystemExit(
                f'pair {i}: label count {len(lab)} != cloud points {len(xyz)}')
        norm = np.linalg.norm(xyz, axis=1)
        valid = np.isfinite(xyz).all(axis=1) & (norm >= args.blind_dis) \
            & (norm <= args.max_range)
        n_invalid_dropped += int((~valid).sum())
        for x in lab[valid]:
            if x == MOVING:
                n_dynamic += 1
            else:
                n_static += 1
        labels_out = np.where(lab[valid] == MOVING, 1, 0).astype(np.uint8)
        np.savez_compressed(out / f'{i:06d}.npz',
                            stamp=np.float64(stamp),
                            xyz=xyz[valid].astype(np.float32),
                            labels=labels_out)
        records.append({'idx': i, 'stamp': stamp,
                        'n_points': int(valid.sum()),
                        'n_dropped_invalid': int((~valid).sum())})
        n_pairs += 1
    summary = {
        'n_clouds': len(clouds),
        'n_label_files': len(labels),
        'n_pairs_written': n_pairs,
        'n_trailing_empty_labels': n_trailing_empty,
        'n_invalid_points_dropped': n_invalid_dropped,
        'n_dynamic_points': n_dynamic,
        'n_static_points': n_static,
        'blind_dis': args.blind_dis,
        'max_range': args.max_range,
        'first_idx': records[0]['idx'] if records else None,
        'last_idx': records[-1]['idx'] if records else None,
        # T-Q1R-2: explicit set-difference identity report (NOT a tautology).
        'source_identity': {
            'n_cloud_indices': len(cloud_idx),
            'n_label_indices': len(label_idx),
            'n_common_indices': len(common),
            'cloud_only_indices': cloud_only,
            'label_only_indices': label_only,
            'n_cloud_only': len(cloud_only),
            'n_label_only': len(label_only),
            'pairs_written_from_common': n_pairs,
            'identity_clean': (len(cloud_only) == 0 and len(label_only) == 0),
        },
    }
    (out / 'manifest.json').write_text(json.dumps(
        {'summary': summary, 'frames': records}, indent=2, sort_keys=True))
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
