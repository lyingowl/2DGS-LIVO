#!/usr/bin/env python3
"""CPU fake-CUDA checks for the production KF-STOP call sites."""
import json
import hashlib
import queue
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import train_slam as ts  # noqa: E402
import tm_kf_stop_gate as entry  # noqa: E402
from test_tm_kf_stop_gate import _rebind_package  # noqa: E402
from scene import PointCloudProvider  # noqa: E402
from scene.gaussian_model import GaussianModel, _map_writer  # noqa: E402
from utils.stop_gate import StopGate  # noqa: E402
from utils.submit_ledger import SubmitLedger  # noqa: E402
from utils.tmr_boundary import R3Probe  # noqa: E402
from utils.graphics_utils import BasicPointCloud  # noqa: E402
from utils.evidence_clock import build_evidence  # noqa: E402
from ros_bridge import PROCESS_CLOCK_DOMAIN  # noqa: E402


class Clock:
    def __init__(self, now=0):
        self.now = now


def config():
    return dict(schema='tmr-r3b-manifest-v2', target_progress_sec=140.0,
                checkpoint_targets_sec=[140.0], wall_budget_sec=150.0,
                terminal_snapshot=True, frozen_train_md5s=[], cal21_md5s=[],
                hist60_md5s=[], frozen_holdout_md5s=[], expected_train40=0,
                mapping=dict(scope='bag_record', publication_origin_sec=0.0,
                             topic_offsets_sec={'rgb': 0.0, 'cloud': 0.0}))


def gate_at(root, *, margin=500, deadline=2000):
    clock = Clock()
    gate = StopGate(enabled=True, margin_ns=margin, directory=Path(root) / 'gate',
                    clock=lambda: clock.now,
                    sleep=lambda sec: setattr(clock, 'now',
                                               clock.now + int(sec * 1e9)))
    gate.bind(0, deadline)
    return gate, clock


def cpu_model(n=8):
    model = GaussianModel(3)
    model._xyz = torch.nn.Parameter(torch.zeros(n, 3))
    model._features_dc = torch.nn.Parameter(torch.zeros(n, 1, 3))
    model._features_rest = torch.nn.Parameter(torch.zeros(n, 15, 3))
    model._opacity = torch.nn.Parameter(torch.zeros(n, 1))
    model._scaling = torch.nn.Parameter(torch.zeros(n, 3))
    model._rotation = torch.nn.Parameter(torch.zeros(n, 4))
    model.optimizer = torch.optim.Adam([
        {'params': [model._xyz], 'lr': 1e-3},
        {'params': [model._features_dc], 'lr': 1e-3},
        {'params': [model._features_rest], 'lr': 1e-3},
        {'params': [model._opacity], 'lr': 1e-3},
        {'params': [model._scaling], 'lr': 1e-3},
        {'params': [model._rotation], 'lr': 1e-3},
    ])
    return model


def probe_at(root, model, lock, gate, *, deadline=10**18):
    probe = R3Probe(Path(root) / 'r3', config(), model, lock, None, None, [0])
    probe.stop_gate = gate
    probe.common_deadline_ns = deadline
    probe.ready_monotonic_ns = 0
    model._r3_map_lock = lock
    return probe


def check(results, name, condition, detail=None):
    if not condition:
        raise AssertionError('%s failed: %r' % (name, detail))
    results.append(dict(name=name, ok=True, detail=detail))


def run():
    results = []
    with tempfile.TemporaryDirectory(prefix='kfstop_r2_') as td:
        root = Path(td)

        # Actual GaussianModel SH method + its real _map_writer decorator,
        # called through the extracted production train_slam helper.
        lock = threading.RLock()
        gate, clock = gate_at(root / 'sh')
        model = cpu_model()
        probe = probe_at(root / 'sh', model, lock, gate)
        clock.now = 1400
        check(results, 'sh_actual_open_callsite',
              ts._sh_degree_step(gate, lock, model, 1000) is True
              and model.active_sh_degree == 1 and model.map_epoch == 1)
        clock.now = 1500
        check(results, 'sh_rejected_at_c',
              ts._sh_degree_step(gate, lock, model, 2000) is False
              and model.active_sh_degree == 1
              and gate.summary()['counts']['rejected_after_c'] == 1)
        # The real low-level writer is intentionally frozen-only: a write
        # already admitted before C can finish; terminal freeze rejects it.
        model.oneupSHdegree()
        check(results, 'real_map_writer_crosses_c', model.active_sh_degree == 2)
        probe.frozen = True
        try:
            model.oneupSHdegree()
        except RuntimeError as exc:
            check(results, 'real_map_writer_rejects_after_freeze',
                  'terminal boundary' in str(exc) and model.active_sh_degree == 2)
        else:
            raise AssertionError('_map_writer allowed terminal-frozen mutation')

        # Actual optimizer_step on a real GaussianModel/torch Adam CPU fixture;
        # production gate helpers retain request -> lock -> admit -> step -> sync.
        gate, clock = gate_at(root / 'optimizer')
        lock = threading.RLock()
        model = cpu_model()
        probe = probe_at(root / 'optimizer', model, lock, gate)
        ledger = SubmitLedger(enabled=True)
        token = 'iter:cpu'
        clock.now = 1400
        ledger.request(token, iteration=1, request_ns=clock.now)
        before = model._xyz.detach().clone()
        with lock:
            ledger.acquired(token, acquire_ns=clock.now + 1)
            gate_token, admitted = ts._optimizer_gate_admit(gate, ledger, token, 1)
            for group in model.optimizer.param_groups:
                for param in group['params']:
                    param.grad = torch.ones_like(param)
            check(results, 'optimizer_actual_admit', admitted and gate_token is not None)
            model.optimizer_step()
            with mock.patch.object(torch.cuda, 'synchronize') as sync:
                ts._optimizer_gate_sync_complete(gate, ledger, token, gate_token)
                sync.assert_called_once()
        check(results, 'optimizer_actual_step_and_receipt',
              not torch.equal(before, model._xyz)
              and ledger.counts['submit'] == 1 and ledger.counts['completion'] == 1
              and gate.summary()['counts']['completed'] == 1)

        # Late completion through the same production helper is fail-closed.
        gate, clock = gate_at(root / 'late')
        model = cpu_model(); lock = threading.RLock()
        probe = probe_at(root / 'late', model, lock, gate)
        clock.now = 1499
        late_token = gate.try_begin('optimizer_step')
        clock.now = 2000
        gate.complete(late_token.token, success=True, evidence='fake_sync')
        check(results, 'optimizer_completion_at_d_invalidates_terminal',
              gate.terminal_status()['valid'] is False
              and gate.summary()['counts']['completion_after_d'] == 1)

        # Actual voxel helper and shared lock alias, plus the ingest-side query
        # acquiring that same lock in the production lock order.
        gaussians_lock = threading.RLock()
        voxel_lock = ts._dynamic_voxel_lock_for(True, True, gaussians_lock)
        check(results, 'voxel_lock_alias_identity', voxel_lock is gaussians_lock)
        independent = ts._dynamic_voxel_lock_for(False, False, gaussians_lock)
        check(results, 'voxel_off_lock_independent', independent is not gaussians_lock)
        voxel = ts.DynamicVoxelMap(
            0.1, 3, 0.5, 0.01, 0.05, None, ordered=True,
            clock_domain=PROCESS_CLOCK_DOMAIN,
            expected_stream_id='/cloud_registered', pair_max_dt_sec=0.1)
        vg, vc = gate_at(root / 'voxel')
        for index, source in enumerate((1.0, 1.1, 1.2)):
            record = build_evidence(
                'kf-stop-voxel-%d' % index, (index + 1) * 10,
                PROCESS_CLOCK_DOMAIN, source, '/cloud_registered',
                pair_source_ts=source, pair_max_dt_sec=0.1)
            with voxel_lock:
                ts._voxel_update_step(
                    vg, voxel, np.array([[0.05, 0.05, 0.05]]), source,
                    evidence=record)
        old_ts = voxel.latest_observation_ts
        vc.now = 1500
        rejected_record = build_evidence(
            'kf-stop-voxel-closed', 40, PROCESS_CLOCK_DOMAIN, 1.3,
            '/cloud_registered', pair_source_ts=1.3, pair_max_dt_sec=0.1)
        with voxel_lock:
            admitted, new_ts = ts._voxel_update_step(
                vg, voxel, np.array([[0.15, 0.05, 0.05]]), 1.3,
                evidence=rejected_record)
        check(results, 'voxel_actual_gate_rejects_without_clock_advance',
              not admitted and new_ts == old_ts and len(voxel.cells) == 1)
        # Production ingest lock order: map/Gaussian lock then voxel query lock.
        with gaussians_lock:
            query = ts._dynamic_voxel_contains_locked(
                voxel, voxel_lock,
                np.array([[0.05, 0.05, 0.05]], dtype=np.float32))
        check(results, 'ingest_filter_reentrant_shared_lock', len(query) == 1)

        # Actual lock-free Provider phase-3 commit, including its real epoch
        # recheck and R3 map_mutation/gate admission. Only CUDA extend is faked.
        pg, pc = gate_at(root / 'phase3')
        lock = threading.RLock(); model = cpu_model()
        probe = probe_at(root / 'phase3', model, lock, pg)
        model._r3_probe = probe
        args = SimpleNamespace()
        provider = PointCloudProvider(
            queue.Queue(), model, lock, lambda: 5.0, args,
            min_new_points=1, ema_loss_fn=None, enable_online_extend=True,
            enable_pointcloud_sampling=False, slam_args=args, lockfree_dedup=True)
        provider._initialized = True
        extend_calls = []
        def cpu_extend(self, pcd, extent, training_args):
            extend_calls.append(len(pcd.points))
            rows = torch.as_tensor(np.asarray(pcd.points), dtype=self._xyz.dtype)
            self._xyz = torch.nn.Parameter(torch.cat((self._xyz.detach(), rows), dim=0))
        import types
        provider.gaussians.extend_xyz = types.MethodType(_map_writer(cpu_extend), model)
        # Trigger the real stale-snapshot recheck while Phase 2 is lock-free.
        original_dedup = provider._deduplicate
        dedup_calls = [0]
        def bump_epoch_during_dedup(*args, **kwargs):
            out = original_dedup(*args, **kwargs)
            dedup_calls[0] += 1
            if dedup_calls[0] == 1:
                model.map_epoch += 1
            return out
        provider._deduplicate = bump_epoch_during_dedup
        rng = np.random.default_rng(42)
        xyz = rng.uniform(-2, 2, size=(600, 3)).astype(np.float32)
        rgb = np.zeros_like(xyz); normals = np.zeros_like(xyz)
        pc.now = 1400
        provider._process_cloud_lockfree(xyz, rgb, normals, 5.0)
        check(results, 'phase3_real_commit_and_epoch_recheck',
              provider._lockfree_recheck_count == 1 and len(extend_calls) == 1
              and probe._map_mutations[-1]['success'] is True
              and pg.summary()['counts']['completed'] == 1)
        pc.now = 1400
        before_n = int(model._xyz.shape[0])
        def cross_cutoff_during_phase2(*args, **kwargs):
            out = original_dedup(*args, **kwargs)
            pc.now = 1500
            return out
        provider._deduplicate = cross_cutoff_during_phase2
        provider._process_cloud_lockfree(xyz + 10, rgb, normals, 5.0)
        check(results, 'phase3_rejects_at_c',
              int(model._xyz.shape[0]) == before_n)
        provider._stop_event.set()
        provider._ingest_thread.join(timeout=1.0)

        # Actual terminal-tail helpers: wait to D before capture; early exit
        # records missing and never writes a terminal manifest.
        tg, tc = gate_at(root / 'terminal')
        tm = cpu_model(); tl = threading.RLock()
        tp = probe_at(root / 'terminal', tm, tl, tg, deadline=0)
        tc.now = 1600
        ts._stop_gate_seal(tg, tp)
        tp.batch = lambda phase, cameras, event_seq=None, domain=None: []
        ts._terminal_capture_step(tp, False)
        check(results, 'terminal_tail_wait_close_capture',
              tc.now == 2000 and tg.summary()['closed'] and tp.frozen
              and tp._terminal is not None and tp._terminal.get('stop_gate_valid') is True)

        eg, ec = gate_at(root / 'early_terminal', deadline=10**18)
        em = cpu_model(); el = threading.RLock()
        ep = probe_at(root / 'early_terminal', em, el, eg, deadline=10**18)
        ec.now = 1600
        ts._stop_gate_seal(eg, ep)
        ts._terminal_capture_step(ep, False)
        check(results, 'terminal_tail_early_is_missing',
              ep._terminal is None
              and ep._terminal_missing['reason'] == 'run_ended_before_common_deadline'
              and not (ep.directory / 'terminal' / 'manifest.json').exists())

        # Execute guards are behavioral; external anchor must match, and its
        # internally frozen manifest/report/docs are validated by preflight.
        try:
            entry._require_execute(False)
        except SystemExit:
            guarded = True
        else:
            guarded = False
        check(results, 'execute_guard_behavior', guarded)
        clone = root / 'dryrun_package'
        _rebind_package(entry.PACKAGE, clone)
        dry = entry.dry_run(clone)
        check(results, 'dry_run_calls_behavioral_execute_guard',
              dry['checks']['explicit_execute'] is True)
        with mock.patch.object(entry, '_require_execute', return_value=None):
            try:
                entry.dry_run(clone)
            except AssertionError:
                weakened_guard_detected = True
            else:
                weakened_guard_detected = False
        check(results, 'dry_run_detects_weakened_guard', weakened_guard_detected)
        correct_anchor = entry._check_anchor(
            entry.PACKAGE,
            __import__('hashlib').sha256(
                (entry.PACKAGE / 'freeze_anchor.json').read_bytes()).hexdigest())
        check(results, 'correct_external_anchor_accepted',
              correct_anchor['external_sha_verified'] is True)
        stale_clone = root / 'stale_report_package'
        _rebind_package(entry.PACKAGE, stale_clone)
        manifest_path = stale_clone / 'manifest.json'
        manifest = json.loads(manifest_path.read_text())
        manifest['report']['sha256'] = '0' * 64
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
        anchor_path = stale_clone / 'freeze_anchor.json'
        anchor = json.loads(anchor_path.read_text())
        anchor['manifest_sha256'] = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        anchor_path.write_text(json.dumps(anchor, indent=2, sort_keys=True) + '\n')
        stale_sha = hashlib.sha256(anchor_path.read_bytes()).hexdigest()
        try:
            entry._check_anchor(stale_clone, stale_sha)
        except SystemExit as exc:
            stale_report_rejected = 'manifest report hash stale' in str(exc)
        else:
            stale_report_rejected = False
        check(results, 'stale_manifest_report_rejected', stale_report_rejected)
        wrong_anchor_rejected = False
        try:
            entry._check_anchor(entry.PACKAGE, '0' * 64)
        except SystemExit:
            wrong_anchor_rejected = True
        check(results, 'wrong_external_anchor_rejected', wrong_anchor_rejected)
        try:
            entry.run(execute=True)
        except SystemExit as exc:
            missing_anchor_rejected = '--freeze-anchor-sha' in str(exc)
        else:
            missing_anchor_rejected = False
        check(results, 'missing_external_anchor_rejected', missing_anchor_rejected)

    return dict(schema='tmr-kf-stop-callsites-cpu-v1', ok=True,
                n_checks=len(results), checks=results,
                cuda_visible_devices=__import__('os').environ.get('CUDA_VISIBLE_DEVICES'))


if __name__ == '__main__':
    print(json.dumps(run(), indent=2, sort_keys=True, default=str))
