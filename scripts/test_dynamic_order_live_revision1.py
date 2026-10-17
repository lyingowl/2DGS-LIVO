#!/usr/bin/env python3
"""SVC-D2 revision1 CPU checks for the four review blockers (D2-B1..B4).

No ROS master, bag, GPU rasterizer, CUDA device, or training process starts.
The production CameraProvider acceptance, controller, D1 controlled commit,
real DynamicVoxelMap/StopGate, the extracted production gate/publish helper,
the real ros_bridge cache lookup methods, and the startup precondition helper
are exercised.  Only camera image/depth products and CUDA output are fake.

Run:
    CUDA_VISIBLE_DEVICES="" python scripts/test_dynamic_order_live_revision1.py \
      --json output/s6/tmr_preflight/dynamic_order_live/revision1/results/cpu_revision1.json
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts/audit_geom_gate/rostub')]

import scene  # noqa: E402
from utils.evidence_clock import build_evidence  # noqa: E402
from utils.image_identity import image_md5_uint8  # noqa: E402

PASSED = []
STREAM = '/points'
DOMAIN = 'live-revision1-domain'
RUN_ID = 'live-revision1-run'
BAG_SHA = 'e' * 64


def _load_tdl():
    spec = importlib.util.spec_from_file_location(
        'tdl_revision1_helpers', ROOT / 'scripts/test_dynamic_order_live.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.STREAM = STREAM
    module.DOMAIN = DOMAIN
    module.RUN_ID = RUN_ID
    module.BAG_SHA = BAG_SHA
    return module


TDL = _load_tdl()


def _prod_helpers():
    path = ROOT / 'train_slam.py'
    parsed = ast.parse(path.read_text(encoding='utf-8'))
    names = {
        '_publish_dynamic_voxel_snapshot', '_select_frontend_voxels_evidence',
        '_dynamic_voxel_cloud', '_validate_dynamic_order_live_preconditions',
        'DynamicVoxelMap', '_compute_dynamic_candidates',
        '_dynamic_mask_to_world_points', '_camera_w2c', '_camera_intrinsics',
    }
    nodes = [node for node in parsed.body
             if getattr(node, 'name', None) in names]
    from utils.evidence_clock import (validate_evidence,
                                      evaluate_publish_gate)
    from sensor_msgs.msg import PointCloud2, PointField
    from std_msgs.msg import Header
    import rospy
    namespace = {
        'np': np, 'torch': torch, 'time': time, 'threading': threading,
        'deque': __import__('collections').deque,
        'validate_evidence': validate_evidence,
        'evaluate_publish_gate': evaluate_publish_gate,
        'PointCloud2': PointCloud2, 'PointField': PointField,
        'Header': Header, 'rospy': rospy,
        'PROCESS_CLOCK_DOMAIN': DOMAIN,
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'),
         namespace)
    return namespace


PROD = _prod_helpers()


def check(name):
    PASSED.append(name)
    print('SVC-D2 REV1 CPU CHECK PASS: %s' % name)


def _prov(index, progress=10.0):
    return {
        'schema': 'tmr-bag-record-provenance-v1',
        'scope': 'bag_record',
        'input_id': '%s:%d' % (RUN_ID, index),
        'bag_run_id': RUN_ID,
        'bag_sha256': BAG_SHA,
        'bag_record_index': int(index),
        'bag_progress_sec': float(progress),
        'publication_time': 1000.0 + float(progress),
        'components': [{'publication_time': 1000.0 + float(progress),
                        'source_time': 1000.0 + float(progress)}],
    }


def _ledger(td):
    from utils.tmr_boundary import BoundaryLedger
    return BoundaryLedger(
        Path(td) / 'ledger',
        {'scope': 'bag_record', 'publication_origin_sec': 1000.0,
         'topic_offsets_sec': {'rgb': 0.0, 'cloud': 0.0, 'odom': 0.0},
         'bag_run_id': RUN_ID, 'bag_sha256': BAG_SHA}, 140.0)


def _gate(clock):
    from utils.stop_gate import StopGate
    gate = StopGate(enabled=True, margin_ns=100_000_000, clock=clock)
    gate.bind(0, 1_000_000_000)
    return gate


def _map(clock):
    return PROD['DynamicVoxelMap'](
        0.1, 3, 0.5, 0.01, 0.05, 0.5, ordered=True,
        clock_domain=DOMAIN, expected_stream_id=STREAM,
        pair_max_dt_sec=0.1)


def _controller(ledger, gate, voxel_map, clock, audit=None):
    from utils.dynamic_order_live import DynamicOrderLiveController
    return DynamicOrderLiveController(
        ledger=ledger, gate=gate, voxel_map=voxel_map,
        expected_stream_id=STREAM, clock_domain=DOMAIN,
        expected_bag_run_id=RUN_ID, expected_bag_sha256=BAG_SHA,
        audit=audit, render_lock=threading.RLock(),
        map_lock=threading.RLock(), enabled=True, clock=clock,
        max_receive_age_ns=100_000_000)


def _image(uid, height=24, width=32):
    image = np.zeros((height, width, 3), dtype=np.uint8)
    image.reshape(-1)[:16] = np.frombuffer(int(uid).to_bytes(8, 'little') * 2,
                                           dtype=np.uint8)
    return image


def _keyframe(uid, image, header_ts, provenance, occurrence):
    return {
        'image': image, 'pose': np.eye(4, dtype=np.float32),
        'ts': time.time(), 'header_ts': float(header_ts),
        'recv_ts': time.time(), 'odom_header_ts': float(header_ts),
        'flow_occurrence_id': occurrence, 'input_provenance': provenance,
    }


def _camera(uid, image, header_ts, provenance, occurrence, recv_ns):
    cam = scene._keyframe_to_camera(
        _keyframe(uid, image, header_ts, provenance, occurrence), uid,
        32., 32., 16., 12., 32, 24)
    cam.lidar_input_provenance = provenance
    cam.lidar_cloud_ts = float(header_ts)
    cam.lidar_evidence = build_evidence(
        'rev1-cloud:%d' % uid, int(recv_ns), DOMAIN, float(header_ts), STREAM,
        pair_source_ts=float(header_ts), pair_max_dt_sec=0.1)
    return cam


class CaptureProbe:
    def __init__(self):
        self.events = []

    def observe_publish(self, **kwargs):
        self.events.append(dict(kwargs))


class CapturePublisher:
    def __init__(self):
        self.messages = []

    def publish(self, message):
        self.messages.append(message)


def _wait(predicate, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.005)
    return False


def _publish(controller, publisher, probe, clock, last_stamp, observation=None):
    return PROD['_publish_dynamic_voxel_snapshot'](
        dynamic_voxel_map=controller.voxel_map,
        dynamic_voxel_lock=controller.map_lock, publisher=publisher,
        iteration=1, last_stamp=last_stamp, max_publish_age_sec=0.1,
        frame_id='map', clock_domain=DOMAIN, offline_replay_dir='/tmp',
        observation=observation, svc_runtime_probe=probe,
        logwarn=lambda *a, **k: None, publish_clock=clock)


def scenario_b1_commit_then_publish():
    """Three new evidences -> real confirmed -> production gate -> local publish."""
    with tempfile.TemporaryDirectory() as td:
        clock = TDL.FakeClock(50_000_000)
        controller = _controller(_ledger(td), _gate(clock), _map(clock), clock)
        images = [_image(300 + i) for i in range(3)]
        manifest = TDL._split_file(td, [
            {'record_index': 40 + i, 'image_md5': image_md5_uint8(images[i]),
             'split': 'train'} for i in range(3)])
        provider, bridge = TDL._make_provider(
            Path(td) / 'model', controller=controller, split_index=manifest,
            clock=clock, provenance=_prov(40))
        publisher, probe = CapturePublisher(), CaptureProbe()
        last_stamp = [0.0]
        commits = []
        try:
            for i in range(3):
                clock.set(50_000_000 + i * 20_000_000)
                bridge.provenance = _prov(40 + i)
                header = 1000.0 + i * 0.03
                provider._kf_queue.put(TDL._keyframe(
                    300 + i, 40 + i, images[i], header, _prov(40 + i),
                    'rev1-occ-%d' % i))
                assert _wait(lambda i=i: (
                    controller.scheduler.snapshot().get('pending') is not None
                    or len(provider.get_train_cameras()) >= i + 1))
                cam = provider.get_train_cameras()[-1]
                result = controller.poll(
                    now_mono_ns=clock(), map_epoch=0,
                    camera_provider=provider,
                    render_fn=TDL._fake_render(TDL._points(cam)))
                assert result.get('reason') == 'commit_accepted', (i, result)
                metrics = _publish(controller, publisher, probe, clock, last_stamp,
                                   observation=result['observation'])
                commits.append(metrics)
                assert metrics['external_ack'] is False
                assert metrics['publish_call_mono_ns'] is not None
                assert metrics['publish_return_mono_ns'] is not None
                assert metrics['observation_recv_age_sec'] is not None
            # Expired confirmed group is still published as an explicit clear.
            expired_before = len(publisher.messages)
            clock.set(2_000_000_000)
            cleared = _publish(controller, publisher, probe, clock, last_stamp)
            assert len(publisher.messages) == expired_before + 1
            assert cleared['published_cells'] == 0
            # No confirmed cells also produces one explicit clear cloud.
            empty_before = len(publisher.messages)
            empty_controller = _controller(
                _ledger(Path(td) / 'empty-ledger'), _gate(clock), _map(clock),
                clock)
            empty = _publish(empty_controller, publisher, probe, clock,
                             last_stamp)
            assert empty['published_cells'] == 0
            assert len(publisher.messages) == empty_before + 1
            # Legacy old-branch publish remains after the no-camera/AUX paths.
            lines = (ROOT / 'train_slam.py').read_text(encoding='utf-8').splitlines()
            live_call = next(i + 1 for i, line in enumerate(lines)
                             if '_live_publish_metrics = _publish_dynamic_voxel_snapshot' in line)
            legacy_call = next(i + 1 for i, line in enumerate(lines)
                               if 'publisher=(dynamic_voxel_pub if _legacy_due' in line)
            no_camera = next(i + 1 for i, line in enumerate(lines)
                             if 'No cameras yet, sleeping' in line)
            aux_lines = [i + 1 for i, line in enumerate(lines)
                         if "_aux_decision['action'] == 'skip" in line
                         or "_aux_decision['action'] == 'skip_rgb'" in line]
            assert live_call < no_camera < legacy_call, (live_call, no_camera, legacy_call)
            assert all(line < legacy_call for line in aux_lines), (aux_lines, legacy_call)
            result = {
                'commits': commits,
                'map_total_updates': int(controller.voxel_map.total_updates),
                'confirmed_cells': int(commits[-1]['confirmed_cells']),
                'local_publish_calls': len(publisher.messages),
                'expired_clear_published': int(cleared['published_cells'] == 0),
                'no_cells_clear_published': int(
                    empty['published_cells'] == 0
                    and len(publisher.messages) == empty_before + 1),
                'external_ack': bool(any(m['external_ack'] for m in commits)),
                'probe_events': len(probe.events),
                'last_probe_has_recv_age': (
                    probe.events[-1]['observation_recv_age_sec'] is not None),
                'live_call_line': live_call,
                'no_camera_continue_line': no_camera,
                'legacy_call_line': legacy_call,
                'aux_continue_lines': aux_lines,
                'legacy_publish_still_after_aux_and_no_camera': True,
            }
            assert result['map_total_updates'] == 3
            assert result['confirmed_cells'] > 0
            assert result['local_publish_calls'] == 5
            assert result['external_ack'] is False
        finally:
            provider.shutdown()
            controller.shutdown()
        check('B1 three evidence commits -> confirmed -> production gate -> '
              'local publish; expired/no-cell clear; legacy timing preserved')
        return result


def scenario_b2_two_thread_handoff():
    """Actual producer/consumer threads around offer/store and claim/read."""
    from utils.dynamic_order_live import LiveOrderAudit
    with tempfile.TemporaryDirectory() as td:
        clock = TDL.FakeClock(50_000_000)
        controller = _controller(
            _ledger(td), _gate(clock), _map(clock), clock,
            audit=LiveOrderAudit(Path(td) / 'trace.jsonl', enabled=True))
        n = 24
        cameras = {}
        for i in range(n):
            uid = 500 + i
            cameras[str(uid)] = _camera(
                uid, _image(uid), 1000.0 + i * 0.03, _prov(60 + i),
                'rev1-thread-%d' % i, 50_000_000 + i * 1_000_000)

        class FakeProvider:
            def borrow_train_camera(self, uid):
                return cameras.get(str(uid))

        provider = FakeProvider()
        producer_done = threading.Event()
        offer_results = []
        errors = []

        def producer():
            try:
                for i in range(n):
                    clock.set(50_000_000 + i * 1_000_000)
                    cam = cameras[str(500 + i)]
                    offer_results.append(controller.note_camera_accepted(
                        cam, split='train', is_test_frame=False, history=False,
                        now_mono_ns=clock()))
                    time.sleep(0.001)
            except BaseException as exc:  # pragma: no cover - surfaced below
                errors.append(repr(exc))
            finally:
                producer_done.set()

        point = np.asarray([[0.0, 0.0, 2.0], [0.2, 0.0, 2.0]],
                           dtype=np.float32)

        def consumer():
            deadline = time.time() + 6.0
            while time.time() < deadline:
                snapshot = controller.scheduler.snapshot()
                if (producer_done.is_set() and snapshot.get('pending') is None
                        and snapshot.get('active') is None):
                    return
                try:
                    controller.poll(
                        now_mono_ns=clock(), map_epoch=0,
                        camera_provider=provider,
                        render_fn=TDL._fake_render(point))
                except BaseException as exc:  # pragma: no cover
                    errors.append(repr(exc))
                    return
                time.sleep(0.0005)

        producer_thread = threading.Thread(target=producer)
        consumer_thread = threading.Thread(target=consumer)
        producer_thread.start()
        consumer_thread.start()
        producer_thread.join()
        consumer_thread.join()
        assert not errors, errors
        accepted = sum(1 for row in offer_results if row.get('accepted'))
        audit = controller.audit.snapshot()
        offer_rows = [row for row in audit['tail']
                      if row.get('event') == 'offer_accepted']
        identity_fields = ('token', 'frame_occurrence', 'frame_uid',
                           'evidence_id', 'cloud_source_ts')
        missing_identity = [row for row in offer_rows
                            if any(row.get(field) is None for field in identity_fields)]
        result = {
            'offers': len(offer_results),
            'offer_accepted': accepted,
            'map_total_updates': int(controller.voxel_map.total_updates),
            'committed': int(controller.snapshot()['counters']['committed']),
            'admission_not_permitted': int(
                controller.snapshot()['counters'].get('handoff_missing_context', 0)),
            'handoff_missing_context': int(
                controller.snapshot()['counters']['handoff_missing_context']),
            'admission_entries_after': len(controller._admission_by_token),
            'evidence_entries_after': len(controller._evidence_by_token),
            'audit_offer_rows': len(offer_rows),
            'audit_offer_identity_missing': len(missing_identity),
        }
        assert result['offer_accepted'] == n, result
        assert result['handoff_missing_context'] == 0, result
        assert result['map_total_updates'] == result['committed'], result
        assert result['admission_entries_after'] == 0, result
        assert result['evidence_entries_after'] == 0, result
        assert result['audit_offer_identity_missing'] == 0, result
        controller.shutdown()
        check('B2 two-thread offer/store vs claim/read handoff keeps context, '
              'uses stable audit items, and leaks no token entries')
        return result


def scenario_b3_same_cloud_binding():
    """Real ros_bridge: depth/evidence/provenance from exactly one best cloud."""
    import ros_bridge
    bridge = object.__new__(ros_bridge.SLAMDataBridge)
    bridge._pc_cache = []
    bridge._pc_cache_lock = threading.Lock()
    bridge._verbose_logs = False

    def cloud(ts, provenance, evidence_id, recv):
        return {'ts': float(ts), 'xyz': np.array([[0., 0., 2.]], np.float32),
                'input_provenance': provenance, 'evidence_id': evidence_id,
                'recv_mono_ns': recv, 'clock_domain': DOMAIN,
                'stream_id': STREAM}

    pose = np.eye(4, dtype=np.float32)
    K = np.eye(3, dtype=np.float32)
    bridge._pc_cache.append(cloud(100.00, 'PROV_A', 'evA', 10))
    first = bridge.get_lidar_depth_with_metadata(
        100.02, pose, K, 20, 20, max_dt=0.1, return_evidence=True,
        return_binding=True)
    bridge._pc_cache.append(cloud(100.03, 'PROV_B', 'evB', 20))
    second = bridge.get_lidar_depth_with_metadata(
        100.02, pose, K, 20, 20, max_dt=0.1, return_evidence=True,
        return_binding=True)

    tie = object.__new__(ros_bridge.SLAMDataBridge)
    tie._pc_cache = [cloud(200.00, 'PROV_A', 'evA2', 10),
                     cloud(200.00, 'PROV_C', 'evC', 20)]
    tie._pc_cache_lock = threading.Lock()
    tie._verbose_logs = False
    tie_result = tie.get_lidar_depth_with_metadata(
        200.00, pose, K, 20, 20, max_dt=0.1, return_evidence=True,
        return_binding=True)

    legacy3 = bridge.get_lidar_depth_with_metadata(100.02, pose, K, 20, 20)
    legacy4 = bridge.get_lidar_depth_with_metadata(
        100.02, pose, K, 20, 20, return_evidence=True)

    # The live CameraProvider path must not invoke the separate provenance API.
    with tempfile.TemporaryDirectory() as td:
        clock = TDL.FakeClock(50_000_000)
        controller = _controller(_ledger(td), _gate(clock), _map(clock), clock)
        image = _image(700)
        manifest = TDL._split_file(td, [{
            'record_index': 70, 'image_md5': image_md5_uint8(image),
            'split': 'train'}])
        provider, provider_bridge = TDL._make_provider(
            Path(td) / 'model', controller=controller, split_index=manifest,
            clock=clock, provenance=_prov(70))

        def _forbidden(*args, **kwargs):
            raise AssertionError('second provenance lookup was called')

        provider_bridge.get_lidar_provenance = _forbidden
        try:
            provider._kf_queue.put(TDL._keyframe(
                700, 70, image, 1000.0, _prov(70), 'rev1-bind'))
            assert _wait(lambda: len(provider.get_train_cameras()) == 1)
            cam = provider.get_train_cameras()[0]
            assert cam.lidar_input_provenance == _prov(70)
            assert cam.lidar_binding.get('input_provenance') == _prov(70)
        finally:
            provider.shutdown()
            controller.shutdown()

    def same(record):
        depth, dt, ts, evidence, binding = record
        return (evidence.get('evidence_id') == binding.get('evidence_id')
                and ts == binding.get('cloud_ts')
                and evidence.get('source_ts') == ts)

    result = {
        'first_same_record': same(first),
        'first_cloud_ts': first[2],
        'first_evidence': first[3]['evidence_id'],
        'first_provenance': first[4]['input_provenance'],
        'second_same_record': same(second),
        'second_cloud_ts': second[2],
        'second_evidence': second[3]['evidence_id'],
        'second_provenance': second[4]['input_provenance'],
        'cache_update_mixes_records': (first[4]['input_provenance']
                                       != second[4]['input_provenance']),
        'same_header_same_record': same(tie_result),
        'same_header_evidence': tie_result[3]['evidence_id'],
        'same_header_provenance': tie_result[4]['input_provenance'],
        'legacy_3_tuple': len(legacy3) == 3,
        'legacy_4_tuple': len(legacy4) == 4,
        'live_path_second_provenance_lookup': False,
    }
    assert result['first_same_record'] and result['first_provenance'] == 'PROV_A'
    assert result['second_same_record'] and result['second_provenance'] == 'PROV_B'
    assert result['same_header_same_record']
    assert result['legacy_3_tuple'] and result['legacy_4_tuple']
    check('B3 one ros_bridge best selection binds depth/evidence/provenance; '
          'cache update and same-header messages cannot mix records')
    return result


def scenario_b4_startup_validation():
    """Missing frozen split/ledger/gate/stream refuses to start."""
    def validate(provider, r3, gate):
        return PROD['_validate_dynamic_order_live_preconditions'](
            provider, r3, gate)

    good_split = SimpleNamespace(records={0: {'split': 'train'}})
    good_r3 = SimpleNamespace(ledger=object())
    good_gate = SimpleNamespace(enabled=True)
    good_provider = SimpleNamespace(
        _identity_split=good_split,
        _bridge=SimpleNamespace(cloud_topic=STREAM))
    ledger, stream = validate(good_provider, good_r3, good_gate)
    failures = {}

    def expect(name, provider, r3, gate):
        try:
            validate(provider, r3, gate)
        except SystemExit as exc:
            failures[name] = str(exc)
        else:
            failures[name] = None

    expect('missing_split', SimpleNamespace(
        _identity_split=None, _bridge=good_provider._bridge), good_r3, good_gate)
    expect('empty_split', SimpleNamespace(
        _identity_split=SimpleNamespace(records={}),
        _bridge=good_provider._bridge), good_r3, good_gate)
    expect('missing_ledger', good_provider, SimpleNamespace(ledger=None), good_gate)
    expect('missing_gate', good_provider, good_r3,
           SimpleNamespace(enabled=False))
    expect('missing_stream', SimpleNamespace(
        _identity_split=good_split, _bridge=None), good_r3, good_gate)

    startup = (ROOT / 'train_slam.py').read_text(encoding='utf-8')
    result = {
        'valid_ledger_returned': ledger is good_r3.ledger,
        'valid_stream': stream,
        'failures': failures,
        'startup_calls_shared_helper': (
            '_validate_dynamic_order_live_preconditions(' in startup),
    }
    assert result['valid_ledger_returned'] and result['valid_stream'] == STREAM
    assert all(value for value in failures.values()), failures
    assert 'split_not_train' in failures['missing_split']
    assert result['startup_calls_shared_helper']
    check('B4 startup rejects missing frozen split as an explicit configuration '
          'error, plus missing R3/gate/stream; valid config passes')
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--json', default='')
    args = parser.parse_args()
    original_cuda = torch.Tensor.cuda
    torch.Tensor.cuda = lambda self, *a, **k: self
    try:
        checks = {
            'B1_commit_gate_publish': scenario_b1_commit_then_publish(),
            'B2_two_thread_handoff': scenario_b2_two_thread_handoff(),
            'B3_same_cloud_binding': scenario_b3_same_cloud_binding(),
            'B4_startup_validation': scenario_b4_startup_validation(),
        }
    finally:
        torch.Tensor.cuda = original_cuda
    payload = {
        'schema': 'tmr-dynamic-order-live-revision1-cpu-v1',
        'checks': checks,
        'passed': len(PASSED), 'failed': 0, 'total': len(PASSED),
        'cuda_visible_devices': os.environ.get('CUDA_VISIBLE_DEVICES'),
        'mocked_inputs_only': ['camera image/depth arrays', 'GPU render output'],
        'limits': {
            'deadline_from_cloud_recv_ns': 100_000_000,
            'pending': 1, 'active': 1, 'min_hits': 3,
            'min_observation_dt_sec': 0.01,
            'min_observation_span_sec': 0.05,
            'observation_window_sec': 0.5,
        },
        'not_validated': [
            'real GPU render cost / 0.1 s reachability',
            'actual ROS publish/subscriber timing',
            'actual bag/run identity per accepted frame',
        ],
    }
    text = json.dumps(payload, indent=2, sort_keys=True) + '\n'
    print(text)
    if args.json:
        target = Path(args.json)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding='utf-8')
    print('SVC-D2 REV1 CPU RESULT: %d passed / 0 failed / %d total'
          % (len(PASSED), len(PASSED)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
