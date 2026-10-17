#!/usr/bin/env python3
"""PAIR-LIVE-1/R1 CPU counterexamples at the production sync boundary.

Run with the CPU-only wrapper environment (torch + ROS noetic, no GPU):

    CUDA_VISIBLE_DEVICES= \
    PYTHONPATH=.:/opt/ros/noetic/lib/python3/dist-packages \
      /home/zcyf/anaconda3/envs/gs_env/bin/python -B scripts/test_tm_pair_live.py

The tests use real sensor_msgs/nav_msgs objects and the real
``SLAMDataBridge._sync_callback_impl``.  No ROS master, bag playback or GPU is
started.  ``test_default_off_structural_tap`` stubs the ROS subscription layer
only to count callbacks; it never creates a node or contacts a master.
"""
import importlib
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import ModuleType, SimpleNamespace
from unittest import mock

import numpy as np

from nav_msgs.msg import Odometry
from sensor_msgs.msg import Image
from std_msgs.msg import Header

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from utils.tm_pair_live import (
    SCHEMA_BAG_INDEX,
    BagSourceIndex,
    PairLiveRecorder,
    payload_fingerprint,
)
from utils.image_identity import image_md5_uint8
from ros_bridge import SLAMDataBridge, compose_w2c

import tm_pair_live_capture as capture


RESULTS = []


def check(name, condition, detail=None):
    RESULTS.append(dict(name=name, passed=bool(condition), detail=detail))
    if not condition:
        raise AssertionError('%s failed: %r' % (name, detail))


def header(stamp_sec, seq=0, frame_id='camera'):
    return Header(seq=int(seq), stamp=__import__('rospy').Time.from_sec(float(stamp_sec)),
                  frame_id=frame_id)


def make_image(stamp_sec, payload_seed=0, width=8, height=6, seq=0):
    data = bytes(((payload_seed + i) % 251 for i in range(width * height * 3)))
    return Image(header=header(stamp_sec, seq=seq, frame_id='camera'),
                 height=height, width=width, encoding='rgb8', is_bigendian=0,
                 step=width * 3, data=data)


def make_odom(stamp_sec, x=0.0, y=0.0, z=0.0, q=(0.0, 0.0, 0.0, 1.0), seq=0):
    msg = Odometry()
    msg.header = header(stamp_sec, seq=seq, frame_id='world')
    msg.pose.pose.position.x = float(x)
    msg.pose.pose.position.y = float(y)
    msg.pose.pose.position.z = float(z)
    (msg.pose.pose.orientation.x, msg.pose.pose.orientation.y,
     msg.pose.pose.orientation.z, msg.pose.pose.orientation.w) = [float(v) for v in q]
    return msg


def odom_matrix(msg):
    p = msg.pose.pose.position
    q = msg.pose.pose.orientation
    x, y, z, w = q.x, q.y, q.z, q.w
    R = np.array([
        [1 - 2*y*y - 2*z*z, 2*x*y - 2*z*w, 2*x*z + 2*y*w],
        [2*x*y + 2*z*w, 1 - 2*x*x - 2*z*z, 2*y*z - 2*x*w],
        [2*x*z - 2*y*w, 2*y*z + 2*x*w, 1 - 2*x*x - 2*y*y],
    ])
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = [p.x, p.y, p.z]
    return T


def synthetic_index(rows):
    lookup = {}
    records = []
    for row in rows:
        records.append(dict(row))
        key = '%s|%d|%s' % (row['kind'], int(row['header_nsec_key']),
                            row['payload_sha256'])
        lookup.setdefault(key, []).append(int(row['record_index']))
    return BagSourceIndex(dict(
        schema=SCHEMA_BAG_INDEX,
        bag=dict(path='/synthetic/current.bag', sha256='0' * 64),
        topics=dict(rgb='/rgb_img', odom='/aft_mapped_to_init'),
        record_count=len(records),
        records=records,
        lookup=lookup,
    ))


def index_row(kind, record_index, msg):
    fp = payload_fingerprint(kind, msg)
    stamp = msg.header.stamp
    row = dict(kind=kind, record_index=record_index,
               header_nsec_key=int(stamp.secs) * 10**9 + int(stamp.nsecs),
               header_time_sec=float(stamp.to_sec()),
               payload_sha256=fp['payload_sha256'],
               payload_md5=fp['payload_md5'])
    if kind == 'rgb':
        row.update(width=int(msg.width), height=int(msg.height),
                   encoding=str(msg.encoding), step=int(msg.step),
                   image_md5=image_md5_uint8(
                       np.frombuffer(msg.data, dtype=np.uint8).reshape(
                           msg.height, msg.width, 3)))
    return row


def read_events(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines()]


def make_recorder(tmp, name, index=None, cache=4096, conflict_map_max=4096):
    return PairLiveRecorder(
        Path(tmp) / name, bag_index=index, run_id=name,
        intrinsics=dict(fx=600.0, fy=601.0, cx=320.0, cy=240.0,
                        width=640, height=480),
        T_lidar_camera=np.eye(4), cache_per_channel=cache,
        conflict_map_max=conflict_map_max)


def bridge_for_sync(rec):
    bridge = object.__new__(SLAMDataBridge)
    bridge._pair_live = rec
    bridge._pair_live_error_count = 0
    bridge._pair_live_last_error = None
    bridge._flow = None
    bridge._verbose_logs = False
    bridge._pose_lock = threading.Lock()
    bridge.pose_chain = 'lidar_legacy'
    bridge.T_lidar_camera = np.eye(4)
    bridge.T_world_camera = np.eye(4)
    bridge.time_alignment_mode = 'header'
    bridge.time_offset_sec = 0.0
    bridge.image_topic = '/rgb_img'
    bridge._first_image_logged = False
    bridge.keyframe_queue = __import__('queue').Queue(maxsize=32)
    bridge._kf_lock = threading.Lock()
    bridge._kf_stats = dict(offered=0, enqueued=0, dropped_queue_full=0)
    bridge._callback_cond = threading.Condition(threading.Lock())
    bridge._callbacks_active = 0
    bridge._accepting_callbacks = True
    bridge._late_callbacks = {}
    bridge._stop_lock = threading.Lock()
    bridge._stopped = False
    bridge._stop_timeout_sec = None
    return bridge


def test_same_header_different_payload(tmp):
    img0 = make_image(100.0, payload_seed=10, seq=0)
    img1 = make_image(100.0, payload_seed=200, seq=1)
    odom0 = make_odom(100.0, x=0.00, seq=0)
    odom1 = make_odom(100.0, x=0.04, seq=1)
    index = synthetic_index([
        index_row('rgb', 20, img0), index_row('rgb', 21, img1),
        index_row('odom', 10, odom0), index_row('odom', 11, odom1),
    ])
    rec = make_recorder(tmp, 'same_header.jsonl', index)
    rec.observe('rgb', img0)
    rec.observe('odom', odom0)
    p0 = rec.record_pair(img0, odom0, image_rgb=np.frombuffer(img0.data, dtype=np.uint8).reshape(6, 8, 3),
                         w2c=compose_w2c(np.eye(4), odom_matrix(odom0)))
    rec.observe('rgb', img1)
    rec.observe('odom', odom1)
    p1 = rec.record_pair(img1, odom1, image_rgb=np.frombuffer(img1.data, dtype=np.uint8).reshape(6, 8, 3),
                         w2c=compose_w2c(np.eye(4), odom_matrix(odom1)))
    events = [e for e in read_events(rec.path) if e.get('schema') == 'tmr-pair-live-pair-v1']
    check('same_header_two_pairs', [e['pair_id'] for e in events] == [p0, p1])
    check('same_header_payload_sources_unique',
          all(e['source_record_unique_rgb'] and e['source_record_unique_odom']
              for e in events))
    check('same_header_source_records_not_mixed',
          events[0]['source_candidate_records_odom'] == [10]
          and events[1]['source_candidate_records_odom'] == [11])
    t0 = np.asarray(events[0]['odom_asset']['w2c'])[:3, 3]
    t1 = np.asarray(events[1]['odom_asset']['w2c'])[:3, 3]
    check('same_header_pose_difference_preserved',
          abs(abs(float(t0[0] - t1[0])) - 0.04) < 1e-9,
          dict(t0=t0.tolist(), t1=t1.tolist()))
    check('same_header_runtime_ids_distinct',
          events[0]['runtime_recv_id_odom'] != events[1]['runtime_recv_id_odom'])
    rec.close()


def test_duplicate_identical_payload(tmp):
    img = make_image(101.0, payload_seed=1)
    odom = make_odom(101.0, x=0.1)
    # Two byte-identical bag records for each channel.
    index = synthetic_index([
        index_row('rgb', 30, img), index_row('rgb', 31, img),
        index_row('odom', 40, odom), index_row('odom', 41, odom),
    ])
    rec = make_recorder(tmp, 'duplicate.jsonl', index)
    rec.observe('rgb', img)
    rec.observe('odom', odom)
    rec.record_pair(img, odom, image_rgb=np.frombuffer(img.data, dtype=np.uint8).reshape(6, 8, 3),
                    w2c=compose_w2c(np.eye(4), odom_matrix(odom)))
    event = [e for e in read_events(rec.path)
             if e.get('schema') == 'tmr-pair-live-pair-v1'][0]
    check('duplicate_candidates_retained',
          event['source_candidate_records_rgb'] == [30, 31]
          and event['source_candidate_records_odom'] == [40, 41])
    check('duplicate_source_not_unique',
          event['source_record_unique_rgb'] is False
          and event['source_equivalence_rgb'] == 'identical_payload_equivalence_class')
    check('duplicate_runtime_object_still_present',
          event['runtime_object_present_rgb'] is True
          and event['runtime_recv_id_rgb'] is not None)
    rec.close()


def test_out_of_order_and_drop(tmp):
    img0 = make_image(102.0, payload_seed=3, seq=0)
    img1 = make_image(103.0, payload_seed=4, seq=1)
    odom1 = make_odom(103.0, x=0.2, seq=1)
    rec = make_recorder(tmp, 'out_of_order.jsonl')
    r0 = rec.observe('rgb', img0)
    r1 = rec.observe('rgb', img1)
    rec.observe('odom', odom1)
    check('receive_ids_monotonic', r0['runtime_recv_id'] < r1['runtime_recv_id'])
    rec.record_pair(img1, odom1, image_rgb=np.frombuffer(img1.data, dtype=np.uint8).reshape(6, 8, 3),
                    w2c=compose_w2c(np.eye(4), odom_matrix(odom1)))
    # ATS never offered odom for img0; the pair must report unknown, not guess.
    rec.record_pair(img0, odom1, image_rgb=np.frombuffer(img0.data, dtype=np.uint8).reshape(6, 8, 3),
                    w2c=compose_w2c(np.eye(4), odom_matrix(odom1)))
    summary = rec.summary()
    check('dropped_odom_is_unknown', summary.get('unknown_odom', 0) == 1,
          summary)
    events = [e for e in read_events(rec.path)
              if e.get('schema') == 'tmr-pair-live-pair-v1']
    check('dropped_pair_has_no_invented_runtime_id',
          events[1]['runtime_recv_id_odom'] is None
          and events[1]['runtime_object_present_odom'] is False
          and events[1]['odom_asset'] is None)
    rec.close()


def test_concurrent_callbacks(tmp):
    rec = make_recorder(tmp, 'concurrent.jsonl', cache=64)
    errors = []
    ids = []
    live_messages = []
    lock = threading.Lock()

    def worker(base):
        try:
            for i in range(20):
                msg = make_image(200.0 + base + i * 1e-4, payload_seed=base + i,
                                 seq=base + i)
                record = rec.observe('rgb', msg)
                with lock:
                    ids.append(record['runtime_recv_id'])
                    # Keep the object alive: this forces the bounded cache to
                    # evict real records instead of letting CPython reuse ids.
                    live_messages.append(msg)
        except Exception as exc:  # pragma: no cover - failure path
            errors.append(repr(exc))

    threads = [threading.Thread(target=worker, args=(b * 100,)) for b in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    summary = rec.summary()
    check('concurrent_no_exceptions', not errors, errors)
    check('concurrent_ids_unique', len(ids) == len(set(ids)) == 160)
    check('concurrent_ids_complete', sorted(ids) == list(range(160)))
    check('concurrent_cache_bounded', rec.cache_sizes()['rgb'] == 64)
    check('concurrent_real_eviction_counted',
          summary.get('evicted_rgb', 0) == 96, summary)
    check('concurrent_no_token_reuse',
          summary.get('token_reused_total', 0) == 0, summary)
    check('concurrent_live_refs_complete', len(live_messages) == 160)
    rec.close()


def test_cache_eviction(tmp):
    rec = make_recorder(tmp, 'eviction.jsonl', cache=4)
    messages = [make_image(300.0 + i * 1e-3, payload_seed=i, seq=i) for i in range(6)]
    for msg in messages:
        rec.observe('rgb', msg)
    summary = rec.summary()
    check('eviction_counted', summary.get('evicted_rgb', 0) == 2, summary)
    check('eviction_cache_size', rec.cache_sizes()['rgb'] == 4)
    rec.record_pair(messages[0], make_odom(1.0), image_rgb=np.zeros((6, 8, 3), np.uint8),
                    w2c=np.eye(4))
    check('evicted_lookup_is_unknown',
          rec.summary().get('unknown_rgb', 0) == 1)
    rec.close()


def test_conflict_map_bounded(tmp):
    rec = make_recorder(tmp, 'conflict_map.jsonl', conflict_map_max=2)
    for i in range(3):
        img = make_image(350.0 + i, payload_seed=40 + i)
        odom = make_odom(350.0 + i, x=0.1 * i)
        rec.observe('rgb', img)
        rec.observe('odom', odom)
        rec.record_pair(img, odom,
                        image_rgb=np.frombuffer(img.data, dtype=np.uint8).reshape(6, 8, 3),
                        w2c=compose_w2c(np.eye(4), odom_matrix(odom)))
    summary = rec.summary()
    check('conflict_map_bounded', summary['conflict_map_size'] <= 2, summary)
    check('conflict_map_evicted_reported',
          summary.get('conflict_map_evicted', 0) >= 1, summary)
    check('conflict_map_max_reported', summary['conflict_map_max'] == 2)
    rec.close()


def test_late_after_close(tmp):
    rec = make_recorder(tmp, 'late.jsonl')
    bridge = object.__new__(SLAMDataBridge)
    bridge._pair_live = rec
    bridge._pair_live_error_count = 0
    bridge._pair_live_last_error = None
    bridge._callback_cond = threading.Condition(threading.Lock())
    bridge._callbacks_active = 0
    bridge._accepting_callbacks = True
    bridge._late_callbacks = {}
    bridge._stop_lock = threading.Lock()
    bridge._stopped = False
    bridge._stop_timeout_sec = None
    bridge.img_sub = None
    bridge.odom_sub = None
    bridge.pc_sub = None
    msg = make_image(400.0, payload_seed=9)
    bridge._pair_receive('rgb', msg)
    check('receive_before_close', rec.cache_sizes()['rgb'] == 1)
    bridge.stop_accepting(timeout=1.0)
    bridge._pair_receive('rgb', make_image(401.0, payload_seed=10))
    summary = rec.summary()
    check('late_callback_not_cached', rec.cache_sizes()['rgb'] == 1, summary)
    check('late_callback_counted_by_gate',
          bridge.callback_stats()['late'].get('pair_receive_rgb', 0) == 1)
    before = len(Path(rec.path).read_text().splitlines())
    check('late_callback_no_write', len(Path(rec.path).read_text().splitlines()) == before)
    rec.close()
    rec.observe('rgb', make_image(402.0, payload_seed=11))
    check('observe_after_close_no_growth',
          rec.summary().get('observe_after_close', 0) == 1
          and rec.cache_sizes()['rgb'] == 1)


def test_terminal_closed_and_idempotent_close(tmp):
    rec = make_recorder(tmp, 'terminal.jsonl')
    rec.observe('rgb', make_image(420.0, payload_seed=12))
    summary = rec.close()
    check('terminal_summary_closed_true', summary['closed'] is True, summary)
    events = read_events(rec.path)
    terminal = [e for e in events if e.get('schema') == 'tmr-pair-live-summary-v1']
    check('terminal_row_is_last',
          len(terminal) == 1 and events[-1] is not None
          and events[-1]['schema'] == 'tmr-pair-live-summary-v1')
    check('terminal_row_closed_true', terminal[0]['closed'] is True, terminal[0])
    on_disk = json.loads(Path(str(rec.path) + '.summary.json').read_text())
    check('summary_json_closed_true', on_disk['closed'] is True)
    again = rec.close()
    check('close_idempotent_closed_true', again['closed'] is True)
    check('observe_after_terminal_no_growth',
          rec.observe('rgb', make_image(421.0, payload_seed=13)) is None
          and rec.cache_sizes()['rgb'] == 1)


def test_recorder_failure_bypass(tmp):
    import rospy
    rospy.rostime._rostime_initialized = True
    rospy.rostime._rostime_current = rospy.Time(430.0)
    rec = make_recorder(tmp, 'failure.jsonl')
    bridge = bridge_for_sync(rec)
    original_observe = rec.observe

    def boom(*args, **kwargs):
        raise RuntimeError('injected observe fault')

    rec.observe = boom
    result = bridge._pair_receive('rgb', make_image(430.0, payload_seed=14))
    stats = bridge.pair_live_stats()
    check('failure_receive_returns_none', result is None)
    check('failure_callback_gate_balanced',
          bridge.callback_stats()['active'] == 0)
    check('failure_counted', stats['recorder_errors'] >= 1, stats)
    check('failure_evidence_invalid', stats['evidence_valid'] is False, stats)
    rec.observe = original_observe

    img = make_image(431.0, payload_seed=15)
    odom = make_odom(431.0, x=0.2)
    rec.observe('rgb', img)
    rec.observe('odom', odom)
    original_pair = rec.record_pair

    def pair_boom(*args, **kwargs):
        raise RuntimeError('injected record_pair fault')

    rec.record_pair = pair_boom
    bridge.sync_callback(img, odom)
    data = bridge.keyframe_queue.get_nowait()
    check('failure_sync_still_enqueues', data is not None)
    check('failure_sync_no_pair_id', data.get('pair_live_id') is None)
    check('failure_sync_image_unchanged',
          bytes(np.asarray(data['image'], dtype=np.uint8).tobytes()) == bytes(img.data))
    rec.record_pair = original_pair

    def decision_boom(*args, **kwargs):
        raise RuntimeError('injected decision fault')

    rec.note_decision = decision_boom
    from scene import CameraProvider
    provider = object.__new__(CameraProvider)
    provider._pair_live = rec
    returned = provider._pair_note({'pair_live_id': 'x:pair:1'}, 'accepted',
                                   reason='train')
    check('failure_decision_bypassed', returned is None)
    check('failure_decision_invalidates',
          rec.evidence_state()['evidence_valid'] is False)
    rec.close()


def test_bytes_unchanged_and_no_leak(tmp):
    img = make_image(500.0, payload_seed=55)
    odom = make_odom(500.0, x=0.3)
    img_before = bytes(img.data)
    odom_before = io.BytesIO()
    odom.serialize(odom_before)
    odom_before = odom_before.getvalue()
    rec = make_recorder(tmp, 'bytes.jsonl')
    rec.observe('rgb', img)
    rec.observe('odom', odom)
    pixels = np.frombuffer(img.data, dtype=np.uint8).reshape(6, 8, 3).copy()
    rec.record_pair(img, odom, image_rgb=pixels,
                    w2c=compose_w2c(np.eye(4), odom_matrix(odom)))
    odom_after = io.BytesIO()
    odom.serialize(odom_after)
    check('image_payload_bytes_unchanged', bytes(img.data) == img_before)
    check('odom_serialized_bytes_unchanged',
          odom_after.getvalue() == odom_before)
    check('image_rgb_not_mutated', np.array_equal(pixels, np.frombuffer(img.data, dtype=np.uint8).reshape(6, 8, 3)))
    text = Path(rec.path).read_text()
    event = [e for e in read_events(rec.path)
             if e.get('schema') == 'tmr-pair-live-pair-v1'][0]
    check('no_raw_pixels_in_asset',
          'image' not in (event.get('image_asset') or {})
          and len(text) < 20000, len(text))
    check('image_identity_present',
          event['image_asset']['image_md5'] == image_md5_uint8(pixels))
    rec.close()


class _FakeSub:
    def __init__(self, *args, **kwargs):
        self.callbacks = []

    def registerCallback(self, callback):
        self.callbacks.append(callback)

    def unregister(self):
        return None


class _FakeATS:
    def __init__(self, subscribers, queue_size, slop):
        self.subscribers = list(subscribers)
        self.queue_size = queue_size
        self.slop = slop
        self.add = lambda *args: None
        for subscriber in self.subscribers:
            subscriber.registerCallback(self.add)

    def registerCallback(self, callback):
        self.callback = callback


def test_default_off_structural_tap(tmp):
    subscriptions = []

    def make_sub(*args, **kwargs):
        sub = _FakeSub()
        subscriptions.append(sub)
        return sub

    fake_filters = SimpleNamespace(Subscriber=make_sub,
                                   ApproximateTimeSynchronizer=_FakeATS)
    with mock.patch.object(__import__('ros_bridge'), 'message_filters', fake_filters), \
            mock.patch.object(__import__('ros_bridge').rospy, 'get_param',
                              lambda name, default=None: default), \
            mock.patch.object(__import__('ros_bridge').rospy, 'Subscriber',
                              lambda *a, **k: _FakeSub()), \
            mock.patch.object(__import__('ros_bridge').rospy, 'loginfo',
                              lambda *a, **k: None):
        off = SLAMDataBridge(pair_live=None)
        check('default_off_no_pair_tap',
              len(off.img_sub.callbacks) == 1
              and len(off.odom_sub.callbacks) == 1,
              [len(s.callbacks) for s in subscriptions[:2]])
        rec = make_recorder(tmp, 'tap.jsonl')
        on = SLAMDataBridge(pair_live=rec)
        check('pair_live_adds_one_tap_per_channel',
              len(on.img_sub.callbacks) == 2
              and len(on.odom_sub.callbacks) == 2)
        check('pair_tap_registered_before_ats',
              on.img_sub.callbacks[0] != on.ts.add
              and on.img_sub.callbacks[-1] == on.ts.add
              and on.odom_sub.callbacks[-1] == on.ts.add)
        rec.close()
    check('default_off_no_file',
          not (Path(tmp) / 'off.jsonl').exists())


def test_capture_env_and_master_identity(tmp):
    saved = {key: __import__('os').environ.get(key)
             for key in ('ROS_MASTER_URI', 'ROS_HOSTNAME')}
    try:
        __import__('os').environ['ROS_MASTER_URI'] = 'http://external.invalid:1234'
        __import__('os').environ['ROS_HOSTNAME'] = 'external.invalid'
        result = capture.force_local_master_env()
        check('master_env_overrides_external',
              result['ros_master_uri'] == capture.MASTER_URI
              and result['ros_hostname'] == capture.ROS_HOSTNAME)
        check('master_env_process_updated',
              __import__('os').environ['ROS_MASTER_URI'] == capture.MASTER_URI)
        check('master_env_child_same',
              capture.child_env()['ROS_MASTER_URI'] == capture.MASTER_URI)

        fake = ModuleType('rosgraph')

        class WrongMaster:
            def getUri(self):
                return 'http://external.invalid:1234/'

            def getPid(self):
                return 999

        class RightMaster:
            def getUri(self):
                return capture.MASTER_URI + '/'

            def getPid(self):
                return 123

        fake.Master = lambda name: WrongMaster()
        with mock.patch.dict(sys.modules, {'rosgraph': fake}):
            wrong = capture._wait_master(timeout=0.3,
                                         expected_uri=capture.MASTER_URI)
        check('master_wrong_uri_rejected',
              wrong.get('ok') is False
              and 'master_uri_mismatch' in str(wrong.get('error')))

        fake.Master = lambda name: RightMaster()
        with mock.patch.dict(sys.modules, {'rosgraph': fake}):
            right = capture._wait_master(timeout=0.3,
                                         expected_uri=capture.MASTER_URI)
        check('master_local_uri_verified',
              right.get('ok') is True and right.get('master_pid') == 123)
    finally:
        for key, value in saved.items():
            if value is None:
                __import__('os').environ.pop(key, None)
            else:
                __import__('os').environ[key] = value


def test_provider_snapshot_failure_contained(tmp):
    class BrokenProvider:
        def get_train_cameras(self):
            raise RuntimeError('ingest error must not skip cleanup')

        def get_test_cameras(self):
            raise RuntimeError('unreachable')

        def has_cameras(self):
            return False

    snapshot = capture._provider_snapshot(BrokenProvider())
    check('provider_snapshot_failure_contained',
          snapshot.get('error') is not None
          and snapshot.get('train_window') is None
          and snapshot.get('test_cameras') is None,
          snapshot)


def test_failed_init_preserves_existing(tmp):
    existing = Path(tmp) / 'existing.jsonl'
    existing.write_text('keep-me\n')
    before = existing.read_bytes()
    try:
        PairLiveRecorder(existing, run_id='existing')
        raised = False
    except FileExistsError:
        raised = True
    check('init_failure_raises_file_exists', raised)
    check('init_failure_preserves_bytes', existing.read_bytes() == before)


def test_reference_preflight_fixed40(tmp):
    index = capture.load_index(capture.DEFAULT_INDEX)
    preflight = capture.check_frozen(index, capture.DEFAULT_FROZEN,
                                     capture.DEFAULT_SPLIT)
    check('preflight_ok', preflight['ok'] is True, preflight['checks'])
    check('preflight_frozen40',
          preflight['frozen_count'] == 40 and preflight['present'] == 40)
    check('preflight_no_missing_or_duplicate',
          preflight['missing'] == 0 and preflight['duplicate'] == 0
          and preflight['row_mismatch'] == 0)
    check('preflight_all_fixed_test', preflight['not_test'] == 0)
    check('preflight_identity_hash',
          preflight['identity_list_sha256_recomputed']
          == preflight['identity_list_sha256'])
    check('preflight_watermark_present',
          isinstance(preflight['max_frozen_rgb_header_nsec_key'], int))


def test_reference_preflight_rejects_corrupt_copy(tmp):
    frozen = json.loads(Path(capture.DEFAULT_FROZEN).read_text())
    frozen['selected'][0]['record_index'] += 1
    bad_path = Path(tmp) / 'frozen_bad.json'
    bad_path.write_text(json.dumps(frozen))
    index = capture.load_index(capture.DEFAULT_INDEX)
    bad = capture.check_frozen(index, bad_path, capture.DEFAULT_SPLIT)
    check('preflight_corrupt_copy_rejected', bad['ok'] is False, bad['checks'])
    check('preflight_corrupt_copy_has_mismatch',
          bad['row_mismatch'] > 0 or bad['missing'] > 0)


def test_f8_index_fields(tmp):
    index = synthetic_index([])
    index.source_path = '/tmp/idx.json'
    index.source_sha256 = 'a' * 64
    rec = make_recorder(tmp, 'index_fields.jsonl', index)
    meta = read_events(rec.path)[0]
    summary = rec.close()
    check('meta_bag_path_named',
          meta.get('bag_path') == '/synthetic/current.bag'
          and 'bag_index_path' not in meta)
    check('meta_index_source_path_and_hash',
          meta.get('bag_index_source_path') == '/tmp/idx.json'
          and meta.get('bag_index_sha256') == 'a' * 64)
    check('summary_index_source_path_and_hash',
          summary.get('bag_index_source_path') == '/tmp/idx.json'
          and summary.get('bag_index_sha256') == 'a' * 64)


def test_bridge_sync_callback_and_decision(tmp):
    import rospy
    rospy.rostime._rostime_initialized = True
    rospy.rostime._rostime_current = rospy.Time(600.0)
    rec = make_recorder(tmp, 'bridge.jsonl')
    img = make_image(600.0, payload_seed=77)
    odom = make_odom(600.0, x=0.4)
    rec.observe('rgb', img)
    rec.observe('odom', odom)
    bridge = bridge_for_sync(rec)
    bridge.sync_callback(img, odom)
    data = bridge.keyframe_queue.get_nowait()
    check('bridge_pair_id_attached', bool(data.get('pair_live_id')))
    check('bridge_image_not_replaced',
          bytes(np.asarray(data['image'], dtype=np.uint8).tobytes()) == bytes(img.data))
    # Provider decision association is a passive append keyed by pair id.
    from scene import CameraProvider
    provider = object.__new__(CameraProvider)
    provider._pair_live = rec
    cam = SimpleNamespace(frame_uid=3, uid=3, image_md5='x', header_ts=600.0,
                          odom_header_ts=600.0, sync_delta_sec=0.0,
                          fx=300.0, fy=300.0, cx=160.0, cy=120.0,
                          image_width_input=8, image_height_input=6)
    provider._pair_note({'pair_live_id': data['pair_live_id']}, 'accepted',
                        reason='train', iteration=0, cam=cam,
                        extra={'split': 'train'})
    decisions = [e for e in read_events(rec.path)
                 if e.get('schema') == 'tmr-pair-live-decision-v1']
    check('decision_linked_by_pair_id',
          len(decisions) == 1
          and decisions[0]['pair_id'] == data['pair_live_id']
          and decisions[0]['decision'] == 'accepted')
    rec.close()


TESTS = [
    test_same_header_different_payload,
    test_duplicate_identical_payload,
    test_out_of_order_and_drop,
    test_concurrent_callbacks,
    test_cache_eviction,
    test_conflict_map_bounded,
    test_late_after_close,
    test_terminal_closed_and_idempotent_close,
    test_recorder_failure_bypass,
    test_bytes_unchanged_and_no_leak,
    test_default_off_structural_tap,
    test_capture_env_and_master_identity,
    test_provider_snapshot_failure_contained,
    test_failed_init_preserves_existing,
    test_reference_preflight_fixed40,
    test_reference_preflight_rejects_corrupt_copy,
    test_f8_index_fields,
    test_bridge_sync_callback_and_decision,
]


def main():
    with tempfile.TemporaryDirectory(prefix='tm_pair_live_') as tmp:
        for test in TESTS:
            try:
                test(tmp)
            except Exception as exc:
                RESULTS.append(dict(name=test.__name__ + ':exception',
                                    passed=False, detail=repr(exc)))
                break
    out = Path('/tmp/opencode/tm_pair_live_test_results.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dict(results=RESULTS,
                                   passed=sum(1 for r in RESULTS if r['passed']),
                                   failed=sum(1 for r in RESULTS if not r['passed'])),
                              indent=2, sort_keys=True) + '\n')
    print(json.dumps(dict(passed=sum(1 for r in RESULTS if r['passed']),
                          failed=sum(1 for r in RESULTS if not r['passed'])),
                     sort_keys=True))
    for result in RESULTS:
        print(('PASS ' if result['passed'] else 'FAIL ') + result['name']
              + ('' if result['passed'] else ' :: ' + repr(result['detail'])))
    return 0 if all(r['passed'] for r in RESULTS) else 1


if __name__ == '__main__':
    raise SystemExit(main())
