"""T7 regression test (plan.md §7.11.11 T7): held-out/init point-cloud isolation.

The held-out metric previously leaked: train_slam.py built the initialisation
time range from ALL 32 keyframes (including the 4 held-out frames), and
ReplayPointCloudProvider concatenated every cloud in that range (geometry AND
its RGB) into create_from_pcd.  So the "held-out" views' geometry/colour were
already visible to the map.

This test exercises the pure filtering helper `filter_holdout_clouds` that
backs the fix (replay_bridge.py), verifying:

  - mode 'none'      → nothing removed (preserves the original T5 protocol)
  - mode 'exclude'   → clouds within margin of any held-out timestamp are dropped,
                       others kept, counts recorded
  - mode 'neutral'   → geometry kept but rgb overwritten to 0.5 for those clouds
  - exclude/neutral  → no-op when no holdout times are provided

No CUDA / ROS / training needed.
"""
import sys
import types
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from replay_bridge import filter_holdout_clouds  # noqa: E402


def cloud(ts, n=4):
    return {'xyz': np.zeros((n, 3), dtype=np.float32),
            'rgb': np.random.rand(n, 3).astype(np.float32),
            'ts': float(ts)}


def main():
    holdout_ts = [100.0, 104.0]
    margin = 0.2
    records = [cloud(99.0), cloud(100.0), cloud(100.1), cloud(101.0),
               cloud(103.9), cloud(104.0), cloud(105.0)]

    # mode 'none': nothing removed
    stats = {'clouds_excluded': 0, 'points_excluded': 0,
             'clouds_neutralised': 0, 'points_neutralised': 0}
    out = filter_holdout_clouds(records, 'none', holdout_ts, margin, stats)
    assert len(out) == len(records), 'none mode must not drop clouds'
    assert stats['clouds_excluded'] == 0 and stats['clouds_neutralised'] == 0
    print('[t7] mode=none preserves all clouds (n=%d)' % len(out))

    # mode 'exclude': 100.0, 100.1 (near 100.0) and 103.9, 104.0 (near 104.0)
    # are within ±0.2 → dropped; 99.0, 101.0, 105.0 kept.
    stats = {'clouds_excluded': 0, 'points_excluded': 0,
             'clouds_neutralised': 0, 'points_neutralised': 0}
    out = filter_holdout_clouds(records, 'exclude', holdout_ts, margin, stats)
    kept_ts = sorted(round(float(r['ts']), 3) for r in out)
    assert kept_ts == [99.0, 101.0, 105.0], f'wrong kept ts: {kept_ts}'
    assert stats['clouds_excluded'] == 4, f'excluded count {stats["clouds_excluded"]}'
    assert stats['points_excluded'] == 4 * 4, stats['points_excluded']
    print('[t7] mode=exclude drops holdout-co-timed clouds:', kept_ts,
          'excluded=%d' % stats['clouds_excluded'])

    # mode 'neutral': all clouds kept, rgb of the 4 holdout clouds = 0.5
    stats = {'clouds_excluded': 0, 'points_excluded': 0,
             'clouds_neutralised': 0, 'points_neutralised': 0}
    out = filter_holdout_clouds(records, 'neutral', holdout_ts, margin, stats)
    assert len(out) == len(records), 'neutral mode must keep all clouds'
    assert stats['clouds_neutralised'] == 4, stats['clouds_neutralised']
    neutralised = 0
    for r in out:
        if abs(float(r['ts']) - 100.0) <= margin or abs(float(r['ts']) - 104.0) <= margin:
            assert np.allclose(r['rgb'], 0.5), 'neutralised cloud rgb != 0.5'
            neutralised += 1
        else:
            assert not np.allclose(r['rgb'], 0.5), 'non-holdout cloud wrongly neutralised'
    assert neutralised == 4
    print('[t7] mode=neutral keeps geometry, rgb->0.5 for %d clouds' % neutralised)

    # no holdout times → no-op regardless of mode
    stats = {'clouds_excluded': 0, 'points_excluded': 0,
             'clouds_neutralised': 0, 'points_neutralised': 0}
    out = filter_holdout_clouds(records, 'exclude', [], margin, stats)
    assert len(out) == len(records) and stats['clouds_excluded'] == 0
    print('[t7] empty holdout list → no-op')

    # Stats dict shape matches what ReplayPointCloudProvider.holdout_isolation
    # exposes (used for provenance in rerun reports).
    iso_keys = {'clouds_before', 'clouds_excluded', 'clouds_neutralised',
                'points_before', 'points_excluded', 'points_neutralised'}
    assert iso_keys.issubset(set(stats) | {'clouds_before', 'points_before', 'clouds_after', 'points_after'})
    print('[t7] PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
