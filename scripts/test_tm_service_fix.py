#!/usr/bin/env python3
"""SVC-F1/F2/F3 CPU contract checks against the real production helpers.

The harness stubs ROS/CUDA-only imports so the actual modules can be imported
on a CPU-only host.  It does not copy the algorithms under test: F1 calls the
production CSV helper, F2 calls the real bridge receive entry / CameraProvider
binding / DynamicVoxelMap / publish gate, and F3 calls the real
PointCloudProvider._process_cloud branch.
"""
import csv
import copy
import contextlib
import io
import queue
import sys
import tempfile
import threading
import time
import types
from collections import OrderedDict
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]


# ── fake ROS / CUDA-extension surface (CPU only) ────────────────────────────
class _RosTime:
    _now_sec = 1000.0

    def __init__(self, sec=None):
        self._sec = _RosTime._now_sec if sec is None else float(sec)

    @classmethod
    def now(cls):
        return cls()

    @classmethod
    def from_sec(cls, sec):
        return cls(sec)

    def to_sec(self):
        return self._sec


rospy = types.ModuleType('rospy')
rospy.Time = _RosTime
rospy.get_param = lambda name, default=None: default
rospy.loginfo = rospy.logwarn = rospy.logerr = rospy.logdebug = lambda *a, **k: None
rospy.loginfo_throttle = rospy.logwarn_throttle = rospy.logerr_throttle = lambda *a, **k: None
rospy.is_shutdown = lambda: False
rospy.Subscriber = lambda *a, **k: SimpleNamespace(unregister=lambda: None)
sys.modules['rospy'] = rospy

message_filters = types.ModuleType('message_filters')
message_filters.Subscriber = lambda *a, **k: SimpleNamespace(registerCallback=lambda cb: None)
message_filters.ApproximateTimeSynchronizer = lambda *a, **k: SimpleNamespace(
    registerCallback=lambda cb: None)
sys.modules['message_filters'] = message_filters

for module_name, attrs in {
    'sensor_msgs': {},
    'sensor_msgs.msg': {'Image': type('Image', (), {}),
                        'PointCloud2': type('PointCloud2', (), {}),
                        'PointField': type('PointField', (), {})},
    'nav_msgs': {},
    'nav_msgs.msg': {'Odometry': type('Odometry', (), {})},
    'std_msgs': {},
    'std_msgs.msg': {'Header': type('Header', (), {})},
}.items():
    module = types.ModuleType(module_name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[module_name] = module

simple_knn = types.ModuleType('simple_knn')
simple_knn_c = types.ModuleType('simple_knn._C')
simple_knn_c.distCUDA2 = lambda xyz: None
simple_knn._C = simple_knn_c
sys.modules['simple_knn'] = simple_knn
sys.modules['simple_knn._C'] = simple_knn_c

rasterizer = types.ModuleType('diff_surfel_rasterization')
rasterizer.GaussianRasterizationSettings = type('GaussianRasterizationSettings', (), {})
rasterizer.GaussianRasterizer = type('GaussianRasterizer', (), {})
sys.modules['diff_surfel_rasterization'] = rasterizer

plyfile = types.ModuleType('plyfile')
plyfile.PlyData = type('PlyData', (), {})
plyfile.PlyElement = type('PlyElement', (), {})
sys.modules['plyfile'] = plyfile

cv2 = types.ModuleType('cv2')
sys.modules['cv2'] = cv2

# Camera construction calls .cuda(); keep tensors on CPU for this CPU harness.
torch.Tensor.cuda = lambda self, *a, **k: self

import ros_bridge  # noqa: E402
import scene  # noqa: E402
import train_slam as ts  # noqa: E402
from utils.evidence_clock import (build_evidence, evaluate_publish_gate,  # noqa: E402
                                  CLOCK_UNBOUND, FUTURE, NO_CONFIRMED_CELLS,
                                  OUT_OF_ORDER, PUBLISH_LATE, STALE)
from utils.loss_log_csv import (LossLogSchemaError, append_loss_log_row,  # noqa: E402
                                build_loss_log_fields, initialize_loss_log)
from utils.rgb_metrics import METRIC_FIELDS  # noqa: E402
from utils.stop_gate import StopGate  # noqa: E402
from utils.tmr_flow import flow_integrity  # noqa: E402


RESULTS = []


def check(name, condition, detail=None):
    if not condition:
        raise AssertionError('%s failed: %r' % (name, detail))
    RESULTS.append(dict(name=name, ok=True, detail=detail))


def _production_fields(breakdown=False):
    return build_loss_log_fields(METRIC_FIELDS, ts._SUB_SEGMENTS_BREAKDOWN,
                                 breakdown)


def test_f1_loss_log_contract():
    fields = _production_fields(False)
    check('f1_schema_91_columns', len(fields) == 91, len(fields))
    check('f1_aux_positions',
          tuple(fields[23:31]) == (
              'aux_depth_policy', 'aux_depth_unknown_drop',
              'aux_depth_unknown_drop_reason', 'aux_depth_unknown_drop_total',
              'aux_depth_future_skip_total', 'aux_depth_other_skip_total',
              'aux_rgb_invalid_total', 'aux_effective_update_total'),
          fields[23:31])
    check('f1_errata_row_map',
          fields.index('confirmed_dynamic_voxels') == 35
          and fields.index('source_to_publish_latency_sec') == 36)
    check('f1_breakdown_schema', len(_production_fields(True)) == 100)

    with tempfile.TemporaryDirectory(prefix='svc_f1_') as td:
        path = str(Path(td) / 'loss_log.csv')
        initialize_loss_log(path, fields)
        sentinel = {name: 'SENTINEL::%02d::%s' % (i, name)
                    for i, name in enumerate(fields)}
        sentinel['skip_reason'] = ''  # optional textual value may be empty
        append_loss_log_row(path, fields, sentinel)

        with open(path, newline='', encoding='utf-8') as stream:
            reader = csv.DictReader(stream)
            header = list(reader.fieldnames)
            row = next(reader)
            check('f1_header_is_single_schema', header == list(fields))
            check('f1_row_width_matches_header', len(row) == len(fields) == 91)
            check('f1_every_sentinel_roundtrips',
                  all(row[name] == sentinel[name] for name in fields))
            check('f1_aux_sentinel_roundtrips',
                  all(row[name] == sentinel[name]
                      for name in fields[23:31]))

        # The production startup initializer is called on resume.  It must
        # preserve the existing row, after which the real append helper adds
        # the next row.
        before_resume = Path(path).read_bytes()
        initialize_loss_log(path, fields)
        check('f1_startup_initialize_preserves_history',
              Path(path).read_bytes() == before_resume)
        second = dict(sentinel)
        second['iteration'] = 'SENTINEL::SECOND'
        append_loss_log_row(path, fields, second)
        with open(path, newline='', encoding='utf-8') as stream:
            rows = list(csv.DictReader(stream))
        check('f1_resume_append', len(rows) == 2
              and rows[1]['iteration'] == 'SENTINEL::SECOND'
              and rows[1]['skip_reason'] == '')

        before = Path(path).read_bytes()
        missing = dict(sentinel)
        missing.pop('aux_depth_policy')
        try:
            append_loss_log_row(path, fields, missing)
        except LossLogSchemaError:
            pass
        else:
            raise AssertionError('missing key was not rejected')
        check('f1_missing_key_rejected_without_damage',
              Path(path).read_bytes() == before)

        extra = dict(sentinel)
        extra['not_a_column'] = 1
        try:
            append_loss_log_row(path, fields, extra)
        except LossLogSchemaError:
            pass
        else:
            raise AssertionError('extra key was not rejected')
        check('f1_extra_key_rejected_without_damage',
              Path(path).read_bytes() == before)

        old = str(Path(td) / 'old_83.csv')
        old_header = fields[:83]
        with open(old, 'w', newline='', encoding='utf-8') as stream:
            csv.writer(stream).writerow(old_header)
        old_before = Path(old).read_bytes()
        try:
            append_loss_log_row(old, fields, sentinel)
        except LossLogSchemaError:
            pass
        else:
            raise AssertionError('incompatible historical header was not rejected')
        check('f1_old_header_rejected_without_damage',
              Path(old).read_bytes() == old_before)

        # Initialization must also validate before its truncating open.
        try:
            initialize_loss_log(old, fields)
        except LossLogSchemaError:
            pass
        else:
            raise AssertionError('initialization overwrote an incompatible header')
        check('f1_init_does_not_destroy_old_file',
              Path(old).read_bytes() == old_before)


def _fake_pc_msg(source_ts, n=1, xyz=None):
    xyz = np.asarray([[0.1, 0.2, 0.3]] if xyz is None else xyz, dtype='<f4')
    n = len(xyz)
    data = xyz.tobytes()
    fields = [SimpleNamespace(name='x', offset=0),
              SimpleNamespace(name='y', offset=4),
              SimpleNamespace(name='z', offset=8)]
    return SimpleNamespace(
        header=SimpleNamespace(stamp=_RosTime(source_ts)),
        point_step=12, width=n, height=1, data=data, fields=fields)


def _new_bridge():
    bridge = object.__new__(ros_bridge.SLAMDataBridge)
    bridge._flow = None
    bridge._bag_provenance = None
    bridge._pc_cache = []
    bridge._pc_cache_lock = threading.Lock()
    bridge._pc_cache_maxlen = 30
    bridge.pointcloud_queue = queue.Queue(maxsize=8)
    bridge.cloud_topic = '/cloud_registered'
    bridge._verbose_logs = False
    bridge._init_pc_stats()
    return bridge


def test_f2_receive_entry():
    bridge = _new_bridge()
    recv_values = [5_000_000_000, 5_000_000_000, 5_000_000_000]

    with mock.patch.object(ros_bridge.time, 'monotonic_ns',
                           side_effect=lambda: recv_values.pop(0)):
        first = _fake_pc_msg(100.0)
        bridge._pc_callback_impl(first)
        pc_first = bridge.pointcloud_queue.get_nowait()
        second = _fake_pc_msg(200.0)
        bridge._pc_callback_impl(second)
        pc_second = bridge.pointcloud_queue.get_nowait()
        third = _fake_pc_msg(100.0)
        bridge._pc_callback_impl(third)
        pc_third = bridge.pointcloud_queue.get_nowait()

    check('f2_receive_stamps_before_queue',
          pc_first['recv_mono_ns'] == 5_000_000_000
          and pc_first['clock_domain'] == ros_bridge.PROCESS_CLOCK_DOMAIN
          and pc_first['evidence_id'])
    check('f2_source_header_preserved',
          pc_first['ts'] == 100.0 and pc_first['header_ts'] == 100.0
          and pc_first['evidence_source_ts'] == 100.0)
    check('f2_header_shift_does_not_change_recv',
          pc_second['recv_mono_ns'] == pc_first['recv_mono_ns']
          and pc_second['ts'] == 200.0)
    check('f2_same_header_distinct_messages_distinct_evidence',
          pc_first['evidence_id'] != pc_third['evidence_id']
          and pc_first['ts'] == pc_third['ts'] == 100.0
          and pc_first['stream_id'] == pc_third['stream_id'] == '/cloud_registered')
    check('f2_receive_entry_ignores_flow_off',
          pc_first['evidence_id'].startswith('ev-'))

    # Exercise the actual nearest-cloud production helper, not a copied
    # matcher: the returned evidence must bind the receive record to the exact
    # camera source timestamp and the configured existing match window.
    with mock.patch.object(ros_bridge, 'project_lidar_to_depth',
                           return_value=torch.zeros((2, 2))):
        matched_depth, matched_dt, matched_ts, matched_evidence = (
            bridge.get_lidar_depth_with_metadata(
                100.0, np.eye(4, dtype=np.float32), np.eye(3, dtype=np.float32),
                2, 2, max_dt=0.1, return_evidence=True))
    check('f2_real_match_helper_binds_source_reference',
          matched_depth is not None and matched_dt == 0.0 and matched_ts == 100.0
          and matched_evidence['evidence_id'] == pc_first['evidence_id']
          and matched_evidence['stream_id'] == '/cloud_registered'
          and matched_evidence['pair_source_ts'] == 100.0
          and matched_evidence['pair_max_dt_sec'] == 0.1)
    matched_map = ts.DynamicVoxelMap(
        0.1, 1, 0.5, 0.01, 0.05, 0.5, True,
        ros_bridge.PROCESS_CLOCK_DOMAIN, '/cloud_registered', 0.1)
    ts._voxel_update_step(SimpleNamespace(enabled=False), matched_map,
                          np.asarray([[0.05, 0.05, 0.05]], dtype=np.float32),
                          matched_ts, evidence=matched_evidence)
    check('f2_actual_match_evidence_admitted_by_map',
          matched_map.latest_source_evidence == matched_evidence
          and len(matched_map.cells) == 1)

    # The real binding code consumes the fourth return value and copies the
    # same record onto the camera exactly once.
    provider = scene.CameraProvider(
        queue.Queue(), str(Path(tempfile.mkdtemp(prefix='svc_cam_'))),
        16.0, 16.0, 8.0, 6.0, 16, 12,
        window_size=4, test_every=0, max_keyframe_age_sec=0.0,
        min_pose_step_m=0.0, min_pose_rot_deg=0.0,
        lidar_depth_max_dt=0.1)
    evidence = dict(pc_first['evidence'])
    evidence['source_ts'] = 100.0
    evidence['pair_source_ts'] = 100.0
    evidence['pair_max_dt_sec'] = 0.1

    class FakeBridge:
        def get_lidar_depth_with_metadata(self, query_ts, pose, K, H, W,
                                          max_dt=0.3, return_evidence=False):
            check('f2_binding_requests_evidence', return_evidence is True)
            bound = dict(evidence, pair_source_ts=float(query_ts),
                         pair_max_dt_sec=float(max_dt))
            return torch.zeros((H, W)), 0.0, 100.0, bound

        def get_lidar_provenance(self, query_ts, max_dt=0.3):
            return None

    provider._bridge = FakeBridge()
    now = time.time()
    kf = {
        'image': np.zeros((12, 16, 3), dtype=np.uint8),
        'pose': np.eye(4, dtype=np.float32),
        'ts': now,
        'recv_ts': now,
        'header_ts': 100.0,
        'time_mode': 'recv',
        'input_provenance': None,
    }
    provider._kf_queue.put(kf)
    deadline = time.time() + 3.0
    while not provider.get_train_cameras() and time.time() < deadline:
        time.sleep(0.01)
    cams = provider.get_train_cameras()
    check('f2_camera_receives_bound_evidence', len(cams) == 1)
    cam = cams[0]
    check('f2_camera_evidence_identity_preserved',
          cam.lidar_evidence == evidence
          and cam.lidar_evidence['pair_source_ts'] == 100.0
          and cam.lidar_evidence['pair_max_dt_sec'] == 0.1
          and cam.lidar_cloud_ts == 100.0
          and cam.lidar_query_ts == 100.0)
    reused = provider.get_train_cameras()[0]
    check('f2_old_camera_reuse_does_not_restamp',
          reused is cam and reused.lidar_evidence['recv_mono_ns'] == 5_000_000_000)
    provider.stop_ingest(timeout=2.0)

    # Shutdown gate: a callback after stop_accepting must not enqueue or stamp.
    stopped_bridge = _new_bridge()
    stopped_bridge._callback_cond = threading.Condition(threading.Lock())
    stopped_bridge._callbacks_active = 0
    stopped_bridge._accepting_callbacks = True
    stopped_bridge._late_callbacks = {}
    stopped_bridge._stop_lock = threading.Lock()
    stopped_bridge._stopped = False
    stopped_bridge._stop_timeout_sec = None
    stopped_bridge.img_sub = stopped_bridge.odom_sub = stopped_bridge.pc_sub = None
    stopped_bridge.stop_accepting(timeout=1.0)
    before = stopped_bridge._pc_stats['received']
    stopped_bridge.pc_callback(_fake_pc_msg(300.0))
    check('f2_stop_callback_no_write',
          stopped_bridge._pc_stats['received'] == before
          and stopped_bridge.pointcloud_queue.empty()
          and stopped_bridge._late_callbacks.get('pc_callback', 0) == 1)


def _ev(domain, recv_ns, source_ts, ident):
    return build_evidence(ident, recv_ns, domain, source_ts,
                          '/cloud_registered', pair_source_ts=source_ts,
                          pair_max_dt_sec=0.1)


def _voxel_state(vmap):
    return (vmap.latest_observation_ts, vmap.latest_source_ts,
            copy.deepcopy(vmap.latest_source_evidence),
            vmap.latest_pair_source_ts, vmap.latest_evidence_recv_mono_ns,
            vmap.last_update_wall_time, copy.deepcopy(vmap.cells),
            tuple(vmap._rate_window), tuple(vmap._source_rate_window),
            vmap.total_updates, vmap.total_source_advances)


def test_f2_publish_gate():
    domain = ros_bridge.PROCESS_CLOCK_DOMAIN
    t0 = 7_000_000_000
    cell = _ev(domain, t0, 100.0, 'cell-a')
    latest = _ev(domain, t0 + 20_000_000, 100.1, 'latest')

    result = evaluate_publish_gate([cell], latest, t0 + 50_000_000, domain)
    check('f2_gate_fresh_valid', result['reason'] is None
          and abs(result['publish_age_sec'] - 0.05) < 1e-9
          and abs(result['source_age_sec'] - 0.1) < 1e-9, result)
    shifted = _ev(domain, t0, 1000.0, 'cell-shift')
    shifted_latest = _ev(domain, t0 + 20_000_000, 1000.1, 'latest-shift')
    shifted_result = evaluate_publish_gate(
        [shifted], shifted_latest, t0 + 50_000_000, domain)
    check('f2_header_translation_keeps_publish_age',
          shifted_result['reason'] is None
          and abs(shifted_result['publish_age_sec']
                  - result['publish_age_sec']) < 1e-12)

    late = evaluate_publish_gate([cell], latest, t0 + 120_000_000, domain)
    check('f2_publish_age_012_rejected',
          late['reason'] == PUBLISH_LATE and not late['publish_age_sec'] <= 0.1)
    stale = evaluate_publish_gate([_ev(domain, t0, 99.5, 'old')],
                                  latest, t0 + 50_000_000, domain)
    check('f2_source_age_06_rejected', stale['reason'] == STALE)
    missing = evaluate_publish_gate([None], latest, t0 + 50_000_000, domain)
    check('f2_missing_evidence_rejected', missing['reason'] == CLOCK_UNBOUND)
    negative = evaluate_publish_gate([cell], latest, t0 - 1, domain)
    check('f2_negative_age_rejected', negative['reason'] == CLOCK_UNBOUND)
    nonfinite = _ev(domain, t0, float('nan'), 'nan-source')
    check('f2_nonfinite_rejected',
          evaluate_publish_gate([nonfinite], latest, t0 + 50_000_000,
                                domain)['reason'] == CLOCK_UNBOUND)
    cross = evaluate_publish_gate([_ev('other-domain', t0, 100.0, 'x')],
                                  latest, t0 + 50_000_000, domain)
    check('f2_cross_domain_rejected', cross['reason'] == CLOCK_UNBOUND)
    cross_stream_latest = build_evidence(
        'other-stream', t0 + 20_000_000, domain, 100.1,
        '/other_cloud', pair_source_ts=100.1, pair_max_dt_sec=0.1)
    cross_stream = evaluate_publish_gate(
        [cell], cross_stream_latest, t0 + 50_000_000, domain,
        expected_stream_id='/cloud_registered')
    check('f2_cross_stream_publish_reference_rejected',
          cross_stream['reason'] == CLOCK_UNBOUND)
    future = evaluate_publish_gate([_ev(domain, t0, 100.2, 'future')],
                                   latest, t0 + 50_000_000, domain)
    check('f2_future_rejected', future['reason'] == FUTURE)
    out_of_order = evaluate_publish_gate(
        [_ev(domain, t0 + 30_000_000, 100.05, 'arrived-late')],
        latest, t0 + 50_000_000, domain)
    check('f2_out_of_order_rejected', out_of_order['reason'] == OUT_OF_ORDER)
    empty = evaluate_publish_gate([], latest, t0 + 50_000_000, domain)
    check('f2_empty_is_no_confirmed_cells',
          empty['reason'] == NO_CONFIRMED_CELLS)
    ref_stale = evaluate_publish_gate([cell], _ev(domain, t0, 100.1, 'old-ref'),
                                      t0 + 120_000_000, domain)
    check('f2_source_stall_reference_age_rejected',
          ref_stale['reason'] == CLOCK_UNBOUND)
    group = evaluate_publish_gate(
        [cell, _ev(domain, t0 - 60_000_000, 100.05, 'cell-b')],
        latest, t0 + 50_000_000, domain)
    check('f2_group_worst_member_fails_closed',
          group['reason'] == PUBLISH_LATE)
    points = np.asarray([[0.5, 0.5, 0.5]], dtype=np.float32)
    conf = np.asarray([1.0], dtype=np.float32)
    ages = np.asarray([0.05], dtype=np.float32)
    out = ts._select_frontend_voxels_evidence(
        points, conf, ages, [cell], latest, t0 + 50_000_000, domain)
    check('f2_production_gate_publishes_nonempty',
          out[3] is True and len(out[0]) == 1 and out[4]['reason'] is None)
    out_bad = ts._select_frontend_voxels_evidence(
        points, conf, ages, [cell], latest, t0 + 120_000_000, domain)
    check('f2_production_gate_clears_on_late',
          out_bad[3] is False and len(out_bad[0]) == 0
          and out_bad[4]['reason'] == PUBLISH_LATE)


def test_f2_voxel_cells_and_stop():
    domain = ros_bridge.PROCESS_CLOCK_DOMAIN
    t0 = 9_000_000_000
    point = np.asarray([[0.05, 0.05, 0.05]], dtype=np.float32)

    def update(vmap, source, recv_ns, ident):
        return ts._voxel_update_step(
            SimpleNamespace(enabled=False), vmap, point, source,
            evidence=_ev(domain, recv_ns, source, ident))

    vmap = ts.DynamicVoxelMap(0.1, 3, 0.5, 0.01, 0.05, 0.5, True, domain,
                              '/cloud_registered', 0.1)
    for i, source in enumerate((100.0, 100.1, 100.2)):
        ok, now = update(vmap, source, t0 + i * 10_000_000, 'ev-%d' % i)
        check('f2_voxel_update_%d' % i, ok and now == source)
    points, conf, ages, evidence = vmap.confirmed_with_evidence(100.2)
    check('f2_confirmed_cell_has_evidence', len(points) == 1
          and evidence[0]['evidence_id'] == 'ev-2'
          and evidence[0]['source_ts'] == 100.2)
    gate = evaluate_publish_gate(evidence, vmap.latest_source_evidence,
                                 t0 + 35_000_000, domain)
    check('f2_fresh_nonempty_valid', gate['reason'] is None)
    shifted = ts.DynamicVoxelMap(0.1, 3, 0.5, 0.01, 0.05, 0.5, True, domain,
                                '/cloud_registered', 0.1)
    for i, source in enumerate((1000.0, 1000.1, 1000.2)):
        update(shifted, source, t0 + i * 10_000_000, 'sh-%d' % i)
    shifted_evidence = shifted.confirmed_with_evidence(1000.2)[3]
    shifted_gate = evaluate_publish_gate(
        shifted_evidence, shifted.latest_source_evidence,
        t0 + 35_000_000, domain)
    check('f2_voxel_header_translation', shifted_gate['reason'] is None
          and abs(shifted_gate['publish_age_sec']
                  - gate['publish_age_sec']) < 1e-12)

    # Reusing the same camera/evidence or a same-header second message does not
    # add a hit and does not refresh the cell or the reference.
    before = dict(vmap.cells[(0, 0, 0)]['last_evidence'])
    before_latest = dict(vmap.latest_source_evidence)
    update(vmap, 100.2, t0 + 40_000_000, 'ev-reuse')
    update(vmap, 100.2, t0 + 45_000_000, 'ev-same-header')
    after = vmap.cells[(0, 0, 0)]['last_evidence']
    check('f2_reuse_does_not_extend_life',
          after == before and vmap.latest_source_evidence == before_latest
          and vmap.cells[(0, 0, 0)]['hits'] == 3)
    before_drop = vmap.dropped_out_of_order
    update(vmap, 99.0, t0 + 50_000_000, 'ev-old')
    check('f2_out_of_order_not_accepted',
          vmap.dropped_out_of_order == before_drop + 1
          and vmap.latest_observation_ts == 100.2)

    # Missing evidence is rejected before source/map/rate/reference mutation;
    # previously bound evidence remains as-is.
    unbound = ts.DynamicVoxelMap(0.1, 3, 0.5, 0.01, 0.05, 0.5, True, domain,
                                 '/cloud_registered', 0.1)
    for i, source in enumerate((100.0, 100.1, 100.2)):
        update(unbound, source, t0 + i * 10_000_000, 'u-%d' % i)
    before_unbound = _voxel_state(unbound)
    ts._voxel_update_step(SimpleNamespace(enabled=False), unbound, point, 100.3)
    unbound_evidence = unbound.confirmed_with_evidence(100.3)[3]
    unbound_gate = evaluate_publish_gate(
        unbound_evidence, unbound.latest_source_evidence,
        t0 + 35_000_000, domain)
    check('f2_unbound_rejected_without_mutation',
          _voxel_state(unbound) == before_unbound
          and unbound_evidence[0]['evidence_id'] == 'u-2'
          and unbound_gate['reason'] is None)

    # Source stall: a fresh cell cannot survive an unrefreshed reference.
    stalled = evaluate_publish_gate(
        evidence, vmap.latest_source_evidence, t0 + 130_000_000, domain)
    check('f2_source_stall_clears', stalled['reason'] == CLOCK_UNBOUND)

    # Quiet period expires cells by source age; resumed motion must re-accumulate.
    quiet = ts.DynamicVoxelMap(0.1, 3, 0.5, 0.01, 0.05, 0.5, True, domain,
                               '/cloud_registered', 0.1)
    for i, source in enumerate((10.0, 10.1, 10.2)):
        update(quiet, source, t0 + i * 10_000_000, 'q-%d' % i)
    check('f2_quiet_before_expiry', len(quiet.confirmed(10.2)[0]) == 1)
    for i, source in enumerate((11.0, 11.1)):
        update(quiet, source, t0 + (i + 10) * 10_000_000, 'r-%d' % i)
    check('f2_resume_needs_three_hits', len(quiet.confirmed(11.1)[0]) == 0)
    update(quiet, 11.2, t0 + 120_000_000, 'r-2')
    resumed = quiet.confirmed_with_evidence(11.2)[3]
    check('f2_resume_reaccumulates',
          len(resumed) == 1 and resumed[0]['evidence_id'] == 'r-2')

    # Closed stop gate: the production call site must not mutate the map.
    class Clock:
        now = 0

    gate = StopGate(enabled=True, margin_ns=500_000_000,
                    clock=lambda: Clock.now,
                    sleep=lambda sec: setattr(Clock, 'now',
                                              Clock.now + int(sec * 1e9)))
    gate.bind(0, 2_000_000_000)
    Clock.now = 1_600_000_000  # past C = D - 0.5 s
    stopped_map = ts.DynamicVoxelMap(0.1, 3, 0.5, 0.01, 0.05, 0.5, True, domain,
                                     '/cloud_registered', 0.1)
    ok, _ = ts._voxel_update_step(
        gate, stopped_map, point, 100.0,
        evidence=_ev(domain, t0, 100.0, 'stopped'))
    check('f2_stop_gate_no_write', ok is False
          and stopped_map.cells == {}
          and stopped_map.latest_observation_ts == float('-inf'))


def test_f2_map_admission_before_any_mutation():
    domain = ros_bridge.PROCESS_CLOCK_DOMAIN
    t0 = 12_000_000_000
    point = np.asarray([[0.05, 0.05, 0.05]], dtype=np.float32)
    map_state = lambda: ts.DynamicVoxelMap(
        0.1, 3, 0.5, 0.01, 0.05, 0.5, True, domain,
        '/cloud_registered', 0.1)

    def update(vmap, evidence, source):
        return ts._voxel_update_step(
            SimpleNamespace(enabled=False), vmap, point, source,
            evidence=evidence)

    empty = map_state()
    before = _voxel_state(empty)
    update(empty, None, 100.0)
    check('f2_first_missing_rejected_without_mutation',
          _voxel_state(empty) == before and empty.cells == {})

    valid = map_state()
    update(valid, _ev(domain, t0, 100.0, 'base'), 100.0)
    before = _voxel_state(valid)
    invalid_records = [
        ('cross_domain', _ev('foreign-clock', t0 + 1, 100.1, 'foreign-clock'), 100.1),
        ('cross_stream', build_evidence('foreign-stream', t0 + 1, domain, 100.1,
                                        '/other_cloud', 100.1, 0.1), 100.1),
        # An arbitrary source leap is not authorized by strict source increase;
        # it must also match the actual keyframe source-time pairing.
        ('unmatched_future', build_evidence('future-unmatched', t0 + 1, domain,
                                            1_000_000.0, '/cloud_registered',
                                            100.1, 0.1), 1_000_000.0),
        ('receive_order_reversal', _ev(domain, t0 - 1, 100.1, 'recv-back'), 100.1),
        ('source_order_reversal', _ev(domain, t0 + 2, 99.9, 'source-back'), 99.9),
        ('same_source_repeat', _ev(domain, t0 + 3, 100.0, 'same-source'), 100.0),
        ('missing_pair_reference', build_evidence('no-pair', t0 + 4, domain,
                                                  100.1, '/cloud_registered'), 100.1),
    ]
    for name, evidence, source in invalid_records:
        update(valid, evidence, source)
        check('f2_%s_rejected_without_mutation' % name,
              _voxel_state(valid) == before)

    # A same-source repetition never refreshes receive age; a camera wrapper
    # reused later still carries its original receive stamp.
    reused = _ev(domain, t0 + 10_000_000, 100.0, 'base-reused')
    before_latest = copy.deepcopy(valid.latest_source_evidence)
    update(valid, reused, 100.0)
    check('f2_same_source_recv_later_does_not_refresh',
          valid.latest_source_evidence == before_latest
          and _voxel_state(valid) == before)

    # No arbitrary source-jump threshold is introduced: a later source is
    # accepted only when the actual pairing reference progresses with it.
    paired_progress = map_state()
    update(paired_progress, _ev(domain, t0, 100.0, 'paired-base'), 100.0)
    allowed_jump = build_evidence(
        'paired-later-source', t0 + 1, domain, 1_000_000.0,
        '/cloud_registered', pair_source_ts=1_000_000.0,
        pair_max_dt_sec=0.1)
    update(paired_progress, allowed_jump, 1_000_000.0)
    check('f2_later_source_requires_and_uses_real_pair_reference',
          paired_progress.latest_source_evidence == allowed_jump
          and paired_progress.latest_pair_source_ts == 1_000_000.0)


class _FakeFlow:
    def __init__(self):
        self.events = []

    def expired(self):
        return False

    def common_deadline_reached(self):
        return False

    def event(self, stage, occurrence_id=None, **details):
        self.events.append(dict(stage=stage, occurrence=occurrence_id, **details))
        return self.events[-1]


class _FakeLedger:
    def __init__(self, status):
        self.status = status

    def classify(self, topic, value):
        return {'status': self.status}


class _FakeProbe:
    def __init__(self, status):
        self.map_lock = threading.RLock()
        self.stop_gate = None
        self.ledger = _FakeLedger(status)

    def stop_requested(self):
        return False

    def offer(self, topic, value):
        return False

    @contextlib.contextmanager
    def map_mutation(self, kind):
        yield {'allowed': True, 'kind': kind}


def _provider_with(status, flow):
    provider = object.__new__(scene.PointCloudProvider)
    provider.gaussians = SimpleNamespace(_r4_flow=flow)
    provider._r3_probe = _FakeProbe(status)
    provider._r3_pending_cloud = None
    provider._cloud_terminal_capacity = 8
    provider._cloud_terminal_ids = OrderedDict()
    provider._cloud_terminal_lock = threading.Lock()
    return provider


def test_f3_unknown_terminal():
    pc = {'count': 1, 'ts': 100.0, 'flow_occurrence_id': 'cloud:occ:1'}
    flow = _FakeFlow()
    provider = _provider_with('unknown', flow)
    processed = []
    provider._process_cloud_unchecked = lambda value: processed.append(value)
    provider._process_cloud(pc)
    outcomes = [e for e in flow.events if e['stage'] == 'cloud_outcome']
    check('f3_unknown_exactly_one_terminal',
          len(outcomes) == 1
          and outcomes[0]['reason'] == 'unknown_provenance'
          and outcomes[0]['occurrence'] == 'cloud:occ:1')
    check('f3_unknown_does_not_enter_processing',
          processed == [] and provider._r3_pending_cloud is None)
    provider._process_cloud(pc)
    provider._process_cloud(dict(pc))  # a different wrapper, same occurrence
    outcomes = [e for e in flow.events if e['stage'] == 'cloud_outcome']
    check('f3_unknown_same_and_rewrapped_reentry_idempotent',
          len(outcomes) == 1 and outcomes[0]['topic'] == 'cloud'
          and outcomes[0]['source_association_status'] == 'unknown')

    future_pc = {'count': 1, 'ts': 101.0, 'flow_occurrence_id': 'cloud:occ:2'}
    future_flow = _FakeFlow()
    future_provider = _provider_with('future', future_flow)
    future_processed = []
    future_provider._process_cloud_unchecked = lambda value: future_processed.append(value)
    future_provider._process_cloud(future_pc)
    future_provider._process_cloud(dict(future_pc))
    check('f3_future_not_falsely_rejected',
          future_provider._r3_pending_cloud is future_pc
          and not [e for e in future_flow.events if e['stage'] == 'cloud_outcome'])

    # A retained future input may later be classified unknown.  It must close
    # exactly once and stop being retried, otherwise every pending loop would
    # append another terminal for the same occurrence.
    future_provider._r3_probe.ledger.status = 'unknown'
    future_provider._process_cloud(dict(future_pc))
    future_provider._process_cloud(future_pc)
    future_outcomes = [e for e in future_flow.events
                       if e['stage'] == 'cloud_outcome']
    check('f3_pending_unknown_closes_once',
          len(future_outcomes) == 1
          and future_outcomes[0]['reason'] == 'unknown_provenance'
          and future_provider._r3_pending_cloud is None
          and future_processed == [])

    accepted_pc = {'count': 1, 'ts': 102.0, 'flow_occurrence_id': 'cloud:occ:3'}
    accepted_flow = _FakeFlow()
    accepted_provider = _provider_with('admitted', accepted_flow)
    accepted_provider._r3_probe.offer = lambda topic, value: True
    accepted_processed = []
    def accepted_process(value):
        accepted_processed.append(value)
        accepted_provider._emit_cloud_terminal(
            accepted_flow, value, reason='bootstrap')
    accepted_provider._process_cloud_unchecked = accepted_process
    accepted_provider._process_cloud(accepted_pc)
    accepted_provider._process_cloud(dict(accepted_pc))
    check('f3_accepted_path_unchanged',
          accepted_processed == [accepted_pc]
          and len([e for e in accepted_flow.events
                   if e['stage'] == 'cloud_outcome']) == 1)

    shutdown_pc = {'count': 1, 'ts': 103.0, 'flow_occurrence_id': 'cloud:occ:shutdown'}
    shutdown_flow = _FakeFlow()
    shutdown_provider = _provider_with('admitted', shutdown_flow)
    shutdown_provider._measurement_closed = lambda: 'stop_gate_closed'
    shutdown_provider._process_cloud(shutdown_pc)
    shutdown_provider._process_cloud(dict(shutdown_pc))
    shutdown_outcomes = [e for e in shutdown_flow.events
                         if e['stage'] == 'cloud_outcome']
    check('f3_shutdown_reentry_terminal_once',
          len(shutdown_outcomes) == 1
          and shutdown_outcomes[0]['reason'] == 'stop_gate_closed')

    # With R4 disabled, the idempotency instrumentation remains inert and the
    # existing processing path is unchanged.
    off_provider = _provider_with('admitted', None)
    off_provider._r3_probe.offer = lambda topic, value: True
    off_processed = []
    off_provider._process_cloud_unchecked = off_processed.append
    off_pc = {'count': 1, 'ts': 104.0}
    off_provider._process_cloud(off_pc)
    off_provider._process_cloud(dict(off_pc))
    check('f3_default_off_path_unchanged', len(off_processed) == 2)

    bounded_flow = _FakeFlow()
    bounded_provider = _provider_with('unknown', bounded_flow)
    bounded_provider._cloud_terminal_capacity = 2
    for index in range(3):
        bounded_provider._emit_cloud_terminal(
            bounded_flow,
            {'flow_occurrence_id': 'cloud:bounded:%d' % index},
            reason='unknown_provenance')
    check('f3_terminal_cache_is_bounded',
          len(bounded_provider._cloud_terminal_ids) == 2)


class _BootstrapGaussian:
    """CPU stand-in for map bootstrap; production Provider helpers stay real."""
    def __init__(self, flow):
        self._r4_flow = flow
        self.bootstrap_calls = []
        self.training_setup_calls = []
        self.get_xyz = SimpleNamespace(shape=(0, 3))

    def create_from_pcd(self, pcd, extent):
        self.bootstrap_calls.append((pcd, extent))
        self.get_xyz = SimpleNamespace(shape=(len(pcd.points), 3))

    def training_setup(self, args):
        self.training_setup_calls.append(args)


def _actual_processing_provider(flow, probe):
    """Build only the boundary fakes; do not replace either production helper."""
    provider = _provider_with('admitted', flow)
    provider.gaussians = _BootstrapGaussian(flow)
    provider._r3_probe = probe
    provider._r3_pending_cloud = None
    provider._min_new_points = 1
    provider._dynamic_voxel_filter = None
    provider._cameras_extent_fn = lambda: 4.0
    provider._enable_pointcloud_sampling = False
    provider._training_setup_args = SimpleNamespace(cpu_fixture=True)
    provider._lockfree_dedup = False
    provider._lock_profile = None
    provider._lock = threading.RLock()
    provider._initialized = False
    provider._stats = {
        'skipped_tiny': 0, 'sampled_empty': 0, 'extend_disabled': 0,
        'loss_gate_skip': 0, 'processed': 0,
    }
    return provider


def test_f3_real_accepted_and_default_off_processing():
    xyz = np.asarray([[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]], dtype=np.float32)
    rgb = np.asarray([[0.2, 0.3, 0.4], [0.5, 0.6, 0.7]], dtype=np.float32)
    normals = np.asarray([[0.0, 0.0, 1.0], [0.0, 1.0, 0.0]], dtype=np.float32)
    pc = {'count': len(xyz), 'xyz': xyz, 'rgb': rgb, 'normals': normals,
          'ts': 102.0, 'flow_occurrence_id': 'cloud:real-bootstrap'}

    r4_flow = _FakeFlow()
    r4_probe = _FakeProbe('admitted')
    r4_probe.offer = lambda topic, value: topic == 'cloud' and value is pc
    r4_provider = _actual_processing_provider(r4_flow, r4_probe)
    # Calling the real wrapper reaches the unmodified production
    # _process_cloud_unchecked and _bootstrap implementation.
    r4_provider._process_cloud(pc)
    r4_events = r4_flow.events
    r4_outcomes = [event for event in r4_events if event['stage'] == 'cloud_outcome']
    bootstrapped_pcd, extent = r4_provider.gaussians.bootstrap_calls[0]
    check('f3_r4_real_helper_bootstraps_and_counts',
          r4_provider.is_initialized()
          and len(r4_provider.gaussians.bootstrap_calls) == 1
          and len(r4_provider.gaussians.training_setup_calls) == 1
          and r4_provider._stats['processed'] == 1
          and np.array_equal(bootstrapped_pcd.points, xyz)
          and extent == 4.0)
    check('f3_r4_real_helper_emits_sample_and_one_bootstrap_terminal',
          [event['stage'] for event in r4_events]
          == ['dequeued', 'cloud_sampled', 'cloud_outcome']
          and r4_events[1]['sampled_points'] == len(xyz)
          and len(r4_outcomes) == 1
          and r4_outcomes[0]['occurrence'] == 'cloud:real-bootstrap'
          and r4_outcomes[0]['reason'] == 'bootstrap'
          and r4_provider._cloud_terminal_seen(pc))

    off_provider = _actual_processing_provider(None, None)
    off_provider._process_cloud(dict(pc, flow_occurrence_id=None))
    off_gaussian = off_provider.gaussians
    check('f3_default_off_real_helper_bootstraps_and_counts',
          off_provider.is_initialized()
          and len(off_gaussian.bootstrap_calls) == 1
          and len(off_gaussian.training_setup_calls) == 1
          and off_provider._stats['processed'] == 1
          and len(off_gaussian.bootstrap_calls[0][0].points) == len(xyz))
    check('f3_default_off_real_helper_has_no_flow_terminal',
          off_gaussian._r4_flow is None
          and off_provider._cloud_terminal_ids == OrderedDict())


def test_f3_flow_aggregate():
    rows = []
    def add(oid, stage, topic='cloud', **details):
        rows.append(dict(schema='tmr-r4-flow-v1', event_id=len(rows) + 1,
                         stage=stage, occurrence_id=oid,
                         monotonic_ns=len(rows) + 1,
                         clock='host_monotonic_ns', topic=topic, **details))

    add('cloud:unknown', 'cloud_received')
    add('cloud:unknown', 'enqueued')
    add('cloud:unknown', 'dequeued')
    add('cloud:unknown', 'cloud_outcome', reason='unknown_provenance',
        source_association_status='unknown')
    add('cloud:queued', 'cloud_received')
    add('cloud:queued', 'enqueued')
    add('cloud:done', 'cloud_received')
    add('cloud:done', 'enqueued')
    add('cloud:done', 'dequeued')
    add('cloud:done', 'cloud_outcome', reason='bootstrap')
    add('cloud:full', 'cloud_received')
    add('cloud:full', 'drop_full', reason='queue_full')
    add('cloud:invalid', 'cloud_received')
    add('cloud:invalid', 'bridge_invalid', reason='invalid_empty')
    add('cloud:other-reject', 'cloud_received')
    add('cloud:other-reject', 'enqueued')
    add('cloud:other-reject', 'dequeued')
    add('cloud:other-reject', 'cloud_outcome', reason='tiny')
    result = flow_integrity(rows)
    unknown = result['per_occurrence']['cloud:unknown']
    counts = result['by_topic']['cloud']
    check('f3_aggregate_preserves_occurrence_topic_reason',
          unknown['topic'] == 'cloud'
          and unknown['terminal_reason'] == 'unknown_provenance'
          and unknown['service_category'] == 'unknown_rejected')
    check('f3_aggregate_separates_service_denominators',
          counts['queued'] == 1 and counts['unknown_rejected'] == 1
          and counts['completed'] == 1
          and counts['queue_full_rejected'] == 1
          and counts['invalid_rejected'] == 1
          and counts['other_rejected'] == 1
          and counts['total_occurrences'] == 6)


def main():
    test_f1_loss_log_contract()
    test_f2_receive_entry()
    test_f2_publish_gate()
    test_f2_voxel_cells_and_stop()
    test_f2_map_admission_before_any_mutation()
    test_f3_unknown_terminal()
    test_f3_real_accepted_and_default_off_processing()
    test_f3_flow_aggregate()
    print('SVC-F1/F2/F3 CPU contract tests passed (%d checks)' % len(RESULTS))
    for item in RESULTS:
        print('PASS %s' % item['name'])


if __name__ == '__main__':
    main()
