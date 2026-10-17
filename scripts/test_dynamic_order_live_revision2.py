#!/usr/bin/env python3
"""SVC-D2 revision2 CPU check for D2-B1-REGRESSION only.

No ROS master, bag, GPU rasterizer, CUDA device, or training process starts.
The real CameraProvider ingestion/acceptance, BoundaryLedger, StopGate,
DynamicVoxelMap, D1 controlled commit and the *actual production live-loop
dispatch block extracted from train_slam.py by AST* are executed.  The helper
is never hand-called to stand in for a production clear.

The scenarios start from three real accepted evidences, real commits and a
non-empty local publish.  Then one independent publisher enters a source stall
(``no_pending``) or an empty-candidate frame (``no_candidates``) at original
recv + 120 ms and must receive exactly one new empty clear from the production
dispatch.  Re-polling must not clear again.  A mixed-age map proves the group
expiry is the earliest cell/reference recv + 100 ms, not the newest single
observation, and a fresh group is not cleared early.  A controller with no
prior non-empty publish emits no meaningless clear.

Run:
    CUDA_VISIBLE_DEVICES="" python scripts/test_dynamic_order_live_revision2.py \
      --json output/s6/tmr_preflight/dynamic_order_live/revision2/results/cpu_revision2.json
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
DOMAIN = 'live-revision2-domain'
RUN_ID = 'live-revision2-run'
BAG_SHA = 'd' * 64


def _load_tdl():
    spec = importlib.util.spec_from_file_location(
        'tdl_revision2_helpers', ROOT / 'scripts/test_dynamic_order_live.py')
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
    src = path.read_text(encoding='utf-8')
    parsed = ast.parse(src)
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
        'deque': __import__('collections').deque, 'math': __import__('math'),
        'validate_evidence': validate_evidence,
        'evaluate_publish_gate': evaluate_publish_gate,
        'PointCloud2': PointCloud2, 'PointField': PointField,
        'Header': Header, 'rospy': rospy,
        'PROCESS_CLOCK_DOMAIN': DOMAIN,
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'),
         namespace)
    return namespace, parsed, src


PROD, TRAIN_AST, TRAIN_SRC = _prod_helpers()


def _extract_live_dispatch():
    """Extract the actual ``if dynamic_order_live is not None`` loop block."""
    found = []
    for node in ast.walk(TRAIN_AST):
        if not isinstance(node, ast.If):
            continue
        segment = ast.get_source_segment(TRAIN_SRC, node) or ''
        if ('dynamic_order_live is not None' in segment
                and 'dynamic_order_live.poll(' in segment
                and '_publish_dynamic_voxel_snapshot' in segment):
            found.append((node, segment))
    assert len(found) == 1, [n.lineno for n, _ in found]
    node, segment = found[0]
    module = ast.Module(body=[node], type_ignores=[])
    ast.fix_missing_locations(module)
    return node.lineno, node.end_lineno, segment, compile(
        module, str(ROOT / 'train_slam.py'), 'exec')


LIVE_LINE0, LIVE_LINE1, LIVE_SEGMENT, LIVE_CODE = _extract_live_dispatch()


def check(name):
    PASSED.append(name)
    print('SVC-D2 REV2 CPU CHECK PASS: %s' % name)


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


def _camera(uid, image, header_ts, provenance, occurrence, recv_ns):
    cam = scene._keyframe_to_camera(
        TDL._keyframe(uid, 60 + uid, image, header_ts, provenance, occurrence),
        uid, 32., 32., 16., 12., 32, 24)
    cam.lidar_input_provenance = provenance
    cam.lidar_cloud_ts = float(header_ts)
    cam.lidar_evidence = build_evidence(
        'rev2-cloud:%d' % uid, int(recv_ns), DOMAIN, float(header_ts), STREAM,
        pair_source_ts=float(header_ts), pair_max_dt_sec=0.1)
    return cam


class CapturePublisher:
    def __init__(self):
        self.messages = []

    def publish(self, message):
        self.messages.append(message)


class _TimeShim:
    def __init__(self, clock):
        self._clock = clock

    def __getattr__(self, name):
        return getattr(time, name)

    def monotonic_ns(self):
        return int(self._clock())

    def perf_counter_ns(self):
        return int(self._clock())


def _wait(predicate, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.005)
    return False


def _make_env(controller, provider, publisher, clock, render_fn):
    shim = _TimeShim(clock)
    # The extracted helper runs with PROD as its globals, so its monotonic
    # stamps must follow the same fake clock as the production block.
    PROD['time'] = shim
    return {
        'dynamic_order_live': controller,
        '_publish_dynamic_voxel_snapshot':
            PROD['_publish_dynamic_voxel_snapshot'],
        'dynamic_voxel_map': controller.voxel_map,
        'dynamic_voxel_lock': controller.map_lock,
        'dynamic_voxel_pub': publisher,
        'iteration': 1,
        '_last_dynvoxel_stamp': [0.0],
        'slam_args': SimpleNamespace(
            dynamic_voxel_frontend_max_latency_sec=0.1,
            dynamic_voxel_frame_id='map'),
        'PROCESS_CLOCK_DOMAIN': DOMAIN,
        'offline_replay_dir': '/tmp',
        'svc_runtime': None,
        'rospy': __import__('rospy'),
        'time': shim,
        'gaussians': SimpleNamespace(map_epoch=0),
        'camera_provider': provider,
        '_dynamic_order_live_render': render_fn,
        'getattr': getattr, 'int': int, 'float': float, 'str': str,
        'bool': bool, 'lambda': lambda: None,
        '_live_publish_metrics': None,
        '_live_stale_publish_expiry_ns': None,
    }


def _dispatch(env):
    """Execute the production live-loop dispatch verbatim, not a helper call."""
    # The production variable survives iterations for tail logging.  Reset it
    # only so the harness can tell whether *this* dispatch published.
    env['_live_publish_metrics'] = None
    exec(LIVE_CODE, env)
    return (env.get('_live_publish_metrics'),
            env.get('_live_stale_publish_expiry_ns'))


def _last_recv_and_expiry(controller):
    with controller.map_lock:
        _, _, _, cell_evidence = controller.voxel_map.confirmed_with_evidence(
            controller.voxel_map.latest_observation_ts)
        latest = controller.voxel_map.latest_source_evidence
    recvs = [int(item['recv_mono_ns']) for item in cell_evidence
             if isinstance(item, dict) and 'recv_mono_ns' in item]
    if isinstance(latest, dict) and 'recv_mono_ns' in latest:
        recvs.append(int(latest['recv_mono_ns']))
    return (int(latest['recv_mono_ns']),
            (min(recvs) + 100_000_000 if recvs else None),
            len(cell_evidence))


def _drive_three_commits(td, prefix, *, empty_after=False):
    """Three real evidences -> real commits -> production non-empty publish."""
    clock = TDL.FakeClock(50_000_000)
    controller = _controller(
        _ledger(Path(td) / (prefix + '-ledger')), _gate(clock),
        _map(clock), clock)
    images = [_image(300 + i) for i in range(4)]
    manifest = TDL._split_file(td, [
        {'record_index': 40 + i, 'image_md5': image_md5_uint8(images[i]),
         'split': 'train'} for i in range(4)])
    provider, bridge = TDL._make_provider(
        Path(td) / (prefix + '-model'), controller=controller,
        split_index=manifest, clock=clock, provenance=_prov(40))
    publisher = CapturePublisher()
    env = _make_env(controller, provider, publisher, clock,
                    TDL._fake_render(np.zeros((0, 3), dtype=np.float32)))
    commits = []
    try:
        for i in range(3):
            clock.set(50_000_000 + i * 20_000_000)
            bridge.provenance = _prov(40 + i)
            header = 1000.0 + i * 0.03
            provider._kf_queue.put(TDL._keyframe(
                300 + i, 40 + i, images[i], header, _prov(40 + i),
                'rev2-occ-%d' % i))
            assert _wait(lambda i=i: (
                controller.scheduler.snapshot().get('pending') is not None
                or len(provider.get_train_cameras()) >= i + 1))
            assert _wait(lambda: (
                controller.scheduler.snapshot().get('pending') is not None))
            cam = provider.get_train_cameras()[-1]
            env['_dynamic_order_live_render'] = TDL._fake_render(TDL._points(cam))
            metrics, expiry = _dispatch(env)
            assert metrics is not None, 'production dispatch did not publish'
            commits.append({
                'poll_reason': 'commit_accepted',
                'published_cells': int(metrics['published_cells']),
                'confirmed_cells': int(metrics['confirmed_cells']),
                'local_publish_ok': bool(metrics['local_publish_ok']),
                'expiry_mono_ns': metrics['expiry_mono_ns'],
                'armed_expiry_ns': expiry,
                'publisher_messages': len(publisher.messages),
            })
        last_recv, expected_expiry, confirmed_group_cells = (
            _last_recv_and_expiry(controller))
        assert expected_expiry == int(commits[-1]['expiry_mono_ns']), (
            expected_expiry, commits[-1]['expiry_mono_ns'])
        assert int(commits[-1]['armed_expiry_ns']) == expected_expiry
        assert commits[-1]['published_cells'] > 0
        return {
            'td': None,
            'controller': controller,
            'provider': provider,
            'bridge': bridge,
            'publisher': publisher,
            'env': env,
            'clock': clock,
            'commits': commits,
            'last_recv_ns': last_recv,
            'expected_expiry_ns': expected_expiry,
            'confirmed_group_cells': confirmed_group_cells,
            'images': images,
            'manifest': manifest,
        }
    except BaseException:
        provider.shutdown()
        controller.shutdown()
        raise


def _close_case(case):
    case['provider'].shutdown()
    case['controller'].shutdown()


def _fresh_poll_no_clear(case, offset_ns):
    case['clock'].set(case['last_recv_ns'] + offset_ns)
    before = len(case['publisher'].messages)
    metrics, expiry = _dispatch(case['env'])
    return {
        'offset_ns': int(offset_ns),
        'poll_reason': case['env'].get('_live_result', {}).get('reason'),
        'metrics_present': metrics is not None,
        'publisher_messages_before': before,
        'publisher_messages_after': len(case['publisher'].messages),
        'armed_expiry_ns': expiry,
    }


def scenario_stall_clear():
    """Source stall: no_pending at original recv + 120 ms clears once."""
    with tempfile.TemporaryDirectory() as td:
        case = _drive_three_commits(td, 'stall')
        try:
            fresh = _fresh_poll_no_clear(case, 50_000_000)
            assert fresh['poll_reason'] == 'no_pending', fresh
            assert fresh['metrics_present'] is False, fresh
            assert fresh['publisher_messages_after'] == fresh['publisher_messages_before']
            assert fresh['armed_expiry_ns'] == case['expected_expiry_ns']

            case['clock'].set(case['last_recv_ns'] + 120_000_000)
            before = len(case['publisher'].messages)
            metrics, expiry = _dispatch(case['env'])
            after = len(case['publisher'].messages)
            assert case['env']['_live_result'].get('reason') == 'no_pending'
            assert metrics is not None, 'production stall dispatch did not clear'
            assert int(metrics['published_cells']) == 0, metrics
            assert bool(metrics['local_publish_ok']) is True
            assert int(metrics['expiry_mono_ns']) == case['expected_expiry_ns']
            assert after == before + 1, (before, after)
            assert case['publisher'].messages[-1].width == 0
            assert expiry is None, expiry

            # Re-poll at the same time: armed was released by the real local
            # clear, so there is no duplicate clear and no old non-empty repeat.
            repeat_before = len(case['publisher'].messages)
            repeat_metrics, repeat_expiry = _dispatch(case['env'])
            assert case['env']['_live_result'].get('reason') == 'no_pending'
            assert repeat_metrics is None, repeat_metrics
            assert repeat_expiry is None
            assert len(case['publisher'].messages) == repeat_before
            result = {
                'commits': case['commits'],
                'confirmed_group_cells': case['confirmed_group_cells'],
                'fresh_no_early_clear': fresh,
                'clear': {
                    'poll_reason': 'no_pending',
                    'offset_ns': 120_000_000,
                    'published_cells': int(metrics['published_cells']),
                    'expiry_mono_ns': int(metrics['expiry_mono_ns']),
                    'publisher_messages_before': before,
                    'publisher_messages_after': after,
                    'armed_after': expiry,
                },
                'repeat_poll_no_duplicate_clear': {
                    'publisher_messages_after_first': repeat_before,
                    'publisher_messages_after_repeat': len(
                        case['publisher'].messages),
                    'armed_after': repeat_expiry,
                    'metrics_present': repeat_metrics is not None,
                },
            }
            assert result['commits'][-1]['published_cells'] > 0
            assert result['clear']['published_cells'] == 0
            check('source stall no_pending reaches production gate/clear at '
                  'original recv + 120 ms, once, then disarms')
            return result
        finally:
            _close_case(case)


def scenario_empty_clear():
    """New empty-candidate frame: no_candidates at recv + 120 ms clears once."""
    with tempfile.TemporaryDirectory() as td:
        case = _drive_three_commits(td, 'empty')
        controller = case['controller']
        try:
            clock = case['clock']
            clock.set(case['last_recv_ns'] + 120_000_000)
            case['bridge'].provenance = _prov(43)
            case['provider']._kf_queue.put(TDL._keyframe(
                303, 43, case['images'][3], 1000.10, _prov(43),
                'rev2-empty-occ'))
            assert _wait(lambda: (
                controller.scheduler.snapshot().get('pending') is not None))
            case['env']['_dynamic_order_live_render'] = TDL._fake_render(
                np.zeros((0, 3), dtype=np.float32))
            before = len(case['publisher'].messages)
            metrics, expiry = _dispatch(case['env'])
            after = len(case['publisher'].messages)
            assert case['env']['_live_result'].get('reason') == 'no_candidates'
            assert metrics is not None, 'production empty dispatch did not clear'
            assert int(metrics['published_cells']) == 0, metrics
            assert bool(metrics['local_publish_ok']) is True
            assert int(metrics['expiry_mono_ns']) == case['expected_expiry_ns']
            assert after == before + 1, (before, after)
            assert case['publisher'].messages[-1].width == 0
            assert expiry is None, expiry

            repeat_before = len(case['publisher'].messages)
            repeat_metrics, repeat_expiry = _dispatch(case['env'])
            assert case['env']['_live_result'].get('reason') == 'no_pending'
            assert repeat_metrics is None, repeat_metrics
            assert repeat_expiry is None
            assert len(case['publisher'].messages) == repeat_before
            result = {
                'commits': case['commits'],
                'confirmed_group_cells': case['confirmed_group_cells'],
                'clear': {
                    'poll_reason': 'no_candidates',
                    'offset_ns': 120_000_000,
                    'published_cells': int(metrics['published_cells']),
                    'expiry_mono_ns': int(metrics['expiry_mono_ns']),
                    'publisher_messages_before': before,
                    'publisher_messages_after': after,
                    'armed_after': expiry,
                },
                'repeat_poll_no_duplicate_clear': {
                    'publisher_messages_after_first': repeat_before,
                    'publisher_messages_after_repeat': len(
                        case['publisher'].messages),
                    'armed_after': repeat_expiry,
                    'metrics_present': repeat_metrics is not None,
                },
            }
            check('empty candidates no_candidates reaches production gate/clear '
                  'at original recv + 120 ms, once, then disarms')
            return result
        finally:
            _close_case(case)


def scenario_mixed_age_expiry():
    """Old A cells + fresh B reference: group expires at the oldest member."""
    with tempfile.TemporaryDirectory() as td:
        clock = TDL.FakeClock(50_000_000)
        controller = _controller(
            _ledger(Path(td) / 'mixed-ledger'), _gate(clock),
            _map(clock), clock)
        cameras = {}
        plan = [
            (380, 1000.00, 45_000_000, [[0.0, 0.0, 2.0]]),
            (381, 1000.03, 65_000_000, [[0.0, 0.0, 2.0]]),
            (382, 1000.06, 85_000_000, [[0.0, 0.0, 2.0]]),
            (383, 1000.10, 105_000_000, [[1.0, 0.0, 2.0]]),
            (384, 1000.13, 125_000_000, [[1.0, 0.0, 2.0]]),
            (385, 1000.16, 145_000_000, [[1.0, 0.0, 2.0]]),
        ]
        for i, (uid, header, recv, _) in enumerate(plan):
            cam = _camera(uid, _image(uid), header, _prov(80 + i),
                          'rev2-age-%d' % i, recv)
            cameras[str(uid)] = cam

        class FakeProvider:
            def borrow_train_camera(self, uid):
                return cameras.get(str(uid))

        publisher = CapturePublisher()
        env = _make_env(controller, FakeProvider(), publisher, clock,
                        TDL._fake_render(np.zeros((0, 3), np.float32)))
        commits = []
        try:
            for i, (uid, header, recv, points) in enumerate(plan):
                clock.set(recv + 5_000_000)
                assert controller.note_camera_accepted(
                    cameras[str(uid)], split='train', is_test_frame=False,
                    history=False, now_mono_ns=clock())['accepted']
                env['_dynamic_order_live_render'] = TDL._fake_render(
                    np.asarray(points, dtype=np.float32))
                metrics, expiry = _dispatch(env)
                assert metrics is not None
                assert case_reason(env) == 'commit_accepted', env['_live_result']
                commits.append({
                    'uid': uid,
                    'recv_ns': recv,
                    'published_cells': int(metrics['published_cells']),
                    'confirmed_cells': int(metrics['confirmed_cells']),
                    'expiry_mono_ns': metrics['expiry_mono_ns'],
                    'armed_expiry_ns': expiry,
                })
            # Old A last recv 85 ms, fresh B/latest reference 145 ms.
            assert int(commits[-1]['expiry_mono_ns']) == 185_000_000, commits[-1]
            assert int(commits[-1]['armed_expiry_ns']) == 185_000_000

            # 180 ms: the old A cells are still inside the group deadline.
            clock.set(180_000_000)
            fresh_before = len(publisher.messages)
            fresh_metrics, fresh_expiry = _dispatch(env)
            assert case_reason(env) == 'no_pending'
            assert fresh_metrics is None
            assert fresh_expiry == 185_000_000
            assert len(publisher.messages) == fresh_before

            # 200 ms: the new B observation cannot extend the old A expiry.
            clock.set(200_000_000)
            before = len(publisher.messages)
            clear_metrics, clear_expiry = _dispatch(env)
            after = len(publisher.messages)
            assert case_reason(env) == 'no_pending'
            assert clear_metrics is not None
            assert int(clear_metrics['published_cells']) == 0
            assert int(clear_metrics['expiry_mono_ns']) == 185_000_000
            assert after == before + 1
            assert clear_expiry is None
            result = {
                'commits': commits,
                'old_group_last_recv_ns': 85_000_000,
                'latest_reference_recv_ns': 145_000_000,
                'group_expiry_ns': 185_000_000,
                'newest_observation_would_expire_ns': 245_000_000,
                'fresh_at_180ms': {
                    'metrics_present': fresh_metrics is not None,
                    'armed_expiry_ns': fresh_expiry,
                    'publisher_messages': fresh_before,
                },
                'clear_at_200ms': {
                    'published_cells': int(clear_metrics['published_cells']),
                    'expiry_mono_ns': int(clear_metrics['expiry_mono_ns']),
                    'publisher_messages_before': before,
                    'publisher_messages_after': after,
                    'armed_after': clear_expiry,
                },
            }
            check('mixed-age group expires at earliest cell/reference recv + '
                  '100 ms; fresh reference does not renew it')
            return result
        finally:
            controller.shutdown()


def case_reason(env):
    result = env.get('_live_result') or {}
    return result.get('reason')


def scenario_no_prior_nonempty():
    """With no prior non-empty publish, a non-commit poll emits no clear."""
    with tempfile.TemporaryDirectory() as td:
        clock = TDL.FakeClock(50_000_000)
        controller = _controller(
            _ledger(Path(td) / 'none-ledger'), _gate(clock), _map(clock),
            clock)
        publisher = CapturePublisher()
        env = _make_env(controller, SimpleNamespace(
            borrow_train_camera=lambda uid: None), publisher, clock,
            TDL._fake_render(np.zeros((0, 3), np.float32)))
        try:
            clock.set(120_000_000)
            metrics, expiry = _dispatch(env)
            assert case_reason(env) == 'no_pending'
            assert metrics is None, metrics
            assert expiry is None
            assert len(publisher.messages) == 0
            result = {
                'poll_reason': case_reason(env),
                'metrics_present': metrics is not None,
                'armed_expiry_ns': expiry,
                'publisher_messages': len(publisher.messages),
            }
            check('no prior non-empty publish -> no meaningless repeated clear')
            return result
        finally:
            controller.shutdown()


def scenario_static_placement():
    lines = TRAIN_SRC.splitlines()

    def lineno(needle):
        return next(i + 1 for i, line in enumerate(lines) if needle in line)

    poll = lineno('dynamic_order_live.poll(')
    live_publish = lineno(
        '_live_publish_metrics = _publish_dynamic_voxel_snapshot')
    no_camera = lineno('No cameras yet, sleeping')
    legacy = lineno('publisher=(dynamic_voxel_pub if _legacy_due')

    def continue_after(needle):
        start = lineno(needle)
        return next(i + 1 for i in range(start, len(lines))
                    if lines[i].strip() == 'continue')

    aux_rgb = continue_after("_aux_decision['action'] == 'skip_rgb'")
    aux_skip = continue_after("_aux_decision['action'] == 'skip'")
    result = {
        'dispatch_line_range': [LIVE_LINE0, LIVE_LINE1],
        'poll_line': poll,
        'live_publish_call_line': live_publish,
        'no_camera_continue_line': no_camera,
        'aux_skip_rgb_continue_line': aux_rgb,
        'aux_skip_continue_line': aux_skip,
        'legacy_publish_line': legacy,
        'dispatch_before_all_old_continues': (
            LIVE_LINE1 < min(no_camera, aux_rgb, aux_skip)),
        'live_publish_before_all_old_continues': (
            live_publish < min(no_camera, aux_rgb, aux_skip)),
        'legacy_publish_still_after_all_old_continues': (
            legacy > max(no_camera, aux_rgb, aux_skip)),
        'non_commit_reaches_same_helper': (
            "_live_stale_publish_expiry_ns is not None" in LIVE_SEGMENT
            and '_live_publish_due = True' in LIVE_SEGMENT),
        'state_after_local_publish_only': (
            "get('local_publish_ok')" in LIVE_SEGMENT
            and 'local_publish_ok' in LIVE_SEGMENT),
        'external_ack_absent': 'external_ack' not in LIVE_SEGMENT,
        'no_new_thread_or_timer': 'threading.Thread' not in LIVE_SEGMENT,
    }
    assert result['dispatch_before_all_old_continues'], result
    assert result['live_publish_before_all_old_continues'], result
    assert result['legacy_publish_still_after_all_old_continues'], result
    assert result['non_commit_reaches_same_helper'], result
    assert result['state_after_local_publish_only'], result
    assert result['external_ack_absent'] and result['no_new_thread_or_timer']
    check('production dispatch stays before no-camera/AUX continues; legacy '
          'publish timing unchanged; no thread/timer or external ACK')
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--json', default='')
    args = parser.parse_args()
    original_cuda = torch.Tensor.cuda
    torch.Tensor.cuda = lambda self, *a, **k: self
    original_prod_time = PROD['time']
    try:
        # Each scenario installs its own clock shim through _make_env; the
        # module-level helper namespace must keep following it.
        checks = {
            'stall_no_pending_clear': scenario_stall_clear(),
            'empty_no_candidates_clear': scenario_empty_clear(),
            'mixed_age_earliest_expiry': scenario_mixed_age_expiry(),
            'no_prior_nonempty_no_clear': scenario_no_prior_nonempty(),
            'static_placement': scenario_static_placement(),
        }
    finally:
        PROD['time'] = original_prod_time
        torch.Tensor.cuda = original_cuda
    payload = {
        'schema': 'tmr-dynamic-order-live-revision2-cpu-v1',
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
            'no_new_thread_or_fixed_rate': True,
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
    print('SVC-D2 REV2 CPU RESULT: %d passed / 0 failed / %d total'
          % (len(PASSED), len(PASSED)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
