#!/usr/bin/env python3
"""CPU fake-process checks for N5 publisher grace and first-arm stop.

No GPU, ROS, publisher or training process is started.  A virtual clock and
fake ``poll``/``terminate`` processes exercise the real supervision/run-control
code in ``scripts/tm_n5_runner.py``.
"""
import json
from pathlib import Path
import sys
import tempfile
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_n5_runner as runner  # noqa: E402
import test_tm_n5_analysis as analysis_fixture  # noqa: E402


class Clock:
    def __init__(self, start=0.0):
        self.value = float(start)

    def __call__(self):
        return self.value

    def sleep(self, seconds):
        self.value += float(seconds)


class FakeProcess:
    def __init__(self, clock, exit_at=None, rc=0):
        self.clock = clock
        self.exit_at = exit_at
        self.rc = int(rc)
        self.returncode = None
        self.terminated = False
        self.killed = False

    def poll(self):
        if self.returncode is None and self.exit_at is not None:
            if self.clock is None or self.clock() >= self.exit_at:
                self.returncode = self.rc
        return self.returncode

    def terminate(self):
        self.terminated = True
        if self.returncode is None:
            self.returncode = -15

    def wait(self, timeout=None):
        if self.returncode is None:
            self.returncode = -15
        return self.returncode

    def kill(self):
        self.killed = True
        self.returncode = -9


def check(name):
    print('N5 RUN CONTROL CHECK PASS: %s' % name)


def case_publisher_finishes_within_grace():
    clock = Clock()
    publisher = FakeProcess(clock, exit_at=2.0, rc=0)
    train = FakeProcess(clock, exit_at=0.0, rc=0)
    outcome = runner._supervise_with_grace(
        publisher, train, sleep=clock.sleep, _clock=clock)
    assert outcome['status'] == 'ok', outcome
    assert outcome['publisher_rc'] == 0 and outcome['train_rc'] == 0
    assert not publisher.terminated, 'publisher was stopped before its grace exit'
    check('train success gives bounded grace; publisher rc=0 within 10s -> ok')


def case_publisher_times_out():
    clock = Clock()
    publisher = FakeProcess(clock, exit_at=None, rc=0)
    train = FakeProcess(clock, exit_at=0.0, rc=0)
    outcome = runner._supervise_with_grace(
        publisher, train, sleep=clock.sleep, _clock=clock)
    assert outcome['status'] == 'publisher_incomplete', outcome
    assert publisher.terminated and not publisher.killed
    assert clock() >= runner.PUBLISHER_GRACE_SEC
    check('train success with publisher alive after grace -> publisher_incomplete')


def case_train_failure_stops_immediately():
    clock = Clock()
    publisher = FakeProcess(clock, exit_at=None, rc=0)
    train = FakeProcess(clock, exit_at=0.0, rc=1)
    outcome = runner._supervise_with_grace(
        publisher, train, sleep=clock.sleep, _clock=clock)
    assert outcome['status'] == 'train_failed', outcome
    assert publisher.terminated
    assert clock() == 0.0, 'failed train must not receive publisher grace'
    check('train failure stops publisher immediately, no grace')


def case_publisher_failure_stops_train():
    clock = Clock()
    publisher = FakeProcess(clock, exit_at=0.0, rc=2)
    train = FakeProcess(clock, exit_at=None, rc=0)
    outcome = runner._supervise_with_grace(
        publisher, train, sleep=clock.sleep, _clock=clock)
    assert outcome['status'] == 'publisher_failed', outcome
    assert train.terminated
    check('publisher non-zero stops train and fails the arm')


def _package(root):
    package = Path(root)
    run_ids = list(runner.ARM_RUN_IDS)
    commands = {'schema': 'tmr-n5-runner-commands-v1',
                'dataset': str(root), 'publisher': {}, 'train': {}, 'paths': {}}
    for run_id in run_ids:
        run_dir = package / 'runs' / run_id
        for key in ('model', 'ready', 'r4'):
            (run_dir / key).mkdir(parents=True, exist_ok=True)
        commands['publisher'][run_id] = ['publisher', run_id]
        commands['train'][run_id] = ['train', run_id]
        commands['paths'][run_id] = dict(
            run_dir=str(run_dir), model_dir=str(run_dir / 'model'),
            out_dir=str(run_dir), ready_dir=str(run_dir / 'ready'),
            r4_dir=str(run_dir / 'r4'), r3_manifest=str(run_dir / 'r3.json'),
            bag_provenance=str(run_dir / 'provenance.jsonl'),
            release_plan=str(run_dir / 'plan.json'),
            config=str(run_dir / 'cfg.json'), log=str(run_dir / 'log.txt'))
    (package / 'commands.json').write_text(json.dumps(commands, indent=2))
    return package


def _facts():
    return dict(record_count=11718, bag='bag', bag_sha256='hash',
                origin_sec=0.0, first_remaining_progress_sec=0.130743)


def _run_package(package, launch):
    with mock.patch.object(runner.base, 'load_bag_facts',
                           return_value=_facts()), \
            mock.patch.object(runner, 'load_identity', return_value={}), \
            mock.patch.object(runner.base, 'residual_artifacts',
                              return_value=[]), \
            mock.patch.object(runner.base, 'handshake_report_status',
                              return_value={'ok': True}):
        return runner.run(package, execute=True, _launch=launch,
                          _sleep=lambda seconds: None)


def _write_valid_terminal(package, run_id):
    """Same production-schema fixture as the analyzer's positive case."""
    uid = 1000 + list(runner.ARM_RUN_IDS).index(run_id)
    md5 = 'valid-%s' % run_id
    rows = [analysis_fixture.row(md5, 20.0, uid)]
    analysis_fixture.write_arm(package, run_id, rows, [(md5, uid)])


def case_first_arm_failure_stops_sequence():
    with tempfile.TemporaryDirectory(prefix='n5-run-control-') as directory:
        package = _package(directory)
        launched = []

        def launch(command, cwd):
            launched.append(command)
            if command[0] == 'publisher':
                return FakeProcess(None, exit_at=None, rc=0)
            return FakeProcess(None, exit_at=0.0, rc=1)

        result = _run_package(package, launch)
        assert len(launched) == 2, launched
        assert launched[0][0] == 'publisher' and launched[1][0] == 'train'
        assert result['arms']['ctl_s0']['status'] == 'train_failed'
        assert result['not_started'] == ['n5_s0', 'ctl_s1', 'n5_s1'], result
        assert not (package / 'run_result_n5_s0.json').exists()
        saved = json.loads((package / 'run_result.json').read_text())
        assert saved['not_started'] == result['not_started']
        check('first arm failure breaks the sequence and records not_started')


def case_terminal_missing_stops_sequence():
    with tempfile.TemporaryDirectory(prefix='n5-run-terminal-missing-') as directory:
        package = _package(directory)
        launched = []

        def launch(command, cwd):
            launched.append(command)
            return FakeProcess(None, exit_at=0.0, rc=0)

        result = _run_package(package, launch)
        outcome = result['arms']['ctl_s0']
        assert len(launched) == 2, launched
        assert launched[0][0] == 'publisher' and launched[1][0] == 'train'
        assert outcome['status'] == 'terminal_invalid', outcome
        assert outcome['terminal']['ok'] is False
        assert 'missing_terminal_manifest' in outcome['terminal_reasons']
        assert result['not_started'] == ['n5_s0', 'ctl_s1', 'n5_s1'], result
        assert not (package / 'run_result_n5_s0.json').exists()
        saved = json.loads((package / 'run_result.json').read_text())
        assert saved['arms']['ctl_s0']['status'] == 'terminal_invalid'
        assert saved['not_started'] == result['not_started']
        check('process rc=0 + handshake ok but missing terminal -> terminal_invalid, '
              'only two processes launched')


def case_valid_terminal_continues_sequence():
    with tempfile.TemporaryDirectory(prefix='n5-run-terminal-valid-') as directory:
        package = _package(directory)
        for run_id in runner.ARM_RUN_IDS:
            _write_valid_terminal(package, run_id)
        launched = []

        def launch(command, cwd):
            launched.append(command)
            return FakeProcess(None, exit_at=0.0, rc=0)

        result = _run_package(package, launch)
        assert len(launched) == 8, launched
        assert result['not_started'] == [], result
        assert result['ok'] is True
        for run_id in runner.ARM_RUN_IDS:
            outcome = result['arms'][run_id]
            assert outcome['status'] == 'ok', outcome
            assert outcome['terminal']['ok'] is True, outcome
        check('valid production-schema terminal keeps the sequence running')


def main():
    case_publisher_finishes_within_grace()
    case_publisher_times_out()
    case_train_failure_stops_immediately()
    case_publisher_failure_stops_train()
    case_first_arm_failure_stops_sequence()
    case_terminal_missing_stops_sequence()
    case_valid_terminal_continues_sequence()
    print('N5 RUN CONTROL CHECKS PASSED: 7')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
