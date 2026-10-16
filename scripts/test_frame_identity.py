#!/usr/bin/env python3
"""T-M1 (plan.md 12.8.23.1) identity and lifecycle checks.

The measurement entry is only usable for cross-run pairing if its image digest is
the SAME byte string the archived research tables already contain.  This test
recomputes digests from the frozen replay NPZs and compares them against
docs/stage6/s6_r3q1_replay_raw_results/human_s0/prequential_uid_map.csv, so a
future refactor that quietly changes the digest convention fails here instead of
silently breaking every paired comparison.

Usage (conda gs_env, CPU only for the digest part):
    python scripts/test_frame_identity.py
Exit 0 = all checks passed.
"""

import csv
import os
import sys
import tempfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

REPLAY = os.path.join(ROOT, 'output', 's6', 'r3q0_ctl001', 'replay')
ARCHIVED_UID_MAP = os.path.join(
    ROOT, 'docs', 'stage6', 's6_r3q1_replay_raw_results', 'human_s0',
    'prequential_uid_map.csv')

_failures = []


def check(name, condition, detail=''):
    status = 'PASS' if condition else 'FAIL'
    print(f'[{status}] {name}' + (f' -- {detail}' if detail else ''))
    if not condition:
        _failures.append(name)


def load_keyframe(index):
    from replay_bridge import _keyframe_to_camera
    path = os.path.join(REPLAY, 'keyframes', f'{index:06d}.npz')
    with np.load(path, allow_pickle=False) as data:
        record = {k: data[k] for k in data.files}
    record['replay_index'] = index
    return record, _keyframe_to_camera(record, index, index)


def test_digest_agrees_with_archived_table():
    if not os.path.isdir(REPLAY):
        check('replay data present', False, f'{REPLAY} missing')
        return
    from utils.image_identity import image_md5_uint8
    from utils.frame_identity_probe import image_md5 as probe_image_md5

    with open(ARCHIVED_UID_MAP, newline='') as f:
        archived = {int(row['replay_index']): row['image_md5']
                    for row in csv.DictReader(f) if row['image_md5']}
    check('archived uid map readable', bool(archived), f'{len(archived)} rows')
    if not archived:
        return

    indices = sorted(archived)[:8]
    mismatches = []
    for index in indices:
        record, cam = load_keyframe(index)
        digest_raw = image_md5_uint8(record['image'])
        digest_probe = probe_image_md5(record['image'])
        digest_camera = cam.image_md5
        expected = archived[index]
        if not (digest_raw == digest_probe == digest_camera == expected):
            mismatches.append((index, expected, digest_raw, digest_probe, digest_camera))
    check('MD5 identical across raw bytes / probe / camera / archived table',
          not mismatches,
          '; '.join(f'idx {i}: archived={e} raw={a} probe={b} cam={c}'
                    for i, e, a, b, c in mismatches[:3]))


def test_prequential_delegate_unchanged():
    """The refactor must not change what utils.prequential_eval hashes to."""
    if not os.path.isdir(REPLAY):
        return
    from utils.prequential_eval import camera_image_md5 as prequential_md5
    _, cam = load_keyframe(0)
    check('prequential_eval delegate returns the canonical digest',
          prequential_md5(cam) == cam.image_md5,
          f'{prequential_md5(cam)} vs {cam.image_md5}')


def test_camera_identity_attributes():
    if not os.path.isdir(REPLAY):
        return
    record, cam = load_keyframe(3)
    check('cam.image_md5 set', bool(getattr(cam, 'image_md5', '')))
    check('cam.frame_uid set', int(getattr(cam, 'frame_uid', -1)) == 3)
    check('cam.odom_header_ts is NaN for pre-T-M1 recordings',
          np.isnan(cam.odom_header_ts), f'{cam.odom_header_ts}')
    check('cam.sync_delta_sec is NaN when odom header is unknown',
          np.isnan(cam.sync_delta_sec), f'{cam.sync_delta_sec}')

    from utils.image_identity import attach_identity

    class _Stub:
        pass

    stub = _Stub()
    stub.uid = 42
    stub.header_ts = 100.25
    attach_identity(stub, image_np=np.zeros((2, 2, 3), np.uint8), odom_header_ts=100.0)
    check('sync_delta_sec = image header - odom header',
          abs(stub.sync_delta_sec - 0.25) < 1e-9, f'{stub.sync_delta_sec}')
    check('frame_uid falls back to uid', int(stub.frame_uid) == 42)


def test_digest_changes_with_pixels():
    from utils.image_identity import image_md5_uint8
    a = np.zeros((4, 4, 3), np.uint8)
    b = a.copy()
    b[1, 1, 0] = 1
    check('digest is pixel-sensitive', image_md5_uint8(a) != image_md5_uint8(b))


def test_frame_lifecycle():
    from utils.frame_lifecycle import FrameLifecycle, FRAME_LIFECYCLE_FIELDS

    class _Cam:
        def __init__(self, uid, md5):
            self.uid, self.frame_uid, self.image_md5 = uid, uid, md5
            self.header_ts = 10.0 + uid
            self.odom_header_ts = float('nan')
            self.sync_delta_sec = float('nan')

    first = _Cam(0, 'a' * 32)
    second = _Cam(1, 'b' * 32)
    holdout = _Cam(2, 'c' * 32)

    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'frame_lifecycle.csv')
        life = FrameLifecycle(path, run_id='unit')
        life.note_entry(first, 8)
        life.note_selected(first, 12)
        life.note_updated(first, 12)
        life.note_selected(first, 13)          # selected but skipped => no update
        life.note_entry(second, 16)
        life.note_updated(second, 17)
        life.note_exit(first, 24, 'evicted')
        life.note_exit(first, 32, 'evicted')   # must not overwrite the first exit
        life.note_holdout(holdout, 24)
        life.note_in_window(second)
        life.flush()

        with open(path, newline='') as f:
            rows = list(csv.DictReader(f))
        header = open(path).readline().strip().split(',')
        check('csv header is run_id + frozen fields',
              header == ['run_id'] + list(FRAME_LIFECYCLE_FIELDS), str(header))
        check('one row per image digest', len(rows) == 3, str(len(rows)))
        by_md5 = {row['image_md5']: row for row in rows}

        r0 = by_md5['a' * 32]
        check('entry/first selection recorded',
              (r0['entry_iter'], r0['first_sel_iter']) == ('8', '12'), str(r0))
        check('selections and updates counted separately',
              (r0['n_selections'], r0['n_updates']) == ('2', '1'), str(r0))
        check('exit recorded once, later exit ignored',
              (r0['exit_iter'], r0['exit_reason']) == ('24', 'evicted'), str(r0))
        r1 = by_md5['b' * 32]
        check('in-window frame keeps exit_iter -1',
              (r1['exit_iter'], r1['exit_reason']) == ('-1', 'in_window_at_end'), str(r1))
        r2 = by_md5['c' * 32]
        check('holdout never enters the window and is never trained',
              (r2['split'], r2['entry_iter'], r2['n_updates']) == ('test', '-1', '0'),
              str(r2))

        # A camera without a digest must be ignored rather than crash the loop.
        class _NoDigest:
            uid = 9
        life.note_selected(_NoDigest(), 40)
        check('camera without a digest is skipped', life.n_frames() == 3)


def main():
    tests = [test_digest_agrees_with_archived_table,
             test_prequential_delegate_unchanged,
             test_camera_identity_attributes,
             test_digest_changes_with_pixels,
             test_frame_lifecycle]
    for test in tests:
        try:
            test()
        except Exception as exc:
            import traceback
            traceback.print_exc()
            check(f'{test.__name__} raised', False, repr(exc))
    print('\n%d check(s) failed.' % len(_failures))
    return 1 if _failures else 0


if __name__ == '__main__':
    sys.exit(main())
