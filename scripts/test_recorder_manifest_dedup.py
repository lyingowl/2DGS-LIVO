"""T12 regression test (plan.md §7.11.12): ReplayRecorder write-side dedup.

Root cause (run_003, 2026-08-31): ReplayRecorder APPENDED to any existing
manifest.jsonl, so restarting a recording session into the same directory
accumulated duplicate (idx, type) entries (1189 keyframe entries for only 609
keyframe files).  The read-side dedup in `_load_manifest` was only a mitigation.

This fix makes the WRITE side safe:
  1. A fresh ReplayRecorder() session truncates any existing manifest, so a
     restart cannot accumulate entries from an earlier pass.
  2. `_append_manifest` keeps an in-session (type, idx) set and raises on a
     duplicate, so a single session can never write the same key twice.

CPU-only (no CUDA / ROS / run_003 data needed).  Exit 0 == pass.
"""
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from replay_bridge import ReplayRecorder, _load_manifest  # noqa: E402


def fake_camera(ts=0.0, size=8):
    """Minimal stand-in for the fields ReplayRecorder.save_keyframe touches."""
    class _Cam:
        pass
    c = _Cam()
    c.original_image = __import__('torch').zeros(3, size, size)
    c.R = np.eye(3, dtype=np.float32)
    c.T = np.zeros(3, dtype=np.float32)
    c.ts = ts
    c.header_ts = ts
    c.recv_ts = ts
    c.lidar_depth_dt = float('inf')
    c.lidar_cloud_ts = float('nan')
    c.lidar_query_ts = float('nan')
    c.fx = c.fy = c.cx = c.cy = 8.0
    c.calib_width = c.calib_height = size
    c.image_width_input = c.image_height_input = size
    c.lidar_depth = None
    return c


def fake_pc(ts=0.0, n=3):
    return {'xyz': np.zeros((n, 3), dtype=np.float32),
            'rgb': np.ones((n, 3), dtype=np.float32),
            'normals': np.zeros((n, 3), dtype=np.float32),
            'count': n, 'ts': ts}


def main():
    with tempfile.TemporaryDirectory(prefix='t12_recorder_') as td:
        rep = Path(td)

        # Session 1: write 2 keyframes + 2 pointclouds.
        rec1 = ReplayRecorder(str(rep))
        rec1.save_keyframe(fake_camera(ts=1.0))
        rec1.save_pointcloud(fake_pc(ts=0.9))
        rec1.save_keyframe(fake_camera(ts=2.0))
        rec1.save_pointcloud(fake_pc(ts=1.9))
        manifest = rep / 'manifest.jsonl'
        lines1 = [json.loads(l) for l in manifest.read_text().splitlines() if l.strip()]
        assert len(lines1) == 4, f'session1 expected 4 lines, got {len(lines1)}'
        print('[t12] session1 manifest lines =', len(lines1))

        # "Restart" the session into the SAME directory (the run_003 bug path):
        # a fresh ReplayRecorder must truncate the old manifest, so the new pass
        # starts clean and cannot accumulate duplicates.
        rec2 = ReplayRecorder(str(rep))
        assert not manifest.exists(), 'fresh session must truncate old manifest'
        rec2.save_keyframe(fake_camera(ts=3.0))
        rec2.save_pointcloud(fake_pc(ts=2.9))
        rec2.save_keyframe(fake_camera(ts=4.0))
        rec2.save_pointcloud(fake_pc(ts=3.9))
        lines2 = [json.loads(l) for l in manifest.read_text().splitlines() if l.strip()]
        assert len(lines2) == 4, f'restarted session expected 4 lines, got {len(lines2)}'
        entries = _load_manifest(str(rep))
        kf = [e for e in entries if e['type'] == 'keyframe']
        pc = [e for e in entries if e['type'] == 'pointcloud']
        assert len(kf) == 2 and len(pc) == 2, f'after restart kf={len(kf)} pc={len(pc)}'
        assert len({(e['type'], e['idx']) for e in entries}) == 4, 'duplicate (type,idx) present'
        print('[t12] restarted session: no duplicates, kf=2 pc=2')

        # Same-session duplicate must raise.
        try:
            rec2._append_manifest({'type': 'keyframe', 'idx': 0, 'path': 'x'})
            raise AssertionError('duplicate within session should have raised')
        except RuntimeError as e:
            print('[t12] duplicate within session raised:', str(e)[:60], '...')

        # _load_manifest must round-trip the fresh manifest unchanged.
        assert len(_load_manifest(str(rep))) == len(lines2)
        print('[t12] PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
