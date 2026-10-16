#!/usr/bin/env python3
"""Freeze HIST-FROZEN: the physical images that had already left the training
window during the first T-M1 run (plan.md 12.8.23.0).

Arms in T-M4 ingest a slightly different number of keyframes, so a per-run
"all history frames" denominator changes size between arms.  Freezing a fixed
MD5 pool keeps the "left window -> re-evaluated" regression comparable.

The subset rule is structural (evenly spaced over ascending uid) so no frame is
selected because of its measured quality.
"""
import argparse
import hashlib
import json
from pathlib import Path

FIELDS = ['phase', 'iteration', 'split', 'frame_uid', 'uid', 'replay_index', 'image_md5']


def parse_args():
    ap = argparse.ArgumentParser()
    ap.add_argument('--eval-frames', default='output/s6/tm1_meas_s0/eval_frames.csv')
    ap.add_argument('--lifecycle', default='output/s6/tm1_meas_s0/frame_lifecycle.csv')
    ap.add_argument('--out', default='docs/stage6/s6_tm1_uid_freeze.json')
    ap.add_argument('--size', type=int, default=60)
    return ap.parse_args()


def main():
    args = parse_args()
    src = Path(args.eval_frames)
    rows = src.read_text().splitlines()
    header = rows[0].split(',')
    idx = {name: header.index(name) for name in FIELDS}

    pool = {}
    for line in rows[1:]:
        parts = line.split(',')
        if len(parts) < len(header):
            continue
        if parts[idx['phase']] != 'final' or parts[idx['split']] != 'train_history':
            continue
        md5 = parts[idx['image_md5']]
        if md5 not in pool:
            pool[md5] = int(parts[idx['uid']])
    if not pool:
        raise SystemExit(f'no final/train_history rows in {src}')

    uids = sorted(pool.values())
    by_uid = {v: k for k, v in pool.items()}
    n = min(args.size, len(uids))
    stride = (len(uids) - 1) / (n - 1) if n > 1 else 0.0
    chosen = sorted({uids[round(i * stride)] for i in range(n)})

    lc_path = Path(args.lifecycle)
    lc = lc_path.read_text().splitlines()
    lc_header = lc[0].split(',')
    exit_col = lc_header.index('exit_iter')
    reason_col = lc_header.index('exit_reason')
    md5_col = lc_header.index('image_md5')
    exits = {r.split(',')[md5_col]: (r.split(',')[exit_col], r.split(',')[reason_col])
             for r in lc[1:] if len(r.split(',')) == len(lc_header)}

    payload = {
        'name': 'HIST-FROZEN',
        'pre_registration': 'plan.md 12.8.23.0',
        'frozen_at': '2026-10-16',
        'source_run': 'output/s6/tm1_meas_s0',
        'source_eval_frames_sha256': hashlib.sha256(src.read_bytes()).hexdigest(),
        'identity': 'RGB uint8 MD5 (utils.image_identity.image_md5_uint8)',
        'pairing': 'analysis-time only; never used for arm selection',
        'pool_size': len(uids),
        'subset_rule': f'evenly spaced over ascending uid, n={n}',
        'uids': chosen,
        'frames': [{'uid': u,
                    'image_md5': by_uid[u],
                    'exit_iter': exits.get(by_uid[u], ('', ''))[0],
                    'exit_reason': exits.get(by_uid[u], ('', ''))[1]} for u in chosen],
        'pool_uids': uids,
        'pool_md5': [by_uid[u] for u in uids],
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=1, sort_keys=True) + '\n')
    print(f'HIST-FROZEN: pool={len(uids)} frozen={n} -> {out}')
    print('uids:', ','.join(str(u) for u in chosen))


if __name__ == '__main__':
    main()
