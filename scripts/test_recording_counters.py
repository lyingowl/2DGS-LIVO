"""T0 regression tests (CPU-only, no ROS master / CUDA required).

Covers the two recorder-side defects identified in
docs/stage1/run002_cloud_truncation_rootcause.md:

  1. Record-before-filter: ReplayRecorder must receive clouds whose point
     count is below PointCloudProvider's min_new_points. In run_002 the
     filter ran BEFORE save_pointcloud, so sub-threshold scans were silently
     excluded from the recording (evidence: recorded count minimum == exactly
     the 100-point threshold).

  2. Bridge counters: pc_callback must count received / enqueued /
     dropped-queue-full / invalid messages instead of silently dropping when
     pointcloud_queue is full.

Also exercises the exception-hardened ingest loop: a cloud that makes
processing raise must not kill the ingestion thread.

Run: python scripts/test_recording_counters.py
"""
import queue
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import numpy as np


def _silence_rospy_logging():
    """No-op rospy logging so tests run without a ROS master."""
    import rospy
    for name in ('loginfo', 'loginfo_throttle', 'logwarn', 'logwarn_throttle',
                 'logdebug', 'logdebug_throttle', 'logerr', 'logerr_throttle'):
        setattr(rospy, name, lambda *a, **k: None)


def _make_pc_data(count, ts=100.0):
    return {
        'xyz': np.random.rand(count, 3).astype(np.float32),
        'rgb': np.full((count, 3), 0.5, dtype=np.float32),
        'normals': np.zeros((count, 3), dtype=np.float32),
        'count': count,
        'ts': ts,
        'header_ts': ts,
        'recv_ts': ts,
    }


def test_record_before_min_new_points_filter():
    """A 5-point cloud must be saved by the recorder even with min_new_points=100,
    then skipped for training; a crashing cloud must not kill the thread."""
    _silence_rospy_logging()
    from scene import PointCloudProvider
    from replay_bridge import ReplayRecorder

    tmp = tempfile.mkdtemp(prefix='t0_rec_test_')
    rec = ReplayRecorder(tmp)
    q = queue.Queue()
    provider = PointCloudProvider(
        pointcloud_queue=q,
        gaussians=None,          # any bootstrap attempt will raise -> exercises hardening
        gaussians_lock=threading.Lock(),
        cameras_extent_fn=lambda: 5.0,
        opt=None,
        min_new_points=100,
        recorder=rec,
    )

    tiny1 = _make_pc_data(5, ts=100.0)      # below threshold: must be recorded AND skipped
    big = _make_pc_data(500, ts=101.0)      # above threshold: reaches bootstrap -> raises (gaussians=None)
    tiny2 = _make_pc_data(7, ts=102.0)      # proves the thread survived the exception

    for d in (tiny1, big, tiny2):
        q.put(d)

    deadline = time.time() + 10.0
    while time.time() < deadline:
        if provider._stats['dequeued'] >= 3 and provider._stats.get('last_error'):
            break
        time.sleep(0.05)
    time.sleep(0.5)  # allow save threads to finish writes
    provider.shutdown()

    s = provider._stats
    assert s['dequeued'] == 3, f"dequeued={s['dequeued']} != 3"
    assert s['saved_to_recorder'] == 3, \
        f"recorder saw {s['saved_to_recorder']} clouds, expected 3 (record-before-filter broken)"
    assert s['skipped_tiny'] == 2, f"skipped_tiny={s['skipped_tiny']} != 2"
    assert 'last_error' in s and 'gaussians' in s.get('last_error', ''), \
        "big-cloud failure was not captured in stats['last_error']"

    pcs = sorted(Path(tmp, 'pointclouds').glob('*.npz'))
    assert len(pcs) == 3, f"expected 3 recorded clouds, found {len(pcs)}"
    counts = []
    for p in pcs:
        with np.load(p, allow_pickle=False) as z:
            counts.append(int(z['count']))
    assert counts == [5, 500, 7], f"recorded counts wrong: {counts}"
    print('PASS test_record_before_min_new_points_filter')


def _make_pc_msg_stub(n_points=4, point_step=16, fields=('x', 'y', 'z'), ts=123.5):
    data = bytearray(n_points * point_step)
    if n_points > 0 and point_step >= 12:
        arr = np.frombuffer(data, dtype=np.uint8).reshape(n_points, point_step)
        xyz = np.arange(n_points * 3, dtype=np.float32).reshape(n_points, 3)
        arr[:, 0:12] = xyz.view(np.uint8).reshape(n_points, 12)
    return SimpleNamespace(
        point_step=point_step,
        data=bytes(data),
        width=n_points,
        height=1,
        fields=[SimpleNamespace(name=f, offset=i * 4) for i, f in enumerate(fields)],
        header=SimpleNamespace(stamp=SimpleNamespace(to_sec=lambda: ts)),
    )


def test_bridge_pc_counters():
    """pc_callback must count enqueued vs dropped-queue-full vs invalid messages."""
    _silence_rospy_logging()
    import ros_bridge
    import rospy
    rospy.Time = SimpleNamespace(now=lambda: SimpleNamespace(to_sec=lambda: 1000.0))

    bridge = ros_bridge.SLAMDataBridge.__new__(ros_bridge.SLAMDataBridge)
    bridge._verbose_logs = False
    bridge.pointcloud_queue = queue.Queue(maxsize=1)
    bridge._pc_cache = []                    # attrs normally created in __init__
    import threading as _th
    bridge._pc_cache_lock = _th.Lock()
    bridge._pc_cache_maxlen = 30
    bridge._init_pc_stats()

    ok_msg = _make_pc_msg_stub()
    bridge.pc_callback(ok_msg)
    assert bridge._pc_stats['received'] == 1
    assert bridge._pc_stats['enqueued'] == 1
    assert bridge.pointcloud_queue.qsize() == 1

    # queue now full: this message must be counted as dropped, not queued
    bridge.pc_callback(_make_pc_msg_stub(ts=124.0))
    assert bridge._pc_stats['dropped_queue_full'] == 1, bridge._pc_stats
    assert bridge.pointcloud_queue.qsize() == 1
    assert bridge._pc_stats['enqueued'] == 1

    bridge.pc_callback(_make_pc_msg_stub(point_step=0))
    assert bridge._pc_stats['invalid_empty'] == 1

    bridge.pc_callback(_make_pc_msg_stub(fields=('x', 'y')))
    assert bridge._pc_stats['missing_fields'] == 1

    summary = bridge.pc_stats_summary()
    assert 'drop_full=1' in summary and 'recv=4' in summary
    print('PASS test_bridge_pc_counters')


def test_bridge_keyframe_counters():
    """[T-M4] sync_callback must count every hand-off attempt and split it into
    enqueued vs dropped-queue-full.

    The real-time gate of the T-M4 live arms reads these cumulative counters out of
    fps_log.csv: the per-drop ROS warning is throttled to 1/s, so log lines alone
    cannot say how many frames fell behind.  A queue-full drop must be counted, not
    silently swallowed.
    """
    _silence_rospy_logging()
    import ros_bridge
    import threading as _th

    bridge = ros_bridge.SLAMDataBridge.__new__(ros_bridge.SLAMDataBridge)
    bridge._first_image_logged = True
    bridge._verbose_logs = False
    bridge.image_topic = '/rgb_img'
    bridge.time_alignment_mode = 'header'
    bridge.time_offset_sec = 0.0
    bridge.img_to_numpy = lambda msg: np.zeros((2, 2, 3), dtype=np.uint8)
    bridge.odom_to_matrix = lambda msg: np.eye(4)
    bridge.keyframe_queue = queue.Queue(maxsize=1)
    bridge._kf_lock = _th.Lock()
    bridge._init_kf_stats()

    def _msgs(ts):
        header = SimpleNamespace(stamp=SimpleNamespace(to_sec=lambda: ts), frame_id='camera')
        img = SimpleNamespace(header=header, width=2, height=2, encoding='rgb8', step=6)
        return img, SimpleNamespace(header=header, pose=[1, 0, 0, 0, 0, 0, 0])

    bridge.sync_callback(*_msgs(10.0))
    assert bridge.kf_stats() == {'offered': 1, 'enqueued': 1,
                                 'dropped_queue_full': 0, 'queue_size': 1}, bridge.kf_stats()

    # Queue is full now: this frame must land in dropped_queue_full, not vanish.
    bridge.sync_callback(*_msgs(10.1))
    s = bridge.kf_stats()
    assert s['dropped_queue_full'] == 1 and s['enqueued'] == 1 and s['offered'] == 2, s

    bridge.sync_callback(*_msgs(10.2))
    s = bridge.kf_stats()
    assert s['dropped_queue_full'] == 2, s
    assert 'kf_drop_full=2' in bridge.kf_stats_summary(), bridge.kf_stats_summary()

    # Draining the queue must restore the enqueue path (no stale "always dropping").
    bridge.keyframe_queue.get()
    bridge.sync_callback(*_msgs(10.3))
    s = bridge.kf_stats()
    assert s == {'offered': 4, 'enqueued': 2, 'dropped_queue_full': 2, 'queue_size': 1}, s
    print('PASS test_bridge_keyframe_counters')


if __name__ == '__main__':
    test_record_before_min_new_points_filter()
    test_bridge_pc_counters()
    test_bridge_keyframe_counters()
    print('ALL T0 RECORDING COUNTER TESTS PASSED')
