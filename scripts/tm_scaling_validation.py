#!/usr/bin/env python3
"""SCALE-D single fixed-version ON validation entry (CPU preparation only).

The runtime package ``output/s6/tmr_preflight/scaling_validation`` is generated
on demand and reuses ``scripts/tm_budget_v2_runner.py``.  It freezes the M2V
identity/probe manifests, prepares only the ON seed-0 arm and pins the same
139.869257 s optimisation deadline.  ``run`` still refuses without ``--execute``.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
from types import SimpleNamespace
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_budget_runner as base  # noqa: E402
import tm_budget_v2_runner as v2  # noqa: E402

PREFLIGHT = ROOT / 'output/s6/tmr_preflight'
SOURCE_PACKAGE = PREFLIGHT / 'm2v'
DEFAULT_PACKAGE = PREFLIGHT / 'scaling_validation'
ARM = 'on_s0'
EXPECTED_DEADLINE_SEC = 139.869257
DIAG_REL = Path('runs') / ARM / 'diagnostics'
DIAG_ENV = 'TMR_SNAPSHOT_DIAG_DIR'
STOP_ENV = 'TMR_STOP_ON_SNAPSHOT_MISSING'
STOP_SELECTOR = 'invalid render tensor: _scaling'
GENERATED_SCHEMA = 'tmr-scale-d-validation-prepare-v1'
DRY_RUN_SCHEMA = 'tmr-scale-d-validation-dry-run-v1'
SELFTEST_SCHEMA = 'tmr-scale-d-validation-cpu-selftest-v1'


def _read_json(path):
    with open(path) as stream:
        return json.load(stream)


def _write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _diag_dir(package):
    return (Path(package) / DIAG_REL).resolve()


def _copy_frozen_identity(package):
    source = SOURCE_PACKAGE / 'identity'
    target = Path(package) / 'identity'
    target.mkdir(parents=True, exist_ok=True)
    copied = {}
    for name in ('identity_split.json', 'probe40.json'):
        shutil.copy2(source / name, target / name)
        copied[name] = _sha256(target / name)
    return copied


def _env_for(command, package):
    env = os.environ.copy()
    env.pop(DIAG_ENV, None)
    env.pop(STOP_ENV, None)
    if any('train_slam.py' in str(part) for part in command):
        env[DIAG_ENV] = str(_diag_dir(package))
        env[STOP_ENV] = STOP_SELECTOR
    return env


def _make_launch(package):
    def launch(command, cwd):
        return subprocess.Popen(command, cwd=cwd, env=_env_for(command, package))
    return launch


def prepare(package=DEFAULT_PACKAGE):
    """Generate the runtime package and only the ON arm."""
    package = Path(package)
    package.mkdir(parents=True, exist_ok=True)
    identity_hashes = _copy_frozen_identity(package)
    report = v2.prepare(run_ids=(ARM,), dataset=v2.DATASET, package=package)
    deadline = float(report['deadline_offset_sec'])
    if abs(deadline - EXPECTED_DEADLINE_SEC) > 1e-6:
        raise SystemExit('unexpected common deadline: %.9f' % deadline)
    diag = _diag_dir(package)
    diag.mkdir(parents=True, exist_ok=True)
    env_record = dict(
        schema='tmr-scale-d-validation-env-v1',
        diagnostic_dir=str(diag),
        stop_env=STOP_ENV,
        stop_selector=STOP_SELECTOR,
        unset_behavior='OFF (pre-existing deadline-only behavior)',
        train_only=True,
    )
    _write_json(package / 'validation_env.json', env_record)
    result = dict(
        schema=GENERATED_SCHEMA,
        generated_utc=_now(),
        arm=ARM,
        package=str(package),
        source_package=str(SOURCE_PACKAGE),
        identity_hashes=identity_hashes,
        bag_sha256=report['facts']['bag_sha256'],
        bag_path=report['facts']['bag'],
        dataset=str(v2.DATASET),
        seed=int(base.SEED),
        deadline_offset_sec=deadline,
        targets_sec=report['facts'].get('targets_sec', list(base.TARGETS_SEC)),
        hard_limit_sec=base.HARD_LIMIT_SEC,
        diagnostic_dir=str(diag),
        stop_selector=STOP_SELECTOR,
        commands=str(package / 'commands.json'),
    )
    _write_json(package / 'validation_prepare.json', result)
    return result


def dry_run(package=DEFAULT_PACKAGE):
    """CPU-only command/identity/env checks; never launches a child."""
    package = Path(package)
    generated = _read_json(package / 'validation_prepare.json')
    commands = _read_json(package / 'commands.json')
    env_record = _read_json(package / 'validation_env.json')
    paths = commands['paths'][ARM]
    cfg = _read_json(paths['config'])
    r3 = _read_json(paths['r3_manifest'])
    effective = v2._train_effective_args(commands['train'][ARM][2:])
    source_hashes = {name: _sha256(SOURCE_PACKAGE / 'identity' / name)
                     for name in ('identity_split.json', 'probe40.json')}
    target_hashes = {name: _sha256(package / 'identity' / name)
                     for name in ('identity_split.json', 'probe40.json')}
    probe = _read_json(package / 'identity' / 'probe40.json')
    facts = base.load_bag_facts()
    train_env = _env_for(commands['train'][ARM], package)
    pub_env = _env_for(commands['publisher'][ARM], package)
    tokens = [str(token) for group in ('publisher', 'train')
              for token in commands[group][ARM]]
    checks = {
        'one_arm_only': set(commands['train']) == {ARM}
                         and set(commands['publisher']) == {ARM},
        'deadline_is_139_869257': abs(float(generated['deadline_offset_sec'])
                                      - EXPECTED_DEADLINE_SEC) <= 1e-6,
        'same_bag_sha256': generated['bag_sha256'] == facts['bag_sha256'],
        'seed_is_zero': int(effective['seed']) == 0,
        'dataset_matches': str(effective['source_path']) == generated['dataset'],
        'identity_copied_byte_exact': source_hashes == target_hashes,
        'identity_hashes_recorded': generated['identity_hashes'] == target_hashes,
        'same_identity_argv': effective['tmr_identity_split'] == cfg['tmr_identity_split'],
        'time_alignment_recv': effective.get('tmr_time_alignment_mode') == 'recv',
        'r3_identity_matches': r3.get('identity_split_manifest') == cfg['tmr_identity_split'],
        'r3_identity_hash_matches': r3.get('identity_split_sha256')
                                    == target_hashes['identity_split.json'],
        'r3_probe_hash_matches': r3.get('probe_selected_sha256')
                                 == probe.get('selected_sha256'),
        'r3_terminal_enabled': r3.get('terminal_snapshot') is True,
        'targets_120_140': [float(value) for value in r3['checkpoint_targets_sec']]
                           == [120.0, 140.0],
        'diagnostic_dir_concrete': env_record['diagnostic_dir'] == str(_diag_dir(package))
                                   and '<' not in env_record['diagnostic_dir'],
        'stop_selector_recorded': env_record['stop_selector'] == STOP_SELECTOR,
        'train_env_sets_diag': train_env.get(DIAG_ENV) == str(_diag_dir(package))
                               and train_env.get(STOP_ENV) == STOP_SELECTOR,
        'publisher_env_unchanged': DIAG_ENV not in pub_env and STOP_ENV not in pub_env,
        'no_placeholder_tokens': not any('<' in token or '>' in token for token in tokens),
    }
    result = dict(schema=DRY_RUN_SCHEMA, ok=all(checks.values()), checks=checks,
                  deadline_offset_sec=generated['deadline_offset_sec'],
                  diagnostic_dir=env_record['diagnostic_dir'],
                  stop_selector=STOP_SELECTOR,
                  commands=str(package / 'commands.json'))
    _write_json(package / 'validation_dry_run.json', result)
    if not result['ok']:
        raise SystemExit(json.dumps(result, indent=2, sort_keys=True))
    return result


def _stop_simulation(root):
    from utils.tmr_boundary import R3Probe, snapshot_stop_matches
    cases = {
        'unset_is_off': not snapshot_stop_matches(STOP_SELECTOR, ''),
        'zero_is_off': not snapshot_stop_matches(STOP_SELECTOR, '0'),
        'false_is_off': not snapshot_stop_matches(STOP_SELECTOR, 'false'),
        'scaling_matches': snapshot_stop_matches(STOP_SELECTOR, STOP_SELECTOR),
        'other_field_does_not_match': not snapshot_stop_matches(
            'invalid render tensor: _xyz', STOP_SELECTOR),
        'one_matches_any': snapshot_stop_matches('anything', '1'),
    }
    probe = R3Probe.__new__(R3Probe)
    probe.stop_on_snapshot_missing = STOP_SELECTOR
    probe._snapshot_stop_requested = False
    probe.frozen = False
    probe.common_deadline_ns = None
    probe.hard_limit_ns = None
    probe.manifest = {}
    probe.model = SimpleNamespace(map_epoch=1293)
    probe.iteration_ref = [851]
    probe.events = io.StringIO()
    probe.seq = 0
    probe.directory = Path(root) / 'stop_probe'
    probe.directory.mkdir(parents=True, exist_ok=True)
    matched = probe._note_snapshot_missing_stop(STOP_SELECTOR)
    cases['matching_failure_freezes'] = bool(
        matched and probe.stop_requested() and probe.frozen
        and probe.manifest.get('diagnostic_stop_reason') == STOP_SELECTOR)
    other = R3Probe.__new__(R3Probe)
    other.stop_on_snapshot_missing = STOP_SELECTOR
    other._snapshot_stop_requested = False
    other.frozen = False
    other.common_deadline_ns = None
    other.hard_limit_ns = None
    other.manifest = {}
    other.model = SimpleNamespace(map_epoch=1293)
    other.iteration_ref = [851]
    other.events = io.StringIO()
    other.seq = 0
    other.directory = Path(root) / 'stop_probe_other'
    other.directory.mkdir(parents=True, exist_ok=True)
    other_matched = other._note_snapshot_missing_stop('invalid render tensor: _xyz')
    cases['nonmatching_failure_does_not_stop'] = bool(
        not other_matched and not other.stop_requested() and not other.frozen)
    return cases


def selftest(out=None):
    """CPU simulation of preparation, command parsing and the stop hook."""
    with tempfile.TemporaryDirectory(prefix='scaling-validation-cpu-') as tmp:
        package = Path(tmp) / 'scaling_validation'
        generated = prepare(package)
        dry = dry_run(package)
        stop = _stop_simulation(tmp)
        checks = dict(dry['checks'])
        checks.update(stop)
        result = dict(schema=SELFTEST_SCHEMA, ok=all(checks.values()), checks=checks,
                      deadline_offset_sec=generated['deadline_offset_sec'],
                      diagnostic_dir=generated['diagnostic_dir'],
                      stop_selector=STOP_SELECTOR,
                      gpu_ros_training_started=False)
        if out:
            _write_json(out, result)
        print(json.dumps(result, indent=2, sort_keys=True))
        if not result['ok']:
            raise SystemExit(1)
        return result


def run(package=DEFAULT_PACKAGE, execute=False):
    if not execute:
        raise SystemExit('refusing to start a GPU/ROS run without --execute')
    package = Path(package)
    env_record = _read_json(package / 'validation_env.json')
    if env_record['stop_selector'] != STOP_SELECTOR:
        raise SystemExit('unexpected stop selector')
    return v2.run(package=package, execute=True, arm=ARM,
                  _launch=_make_launch(package))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('mode', choices=('prepare', 'dry-run', 'run', 'selftest'))
    parser.add_argument('--package', default=str(DEFAULT_PACKAGE))
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--out', default='')
    args = parser.parse_args(argv)
    if args.mode == 'prepare':
        report = prepare(Path(args.package))
    elif args.mode == 'dry-run':
        report = dry_run(Path(args.package))
    elif args.mode == 'selftest':
        report = selftest(args.out or None)
    else:
        report = run(Path(args.package), execute=args.execute)
    if args.mode != 'selftest':
        print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
