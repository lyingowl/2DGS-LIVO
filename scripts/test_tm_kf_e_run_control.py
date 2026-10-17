"""CPU-only KF-E run-control counterexamples (no ROS/GPU).

    CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python \
        scripts/test_tm_kf_e_run_control.py
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_kf_e_runner as runner  # noqa: E402


class _Proc:
    def __init__(self, run_id, run_dir):
        self.run_id = run_id
        self.run_dir = Path(run_dir)


class _FakeMaster:
    uri = 'http://127.0.0.1:0'

    def stop(self):
        pass


def _minimal_package(tmp, ref_path, alt_path):
    package = Path(tmp) / 'package'
    package.mkdir(parents=True)
    paths = {}
    for arm in runner.ARM_RUN_IDS:
        paths[arm] = dict(run_dir=str(package / 'runs' / arm),
                          terminal_eval_manifest=str(ref_path),
                          pose_alternatives='')
    commands = dict(schema='test', dataset=str(ROOT), publisher={}, train={}, paths=paths)
    (package / 'commands.json').write_text(json.dumps(commands))
    return package


def _fake_launch(command, cwd):
    if '--run-id' in command:
        run_id = command[command.index('--run-id') + 1]
        run_dir = command[command.index('--out-dir') + 1]
    else:
        run_id = command[command.index('--tmr_handshake_run_id') + 1]
        run_dir = str(Path(command[command.index('-m') + 1]).parent)
    return _Proc(run_id, run_dir)


def _write_fixed40(run_dir, valid=True):
    path = Path(run_dir) / 'terminal_fixed40'
    path.mkdir(parents=True, exist_ok=True)
    payload = dict(
        status='valid' if valid else 'invalid',
        n=40 if valid else 39, expected=40,
        identity_list_sha256=runner.EXPECTED_IDENTITY_SHA256,
        snapshot_digest='d' * 64, map_epoch=1,
        denominator='fixed 40 identities',
        terminal_digest='d' * 64, terminal_epoch=1,
        max_rgb_progress_sec=1.0, max_odom_progress_sec=1.0,
        arm_consumed_progress_max=2.0,
    )
    (path / 'manifest.json').write_text(json.dumps(payload))


def run():
    checks = []

    def check(name, condition, detail=None):
        if not condition:
            raise AssertionError('%s failed: %r' % (name, detail))
        checks.append(dict(name=name, ok=True, detail=detail))

    ref = ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json'
    alt = ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_pose_alternatives.json'
    original = dict(
        load_manifest=runner.te.load_manifest,
        supervise=runner.n5._supervise_with_grace,
        handshake=runner.base.handshake_report_status,
        arm_side=runner.n5._arm_side,
    )
    try:
        runner.te.load_manifest = lambda *a, **k: {'cameras': [{}] * 40}
        runner.base.handshake_report_status = lambda *a, **k: {'ok': True}

        def arm_side(run_id, attempt_root):
            return {'terminal': dict(ok=True, snapshot_digest='d' * 64,
                                     map_epoch=1, receipt_status='complete',
                                     consumed_progress_max=2.0, reasons=[])}

        runner.n5._arm_side = arm_side

        # Case A: second arm fails -> remaining arms are not_started.
        def supervise_fail_second(publisher, train, **kwargs):
            if train.run_id == 'cand_s0':
                return {'status': 'train_failed', 'returncode': 3}
            _write_fixed40(train.run_dir, valid=True)
            return {'status': 'ok'}

        runner.n5._supervise_with_grace = supervise_fail_second
        pkg = _minimal_package(tempfile.mkdtemp(prefix='kfe_run_a_'), ref, alt)
        result = runner.run(pkg, execute=True, _launch=_fake_launch, _master_factory=lambda root: _FakeMaster())
        check('attempt_created', Path(result['attempt_root']).is_dir()
              and (Path(result['attempt_root']) / 'commands.json').is_file())
        check('serial_stop_after_second',
              result['not_started'] == ['ctl_s1', 'cand_s1']
              and result['arms']['ctl_s0']['status'] == 'ok'
              and result['arms']['cand_s0']['status'] == 'train_failed', result)
        check('fresh_attempt_not_runs', 'attempts/attempt_' in result['attempt_root']
              and not (pkg / 'runs').exists())
        check('package_pointer',
              json.loads((pkg / 'run_result.json').read_text())['latest_attempt_root']
              == result['attempt_root'])
        master = json.loads((Path(result['attempt_root']) / 'ros_master.json').read_text())
        check('master_pinned_false_before_init',
              master['use_sim_time'] is False
              and master['pinned_before_node_init'] is True)

        # Case B: first arm's fixed-40 result is invalid -> stop before arm 2.
        def supervise_bad_fixed40(publisher, train, **kwargs):
            _write_fixed40(train.run_dir, valid=False)
            return {'status': 'ok'}

        runner.n5._supervise_with_grace = supervise_bad_fixed40
        pkg2 = _minimal_package(tempfile.mkdtemp(prefix='kfe_run_b_'), ref, alt)
        result2 = runner.run(pkg2, execute=True, _launch=_fake_launch, _master_factory=lambda root: _FakeMaster())
        check('fixed40_invalid_stops',
              result2['arms']['ctl_s0']['status'] == 'fixed40_invalid'
              and result2['not_started'] == ['cand_s0', 'ctl_s1', 'cand_s1'], result2)

        # Case C: no --execute is a hard refusal.
        try:
            runner.run(pkg2, execute=False)
        except SystemExit as error:
            check('requires_execute', '--execute' in str(error))
        else:
            raise AssertionError('run started without --execute')

        # Case D: terminal invalid stops even when fixed-40 looks valid.
        def arm_side_bad(run_id, attempt_root):
            return {'terminal': dict(ok=False, reasons=['receipt_complete'],
                                     consumed_progress_max=2.0)}

        runner.n5._arm_side = arm_side_bad
        runner.n5._supervise_with_grace = lambda publisher, train, **kwargs: (
            _write_fixed40(train.run_dir, valid=True) or {'status': 'ok'})
        pkg3 = _minimal_package(tempfile.mkdtemp(prefix='kfe_run_c_'), ref, alt)
        result3 = runner.run(pkg3, execute=True, _launch=_fake_launch, _master_factory=lambda root: _FakeMaster())
        check('terminal_invalid_stops',
              result3['arms']['ctl_s0']['status'] == 'terminal_invalid'
              and result3['not_started'] == ['cand_s0', 'ctl_s1', 'cand_s1'], result3)
    finally:
        runner.te.load_manifest = original['load_manifest']
        runner.n5._supervise_with_grace = original['supervise']
        runner.base.handshake_report_status = original['handshake']
        runner.n5._arm_side = original['arm_side']

    return dict(schema='tmr-kf-e-run-control-cpu-v1', ok=True,
                checks=checks, n_checks=len(checks),
                cuda_visible_devices=__import__('os').environ.get('CUDA_VISIBLE_DEVICES'))


if __name__ == '__main__':
    print(json.dumps(run(), indent=2, sort_keys=True, default=str))
