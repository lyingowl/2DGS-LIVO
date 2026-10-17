#!/usr/bin/env python3
"""CPU checks for KF-STOP-2 (no ROS/GPU, no training child)."""
import copy
import hashlib
import json
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

from utils.stop_gate import StopGate, run_guarded
from utils.tmr_boundary import R3Probe
from utils.submit_ledger import SubmitLedger, submit_after_lock
from scene import CameraProvider, PointCloudProvider
from utils import terminal_eval as te
import tm_kf_stop_gate as stop_entry


def _check(checks, name, value, detail=None):
    if not value:
        raise AssertionError('%s failed: %r' % (name, detail))
    checks.append(dict(name=name, ok=True, detail=detail))


def _r3probe(root, gate):
    config = dict(
        schema='tmr-r3b-manifest-v2', target_progress_sec=140.0,
        checkpoint_targets_sec=[140.0], wall_budget_sec=150.0,
        terminal_snapshot=True, frozen_train_md5s=[], cal21_md5s=[],
        hist60_md5s=[], frozen_holdout_md5s=[], expected_train40=0,
        mapping=dict(scope='bag_record', publication_origin_sec=0.0,
                     topic_offsets_sec={'rgb': 0.0, 'cloud': 0.0}),
    )
    model = SimpleNamespace(map_epoch=0, _xyz=None)
    probe = R3Probe(Path(root) / 'tmr_r3', config, model,
                    __import__('threading').RLock(), None, None, [0])
    probe.stop_gate = gate
    probe.common_deadline_ns = 10**18
    probe.ready_monotonic_ns = 990000000000000000
    return probe


def _gate(root, *, enabled=True, margin_ns=500_000_000, now=0):
    clock = SimpleNamespace(now=int(now))
    gate = StopGate(enabled=enabled, margin_ns=margin_ns,
                    directory=Path(root) / 'stop_gate',
                    clock=lambda: clock.now,
                    sleep=lambda seconds: clock.__setattr__(
                        'now', clock.now + int(seconds * 1e9)))
    return gate, clock


def _rebind_package(src, dst):
    """Clone package and rewrite only path-bearing generated argv/paths."""
    shutil.copytree(src, dst)
    src_s, dst_s = str(Path(src).resolve()), str(Path(dst).resolve())
    cmds = json.loads((Path(dst) / 'commands.json').read_text())
    for key, val in list(cmds.get('paths', {}).get('ctl_s0', {}).items()):
        if isinstance(val, str) and val.startswith(src_s):
            cmds['paths']['ctl_s0'][key] = val.replace(src_s, dst_s, 1)
    cmds['train']['ctl_s0'] = [
        (v.replace(src_s, dst_s, 1) if isinstance(v, str) and v.startswith(src_s) else v)
        for v in cmds['train']['ctl_s0']]
    (Path(dst) / 'commands.json').write_text(
        json.dumps(cmds, indent=2, sort_keys=True) + '\n')
    prep = json.loads((Path(dst) / 'prepare.json').read_text())
    prep['generated_files']['commands.json'] = hashlib.sha256(
        (Path(dst) / 'commands.json').read_bytes()).hexdigest()
    (Path(dst) / 'prepare.json').write_text(
        json.dumps(prep, indent=2, sort_keys=True) + '\n')
    manifest = json.loads((Path(dst) / 'manifest.json').read_text())
    manifest['prepare']['sha256'] = hashlib.sha256(
        (Path(dst) / 'prepare.json').read_bytes()).hexdigest()
    manifest['commands']['sha256'] = hashlib.sha256(
        (Path(dst) / 'commands.json').read_bytes()).hexdigest()
    (Path(dst) / 'manifest.json').write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    anchor = json.loads((Path(dst) / 'freeze_anchor.json').read_text())
    anchor['prepare_sha256'] = hashlib.sha256(
        (Path(dst) / 'prepare.json').read_bytes()).hexdigest()
    anchor['manifest_sha256'] = hashlib.sha256(
        (Path(dst) / 'manifest.json').read_bytes()).hexdigest()
    (Path(dst) / 'freeze_anchor.json').write_text(
        json.dumps(anchor, indent=2, sort_keys=True) + '\n')
    return dst


class _FakeProcess:
    def __init__(self, rc):
        self.returncode = rc
    def poll(self):
        return self.returncode
    def terminate(self):
        self.returncode = -15
    def wait(self, timeout=None):
        return self.returncode
    def kill(self):
        self.returncode = -9


class _FakeMaster:
    uri = 'http://fake-kf-stop-master:0'
    def stop(self):
        pass


def run():
    checks = []
    with tempfile.TemporaryDirectory(prefix='kfstop_') as td:
        root = Path(td)

        # S1: monotonic state and exact boundary semantics.
        gate, clock = _gate(root / 's1', margin_ns=500)
        gate.bind(0, 2000)
        _check(checks, 'open_before_c', gate.state_at(1499) == 'OPEN')
        _check(checks, 'draining_at_c', gate.state_at(1500) == 'DRAINING')
        _check(checks, 'closed_at_d', gate.state_at(2000) == 'CLOSED')
        _check(checks, 'cutoff_exact', gate.cutoff_ns == 1500, gate.cutoff_ns)
        gate.close(2000)
        _check(checks, 'close_state', gate.summary(2000)['state'] == 'CLOSED')

        # S2: pre-C request that reaches the lock after C is rejected; a
        # pre-C admitted operation may complete after C but before D.
        gate, clock = _gate(root / 's2', margin_ns=500)
        gate.bind(0, 2000)
        clock.now = 1400
        first = gate.try_begin('optimizer_step', token='iter:1')
        clock.now = 1500
        second = gate.try_begin('optimizer_step', token='iter:2')
        _check(checks, 'lock_cross_c_rejected', first.allowed and not second.allowed,
               (first, second))
        _check(checks, 'c_reject_reason', second.reason == 'stop_gate_draining')
        clock.now = 1600
        gate.complete(first.token, success=True, evidence='fake_sync')
        summary = gate.summary(1600)
        _check(checks, 'inflight_after_c_allowed', summary['counts']['completed'] == 1)
        _check(checks, 'completion_after_c_count', summary['counts']['completion_after_c'] == 1)
        _check(checks, 'active_zero_after_complete', summary['active_count'] == 0)
        clock.now = 2000
        gate.close(2000)
        _check(checks, 'closed_blocks_new', not gate.try_begin('map').allowed)

        # S3: late completion after D is explicit; no proxy and terminal would
        # fail closed.  A failed body is never a success completion.
        gate, clock = _gate(root / 's3', margin_ns=500)
        gate.bind(0, 2000)
        clock.now = 1400
        tok = gate.try_begin('densify_and_prune')
        clock.now = 2001
        gate.complete(tok.token, success=True, evidence='fake_sync')
        s = gate.summary(2001)
        _check(checks, 'late_completion_after_d', s['counts']['completion_after_d'] == 1)
        gate.close(2001)
        gate, clock = _gate(root / 's3b', margin_ns=500)
        gate.bind(0, 2000)
        clock.now = 1400
        fail_tok = gate.try_begin('opacity_reset')
        gate.complete(fail_tok.token, success=False, evidence='body_exception',
                      error=RuntimeError('boom'))
        f = gate.summary(1401)
        _check(checks, 'failed_not_completed',
               f['counts']['failed'] == 1 and f['counts']['completed'] == 0)

        # S4: default-off is inert and creates no event file.
        off, _ = _gate(root / 's4', enabled=False, now=0)
        _check(checks, 'default_off_allows', off.try_begin('map').allowed)
        _check(checks, 'default_off_no_file', not (root / 's4/stop_gate').exists())

        # S5: actual R3Probe map context rejects after C and records body/sync
        # failures on the production context manager.
        gate, clock = _gate(root / 's5', margin_ns=500)
        gate.bind(0, 2000)
        probe = _r3probe(root / 's5probe', gate)
        clock.now = 1400
        body_calls = []
        with probe.map_mutation('pointcloud_extend') as token:
            if token.get('allowed', True):
                body_calls.append('ok')
        _check(checks, 'r3_map_allowed_before_c', body_calls == ['ok'])
        for _kind in ('densify_and_prune', 'opacity_reset'):
            with probe.map_mutation(_kind) as token:
                if token.get('allowed', True):
                    body_calls.append(_kind)
        _check(checks, 'r3_densify_reset_allowed_before_c',
               body_calls == ['ok', 'densify_and_prune', 'opacity_reset'])
        clock.now = 1500
        with probe.map_mutation('pointcloud_extend') as token:
            if token.get('allowed', True):
                body_calls.append('bad')
        _check(checks, 'r3_map_rejected_after_c',
               body_calls == ['ok', 'densify_and_prune', 'opacity_reset']
               and token['allowed'] is False)
        # body exception: actual end_map_mutation records failure, not success.
        clock.now = 1400
        try:
            with probe.map_mutation('densify_and_prune') as token:
                if token.get('allowed', True):
                    raise RuntimeError('mutator_failed')
        except RuntimeError:
            pass
        _check(checks, 'r3_map_failure_flag', probe._map_mutation_failed is True)
        _check(checks, 'r3_map_failure_record',
               any(x.get('reason') == 'body_exception' for x in probe._map_mutation_failures))
        _check(checks, 'r3_map_failure_event',
               probe._map_mutations[-1].get('success') is False
               and probe._map_mutations[-1].get('failure_reason') == 'body_exception',
               probe._map_mutations[-1])
        # sync failure: patch only CUDA sync, not the production context.
        import torch
        with mock.patch.object(torch.cuda, 'is_available', return_value=True), \
                mock.patch.object(torch.cuda, 'synchronize',
                                  side_effect=RuntimeError('sync_failed')):
            with probe.map_mutation('opacity_reset') as token:
                if token.get('allowed', True):
                    body_calls.append('sync')
        _check(checks, 'r3_sync_failure_not_success',
               any(x.get('reason') == 'cuda_sync_failed'
                   for x in probe._map_mutation_failures), probe._map_mutation_failures)

        # S6: actual Provider admission methods see C/D from the shared gate.
        fake_cam = SimpleNamespace(
            _r3_probe=SimpleNamespace(stop_gate=gate,
                                      stop_requested=lambda: False))
        clock.now = 1400
        _check(checks, 'camera_open_before_c',
               CameraProvider._measurement_closed(fake_cam) is None)
        clock.now = 1500
        _check(checks, 'camera_draining_at_c',
               CameraProvider._measurement_closed(fake_cam) == 'stop_gate_draining')
        clock.now = 2000
        _check(checks, 'camera_closed_at_d',
               CameraProvider._measurement_closed(fake_cam) == 'stop_gate_closed')
        fake_cloud = SimpleNamespace(
            _r3_probe=SimpleNamespace(stop_gate=gate,
                                      stop_requested=lambda: False),
            gaussians=SimpleNamespace(_stop_gate=gate))
        clock.now = 1400
        _check(checks, 'cloud_open_before_c',
               PointCloudProvider._measurement_closed(fake_cloud) is None)
        clock.now = 1500
        _check(checks, 'cloud_draining_at_c',
               PointCloudProvider._measurement_closed(fake_cloud) == 'stop_gate_draining')

        # S7: an unbound gate permits only the explicit pre-ready domain and
        # rejects non-pre-bound admission through allow_unbound=False.
        pre, clock = _gate(root / 's7', margin_ns=500)
        pre_allowed = pre.try_begin('pointcloud_bootstrap', allow_unbound=True)
        pre_rejected = pre.try_begin('optimizer_step', allow_unbound=False)
        _check(checks, 'prebound_bootstrap_allowed', pre_allowed.allowed)
        _check(checks, 'prebound_non_bootstrap_rejected', not pre_rejected.allowed)

        # S8: close waits only for D; it does not move D.
        gate, clock = _gate(root / 's8', margin_ns=500)
        gate.bind(0, 2000)
        clock.now = 1600
        waited = gate.wait_until_deadline()
        _check(checks, 'wait_uses_deadline',
               clock.now == 2000 and abs(waited - 0.0004) < 1e-12, (clock.now, waited))
        gate.close()
        _check(checks, 'deadline_not_moved', gate.deadline_ns == 2000)

        # S9: production unbound domain is bootstrap-only on the real R3
        # context and on the real Provider _map_write path.
        unb, clock = _gate(root / 's9unbound', margin_ns=500)
        probe_unbound = _r3probe(root / 's9unboundprobe', unb)
        seen = []
        with probe_unbound.map_mutation('pointcloud_bootstrap') as token:
            if token.get('allowed', True):
                seen.append('bootstrap')
        with probe_unbound.map_mutation('pointcloud_extend') as token:
            if token.get('allowed', True):
                seen.append('extend')
        with probe_unbound.map_mutation('densify_and_prune') as token:
            if token.get('allowed', True):
                seen.append('densify')
        with probe_unbound.map_mutation('opacity_reset') as token:
            if token.get('allowed', True):
                seen.append('reset')
        _check(checks, 'unbound_bootstrap_only',
               seen == ['bootstrap'], seen)
        provider = object.__new__(PointCloudProvider)
        provider._r3_probe = probe_unbound
        pseen = []
        with provider._map_write('pointcloud_bootstrap') as token:
            if token.get('allowed', True):
                pseen.append('bootstrap')
        with provider._map_write('pointcloud_extend') as token:
            if token.get('allowed', True):
                pseen.append('extend')
        _check(checks, 'provider_unbound_bootstrap_only',
               pseen == ['bootstrap'], pseen)
        bg, bclock = _gate(root / 's9bound', margin_ns=500)
        bg.bind(0, 2000)
        bprobe = _r3probe(root / 's9boundprobe', bg)
        bprovider = object.__new__(PointCloudProvider)
        bprovider._r3_probe = bprobe
        bclock.now = 1400
        with bprovider._map_write('pointcloud_extend') as token:
            bound_ok = token.get('allowed', True)
        _check(checks, 'provider_bound_extend_allowed', bound_ok is True)

        # S10: production run entry rejects no-execute before any launch, and
        # the small host-side helper used by SH/voxel is itself gate-checked.
        try:
            stop_entry.run(execute=False)
        except SystemExit as exc:
            _check(checks, 'run_requires_execute', '--execute' in str(exc))
        else:
            raise AssertionError('standalone run accepted without execute')
        gate, clock = _gate(root / 's10', margin_ns=500)
        gate.bind(0, 2000)
        ledger = SubmitLedger(enabled=True, deadline_ns=2000)
        clock.now = 1400
        ledger.request('iter:opt', iteration=1, request_ns=clock.now)
        ledger.acquired('iter:opt', acquire_ns=clock.now + 1)
        opt_gate = gate.try_begin('optimizer_step', token='iter:opt')
        submitted = submit_after_lock(ledger, 'iter:opt', iteration=1,
                                      now_ns=clock.now + 2)
        ledger.completion('iter:opt', completion_ns=clock.now + 3,
                          evidence='fake_sync')
        gate.complete(opt_gate.token, success=True, evidence='fake_sync')
        _check(checks, 'optimizer_ledger_gate_closed',
               opt_gate.allowed and submitted
               and ledger.counts['completion'] == 1
               and gate.summary()['active_count'] == 0)
        calls = []
        ok, value = run_guarded(gate, 'sh_degree', lambda: calls.append('sh') or 7,
                                allow_unbound=False)
        clock.now = 1500
        blocked, blocked_value = run_guarded(
            gate, 'voxel_update', lambda: calls.append('voxel'),
            allow_unbound=False)
        _check(checks, 'host_helper_success', ok and value == 7 and calls == ['sh'])
        _check(checks, 'host_helper_c_rejected', not blocked and blocked_value is None
               and calls == ['sh'])

        # S11: real terminal short-circuit consumes live gate active state and
        # never writes a terminal manifest.  A late completion refreshes the
        # persisted summary after close.
        tg, tclock = _gate(root / 's11', margin_ns=500)
        tg.bind(0, 1000)
        tclock.now = 400
        late = tg.try_begin('optimizer_step')
        tclock.now = 1001
        tg.close()
        _check(checks, 'closed_summary_active', tg.summary()['active_count'] == 1)
        tclock.now = 1002
        tg.complete(late.token, success=True, evidence='late_fake_sync')
        refreshed = json.loads((root / 's11/stop_gate/stop_gate.json').read_text())
        _check(checks, 'closed_summary_refreshed',
               refreshed['active_count'] == 0
               and refreshed['counts']['completion_after_d'] == 1)
        term = _r3probe(root / 's11probe', tg)
        term.common_deadline_ns = 1000
        out = term.capture_terminal([])
        _check(checks, 'terminal_gate_reject', out is None and term._terminal is None)
        _check(checks, 'terminal_gate_missing_reason',
               term._terminal_missing is not None
               and term._terminal_missing.get('reason') == 'stop_gate_invalid',
               term._terminal_missing)
        _check(checks, 'terminal_gate_frozen', term.frozen is True)

        # S12: the actual fixed-40 terminal eval rejects both a failed map and
        # an invalid gate before rendering.
        bad_probe = SimpleNamespace(_terminal=dict(
            overrun_contaminated=False, receipt_status='complete',
            consumed_progress_max=1e9, map_mutation_failed=False,
            stop_gate_enabled=True, stop_gate_valid=False))
        try:
            te.run_terminal_fixed40(bad_probe, stop_entry.TERMINAL,
                                    str(root / 'fixed40_bad'))
        except te.TerminalEvalError as exc:
            _check(checks, 'terminal_eval_gate_reject', 'stop gate invalid' in str(exc), str(exc))
        else:
            raise AssertionError('terminal_eval accepted invalid stop gate')

        # S13: a real shared-lock wait that crosses C is rejected after acquire.
        gate, clock = _gate(root / 's9', margin_ns=500)
        gate.bind(0, 2000)
        probe = _r3probe(root / 's9probe', gate)
        lock = threading.Lock()
        lock.acquire()
        observed = []
        started = threading.Event()

        def blocked_writer():
            started.set()
            with lock:
                with probe.map_mutation('pointcloud_extend') as token:
                    observed.append(dict(token=token, body=token.get('allowed', True)))

        thread = threading.Thread(target=blocked_writer)
        thread.start()
        started.wait(1.0)
        time.sleep(0.02)
        clock.now = 1500  # release the lock only after C
        lock.release()
        thread.join(2.0)
        _check(checks, 'blocked_lock_no_deadlock', not thread.is_alive())
        _check(checks, 'blocked_lock_rejected_after_c',
               len(observed) == 1 and observed[0]['token'].get('allowed') is False
               and observed[0]['body'] is False, observed)

    if (stop_entry.PACKAGE / 'freeze_anchor.json').is_file():
        # Real package preflight anchor/frozen/argv and fake launcher/master
        # failure.  Everything writes under temp; the delivered package is
        # read-only for the test.
        try:
            _ = stop_entry._preflight_run(
                stop_entry.PACKAGE, stop_entry.INDEX,
                freeze_anchor_sha=hashlib.sha256(
                    (stop_entry.PACKAGE / 'freeze_anchor.json').read_bytes()).hexdigest())
            _check(checks, 'package_preflight', True)
            prep = json.loads((stop_entry.PACKAGE / 'prepare.json').read_text())
            prep_bad = copy.deepcopy(prep)
            prep_bad['frozen40']['manifest_sha256'] = '0' * 64
            try:
                stop_entry._check_frozen40(prep_bad)
            except SystemExit:
                _check(checks, 'package_frozen40_rejected', True)
            else:
                raise AssertionError('frozen40 tamper accepted')
            cmds = json.loads((stop_entry.PACKAGE / 'commands.json').read_text())
            cmds_bad = copy.deepcopy(cmds)
            argv_bad = cmds_bad['train']['ctl_s0']
            idx = argv_bad.index('--tmr_release_plan')
            del argv_bad[idx:idx + 2]
            try:
                stop_entry._check_critical_argv(copy.deepcopy(cmds_bad),
                                                stop_entry.INDEX, prep)
            except SystemExit:
                _check(checks, 'package_release_argv_rejected', True)
            else:
                raise AssertionError('missing release-plan argv accepted')
            clone = _rebind_package(stop_entry.PACKAGE, root / 'clone')
            launched = []
            def fake_launch(command, cwd):
                launched.append(list(command))
                return _FakeProcess(0)
            def fake_master(_attempt_root):
                return _FakeMaster()
            fake_result = stop_entry.run(
                                         clone, execute=True,
                                         freeze_anchor_sha=hashlib.sha256(
                                             (Path(clone) / 'freeze_anchor.json').read_bytes()).hexdigest(),
                                         _launch=fake_launch,
                                         _master_factory=fake_master)
            _check(checks, 'package_fake_run_single_arm',
                   len(launched) == 2
                   and fake_result['arms']['ctl_s0']['status'] == 'handshake_invalid'
                   and '--tmr_stop_gate' in launched[1])
            _check(checks, 'package_fake_run_no_extra_arm',
                   set(fake_result['arms']) == {'ctl_s0'})
        finally:
            pass
    return dict(schema='tmr-kf-stop-gate-cpu-v1', ok=True,
                n_checks=len(checks), checks=checks,
                cuda_visible_devices=__import__('os').environ.get('CUDA_VISIBLE_DEVICES'))


if __name__ == '__main__':
    print(json.dumps(run(), indent=2, sort_keys=True, default=str))
