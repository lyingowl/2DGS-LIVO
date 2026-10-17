#!/usr/bin/env python3
"""Targeted CPU checks for M2V1-M2V4; no CUDA/ROS/bag/GPU run."""
import argparse
from contextlib import ExitStack
import io
import json
from pathlib import Path
import queue
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts/audit_geom_gate/rostub'), str(ROOT), str(ROOT / 'scripts')]
import numpy as np
import torch
import scene
import scene.gaussian_model as gm
from utils.frame_lifecycle import FrameLifecycle
from utils.render_snapshot import state_digest
from utils.rgb_metrics import metric_record
from utils.source_identity import SourceSplitIndex
from utils.tmr_boundary import R3Probe
from test_tmr_r2 import model as gaussian_fixture
import tmr_v2_current_bag_index as bag_index


def provenance(index, progress):
    return dict(input_id='fixture:%d' % index, bag_run_id='fixture_run',
                bag_sha256='fixture_sha', bag_record_index=index,
                bag_progress_sec=progress, publication_time=progress)


def camera(uid, progress, record_index=None):
    image = np.zeros((12, 16, 3), dtype=np.uint8)
    image.reshape(-1)[:8] = np.frombuffer(int(uid).to_bytes(8, 'little'), dtype=np.uint8)
    return scene._keyframe_to_camera(
        dict(image=image, pose=np.eye(4, dtype=np.float32), ts=2000. + progress,
             input_provenance=provenance(100 + uid if record_index is None else record_index,
                                         progress)),
        uid, 16., 16., 8., 6., 16, 12)


def cpu_evaluate(state, cameras):
    for cam in cameras:
        image = torch.ones_like(cam.original_image) * float(
            state['tensors']['_opacity'][0, 0].sigmoid())
        yield cam, metric_record(image, cam.original_image, image_md5=cam.image_md5)


def config(cams, targets=(120., 140.)):
    return dict(target_progress_sec=targets[-1], checkpoint_targets_sec=list(targets),
                terminal_snapshot=True,
                frozen_train_md5s=[c.image_md5 for c in cams],
                cal21_md5s=[], hist60_md5s=[], frozen_holdout_md5s=[],
                mapping=dict(scope='bag_record', publication_origin_sec=0.,
                             topic_offsets_sec=dict(rgb=0., cloud=0.),
                             bag_run_id='fixture_run', bag_sha256='fixture_sha'),
                evidence_kind='controlled fixture')


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack = ExitStack()
        for name in ('zeros', 'ones', 'empty', 'tensor', 'full'):
            original = getattr(torch, name)
            def cpu(*args, _original=original, **kwargs):
                if str(kwargs.get('device', '')).startswith('cuda'):
                    kwargs['device'] = 'cpu'
                return _original(*args, **kwargs)
            cls.stack.enter_context(mock.patch.object(torch, name, cpu))
        cls.stack.enter_context(mock.patch.object(torch.Tensor, 'cuda', lambda t, *a, **k: t))
        cls.stack.enter_context(mock.patch.object(gm, 'distCUDA2',
                                                  lambda xyz: torch.full((len(xyz),), .01)))

    @classmethod
    def tearDownClass(cls):
        cls.stack.close()

    def probe(self, directory, cams, targets=(120., 140.)):
        m = gaussian_fixture()
        lock = threading.RLock()
        m._r3_map_lock = lock
        cfg = config(cams, targets)
        p = R3Probe(directory, cfg, m, lock,
                    SimpleNamespace(compute_cov3D_python=False, depth_ratio=0.),
                    torch.zeros(3), [10], evaluate=cpu_evaluate)
        return p, m, lock


class Terminal(Base):
    def _admit(self, p, cams, split='train'):
        for cam in cams:
            self.assertTrue(p.ledger.admit('rgb', cam))
            p.accept_camera(cam, split)

    def test_two_missing_targets_alive_repeat_close_one_terminal(self):
        with tempfile.TemporaryDirectory() as tmp:
            cams = [camera(1, 100.), camera(2, 110.), camera(3, 118.)]
            p, m, lock = self.probe(Path(tmp), cams)
            try:
                self._admit(p, cams)
                p.ledger.note_rgb_update(cams[0])
                deadline = time.monotonic_ns() - 1000
                p.common_deadline_ns = deadline
                p.note_gpu_completion(cams[0], iteration=10, completion_ns=deadline - 500)
                p.set_ingest_alive(lambda: True)
                result = p.capture_terminal(cams, ingest_alive=True)
                again = p.capture_terminal(cams, ingest_alive=True)
                p._finalize_missing_targets('common deadline reached before all checkpoints')
                p._finalize_missing_targets('repeat must not duplicate rows')
                p.close()
                p.close()
                manifest = json.loads((Path(tmp) / 'terminal/manifest.json').read_text())
                events = [json.loads(x) for x in (Path(tmp) / 'events.jsonl').read_text().splitlines()]
                self.assertEqual(sum(e['event'] == 'terminal_watermark' for e in events), 1)
                self.assertEqual(result['event_seq'], again['event_seq'])
                self.assertEqual(manifest['consumed_progress_max'], 118.)
                self.assertNotEqual(manifest['target_progress_sec'], 140.)
                self.assertEqual(manifest['target_label'],
                                 'actual_consumed_watermark_not_target_140')
                self.assertTrue(manifest['ingest_alive'])
                self.assertEqual(manifest['n_supported'], 3)
                self.assertEqual(manifest['n_G_non_null'], 0)
                self.assertIsNotNone(manifest['last_completion'])
                self.assertFalse(manifest['overrun_contaminated'])
                self.assertEqual(manifest['receipt_status'], 'complete')
                self.assertFalse(manifest['strict_same_budget_quality_adopt'])
                self.assertEqual([c['target_progress_sec'] for c in p.manifest['checkpoints']],
                                 [120.0, 140.0])
                self.assertEqual([c['captured'] for c in p.manifest['checkpoints']],
                                 [False, False])
                self.assertFalse(p.manifest['all_target_barriers_captured'])
            finally:
                if not p._closed:
                    p.close()

    def test_poll_deadline_captures_terminal_before_missing_targets(self):
        with tempfile.TemporaryDirectory() as tmp:
            cams = [camera(31, 100.)]
            p, m, lock = self.probe(Path(tmp), cams)
            try:
                self._admit(p, cams)
                p.common_deadline_ns = time.monotonic_ns() - 1
                p.set_ingest_alive(lambda: True)
                self.assertEqual(p.poll_checkpoint(), [])
                self.assertTrue(p.frozen)
                self.assertEqual([c['target_progress_sec'] for c in p.manifest['checkpoints']],
                                 [120.0, 140.0])
                self.assertEqual([c['captured'] for c in p.manifest['checkpoints']],
                                 [False, False])
                self.assertEqual(p.manifest['terminal']['target_progress_sec'], 100.)
                self.assertTrue(p.manifest['terminal']['ingest_alive'])
                self.assertIsNone(p.poll_checkpoint())
                events = [json.loads(x) for x in (Path(tmp) / 'events.jsonl').read_text().splitlines()]
                self.assertEqual(sum(e['event'] == 'terminal_watermark' for e in events), 1)
            finally:
                p.close()

    def test_first_exit_terminal_contract_same_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            cams = [camera(21, 100.)]
            m = gaussian_fixture()
            lock = threading.RLock()
            m._r3_map_lock = lock
            scores = iter((10., 20., 15.))
            def evaluate(state, cameras):
                score = next(scores)
                for cam in cameras:
                    prediction = cam.original_image.double() + 10. ** (-score / 20.)
                    yield cam, metric_record(prediction, cam.original_image.double(),
                                             image_md5=cam.image_md5)
            p = R3Probe(Path(tmp), config(cams), m, lock,
                        SimpleNamespace(compute_cov3D_python=False, depth_ratio=0.),
                        torch.zeros(3), [10], evaluate=evaluate)
            try:
                self._admit(p, cams)
                p.note_lifecycle('entry', cams[0], {'n_updates': 0})
                p.note_lifecycle('selected', cams[0], {'n_updates': 0})
                p.ledger.note_rgb_update(cams[0])
                p.note_lifecycle('optimized', cams[0], {'n_updates': 1})
                p.note_lifecycle('exit', cams[0], {'n_updates': 1})
                deadline = time.monotonic_ns() - 1000
                p.common_deadline_ns = deadline
                p.note_gpu_completion(cams[0], iteration=1, completion_ns=deadline - 5)
                manifest = p.capture_terminal(cams)
                import csv
                with (Path(tmp) / 'terminal/train_event_summary.csv').open() as stream:
                    row = next(csv.DictReader(stream))
                self.assertAlmostEqual(float(row['G']), 10., places=6)
                self.assertAlmostEqual(float(row['D_terminal_raw']), 5., places=6)
                self.assertAlmostEqual(float(row['D_terminal']), 5., places=6)
                self.assertEqual(row['strict_same_budget_quality_adopt'], 'True')
                self.assertEqual(manifest['n_D_terminal_non_null'], 1)
                self.assertEqual(manifest['n_G_non_null'], 1)
                with (Path(tmp) / 'terminal/measurements.csv').open() as stream:
                    metric_rows = list(csv.DictReader(stream))
                self.assertEqual(len(metric_rows), 1)
                self.assertEqual(metric_rows[0]['phase'], 'terminal')
                self.assertTrue(metric_rows[0]['metric_schema'])
                self.assertEqual(metric_rows[0]['measurement_status'], 'measured')
            finally:
                p.close()

    def test_overrun_marks_contaminated_and_refuses_strict_adoption(self):
        with tempfile.TemporaryDirectory() as tmp:
            cams = [camera(11, 100.)]
            p, m, lock = self.probe(Path(tmp), cams)
            try:
                self._admit(p, cams)
                p.ledger.note_rgb_update(cams[0])
                deadline = time.monotonic_ns() - 10
                p.common_deadline_ns = deadline
                p.note_gpu_completion(cams[0], iteration=11, completion_ns=deadline + 5)
                manifest = p.capture_terminal(cams, ingest_alive=False)
                self.assertTrue(manifest['overrun_contaminated'])
                self.assertFalse(manifest['strict_same_budget_quality_adopt'])
                self.assertFalse(manifest['quality_adopt'])
                self.assertEqual(len(manifest['out_of_bounds_completions']), 1)
                self.assertTrue(manifest['out_of_bounds_completions'][0]['in_window'] is False)
                self.assertEqual(manifest['last_completion']['completion_monotonic_ns'],
                                 deadline + 5)
            finally:
                p.close()


    def test_deadline_unknown_writes_missing_not_terminal(self):
        with tempfile.TemporaryDirectory() as tmp:
            cams = [camera(41, 100.)]
            p, m, lock = self.probe(Path(tmp), cams)
            try:
                self._admit(p, cams)
                self.assertIsNone(p.capture_terminal(cams, ingest_alive=True))
                self.assertFalse((Path(tmp) / 'terminal/manifest.json').exists())
                missing = json.loads((Path(tmp) / 'terminal_missing.json').read_text())
                self.assertEqual(missing['reason'], 'deadline_unknown')
                self.assertFalse(missing['deadline_known'])
                self.assertFalse(missing['deadline_reached'])
                self.assertFalse(missing['terminal_manifest_written'])
                self.assertIsNone(p.capture_terminal(cams))
                events = [json.loads(x) for x in
                          (Path(tmp) / 'events.jsonl').read_text().splitlines()]
                self.assertEqual(sum(e['event'] == 'terminal_missing' for e in events), 1)
            finally:
                p.close()

    def test_early_capture_writes_missing_not_terminal(self):
        with tempfile.TemporaryDirectory() as tmp:
            cams = [camera(42, 100.)]
            p, m, lock = self.probe(Path(tmp), cams)
            try:
                self._admit(p, cams)
                p.common_deadline_ns = time.monotonic_ns() + 5_000_000_000
                self.assertIsNone(p.capture_terminal(cams, ingest_alive=False))
                self.assertFalse((Path(tmp) / 'terminal/manifest.json').exists())
                missing = json.loads((Path(tmp) / 'terminal_missing.json').read_text())
                self.assertEqual(missing['reason'], 'deadline_not_reached')
                self.assertTrue(missing['deadline_known'])
                self.assertFalse(missing['deadline_reached'])
            finally:
                p.close()

    def test_missing_receipt_refuses_strict_adoption(self):
        with tempfile.TemporaryDirectory() as tmp:
            cams = [camera(43, 100.)]
            m = gaussian_fixture()
            lock = threading.RLock()
            m._r3_map_lock = lock
            scores = iter((10., 20., 15.))
            def evaluate(state, cameras):
                score = next(scores)
                for cam in cameras:
                    prediction = cam.original_image.double() + 10. ** (-score / 20.)
                    yield cam, metric_record(prediction, cam.original_image.double(),
                                             image_md5=cam.image_md5)
            p = R3Probe(Path(tmp), config(cams), m, lock,
                        SimpleNamespace(compute_cov3D_python=False, depth_ratio=0.),
                        torch.zeros(3), [10], evaluate=evaluate)
            try:
                self._admit(p, cams)
                p.note_lifecycle('entry', cams[0], {'n_updates': 0})
                p.note_lifecycle('selected', cams[0], {'n_updates': 0})
                p.ledger.note_rgb_update(cams[0])
                p.note_lifecycle('optimized', cams[0], {'n_updates': 1})
                p.note_lifecycle('exit', cams[0], {'n_updates': 1})
                p.common_deadline_ns = time.monotonic_ns() - 1000
                manifest = p.capture_terminal(cams)
                self.assertTrue((Path(tmp) / 'terminal/manifest.json').exists())
                self.assertEqual(manifest['receipt_status'], 'missing')
                self.assertTrue(manifest['deadline_known'])
                self.assertTrue(manifest['deadline_reached'])
                self.assertFalse(manifest['overrun_contaminated'])
                self.assertEqual(manifest['n_D_terminal_non_null'], 0)
                self.assertFalse(manifest['quality_adopt'])
                self.assertFalse(manifest['strict_same_budget_quality_adopt'])
                import csv
                with (Path(tmp) / 'terminal/train_event_summary.csv').open() as stream:
                    row = next(csv.DictReader(stream))
                self.assertAlmostEqual(float(row['D_terminal_raw']), 5., places=6)
                self.assertEqual(row['D_terminal'], '')
                self.assertEqual(row['strict_same_budget_quality_adopt'], 'False')
            finally:
                p.close()

    def test_map_mutation_crossing_deadline_without_optimizer_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            cams = [camera(44, 100.)]
            p, m, lock = self.probe(Path(tmp), cams)
            try:
                self._admit(p, cams)
                with p.map_mutation('densify_and_prune'):
                    p.common_deadline_ns = time.monotonic_ns()
                    time.sleep(0.002)
                self.assertTrue(p._map_mutations[-1]['map_mutation_after_deadline'])
                self.assertEqual(p._gpu_completions, [])
                manifest = p.capture_terminal(cams)
                self.assertTrue(manifest['overrun_contaminated'])
                self.assertTrue(manifest['map_mutation_after_deadline'])
                self.assertEqual(manifest['out_of_bounds_completions'], [])
                self.assertEqual(manifest['receipt_status'], 'missing')
                self.assertFalse(manifest['strict_same_budget_quality_adopt'])
            finally:
                p.close()


class ProviderDeadline(Base):
    def _provider(self, probe, gaussians_lock=None, flow=None):
        gaussians = SimpleNamespace(_r3_probe=probe, _r4_flow=flow,
                                    get_xyz=torch.zeros(1, 3))
        lock = gaussians_lock or threading.Lock()
        provider = scene.PointCloudProvider(
            queue.Queue(), gaussians, lock, lambda: 1.0, SimpleNamespace(),
            min_new_points=1, enable_pointcloud_sampling=False)
        return provider, gaussians

    @staticmethod
    def _cloud():
        return dict(count=2, xyz=np.zeros((2, 3), np.float32),
                    rgb=np.ones((2, 3), np.float32),
                    normals=np.zeros((2, 3), np.float32), ts=0.)

    def test_camera_lock_recheck_rejects_after_deadline(self):
        with tempfile.TemporaryDirectory() as tmp:
            cams = [camera(51, 100.)]
            p, m, lock = self.probe(Path(tmp) / 'probe', cams)
            kf = dict(image=np.zeros((12, 16, 3), np.uint8),
                      pose=np.eye(4, dtype=np.float32), ts=2100.,
                      input_provenance=provenance(151, 100.))
            q = queue.Queue()
            q.put(kf)
            provider = None
            try:
                with mock.patch.object(threading.Thread, 'start', lambda self: None):
                    provider = scene.CameraProvider(
                        q, str(Path(tmp) / 'provider'), 16, 16, 8, 6, 16, 12,
                        window_size=2, test_every=1, max_keyframe_age_sec=0,
                        min_pose_step_m=0, min_pose_rot_deg=0, r3_probe=p)
                p.common_deadline_ns = time.monotonic_ns() + 2_000_000_000
                p.map_lock.acquire()
                thread = threading.Thread(target=provider._ingest_loop_impl)
                thread.start()
                time.sleep(0.05)
                p.common_deadline_ns = time.monotonic_ns() - 1
                p.map_lock.release()
                provider._stop_event.set()
                thread.join(2)
                self.assertFalse(thread.is_alive())
                self.assertEqual(provider.get_train_cameras(), [])
                self.assertEqual(provider.get_test_cameras(), [])
                self.assertEqual(provider._total_ingested, 0)
            finally:
                if provider is not None:
                    provider._stop_event.set()
                p.close()

    def test_cloud_map_lock_recheck_rejects_after_deadline(self):
        with tempfile.TemporaryDirectory() as tmp:
            cams = [camera(52, 100.)]
            p, m, lock = self.probe(Path(tmp) / 'probe', cams)
            provider, gaussians = self._provider(p)
            calls = []
            provider._bootstrap = lambda *a: calls.append('bootstrap')
            provider._extend = lambda *a: calls.append('extend')
            pc = self._cloud()
            try:
                p.common_deadline_ns = time.monotonic_ns() + 2_000_000_000
                p.map_lock.acquire()
                thread = threading.Thread(target=provider._process_cloud, args=(pc,))
                thread.start()
                time.sleep(0.05)
                p.common_deadline_ns = time.monotonic_ns() - 1
                p.map_lock.release()
                thread.join(2)
                self.assertFalse(thread.is_alive())
                self.assertEqual(calls, [])
                self.assertFalse(provider._initialized)
            finally:
                p.close()

    def test_cloud_self_lock_recheck_covers_off_flow(self):
        state = {'closed': False}
        flow = SimpleNamespace(common_deadline_reached=lambda: state['closed'],
                               expired=lambda: False,
                               event=lambda *a, **k: None)
        provider, gaussians = self._provider(None, flow=flow)
        calls = []
        provider._bootstrap = lambda *a: calls.append('bootstrap')
        provider._extend = lambda *a: calls.append('extend')
        provider._lock.acquire()
        thread = threading.Thread(target=provider._process_cloud_unchecked,
                                  args=(self._cloud(),))
        thread.start()
        time.sleep(0.05)
        state['closed'] = True
        provider._lock.release()
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(calls, [])
        self.assertFalse(provider._initialized)

    def test_cloud_write_crossing_deadline_contaminates_terminal(self):
        with tempfile.TemporaryDirectory() as tmp:
            cams = [camera(53, 100.)]
            p, m, lock = self.probe(Path(tmp) / 'probe', cams)
            provider, gaussians = self._provider(p)
            calls = []
            def bootstrap(*args):
                calls.append('bootstrap')
                p.common_deadline_ns = time.monotonic_ns() - 1
            provider._bootstrap = bootstrap
            p.common_deadline_ns = time.monotonic_ns() + 2_000_000_000
            try:
                provider._process_cloud_unchecked(self._cloud())
                self.assertEqual(calls, ['bootstrap'])
                self.assertTrue(p._map_mutations[-1]['map_mutation_after_deadline'])
                manifest = p.capture_terminal(cams)
                self.assertTrue(manifest['overrun_contaminated'])
                self.assertTrue(manifest['map_mutation_after_deadline'])
                self.assertFalse(manifest['strict_same_budget_quality_adopt'])
            finally:
                p.close()

    def test_explicit_recv_is_applied_before_bridge(self):
        import train_slam
        calls, params = [], {}
        def set_param(key, value):
            calls.append(('set', key, value))
            params[key] = value
        def get_param(key, default=None):
            calls.append(('get', key))
            return params.get(key, default)
        args = SimpleNamespace(tmr_time_alignment_mode='recv')
        fake_rospy = SimpleNamespace(set_param=set_param, get_param=get_param,
                                     loginfo=lambda *a, **k: None)
        with mock.patch.object(train_slam, 'rospy', fake_rospy):
            result = train_slam._apply_tmr_time_alignment_mode(args)
        self.assertEqual(result, dict(mode='recv', time_offset_sec=0.0))
        self.assertEqual(calls[0], ('set', '~time_alignment_mode', 'recv'))
        self.assertIn(('set', '~time_offset_sec', 0.0), calls)
        source = (ROOT / 'train_slam.py').read_text()
        init = source.index("rospy.init_node('slam_2dgs_train'")
        apply = source.index('\n        _apply_tmr_time_alignment_mode(slam_args)')
        bridge = source.index('bridge = SLAMDataBridge(')
        self.assertLess(init, apply)
        self.assertLess(apply, bridge)

    def test_hist60_runtime_checkpoint_and_terminal_use_train_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            cams = [camera(61, 100.)]
            filler = ['filler-%02d' % i for i in range(59)]
            for targets, directory in (((120.,), 'checkpoint'), ((120., 140.), 'terminal')):
                cfg = config(cams, targets=targets)
                cfg['hist60_md5s'] = [cams[0].image_md5] + filler
                cfg['hist60_split_applicability'] = dict(train=51, test=9)
                m = gaussian_fixture()
                lock = threading.RLock()
                m._r3_map_lock = lock
                p = R3Probe(Path(tmp) / directory, cfg, m, lock,
                            SimpleNamespace(compute_cov3D_python=False, depth_ratio=0.),
                            torch.zeros(3), [10], evaluate=cpu_evaluate)
                try:
                    self.assertTrue(p.ledger.admit('rgb', cams[0]))
                    p.accept_camera(cams[0], 'train')
                    if directory == 'checkpoint':
                        p.checkpoint(cams)
                        row = p.manifest['coverage']['hist60']
                        self.assertEqual(row['expected_frozen'], 60)
                        self.assertEqual(row['required_for_contract'], 51)
                    else:
                        p.common_deadline_ns = time.monotonic_ns() - 1
                        row = p.capture_terminal(cams)['hist60_applicability']
                    self.assertEqual(row['split_applicability'], dict(train=51, test=9))
                    self.assertEqual((row['n_train'], row['n_test']), (51, 9))
                    self.assertEqual(row['required_for_contract'], 51)
                    self.assertEqual(row['frozen_total'], 60)
                finally:
                    p.close()


class SourceSplit(Base):
    def _manifest(self, rows):
        return dict(schema='tmr-v2-identity-split-v1', bag_sha256='fixture_sha',
                    records=rows)

    def test_record_identity_is_order_independent_and_test_zero_update(self):
        cams = [camera(1, 10., record_index=8), camera(2, 20., record_index=9)]
        rows = [dict(record_index=8, image_md5=cams[0].image_md5, split='test',
                     ambiguous=False, eligible=True),
                dict(record_index=9, image_md5=cams[1].image_md5, split='train',
                     ambiguous=False, eligible=True)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'identity.json'
            path.write_text(json.dumps(self._manifest(rows)))
            with mock.patch.object(threading.Thread, 'start', lambda self: None):
                provider = scene.CameraProvider(
                    queue.Queue(), str(Path(tmp) / 'provider'), 16, 16, 8, 6, 16, 12,
                    window_size=2, test_every=1, max_keyframe_age_sec=0,
                    min_pose_step_m=0, min_pose_rot_deg=0,
                    identity_split_manifest=str(path))
            try:
                self.assertEqual(provider._resolve_frame_split(cams[0]), ('test', None))
                # Repeated/other-record order does not change this record's split.
                self.assertEqual(provider._resolve_frame_split(cams[1]), ('train', None))
                self.assertEqual(provider._resolve_frame_split(cams[0]), ('test', None))
                with provider._cameras_lock:
                    provider._append_accepted_camera(cams[0], True, 1)
                    provider._append_accepted_camera(cams[1], False, 2)
                self.assertEqual([c.image_md5 for c in provider.get_test_cameras()],
                                 [cams[0].image_md5])
                self.assertEqual([c.image_md5 for c in provider.get_train_cameras()],
                                 [cams[1].image_md5])
                p, m, lock = self.probe(Path(tmp) / 'probe', cams)
                try:
                    p.ledger.admit('rgb', cams[0])
                    p.accept_camera(cams[0], 'test')
                    with self.assertRaisesRegex(ValueError, 'test-split'):
                        p.ledger.note_rgb_update(cams[0])
                finally:
                    p.close()
            finally:
                provider._stop_event.set()

    def test_missing_ambiguous_and_mismatched_are_unknown(self):
        cam = camera(3, 30., record_index=10)
        rows = [dict(record_index=10, image_md5=cam.image_md5, split='test',
                     ambiguous=True, eligible=False)]
        idx = SourceSplitIndex(self._manifest(rows))
        row, reason = idx.resolve(cam.image_md5, provenance(10, 30.))
        self.assertIsNone(row)
        self.assertEqual(reason, 'ambiguous_source_identity')
        row, reason = idx.resolve('other-md5', provenance(10, 31.))
        self.assertIsNone(row)
        self.assertEqual(reason, 'image_md5_record_mismatch')
        row, reason = idx.resolve('other', provenance(99, 30.))
        self.assertIsNone(row)
        self.assertEqual(reason, 'record_not_in_frozen_index')
        row, reason = idx.resolve(cam.image_md5, None)
        self.assertIsNone(row)
        self.assertEqual(reason, 'missing_record_provenance')
        wrong_bag = provenance(10, 30.)
        wrong_bag['bag_sha256'] = 'other_bag'
        row, reason = idx.resolve(cam.image_md5, wrong_bag)
        self.assertIsNone(row)
        self.assertEqual(reason, 'provenance_bag_sha256_mismatch')


class IndexProbe(unittest.TestCase):
    def test_production_conversion_hash_matches_camera_identity(self):
        source = np.arange(12 * 16 * 3, dtype=np.uint8).reshape(12, 16, 3)
        bgr = source[:, :, ::-1].copy()
        from utils.image_identity import image_md5_uint8, ros_image_to_rgb
        rgb = ros_image_to_rgb(12, 16, bgr.tobytes(), 'bgr8')
        self.assertTrue(np.array_equal(rgb, source))
        cam = scene._keyframe_to_camera(
            dict(image=rgb, pose=np.eye(4, dtype=np.float32), ts=1.0,
                 input_provenance=provenance(1, 1.0)), 1, 16., 16., 8., 6., 16, 12)
        self.assertEqual(cam.image_md5, image_md5_uint8(source))

    def test_duplicate_test_priority_and_segment_hash_rule(self):
        rows = []
        def add(ordinal, index, md5, progress, split):
            rows.append(dict(rgb_source_ordinal=ordinal, record_index=index,
                             image_md5=md5, bag_progress_sec=progress, split=split,
                             eligible=True, ambiguous=False, old_domains=[]))
        add(0, 0, 'dup', 5.1, 'train')
        add(1, 1, 'dup', 5.2, 'train')
        add(2, 2, 'a', 5.3, 'train')
        add(3, 3, 'b', 7.6, 'train')
        ambiguous = bag_index.apply_duplicate_policy(rows)
        self.assertIn('dup', ambiguous)
        for row in rows[:2]:
            self.assertEqual(row['split'], 'test')
            self.assertFalse(row['eligible'])
        old = dict(train40=set(), cal21=set(), hist60=set(), holdout=set())
        probe = bag_index.build_probe(rows, old)
        self.assertEqual(len(probe['segments']), 40)
        self.assertEqual(probe['selected_count'], 2)  # segment 0 has 'a', segment 1 has 'b'
        selected = {entry['segment_index']: entry for entry in probe['selected']}
        self.assertEqual(selected[0]['image_md5'], 'a')  # 'dup' is excluded
        self.assertEqual(selected[1]['image_md5'], 'b')
        self.assertEqual(probe['segments'][2]['candidate_count'], 0)
        self.assertIsNone(probe['segments'][2]['selected_image_md5'])
        self.assertIn(2, probe['empty_segments'])

    def test_refreeze_keeps_hist60_on_ordinal_split(self):
        def row(ordinal, md5, domains):
            return dict(rgb_source_ordinal=ordinal, record_index=ordinal,
                        image_md5=md5, bag_progress_sec=float(ordinal), split='test',
                        base_split='test', eligible=False, ambiguous=True,
                        old_domains=list(domains), split_overrides=[])
        rows = [row(0, 'h0', ['hist60']), row(1, 'h1', ['hist60']),
                row(8, 'h2', ['hist60']), row(2, 'hold', ['holdout'])]
        old = dict(train40=set(), cal21=set(), hist60={'h0', 'h1', 'h2'},
                   holdout={'hold'})
        refreshed = bag_index.refreeze_rows(rows, old)
        by_md5 = {entry['image_md5']: entry for entry in refreshed}
        self.assertEqual(by_md5['h0']['split'], 'test')   # ordinal 0
        self.assertEqual(by_md5['h1']['split'], 'train')  # HIST60 is not forced test
        self.assertEqual(by_md5['h2']['split'], 'test')   # ordinal 8
        self.assertEqual(by_md5['hold']['split'], 'test')
        self.assertEqual(by_md5['hold']['split_overrides'], ['old_holdout_test_priority'])

    def test_row_stride_is_recorded_and_unsupported_stride_rejected(self):
        step, row_bytes = bag_index.validate_row_stride(3, 16, 'bgr8', 48)
        self.assertEqual((step, row_bytes), (48, 48))
        with self.assertRaisesRegex(ValueError, 'row stride'):
            bag_index.validate_row_stride(4, 16, 'bgr8', 52)
        src = np.arange(12 * 16 * 3, dtype=np.uint8).reshape(12, 16, 3)
        bgr = src[:, :, ::-1].copy()
        from utils.image_identity import ros_image_to_rgb
        self.assertTrue(np.array_equal(
            ros_image_to_rgb(12, 16, bgr.tobytes(), 'bgr8', step=48), src))
        with self.assertRaisesRegex(ValueError, 'row stride'):
            ros_image_to_rgb(12, 16, bgr.tobytes(), 'bgr8', step=52)


class WholeCard(unittest.TestCase):
    def test_sampler_failure_is_recorded_not_swallowed(self):
        from utils.tmr_flow import FlowLedger
        with tempfile.TemporaryDirectory() as tmp:
            flow = FlowLedger(tmp)
            with mock.patch('utils.tmr_flow.subprocess.run', side_effect=OSError('no nvidia-smi')):
                flow.resource(SimpleNamespace(get_xyz=torch.zeros(1, 3)))
            flow.close({'evidence_kind': 'controlled_fixture'})
            rows = [json.loads(x) for x in (Path(tmp) / 'events.jsonl').read_text().splitlines()]
            resources = [r for r in rows if r['stage'] == 'resources'][0]
            summary = [r for r in rows if r['stage'] == 'whole_card_sampling_summary'][0]
            self.assertIn('unavailable', resources['whole_card_status'])
            self.assertEqual(summary['sample_count'], 1)
            self.assertEqual(summary['peak_semantics'],
                             '1Hz sampled lower bound; whole-card true peak unmeasured')


class Runner(Base):
    def test_prepare_dry_run_real_argv(self):
        import tm_budget_v2_runner as runner
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp)
            identity_dir = package / 'identity'
            identity_dir.mkdir()
            cam = camera(7, 5.5, record_index=12)
            facts = runner.base.load_bag_facts()
            selected = [dict(image_md5=cam.image_md5, record_index=12,
                             rgb_source_ordinal=0, bag_progress_sec=5.5,
                             segment_index=0, segment_start_sec=5.,
                             segment_end_sec=7.5, selection_hash='h', old_domains=[])]
            selected_hash = runner._sha256_bytes(json.dumps(
                [(cam.image_md5, 12)], separators=(',', ':')).encode('utf-8'))
            identity = dict(schema='tmr-v2-identity-split-v1',
                            bag_sha256=facts['bag_sha256'],
                            publication_origin_sec=facts['origin_sec'],
                            records=[dict(record_index=12, image_md5=cam.image_md5,
                                          split='train', ambiguous=False, eligible=True)])
            probe = dict(schema='tmr-v2-probe40-v1', selected=selected,
                         selected_count=1, selected_sha256=selected_hash,
                         max_first_exit_renders=2)
            identity_path = identity_dir / 'identity_split.json'
            identity_path.write_text(json.dumps(identity))
            (identity_dir / 'probe40.json').write_text(json.dumps(probe))
            report = runner.prepare(package=package)
            dry = runner.dry_run(package=package)
            self.assertTrue(dry['ok'])
            self.assertEqual(dry['probe_selected_count'], 1)
            self.assertTrue(dry['identity_parity'])
            tampered = dict(identity, bag_sha256='bad_bag')
            with self.assertRaisesRegex(ValueError, 'bag_sha256'):
                runner.validate_frozen_identity(tampered, probe, facts, identity_path)
            tampered = dict(identity, publication_origin_sec=float(facts['origin_sec']) + 1.)
            with self.assertRaisesRegex(ValueError, 'origin'):
                runner.validate_frozen_identity(tampered, probe, facts, identity_path)
            for train in report['commands']['train'].values():
                self.assertIn('--tmr_identity_split', train)
                self.assertIn('--tmr_time_alignment_mode', train)
                self.assertEqual(
                    train[train.index('--tmr_time_alignment_mode') + 1], 'recv')
            on = report['commands']['train']['on_s0']
            off = report['commands']['train']['off_s0']
            self.assertIn('--tmr_r3_manifest', on)
            self.assertNotIn('--tmr_r3_manifest', off)
            on_r3 = json.loads((package / 'runs/on_s0/r3_manifest.json').read_text())
            self.assertTrue(on_r3['terminal_snapshot'])
            self.assertEqual(on_r3['frozen_train_md5s'], [cam.image_md5])
            self.assertEqual(on_r3['identity_split_sha256'],
                             runner._sha256_file(identity_path))
            self.assertEqual(on_r3['probe_selected_sha256'], selected_hash)
            self.assertNotEqual(on_r3['identity_split_sha256'],
                                on_r3['probe_selected_sha256'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    buffer = io.StringIO()
    result = unittest.TextTestRunner(stream=buffer, verbosity=2).run(suite)
    (out / 'unittest.log').write_text(buffer.getvalue())
    print(buffer.getvalue())
    (out / 'test_results.json').write_text(json.dumps(dict(
        tests=result.testsRun, failures=len(result.failures), errors=len(result.errors),
        skipped=len(result.skipped)), indent=2) + '\n')
    raise SystemExit(not result.wasSuccessful())
