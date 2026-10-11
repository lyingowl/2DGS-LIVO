"""F3 tests for scripts/s6_verify_prequential_uid_map.py (synthetic data, tmp dir).

Run: python3 scripts/test_verify_uid_map.py
"""

import csv
import hashlib
import importlib.util
import json
import math
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    's6_verify', HERE / 's6_verify_prequential_uid_map.py')
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)

NAN = float('nan')
FIELDS = ['uid', 'header_ts', 'lidar_cloud_ts', 'image_md5']


def md5(i):
    return hashlib.md5(f'img{i}'.encode()).hexdigest()


def base_rows(n=5):
    return [{'uid': i, 'header_ts': 100.0 + i * 0.1,
             'lidar_cloud_ts': 99.9 + i * 0.1, 'image_md5': md5(i)}
            for i in range(n)]


def write_map(path, rows):
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow(r)  # float('nan') is written as 'nan'


def write_probe(path, rows):
    with open(path, 'w') as f:
        for r in rows:
            f.write(json.dumps({
                'event': 'frame', 'uid': r['uid'], 'header_ts': r['header_ts'],
                'image_md5': r['image_md5'],
                'lidar_cloud_ts': None if (isinstance(r['lidar_cloud_ts'], float)
                                           and math.isnan(r['lidar_cloud_ts']))
                else r['lidar_cloud_ts'],
                'lidar_depth_bound': True, 'split': 'train'}) + '\n')


def run(tmp, map_rows, probe_rows):
    mp, pp = tmp / 'map.csv', tmp / 'probe.jsonl'
    write_map(mp, map_rows)
    write_probe(pp, probe_rows)
    return V.verify(str(mp), probe_path=str(pp))['sources']['probe']


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        check.failed += 1


check.failed = 0


def main():
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)

        # 1. fully consistent -> lidar_complete true
        e = run(tmp, base_rows(), base_rows())
        check('consistent: lidar_complete=True', e['lidar_complete'] is True)
        check('consistent: lidar_checked=True', e['lidar_checked'] is True)
        check('consistent: complete=True', e['complete'] is True)

        # 2. +100 s on one map row's lidar_cloud_ts
        m = base_rows()
        m[2]['lidar_cloud_ts'] += 100.0
        e = run(tmp, m, base_rows())
        check('+100s: lidar_complete=False', e['lidar_complete'] is False)
        check('+100s: uid 2 in lidar_mismatches',
              [x['uid'] for x in e['lidar_mismatches']] == [2]
              and e['lidar_mismatches'][0]['field'] == 'lidar_cloud_ts')
        check('+100s: existing complete unchanged (True)', e['complete'] is True)
        check('+100s: existing mismatches unchanged (empty)',
              e['mismatches'] == [] and e['n_mismatches'] == 0)

        # 3. NaN in map, finite in probe
        m = base_rows()
        m[1]['lidar_cloud_ts'] = NAN
        e = run(tmp, m, base_rows())
        check('map NaN vs probe finite: mismatch uid 1',
              e['lidar_complete'] is False
              and [x['uid'] for x in e['lidar_mismatches']] == [1])
        check('map NaN vs probe finite: existing complete True',
              e['complete'] is True)

        # 4. finite in map, NaN in probe
        p = base_rows()
        p[3]['lidar_cloud_ts'] = NAN
        e = run(tmp, base_rows(), p)
        check('map finite vs probe NaN: mismatch uid 3',
              e['lidar_complete'] is False
              and [x['uid'] for x in e['lidar_mismatches']] == [3])
        check('map finite vs probe NaN: existing complete True',
              e['complete'] is True)

        # 5. NaN on both ends -> consistent
        m, p = base_rows(), base_rows()
        m[4]['lidar_cloud_ts'] = NAN
        p[4]['lidar_cloud_ts'] = NAN
        e = run(tmp, m, p)
        check('NaN vs NaN: lidar_complete=True, no mismatch',
              e['lidar_complete'] is True and e['lidar_mismatches'] == [])
        check('NaN vs NaN: pre-existing n_lidar_ts_missing_or_nan still counts 1',
              e['n_lidar_ts_missing_or_nan'] == 1)

        # 6. header_ts mismatch still lands in the EXISTING fields only
        m = base_rows()
        m[0]['header_ts'] += 1.0
        e = run(tmp, m, base_rows())
        check('header_ts mismatch -> existing complete False',
              e['complete'] is False and e['n_mismatches'] == 1)
        check('header_ts mismatch -> lidar_complete still True',
              e['lidar_complete'] is True)

        # 7. replay branch: lidar_checked false, never silently True
        rd = tmp / 'replay'
        (rd / 'keyframes').mkdir(parents=True)
        recs = []
        for i in range(5):
            img = np.full((2, 2, 3), i, dtype=np.uint8)
            np.savez(rd / 'keyframes' / f'{i:06d}.npz', image=img,
                     header_ts=np.float64(100.0 + i * 0.1))
            recs.append({'type': 'keyframe', 'idx': i,
                         'path': f'keyframes/{i:06d}.npz'})
        with open(rd / 'manifest.jsonl', 'w') as f:
            for r in recs:
                f.write(json.dumps(r) + '\n')
        rows = base_rows()
        for i, r in enumerate(rows):
            r['image_md5'] = hashlib.md5(np.full((2, 2, 3), i,
                                                 dtype=np.uint8).tobytes()).hexdigest()
        mp = tmp / 'map_replay.csv'
        write_map(mp, rows)
        rep = V.verify(str(mp), replay_dir=str(rd))
        e = rep['sources']['replay']
        check('replay: lidar_checked=False', e['lidar_checked'] is False)
        check('replay: lidar_complete is None (not True)',
              e['lidar_complete'] is None)
        check('replay: existing complete True', e['complete'] is True)
        check('replay: top-level complete True', rep['complete'] is True)

        # 8. exit code follows the EXISTING complete only
        mp2, pp2 = tmp / 'm2.csv', tmp / 'p2.jsonl'
        m = base_rows()
        m[2]['lidar_cloud_ts'] += 100.0
        write_map(mp2, m)
        write_probe(pp2, base_rows())
        rc = V.main(['--uid-map', str(mp2), '--probe', str(pp2)])
        check('exit code 0 despite lidar mismatch (retains old semantics)', rc == 0)

    print('FAILED' if check.failed else 'ALL PASSED', check.failed)
    return 1 if check.failed else 0


if __name__ == '__main__':
    sys.exit(main())
