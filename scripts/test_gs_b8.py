#!/usr/bin/env python3
"""GS-B8 targeted tests (CPU only, no ROS / no GPU run).

Covers the necessary fixed points approved in plan.md §12.8.57:
  * default-OFF strict R4 receipt remains unchanged;
  * light R4 keeps unique invocation/selection identity and GPU-completion
    crediting without fabricating byte digests or changed=True;
  * light receipts cannot be replayed and zero-gradient/failed steps are not
    credited;
  * lock-free Arm-D outcome is emitted exactly once with its real reason and
    no post-terminal success;
  * lock-free commit is element-wise equivalent after epoch changes, in-place
    xyz movement (same voxel / cross voxel) and appends.
"""
from collections import OrderedDict, defaultdict
import json
from pathlib import Path
import shutil
import sys
import threading
from types import SimpleNamespace as S
import unittest
from unittest import mock
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts/audit_geom_gate/rostub'), str(ROOT),
                str(ROOT / 'scripts')]
import numpy as np  # noqa: E402
import torch  # noqa: E402

import test_tmr_r2 as base  # noqa: E402
from scene import PointCloudProvider, _DEDUP_RADIUS  # noqa: E402
from utils.tmr_flow import FlowLedger, flow_integrity  # noqa: E402


class FakeFlow:
    """Minimal event sink; no sqlite, no clock assertions."""

    def __init__(self, deadline=False):
        self.rows = []
        self.deadline = bool(deadline)
        self.seq = 0

    def event(self, stage, occurrence_id=None, **details):
        self.seq += 1
        row = dict(stage=stage, occurrence_id=occurrence_id,
                   event_id=self.seq, monotonic_ns=self.seq, **details)
        self.rows.append(row)
        return row

    def common_deadline_reached(self):
        return self.deadline


class FakeGaussians:
    """Append-only GPU stand-in with the real map_epoch/extend contract."""

    def __init__(self, xyz, epoch=0, flow=None):
        self._xyz = torch.from_numpy(np.asarray(xyz, dtype=np.float32)).clone()
        self.map_epoch = int(epoch)
        self._xyz_epoch = 0
        self._r4_flow = flow
        self._stop_gate = None
        self.extends = 0

    @property
    def get_xyz(self):
        return self._xyz

    def extend_xyz(self, pcd, extent, args):
        added = torch.from_numpy(np.asarray(pcd.points, dtype=np.float32))
        self._xyz = torch.cat([self._xyz, added], dim=0)
        self._xyz_epoch += 1
        self.map_epoch += 1
        self.extends += 1


def make_provider(gaussians, flow):
    p = PointCloudProvider.__new__(PointCloudProvider)
    p.gaussians = gaussians
    p._lock = threading.RLock()
    p._lock_profile = None
    p._initialized = True
    p._min_new_points = 100
    p._dynamic_voxel_filter = None
    p._enable_online_extend = True
    p._ema_loss_fn = None
    p._loss_threshold = 0.25
    p._pending_pcd_list = []
    p._pending_total = 0
    p._use_vectorized_dedup = False
    p._use_exact_vectorized_dedup = True
    p._lockfree_dedup = True
    p._r3_probe = None
    p._stats = defaultdict(float)
    p._training_setup_args = None
    p._cameras_extent_fn = lambda: 1.0
    p._lockfree_recheck_count = 0
    p._cloud_terminal_ids = OrderedDict()
    p._cloud_terminal_lock = threading.Lock()
    p._cloud_terminal_capacity = 1024
    return p


class StrictAndLightReceiptTests(unittest.TestCase):
    def setUp(self):
        self.model = base.model()
        self.model._r3_map_lock = threading.RLock()
        self.ledger_dir = (Path('/tmp/opencode') /
                           ('gs-b8-test-' + uuid.uuid4().hex))
        self.flow = FlowLedger(self.ledger_dir)
        self.oid = self.flow.new_occurrence('rgb')
        self.cam = S(flow_occurrence_id=self.oid)
        for stage in ('source_published', 'rgb_received', 'synced', 'enqueued',
                      'dequeued', 'accept_train'):
            self.flow.event(stage, self.oid)
        self.actions = []
        actions = self.actions
        Event = type('Event', (), {
            'record': lambda self_, stream: actions.append('record'),
            'synchronize': lambda self_: actions.append('synchronize')})
        self.patches = [
            mock.patch.object(torch.cuda, 'Event', Event),
            mock.patch.object(torch.cuda, 'current_stream', lambda *_: None)]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        if not self.flow.closed:
            self.flow.close({'evidence_kind': 'CPU test; mocked cuda event'})
        for patch in reversed(self.patches):
            patch.stop()
        shutil.rmtree(self.ledger_dir, ignore_errors=True)

    def step(self, lr, iteration, grads=True):
        selected = self.flow.event('selected', self.oid, iteration=iteration)
        for group in self.model.optimizer.param_groups:
            group['lr'] = lr
            for param in group['params']:
                if grads:
                    param.grad = torch.ones_like(param)
                else:
                    param.grad = None
        self.model.optimizer_step(_r4_context=dict(
            participants=[self.oid],
            selection_event_ids=[selected['event_id']], iteration=iteration))
        return selected, self.model._r3_last_optimizer_result

    def credit(self, selected, receipt, iteration, finite=True, effective=True):
        return self.flow.gpu_completed(self.cam, self.model, finite, effective,
                                       iteration, selected['event_id'],
                                       step_result=receipt)

    def test_default_off_strict_receipt_unchanged(self):
        self.assertFalse(self.model._r4_light_audit)
        epoch = self.model.map_epoch
        selected, receipt = self.step(0.01, 1)
        self.assertEqual(receipt.audit_mode, 'strict')
        self.assertIs(receipt.parameter_change_verified, True)
        self.assertIs(receipt.changed, True)
        self.assertEqual(len(receipt.before_digest), 64)
        self.assertEqual(len(receipt.after_digest), 64)
        self.assertNotEqual(receipt.before_digest, receipt.after_digest)
        # Only an actual byte change advances the structural epoch in strict mode.
        self.assertEqual(self.model.map_epoch, epoch + 1)
        row = self.credit(selected, receipt, 1)
        self.assertEqual(row['stage'], 'optimizer_completed')
        self.assertEqual(flow_integrity(self.flow.rows())['status'], 'complete')

    def test_default_off_nochange_skip_has_common_flags(self):
        selected, receipt = self.step(0.0, 1)
        self.assertIs(receipt.changed, False)
        row = self.credit(selected, receipt, 1)
        self.assertEqual(row['stage'], 'skip')
        self.assertEqual(row['reason'], 'no_parameter_change')
        self.assertIs(row['finite_loss'], True)
        self.assertIs(row['effective_gradient'], True)
        self.assertEqual(self.flow.rgb_update_seq, 0)

    def test_light_receipt_has_no_digest_and_conservative_epoch(self):
        self.model._r4_light_audit = True
        epoch = self.model.map_epoch
        selected, receipt = self.step(0.01, 1)
        self.assertEqual(receipt.audit_mode, 'light')
        self.assertIs(receipt.parameter_change_verified, False)
        self.assertIsNone(receipt.changed)
        self.assertEqual(receipt.before_digest, '')
        self.assertEqual(receipt.after_digest, '')
        self.assertEqual(self.model.map_epoch, epoch + 1)
        row = self.credit(selected, receipt, 1)
        self.assertEqual(row['stage'], 'optimizer_completed')
        self.assertEqual(row['audit_mode'], 'light')
        self.assertIs(row['parameter_change_verified'], False)
        self.assertNotIn('before_digest', row)
        self.assertNotIn('after_digest', row)
        self.assertNotIn('changed', row)
        self.assertEqual(self.flow.rgb_update_seq, 1)
        self.assertEqual(flow_integrity(self.flow.rows())['status'], 'complete')

    def test_light_advances_epoch_even_for_zero_lr(self):
        self.model._r4_light_audit = True
        epoch = self.model.map_epoch
        selected, receipt = self.step(0.0, 1)
        self.assertIsNone(receipt.changed)
        self.assertEqual(self.model.map_epoch, epoch + 1)
        # Light cannot prove a byte change; it still credits a finite/effective
        # GPU-completed invocation under the common comparison definition.
        row = self.credit(selected, receipt, 1)
        self.assertEqual(row['stage'], 'optimizer_completed')
        self.assertIs(row['parameter_change_verified'], False)

    def test_light_zero_gradient_not_credited(self):
        self.model._r4_light_audit = True
        selected, receipt = self.step(0.01, 1, grads=False)
        row = self.credit(selected, receipt, 1, effective=False)
        self.assertEqual(row['stage'], 'skip')
        self.assertEqual(row['reason'], 'nonfinite_or_no_effective_gradient')
        self.assertIs(row['effective_gradient'], False)
        self.assertEqual(self.flow.rgb_update_seq, 0)

    def test_light_receipt_replay_rejected(self):
        self.model._r4_light_audit = True
        selected, receipt = self.step(0.01, 1)
        self.assertEqual(self.credit(selected, receipt, 1)['stage'],
                         'optimizer_completed')
        replay = self.credit(selected, receipt, 1)
        self.assertEqual(replay['stage'], 'skip')
        self.assertEqual(replay['reason'],
                         'missing_stale_or_mismatched_optimizer_receipt')
        self.assertEqual(self.flow.rgb_update_seq, 1)

    def test_light_fabricated_change_is_invalid(self):
        self.model._r4_light_audit = True
        selected, receipt = self.step(0.01, 1)
        self.credit(selected, receipt, 1)
        rows = self.flow.rows()
        for row in rows:
            if row['stage'] == 'optimizer_step_verified':
                row['changed'] = True
                row['before_digest'] = 'a' * 64
                row['after_digest'] = 'b' * 64
        self.assertIn('light optimizer receipt claims unverified parameter change',
                      flow_integrity(rows)['errors'])


class LockFreeOutcomeTests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(7)
        # Points sit 0.017 into a 0.05 voxel (all-positive so truncation toward
        # zero equals the intended key) so a 1e-4 move keeps the same key.
        keys = rng.integers(0, 40, (300, 3)).astype(np.float32)
        self.existing = (keys * np.float32(_DEDUP_RADIUS)
                         + np.float32(0.017)).astype(np.float32)
        base_pts = self.existing[:120]
        novel = rng.uniform(-1.0, 1.0, (480, 3)).astype(np.float32)
        self.batch = np.concatenate([base_pts, novel], 0)
        self.rgb = rng.random((len(self.batch), 3)).astype(np.float32)
        self.nrm = np.ones_like(self.rgb)
        self.flow = FakeFlow()
        self.gaussians = FakeGaussians(self.existing, flow=self.flow)
        self.provider = make_provider(self.gaussians, self.flow)

    def _append_rows(self):
        return self.gaussians.get_xyz[len(self.existing):].cpu().numpy()

    def test_outcome_emitted_once_with_real_reason(self):
        pc = dict(flow_occurrence_id='cloud:1', evidence_id='e1',
                  count=len(self.batch), ts=1.0, xyz=self.batch,
                  rgb=self.rgb, normals=self.nrm)
        self.provider._sample_pointcloud = lambda xyz, rgb, nrm, extent: (xyz, rgb, nrm)
        self.provider._process_cloud_unchecked(pc)
        self.provider._process_cloud_unchecked(pc)  # same occurrence re-entry
        outcomes = [r for r in self.flow.rows if r['stage'] == 'cloud_outcome']
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(outcomes[0]['reason'], 'extended')
        self.assertGreater(outcomes[0]['added_points'], 0)

    def test_deadline_outcome_is_terminal_not_success(self):
        self.provider._sample_pointcloud = lambda xyz, rgb, nrm, extent: (xyz, rgb, nrm)
        self.flow.deadline = True
        pc = dict(flow_occurrence_id='cloud:deadline', count=len(self.batch),
                  ts=1.0, xyz=self.batch, rgb=self.rgb, normals=self.nrm)
        self.provider._process_cloud_unchecked(pc)
        outcomes = [r for r in self.flow.rows if r['stage'] == 'cloud_outcome']
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(outcomes[0]['reason'], 'r4_common_deadline')
        self.assertEqual(self.gaussians.extends, 0)

    def _commit(self, snapshot, epoch0=0):
        return self.provider._commit_lockfree_batch(
            self.batch, self.rgb, self.nrm, snapshot, epoch0, 0.1,
            len(self.batch))

    def test_commit_matches_exact_dedup_after_epoch_append(self):
        expected = self.provider._deduplicate(
            self.existing, self.batch, self.rgb, self.nrm)[0]
        out = self._commit(self.existing, epoch0=self.gaussians.map_epoch)
        self.assertEqual(out['reason'], 'extended')
        self.assertEqual(out['recheck_n'], 0)
        self.assertEqual(len(self._append_rows()), len(expected))
        self.assertTrue(np.array_equal(self._append_rows(), expected))

        # A different provider/map with a structural append before commit must
        # re-dedup exactly against the new map.
        extra = np.array([[1.7, 1.7, 1.7], [1.8, 1.8, 1.8]], dtype=np.float32)
        g2 = FakeGaussians(self.existing, flow=self.flow)
        g2._xyz = torch.cat([g2._xyz, torch.from_numpy(extra)])
        g2.map_epoch = 9
        p2 = make_provider(g2, self.flow)
        current = g2.get_xyz.cpu().numpy()
        expected2 = p2._deduplicate(current, self.batch, self.rgb, self.nrm)[0]
        out2 = p2._commit_lockfree_batch(
            self.batch, self.rgb, self.nrm, self.existing, 0, 0.1,
            len(self.batch))
        self.assertEqual(out2['reason'], 'extended')
        self.assertEqual(out2['recheck_n'], 1)
        appended = g2.get_xyz[len(current):].cpu().numpy()
        self.assertTrue(np.array_equal(appended, expected2))

    def test_same_voxel_xyz_movement_reuses_snapshot_exactly(self):
        moved = self.existing + np.float32(1e-4)
        self.assertTrue(np.array_equal(
            self.provider._dedup_basis_keys(self.existing),
            self.provider._dedup_basis_keys(moved)))
        # Current map moved in place; the epoch did not change and the phase-1
        # snapshot (self.existing) still describes the same voxel basis.
        self.gaussians._xyz = torch.from_numpy(moved.astype(np.float32)).clone()
        self.gaussians.map_epoch = 0
        expected = self.provider._deduplicate(
            moved, self.batch, self.rgb, self.nrm)[0]
        out = self._commit(self.existing, epoch0=0)
        self.assertEqual(out['reason'], 'extended')
        self.assertEqual(out['recheck_n'], 0)
        appended = self.gaussians.get_xyz[len(self.existing):].cpu().numpy()
        self.assertTrue(np.array_equal(appended, expected))

    def test_cross_voxel_xyz_movement_triggers_exact_recheck(self):
        moved = self.existing + np.float32(_DEDUP_RADIUS)
        self.assertFalse(np.array_equal(
            self.provider._dedup_basis_keys(self.existing),
            self.provider._dedup_basis_keys(moved)))
        self.gaussians._xyz = torch.from_numpy(moved.astype(np.float32)).clone()
        self.gaussians.map_epoch = 0
        expected = self.provider._deduplicate(
            moved, self.batch, self.rgb, self.nrm)[0]
        out = self._commit(self.existing, epoch0=0)
        self.assertEqual(out['reason'], 'extended')
        self.assertEqual(out['recheck_n'], 1)
        appended = self.gaussians.get_xyz[len(self.existing):].cpu().numpy()
        self.assertTrue(np.array_equal(appended, expected))


if __name__ == '__main__':
    unittest.main(verbosity=2)
