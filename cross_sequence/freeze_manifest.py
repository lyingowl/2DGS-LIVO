#!/usr/bin/env python3
"""CROSS-C1 pre-run freeze manifest (paths/sizes/mtimes; no new hash)."""
import argparse
import json
import os
import time
from pathlib import Path

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
CROSS = ROOT / 'output/stage_sota/cross_c1'


def _stat_file(path):
    st = Path(path).stat()
    return {'path': str(path), 'size': int(st.st_size),
            'mtime_ns': int(st.st_mtime_ns)}


def _tree(root, exclude=('__pycache__',)):
    rows = []
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in exclude)
        for name in sorted(files):
            if name.endswith('.pyc'):
                continue
            path = Path(base) / name
            rows.append(_stat_file(path))
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default=str(CROSS / 'freeze/pre_gpu_freeze.json'))
    parser.add_argument('--attempt-root', default='')
    args = parser.parse_args()
    payload = {
        'schema': 'cross-c1-pre-gpu-freeze-v1',
        'generated_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'no_new_hash': 'paths/sizes/mtimes only; identity uses (topic, source_ns, frame_index)',
        'frozen_source': _tree(CROSS / 'source/repo'),
        'inputs': _tree(CROSS / 'input', exclude=('_source_320_cache.npy',)),
        'config': _tree(CROSS / 'config'),
        'cross_sequence': _tree(ROOT / 'cross_sequence'),
        'replay': _tree(CROSS / 'replay/run'),
        'diff_vs_gs_a6': str(CROSS / 'source/diff_vs_gs_a6.patch'),
        'attempt_root': args.attempt_root,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(out)
    print('files', sum(len(payload[k]) for k in
                      ('frozen_source', 'inputs', 'config', 'cross_sequence', 'replay')))


if __name__ == '__main__':
    main()
