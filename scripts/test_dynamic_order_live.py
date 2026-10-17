#!/usr/bin/env python3
"""SVC-D2 CPU acceptance for the default-off ordered dynamic channel.

No ROS master, bag, CUDA device, rasterizer, or training process is started.
The production ``CameraProvider`` ingestion/acceptance path, the real
``BoundaryLedger`` classification, the real ``DynamicVoxelMap`` and candidate
helper (compiled from ``train_slam.py``), ``StopGate``, D1 scheduler and
controlled commit are executed.  Only the camera/depth source and CUDA output
are fake inputs, as permitted for CPU wiring acceptance.

Run:
    CUDA_VISIBLE_DEVICES="" python scripts/test_dynamic_order_live.py
"""
from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import queue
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
from utils.dynamic_order_live import (  # noqa: E402
    DynamicOrderLiveController, LiveOrderAudit)
from utils.evidence_clock import build_evidence  # noqa: E402
from utils.image_identity import image_md5_uint8  # noqa: E402
from utils.source_identity import SourceSplitIndex  # noqa: E402
from utils.stop_gate import StopGate  # noqa: E402
from utils.tmr_boundary import BoundaryLedger  # noqa: E402


RUN_ID = 'live-run'
BAG_SHA = 'c' * 64
STREAM = '/points'
DOMAIN = 'live-domain'
PASSED = []


def check(name):
    PASSED.append(name)
    print('SVC-D2 CPU CHECK PASS: %s' % name)


class FakeClock:
    def __init__(self, ns=50_000_000):
        self.ns = int(ns)

    def __call__(self):
        return int(self.ns)

    def set(self, ns):
        self.ns = int(ns)


def _real_train_helpers():
    path = ROOT / 'train_slam.py'
    parsed = ast.parse(path.read_text(encoding='utf-8'))
    names = {
        '_camera_w2c', '_camera_intrinsics', '_dynamic_mask_to_world_points',
        '_compute_dynamic_candidates', 'DynamicVoxelMap',
    }
    nodes = [node for node in parsed.body
             if getattr(node, 'name', None) in names]
    from utils.evidence_clock import validate_evidence
    namespace = {
        'np': np, 'torch': torch, 'time': time, 'threading': threading,
        'deque': __import__('collections').deque,
        'validate_evidence': validate_evidence,
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'),
         namespace)
    return namespace


HELPERS = _real_train_helpers()


def _mapping():
    return {
        'scope': 'bag_record',
        'publication_origin_sec': 1000.0,
        'topic_offsets_sec': {'rgb': 0.0, 'cloud': 0.0, 'odom': 0.0},
        'bag_run_id': RUN_ID,
        'bag_sha256': BAG_SHA,
    }


def _provenance(index, progress=10.0):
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


def _image(uid, height=24, width=32):
    image = np.zeros((height, width, 3), dtype=np.uint8)
    image.reshape(-1)[:16] = np.frombuffer(int(uid).to_bytes(8, 'little') * 2,
                                           dtype=np.uint8)
    return image


def _manifest(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {'schema': 'tmr-v2-identity-split-v1', 'bag_sha256': BAG_SHA,
               'records': rows}
    path.write_text(json.dumps(payload), encoding='utf-8')
    return SourceSplitIndex(payload, str(path))


class FakeBridge:
    """Only the camera↔cloud GPU depth product is fake; classification/state is real."""

    cloud_topic = STREAM

    def __init__(self, clock, *, provenance=None, depth_value=2.0):
        self.clock = clock
        self.provenance = provenance
        self.depth_value = float(depth_value)
        self.calls = 0

    def get_lidar_depth_with_metadata(self, query_ts, pose, K, H, W,
                                      max_dt=0.3, return_evidence=False,
                                      return_binding=False):
        self.calls += 1
        depth = torch.full((int(H), int(W)), self.depth_value,
                           dtype=torch.float32)
        recv_ns = int(self.clock()) - 5_000_000
        evidence = build_evidence(
            'cloud:%d' % self.calls, recv_ns, DOMAIN, float(query_ts), STREAM,
            pair_source_ts=float(query_ts), pair_max_dt_sec=float(max_dt))
        values = [depth, 0.0, float(query_ts)]
        if return_evidence:
            values.append(evidence)
        if return_binding:
            # Same snapshot as depth/evidence; no second lookup is used.
            values.append({
                'schema': 'tmr-lidar-cloud-binding-v1',
                'cloud_ts': float(query_ts),
                'evidence_id': evidence['evidence_id'],
                'input_provenance': self.provenance,
                'stream_id': STREAM,
                'clock_domain': DOMAIN,
                'recv_mono_ns': recv_ns,
            })
        return tuple(values)

    def get_lidar_provenance(self, query_ts, max_dt=0.3):
        return self.provenance

    def kf_stats(self):
        return {}


def _gate(clock, *, ready_ns=0, deadline_ns=1_000_000_000,
          margin_ns=100_000_000):
    gate = StopGate(enabled=True, margin_ns=margin_ns, clock=clock)
    gate.bind(ready_ns, deadline_ns)
    return gate


def _map(clock):
    return HELPERS['DynamicVoxelMap'](
        0.1, 3, 0.5, 0.01, 0.05, 0.5, ordered=True,
        clock_domain=DOMAIN, expected_stream_id=STREAM,
        pair_max_dt_sec=0.1)


def _controller(ledger, gate, voxel_map, clock, *, audit=None, enabled=True):
    return DynamicOrderLiveController(
        ledger=ledger, gate=gate, voxel_map=voxel_map,
        expected_stream_id=STREAM, clock_domain=DOMAIN,
        expected_bag_run_id=RUN_ID, expected_bag_sha256=BAG_SHA,
        audit=audit, render_lock=threading.RLock(),
        map_lock=threading.RLock(), enabled=enabled, clock=clock,
        max_receive_age_ns=100_000_000)


def _fake_render(candidates, *, complete_ns=None, fail=False):
    def render_fn(camera, item):
        if fail:
            raise RuntimeError('cuda synchronize failed')
        points = np.asarray(candidates, dtype=np.float32).reshape(-1, 3)
        meta = {'gpu_evidence': 'torch_cuda_synchronize',
                'complete_mono_ns': int(complete_ns or time.monotonic_ns())}
        return points, meta
    return render_fn


def _points(cam, mask=True):
    """Use the real production candidate helper; GPU depth output is fake."""
    h, w = int(cam.image_height_input), int(cam.image_width_input)
    depth = torch.full((h, w), 2.0, dtype=torch.float32)
    dynamic_mask = torch.full((h, w), bool(mask), dtype=torch.bool)
    return HELPERS['_compute_dynamic_candidates'](
        dynamic_mask, depth, 0.0, max_dt=0.1, cam=cam)


def _keyframe(uid, record_index, image, header_ts, provenance,
              occurrence):
    return {
        'image': image,
        'pose': np.eye(4, dtype=np.float32),
        'ts': time.time(),
        'header_ts': float(header_ts),
        'recv_ts': time.time(),
        'odom_header_ts': float(header_ts),
        'flow_occurrence_id': occurrence,
        'input_provenance': provenance,
    }


def _make_provider(directory, *, controller=None, split_index=None,
                   clock=None, provenance=None):
    bridge = FakeBridge(clock, provenance=provenance)
    provider = scene.CameraProvider(
        queue.Queue(), str(directory), 32., 32., 16., 12., 32, 24,
        window_size=8, test_every=0, max_keyframe_age_sec=0,
        lidar_depth_max_dt=0.1,
        frame_lifecycle=None, history_enabled=False, fixed_review_uids=(),
        min_pose_step_m=0, min_pose_rot_deg=0,
        identity_split_manifest=(None if split_index is None else split_index.path),
        dynamic_order_live=controller)
    provider._bridge = bridge
    return provider, bridge


def _wait(predicate, timeout=4.0):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def _ledger(directory):
    return BoundaryLedger(directory, _mapping(), 140.0)


def _split_file(directory, rows):
    path = Path(directory) / 'identity_split.json'
    return _manifest(path, rows)


def scenario_positive_provider_path():
    with tempfile.TemporaryDirectory() as td:
        clock = FakeClock()
        ledger = _ledger(Path(td) / 'ledger')
        gate = _gate(clock)
        voxel_map = _map(clock)
        audit = LiveOrderAudit(Path(td) / 'trace.jsonl', enabled=True)
        controller = _controller(ledger, gate, voxel_map, clock, audit=audit)
        image = _image(0)
        manifest = _split_file(td, [{
            'record_index': 7, 'image_md5': image_md5_uint8(image),
            'split': 'train'}])
        provider, bridge = _make_provider(
            Path(td) / 'model', controller=controller, split_index=manifest,
            clock=clock, provenance=_provenance(7))
        try:
            provider._kf_queue.put(_keyframe(0, 7, image, 1000.0,
                                             _provenance(7), 'occ-train-0'))
            assert _wait(lambda: len(provider.get_train_cameras()) == 1)
            snap = controller.scheduler.snapshot()
            assert snap['pending'] is not None, (
                controller.snapshot(), None if audit is None else audit.snapshot()['tail'][-3:])
            assert snap['active'] is None
            assert controller.snapshot()['active_camera_held'] is False
            assert len(voxel_map.cells) == 0
            result = controller.poll(
                now_mono_ns=clock(), map_epoch=0, camera_provider=provider,
                render_fn=_fake_render(_points(provider.get_train_cameras()[0])))
            assert result['consumed'] is True, result
            assert voxel_map.total_updates == 1
            assert controller.snapshot()['active_camera_held'] is False
            # Same actual camera/evidence cannot write twice.
            again = controller.note_camera_accepted(
                provider.get_train_cameras()[0], split='train',
                is_test_frame=False, history=False, now_mono_ns=clock())
            assert again['accepted'] is False
            assert again['reason'] == 'duplicate_evidence'
            assert voxel_map.total_updates == 1
            controller.shutdown()
            assert audit.snapshot()['counters']['trace_rows'] > 0
            terminal = Path(str(audit.path) + '.terminal.json')
            assert terminal.exists()
            assert json.loads(terminal.read_text())['trace_complete'] is True
        finally:
            provider.shutdown()
        check('positive real CameraProvider accept -> offer -> lease -> '
              'candidate -> D1 commit; duplicate evidence writes once')


def scenario_split_test_and_provenance_rejected():
    with tempfile.TemporaryDirectory() as td:
        clock = FakeClock()
        ledger = _ledger(Path(td) / 'ledger')
        gate = _gate(clock)
        voxel_map = _map(clock)
        controller = _controller(ledger, gate, voxel_map, clock)
        image = _image(1)
        manifest = _split_file(td, [{
            'record_index': 8, 'image_md5': image_md5_uint8(image),
            'split': 'test'}])
        provider, _ = _make_provider(
            Path(td) / 'model', controller=controller, split_index=manifest,
            clock=clock, provenance=_provenance(8))
        try:
            provider._kf_queue.put(_keyframe(1, 8, image, 1001.0,
                                             _provenance(8), 'occ-test-1'))
            assert _wait(lambda: len(provider.get_test_cameras()) == 1)
            assert controller.scheduler.snapshot()['pending'] is None
            assert controller.snapshot()['counters']['admission_denied'] >= 1
            assert voxel_map.total_updates == 0
        finally:
            provider.shutdown()
            controller.shutdown()

        # Unknown provenance on an otherwise accepted train frame.
        clock2 = FakeClock()
        ledger2 = _ledger(Path(td) / 'ledger2')
        gate2 = _gate(clock2)
        map2 = _map(clock2)
        controller2 = _controller(ledger2, gate2, map2, clock2)
        image2 = _image(2)
        manifest2 = _split_file(Path(td) / 'model2', [{
            'record_index': 9, 'image_md5': image_md5_uint8(image2),
            'split': 'train'}])
        provider2, _ = _make_provider(
            Path(td) / 'model2', controller=controller2,
            split_index=manifest2, clock=clock2, provenance=None)
        try:
            provider2._kf_queue.put(_keyframe(2, 9, image2, 1002.0,
                                              _provenance(9),
                                              'occ-unknown-2'))
            assert _wait(lambda: len(provider2.get_train_cameras()) == 1)
            assert controller2.scheduler.snapshot()['pending'] is None
            assert map2.total_updates == 0
        finally:
            provider2.shutdown()
            controller2.shutdown()
        check('split=test and real unknown provenance fail closed; no map write')


def scenario_history_rejected_direct():
    with tempfile.TemporaryDirectory() as td:
        clock = FakeClock()
        ledger = _ledger(Path(td) / 'ledger')
        controller = _controller(ledger, _gate(clock), _map(clock), clock)
        image = _image(3)
        cam = scene._keyframe_to_camera(
            _keyframe(3, 7, image, 1003.0, _provenance(7), 'occ-history-3'),
            0, 32., 32., 16., 12., 32, 24)
        result = controller.note_camera_accepted(
            cam, split='train', is_test_frame=False, history=True,
            now_mono_ns=clock())
        assert result['accepted'] is False
        assert result['reason'] == 'history_not_train'
        assert controller.scheduler.snapshot()['pending'] is None
        controller.shutdown()
        check('history frame is rejected even with train split/permission')


def scenario_pending_replacement_and_expiry():
    with tempfile.TemporaryDirectory() as td:
        clock = FakeClock(50_000_000)
        ledger = _ledger(Path(td) / 'ledger')
        gate = _gate(clock)
        voxel_map = _map(clock)
        controller = _controller(ledger, gate, voxel_map, clock)
        image_a, image_b = _image(4), _image(5)
        manifest = _split_file(td, [
            {'record_index': 10, 'image_md5': image_md5_uint8(image_a),
             'split': 'train'},
            {'record_index': 11, 'image_md5': image_md5_uint8(image_b),
             'split': 'train'},
        ])
        provider, _ = _make_provider(
            Path(td) / 'model', controller=controller, split_index=manifest,
            clock=clock, provenance=_provenance(10))
        try:
            provider._kf_queue.put(_keyframe(4, 10, image_a, 1000.0,
                                             _provenance(10), 'occ-a'))
            assert _wait(lambda: len(provider.get_train_cameras()) == 1)
            clock.set(60_000_000)
            provider._bridge.provenance = _provenance(11)
            provider._kf_queue.put(_keyframe(5, 11, image_b, 1000.2,
                                             _provenance(11), 'occ-b'))
            assert _wait(lambda: len(provider.get_train_cameras()) == 2)
            snap = controller.scheduler.snapshot()
            assert snap['counters']['pending_replaced'] == 1, snap
            assert snap['pending']['frame_occurrence'] == 'occ-b', snap
            assert snap['pending']['frame_uid'] == str(
                provider.get_train_cameras()[-1].frame_uid), snap
            assert controller.snapshot()['active_camera_held'] is False
            assert voxel_map.total_updates == 0
            # Expire the replaced pending without writing.
            expired = controller.poll(
                now_mono_ns=snap['pending']['recv_mono_ns'] + 100_000_001,
                map_epoch=0, camera_provider=provider,
                render_fn=_fake_render(np.zeros((0, 3), np.float32)))
            assert expired['consumed'] is False
            assert voxel_map.total_updates == 0
            assert controller.snapshot()['active_camera_held'] is False
        finally:
            provider.shutdown()
            controller.shutdown()
        check('pending replacement holds no Camera/ref; replaced observation '
              'is not revived and expires without map write')


def scenario_gate_crossing_and_render_failure():
    for mode in ('render_complete_after_c', 'gpu_completion_failure'):
        with tempfile.TemporaryDirectory() as td:
            clock = FakeClock(50_000_000)
            ledger = _ledger(Path(td) / 'ledger')
            gate = _gate(clock, deadline_ns=200_000_000,
                         margin_ns=100_000_000)  # C=100 ms
            voxel_map = _map(clock)
            controller = _controller(ledger, gate, voxel_map, clock)
            image = _image(6 if mode.startswith('render') else 7)
            index = 12 if mode.startswith('render') else 13
            manifest = _split_file(td, [{
                'record_index': index, 'image_md5': image_md5_uint8(image),
                'split': 'train'}])
            provider, _ = _make_provider(
                Path(td) / 'model', controller=controller,
                split_index=manifest, clock=clock,
                provenance=_provenance(index))
            try:
                uid = 6 if mode.startswith('render') else 7
                provider._kf_queue.put(_keyframe(
                    uid, index, image, 1000.0, _provenance(index),
                    'occ-%d' % index))
                assert _wait(lambda: controller.scheduler.snapshot()['pending']
                             is not None)
                cam = provider.get_train_cameras()[0]
                if mode == 'render_complete_after_c':
                    def render_fn(camera, item):
                        clock.set(101_000_000)  # after C, within original recv+0.1s
                        return _points(camera), {
                            'gpu_evidence': 'torch_cuda_synchronize',
                            'complete_mono_ns': clock()}
                    result = controller.poll(
                        now_mono_ns=50_000_000, map_epoch=0,
                        camera_provider=provider, render_fn=render_fn)
                    assert result['consumed'] is False
                    assert result['reason'] == 'stop_gate'
                else:
                    result = controller.poll(
                        now_mono_ns=50_000_000, map_epoch=0,
                        camera_provider=provider,
                        render_fn=_fake_render(None, fail=True))
                    assert result['consumed'] is False
                    assert result['reason'] == 'render_error'
                assert voxel_map.total_updates == 0
                assert controller.snapshot()['active_camera_held'] is False
            finally:
                provider.shutdown()
                controller.shutdown()
    check('render started before C but CUDA completion after C rejects map; '
          'GPU completion failure rejects and releases')


def scenario_no_candidates_then_new_evidence_and_audit_failure():
    with tempfile.TemporaryDirectory() as td:
        clock = FakeClock()
        ledger = _ledger(Path(td) / 'ledger')
        gate = _gate(clock)
        voxel_map = _map(clock)
        audit = LiveOrderAudit(Path(td) / 'trace.jsonl', enabled=True)
        controller = _controller(ledger, gate, voxel_map, clock, audit=audit)
        images = [_image(8), _image(9)]
        manifest = _split_file(td, [
            {'record_index': 14, 'image_md5': image_md5_uint8(images[0]),
             'split': 'train'},
            {'record_index': 15, 'image_md5': image_md5_uint8(images[1]),
             'split': 'train'},
        ])
        provider, _ = _make_provider(
            Path(td) / 'model', controller=controller, split_index=manifest,
            clock=clock, provenance=_provenance(14))
        try:
            provider._kf_queue.put(_keyframe(8, 14, images[0], 1000.0,
                                             _provenance(14), 'occ-empty'))
            assert _wait(lambda: len(provider.get_train_cameras()) == 1)
            cam = provider.get_train_cameras()[0]
            result = controller.poll(
                now_mono_ns=clock(), map_epoch=0, camera_provider=provider,
                render_fn=_fake_render(np.zeros((0, 3), np.float32)))
            assert result['reason'] == 'no_candidates'
            assert voxel_map.total_updates == 0
            # Simulated occlusion/quiet then new motion: a strictly newer
            # evidence occurrence must still be consumable.
            clock.set(60_000_000)
            provider._bridge.provenance = _provenance(15)
            provider._kf_queue.put(_keyframe(9, 15, images[1], 1001.0,
                                             _provenance(15), 'occ-motion'))
            assert _wait(lambda: len(provider.get_train_cameras()) == 2)
            # Audit I/O failure must not stop the map write.
            original_record = audit.record
            audit.record = lambda *a, **k: (_ for _ in ()).throw(OSError('disk'))
            try:
                result = controller.poll(
                    now_mono_ns=clock(), map_epoch=0,
                    camera_provider=provider,
                    render_fn=_fake_render(_points(
                        provider.get_train_cameras()[-1])))
            finally:
                audit.record = original_record
            assert result['consumed'] is True, result
            assert voxel_map.total_updates == 1
            assert controller.snapshot()['counters']['audit_failures'] >= 1
        finally:
            provider.shutdown()
            controller.shutdown()
        check('empty/occluded candidate clears active without map; later new '
              'evidence writes; injected audit failure does not block map')


def scenario_default_off():
    with tempfile.TemporaryDirectory() as td:
        clock = FakeClock()
        image = _image(10)
        manifest = _split_file(td, [{
            'record_index': 16, 'image_md5': image_md5_uint8(image),
            'split': 'train'}])
        provider, _ = _make_provider(
            Path(td) / 'model', controller=None, split_index=manifest,
            clock=clock, provenance=_provenance(16))
        try:
            assert provider._dynamic_order_live is None
            provider._kf_queue.put(_keyframe(10, 16, image, 1000.0,
                                             _provenance(16), 'occ-off'))
            assert _wait(lambda: len(provider.get_train_cameras()) == 1)
            assert provider._dynamic_order_live is None
        finally:
            provider.shutdown()
        disabled = _controller(_ledger(Path(td) / 'ledger'), _gate(clock),
                               _map(clock), clock, enabled=False)
        denied = disabled.note_camera_accepted(
            SimpleNamespace(header_ts=1.0, lidar_evidence=None,
                            flow_occurrence_id='x', frame_uid='0'),
            split='train', is_test_frame=False, history=False)
        assert denied['reason'] == 'disabled'
        disabled.shutdown()
        check('default OFF leaves Provider untouched and controller disabled')


def scenario_same_evidence_not_committed_twice():
    with tempfile.TemporaryDirectory() as td:
        clock = FakeClock()
        ledger = _ledger(Path(td) / 'ledger')
        gate = _gate(clock)
        voxel_map = _map(clock)
        controller = _controller(ledger, gate, voxel_map, clock)
        image = _image(11)
        manifest = _split_file(td, [{
            'record_index': 17, 'image_md5': image_md5_uint8(image),
            'split': 'train'}])
        provider, _ = _make_provider(
            Path(td) / 'model', controller=controller, split_index=manifest,
            clock=clock, provenance=_provenance(17))
        try:
            provider._kf_queue.put(_keyframe(11, 17, image, 1000.0,
                                             _provenance(17), 'occ-once'))
            assert _wait(lambda: len(provider.get_train_cameras()) == 1)
            cam = provider.get_train_cameras()[0]
            first = controller.poll(
                now_mono_ns=clock(), map_epoch=0, camera_provider=provider,
                render_fn=_fake_render(_points(cam)))
            assert first['consumed'] is True
            second = controller.poll(
                now_mono_ns=clock(), map_epoch=0, camera_provider=provider,
                render_fn=_fake_render(_points(cam)))
            assert second['consumed'] is False
            assert voxel_map.total_updates == 1
        finally:
            provider.shutdown()
            controller.shutdown()
        check('one evidence occurrence commits at most one map update')


def scenario_training_render_reuse_strict():
    with tempfile.TemporaryDirectory() as td:
        clock = FakeClock()
        ledger = _ledger(Path(td) / 'ledger')
        gate = _gate(clock)
        voxel_map = _map(clock)
        controller = _controller(ledger, gate, voxel_map, clock)
        image = _image(12)
        manifest = _split_file(td, [{
            'record_index': 18, 'image_md5': image_md5_uint8(image),
            'split': 'train'}])
        provider, _ = _make_provider(
            Path(td) / 'model', controller=controller, split_index=manifest,
            clock=clock, provenance=_provenance(18))
        try:
            provider._kf_queue.put(_keyframe(12, 18, image, 1000.0,
                                             _provenance(18), 'occ-reuse'))
            assert _wait(lambda: len(provider.get_train_cameras()) == 1)
            cam = provider.get_train_cameras()[0]
            evidence = cam.lidar_evidence
            controller.note_training_render(
                cam, evidence, _points(cam), complete_mono_ns=clock(),
                map_epoch=0)
            calls = []

            def independent(camera, item):
                calls.append(1)
                return _points(camera), {
                    'gpu_evidence': 'torch_cuda_synchronize',
                    'complete_mono_ns': clock()}
            result = controller.poll(
                now_mono_ns=clock(), map_epoch=0, camera_provider=provider,
                render_fn=independent)
            assert result['consumed'] is True
            assert calls == []
            assert controller.snapshot()['counters']['reused_renders'] == 1
        finally:
            provider.shutdown()
            controller.shutdown()

        # Strict mismatch (map epoch changed) forces independent render.
        clock2 = FakeClock()
        controller2 = _controller(_ledger(Path(td) / 'ledger2'),
                                  _gate(clock2), _map(clock2), clock2)
        image2 = _image(13)
        manifest2 = _split_file(Path(td) / 'model2', [{
            'record_index': 19, 'image_md5': image_md5_uint8(image2),
            'split': 'train'}])
        provider2, _ = _make_provider(
            Path(td) / 'model2', controller=controller2,
            split_index=manifest2, clock=clock2, provenance=_provenance(19))
        try:
            provider2._kf_queue.put(_keyframe(13, 19, image2, 1000.0,
                                              _provenance(19), 'occ-no-reuse'))
            assert _wait(lambda: len(provider2.get_train_cameras()) == 1)
            cam2 = provider2.get_train_cameras()[0]
            controller2.note_training_render(
                cam2, cam2.lidar_evidence, _points(cam2),
                complete_mono_ns=clock2(), map_epoch=0)
            calls = []

            def independent2(camera, item):
                calls.append(1)
                return _points(camera), {
                    'gpu_evidence': 'torch_cuda_synchronize',
                    'complete_mono_ns': clock2()}
            result = controller2.poll(
                now_mono_ns=clock2(), map_epoch=1,
                camera_provider=provider2, render_fn=independent2)
            assert result['consumed'] is True
            assert len(calls) == 1
        finally:
            provider2.shutdown()
            controller2.shutdown()
        check('strict UID/evidence/epoch reuse works; epoch mismatch uses '
              'independent render')


def scenario_lease_failure_on_eviction():
    with tempfile.TemporaryDirectory() as td:
        clock = FakeClock()
        ledger = _ledger(Path(td) / 'ledger')
        gate = _gate(clock)
        voxel_map = _map(clock)
        controller = _controller(ledger, gate, voxel_map, clock)
        image = _image(20)
        manifest = _split_file(td, [{
            'record_index': 20, 'image_md5': image_md5_uint8(image),
            'split': 'train'}])
        provider, _ = _make_provider(
            Path(td) / 'model', controller=controller, split_index=manifest,
            clock=clock, provenance=_provenance(20))
        try:
            provider._kf_queue.put(_keyframe(20, 20, image, 1000.0,
                                             _provenance(20), 'occ-evict'))
            assert _wait(lambda: len(provider.get_train_cameras()) == 1)
            with provider._cameras_lock:
                provider._train_cameras.clear()   # real window eviction state
            result = controller.poll(
                now_mono_ns=clock(), map_epoch=0, camera_provider=provider,
                render_fn=_fake_render(np.zeros((0, 3), np.float32)))
            assert result['consumed'] is False
            assert result['reason'] == 'lease_failed'
            assert voxel_map.total_updates == 0
            assert controller.snapshot()['active_camera_held'] is False
            assert controller.snapshot()['counters']['lease_failed'] == 1
        finally:
            provider.shutdown()
            controller.shutdown()
        check('evicted UID lease fails closed without map write or Camera ref leak')


def main():
    print('SVC-D2 dynamic-order live CPU acceptance')
    # Test-local device shim: the real Camera constructor calls Tensor.cuda().
    # CPU-only checks redirect that one call; no production entry is replaced.
    original_cuda = torch.Tensor.cuda
    torch.Tensor.cuda = lambda self, *a, **k: self
    try:
        scenario_positive_provider_path()
        scenario_split_test_and_provenance_rejected()
        scenario_history_rejected_direct()
        scenario_pending_replacement_and_expiry()
        scenario_gate_crossing_and_render_failure()
        scenario_no_candidates_then_new_evidence_and_audit_failure()
        scenario_same_evidence_not_committed_twice()
        scenario_training_render_reuse_strict()
        scenario_lease_failure_on_eviction()
        scenario_default_off()
    finally:
        torch.Tensor.cuda = original_cuda
    print('SVC-D2 CPU RESULT: %d passed / 0 failed / %d total'
          % (len(PASSED), len(PASSED)))
    if '--json' in sys.argv:
        index = sys.argv.index('--json')
        target = Path(sys.argv[index + 1]) if index + 1 < len(sys.argv) else None
        if target is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps({
                'schema': 'tmr-dynamic-order-live-cpu-v1',
                'checks': PASSED, 'passed': len(PASSED), 'failed': 0,
                'total': len(PASSED),
                'limits': {
                    'pending': 1, 'active': 1,
                    'evidence_ids_per_stream': 4096,
                    'tail_rows': 512, 'trace_rows': 200000,
                    'trace_bytes': 128 * 1024 * 1024,
                    'terminal_bytes': 1024,
                    'deadline_from_cloud_recv_ns': 100000000,
                },
                'stop_gate_kinds': ['dynamic_order_render',
                                    'dynamic_order_commit'],
                'cuda_visible_devices': __import__('os').environ.get(
                    'CUDA_VISIBLE_DEVICES'),
                'real_entry': ('scene.CameraProvider ingest/accept -> controller '
                               'offer -> lease -> production candidate helper -> '
                               'D1 commit -> StopGate'),
                'mocked_inputs_only': ['camera image/depth arrays', 'GPU render output'],
            }, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
