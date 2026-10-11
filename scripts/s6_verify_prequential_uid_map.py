"""T-S6-R3-Q1 acceptance clause 3: verify the uid mapping table.

Joins ``prequential_uid_map.csv`` against one or both independent sources:
  --probe      frame_identity_probe.jsonl (live run, key = cam.uid)
  --replay-dir recorded replay dir with keyframes/ + manifest.jsonl
               (key = manifest keyframe idx == replay frame_uid)

Checks that header_ts and image_md5 agree row-by-row and reports
``complete`` (all rows matched) plus any mismatches.

Appendix (F3): the probe source additionally gets a two-sided lidar_cloud_ts
comparison (exact float equality; NaN==NaN agrees; NaN vs finite differs),
reported in ``lidar_mismatches`` / ``lidar_complete`` / ``lidar_checked``.
These fields never feed ``mismatches``, ``complete`` or the exit code.  The
replay source has no LiDAR field and reports ``lidar_checked: false``.

Run:
  python3 scripts/s6_verify_prequential_uid_map.py \
      --uid-map docs/stage6/s6_r3q1_smoke_raw_results/prequential_uid_map.csv \
      --replay-dir output/s6/r3q0_ctl001/replay \
      --out docs/stage6/s6_r3q1_smoke_raw_results/uid_map_consistency.json
"""

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def load_probe(path):
    out = {}
    for line in open(path):
        line = line.strip()
        if not line:
            continue
        rec = json.loads(line)
        if rec.get('event') == 'frame':
            out[int(rec['uid'])] = {
                'header_ts': float(rec['header_ts']),
                'image_md5': str(rec['image_md5']),
                'lidar_cloud_ts': rec.get('lidar_cloud_ts'),
                'lidar_depth_bound': rec.get('lidar_depth_bound'),
                'split': rec.get('split'),
            }
    return out


def _finite(v):
    import math
    try:
        return v is not None and math.isfinite(float(v))
    except (TypeError, ValueError):
        return False


def _lidar_value(v):
    """Parse a lidar_cloud_ts cell/field to float; None/''/unparsable -> NaN."""
    if v is None:
        return float('nan')
    if isinstance(v, str) and v.strip() == '':
        return float('nan')
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def lidar_equal(a, b):
    """F3 rule: exact float equality; NaN vs NaN agree; NaN vs finite differ."""
    import math
    a_nan, b_nan = math.isnan(a), math.isnan(b)
    if a_nan or b_nan:
        return a_nan and b_nan
    return a == b


def load_replay(replay_dir):
    import numpy as np
    manifest = Path(replay_dir) / 'manifest.jsonl'
    out = {}
    for line in open(manifest):
        line = line.strip()
        if not line:
            continue
        rec = json.loads(line)
        if rec.get('type') != 'keyframe':
            continue
        path = Path(replay_dir) / rec['path']
        with np.load(path, allow_pickle=False) as d:
            arr = np.ascontiguousarray(d['image'])
            out[int(rec['idx'])] = {
                'header_ts': float(d['header_ts']) if 'header_ts' in d.files
                else float(d['ts']),
                'image_md5': hashlib.md5(arr.tobytes()).hexdigest(),
            }
    return out


def verify(uid_map_path, probe_path=None, replay_dir=None):
    rows = list(csv.DictReader(open(uid_map_path)))
    sources = {}
    if probe_path:
        sources['probe'] = load_probe(probe_path)
    if replay_dir:
        sources['replay'] = load_replay(replay_dir)
    if not sources:
        raise SystemExit('provide --probe and/or --replay-dir')
    report = {
        'uid_map': uid_map_path,
        'uid_map_sha256': _sha256(uid_map_path),
        'n_rows': len(rows),
        'sources': {},
    }
    for name, table in sources.items():
        mismatches = []
        missing = []
        # T-Q1R-3(e): also audit lidar timestamp coverage and uncovered frames,
        # not just header/hash.  A row whose lidar_cloud_ts is NaN is a frame
        # whose depth binding silently failed; it must be recorded, not hidden.
        lidar_missing = []
        uncovered = []
        # F3 (appendix): two-sided lidar_cloud_ts comparison, reported in
        # SEPARATE fields; never merged into mismatches/complete (those serve
        # the human-mask identity mapping, see F0 table).
        lidar_mismatches = []
        for row in rows:
            uid = int(row['uid'])
            ref = table.get(uid)
            if ref is None:
                missing.append(uid)
                continue
            got_ts = float(row['header_ts'])
            if got_ts != ref['header_ts']:
                mismatches.append({'uid': uid, 'field': 'header_ts',
                                   'map': got_ts, 'source': ref['header_ts']})
            if str(row['image_md5']) != ref['image_md5']:
                mismatches.append({'uid': uid, 'field': 'image_md5',
                                   'map': row['image_md5'],
                                   'source': ref['image_md5']})
            # lidar audit (only when the source carries the field)
            if 'lidar_cloud_ts' in ref:
                map_lidar = _lidar_value(row.get('lidar_cloud_ts'))
                src_lidar = _lidar_value(ref['lidar_cloud_ts'])
                if not lidar_equal(map_lidar, src_lidar):
                    lidar_mismatches.append({
                        'uid': uid, 'field': 'lidar_cloud_ts',
                        'map': map_lidar, 'source': src_lidar})
                if not _finite(ref['lidar_cloud_ts']):
                    lidar_missing.append(uid)
                if ref.get('lidar_depth_bound') is False:
                    uncovered.append(uid)
        entry = {
            'n_source_frames': len(table),
            'n_missing_in_source': len(missing),
            'missing_uids': missing[:20],
            'n_mismatches': len(mismatches),
            'mismatches': mismatches[:20],
            'complete': not missing and not mismatches,
        }
        if name == 'probe':
            entry.update({
                'n_lidar_ts_missing_or_nan': len(lidar_missing),
                'lidar_ts_missing_uids': lidar_missing,
                'n_uncovered_depth_frames': len(uncovered),
                'uncovered_depth_uids': uncovered[:20],
                'lidar_checked': True,
                'n_lidar_mismatches': len(lidar_mismatches),
                'lidar_mismatches': lidar_mismatches,
                'lidar_complete': not lidar_mismatches,
            })
        else:
            # replay source carries no LiDAR field: explicitly NOT checked.
            entry.update({
                'lidar_checked': False,
                'n_lidar_mismatches': None,
                'lidar_mismatches': None,
                'lidar_complete': None,
            })
        report['sources'][name] = entry
    report['complete'] = all(v['complete'] for v in report['sources'].values())
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--uid-map', required=True)
    ap.add_argument('--probe', default='')
    ap.add_argument('--replay-dir', default='')
    ap.add_argument('--out', default='')
    args = ap.parse_args(argv)
    report = verify(args.uid_map, args.probe or None, args.replay_dir or None)
    text = json.dumps(report, indent=2, sort_keys=True)
    print(text)
    if args.out:
        Path(args.out).write_text(text + '\n')
        print(f'wrote {args.out}')
    return 0 if report['complete'] else 1


if __name__ == '__main__':
    sys.exit(main())
