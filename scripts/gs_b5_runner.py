#!/usr/bin/env python3
"""GS-B5 online entry: one OFF arm (B1 unchanged) and one ON arm (K=32, p=0.3).

The S4 attempt-level argv remains the source of truth.  Only run/attempt paths,
the frozen candidate train script and the B5 switch are changed.  Each arm is a
separate attempt directory; no checkpoint is passed between arms.
"""
import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_budget_runner as base  # noqa: E402
import tm_kf_e_runner as runner  # noqa: E402
import tm_n5_runner as n5  # noqa: E402

SOURCE_ATTEMPT = ROOT / 'output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z'
SOURCE_RUN_ID = 'ctl_s0'
MIN_INTERVAL_SEC = 1.0 / 0.7
READY_TIMEOUT_SEC = 120.0
SUBSCRIBER_TIMEOUT_SEC = 60.0
TARGET_SEC = 140.0
DEADLINE_OFFSET_SEC = 160.0
HARD_LIMIT_SEC = 170.0
STOP_MARGIN_SEC = 0.5

CANDIDATE_TRAIN_SHA256 = (
    '181aeca263203741d397186ae777c823b96affe79e4257d4fc1f61da2fe2bfa6')
CANDIDATE_SCENE_SHA256 = (
    '7d8040c975daeef89d22c97bdd9b4a2e4055eaf37877cf4bc3b12349ffcad0a5')
CANDIDATE_POOL_SHA256 = (
    'b83a5906bfcf7fdf0b8a2c9e41cb88d1ffe2a1de93ff4cf68b483eb87cd9e9af')
ROS_PYTHON = '/opt/ros/noetic/lib/python3/dist-packages'


def _read(path):
    return json.loads(Path(path).read_text())


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def _flag_value(argv, flag):
    return argv[argv.index(flag) + 1] if flag in argv else None


def _append_flag(argv, flag, value=None):
    argv = list(argv)
    if value is None:
        if flag not in argv:
            argv.append(flag)
        return argv
    if flag in argv:
        argv[argv.index(flag) + 1] = str(value)
    else:
        argv += [flag, str(value)]
    return argv


def _rewrite_argv(argv, old_attempt, old_run_dir, new_attempt, new_run_dir,
                  run_id):
    old_attempt = str(old_attempt)
    old_run_dir = str(old_run_dir)
    new_attempt = str(new_attempt)
    new_run_dir = str(new_run_dir)
    out = []
    for token in argv:
        if token == SOURCE_RUN_ID:
            out.append(run_id)
        elif token.startswith(old_run_dir):
            out.append(new_run_dir + token[len(old_run_dir):])
        elif token.startswith(old_attempt):
            out.append(new_attempt + token[len(old_attempt):])
        else:
            out.append(token)
    return out


def _replace_train_script(argv, script):
    script = str(Path(script).resolve())
    out = list(argv)
    for position, token in enumerate(out):
        if token.endswith('/train_slam.py') or token == 'train_slam.py':
            out[position] = script
            return out
    raise SystemExit('train_slam.py token not found in source train argv')


def prepare(attempt_root, run_id, arm, train_script,
            source_attempt=SOURCE_ATTEMPT):
    attempt_root = Path(attempt_root).resolve()
    source_attempt = Path(source_attempt).resolve()
    train_script = Path(train_script).resolve()
    run_dir = attempt_root / run_id
    for sub in ('model', 'ready', 'r4', 'terminal_checkpoint'):
        (run_dir / sub).mkdir(parents=True, exist_ok=True)
    attempt_root.mkdir(parents=True, exist_ok=True)

    source_commands = _read(source_attempt / 'commands.json')
    source_run_dir = source_attempt / SOURCE_RUN_ID
    publisher = _rewrite_argv(source_commands['publisher'][SOURCE_RUN_ID],
                              source_attempt, source_run_dir, attempt_root,
                              run_dir, run_id)
    train = _rewrite_argv(source_commands['train'][SOURCE_RUN_ID],
                          source_attempt, source_run_dir, attempt_root,
                          run_dir, run_id)
    train = _replace_train_script(train, train_script)
    publisher = _append_flag(publisher, '--ready-timeout', '%.1f' % READY_TIMEOUT_SEC)
    publisher = _append_flag(publisher, '--subscriber-timeout', '%.1f' % SUBSCRIBER_TIMEOUT_SEC)
    train = _append_flag(train, '--train_accept_min_interval_sec',
                         '%.10f' % MIN_INTERVAL_SEC)
    history_log = None
    if arm == 'ON':
        history_log = run_dir / 'history_replay_log.csv'
        train = _append_flag(train, '--history_replay_enabled')
        train = _append_flag(train, '--history_replay_probability', '0.3')
        train = _append_flag(train, '--history_replay_capacity', '32')
        train = _append_flag(train, '--history_replay_log', str(history_log))

    r3 = _read(source_run_dir / 'r3_manifest.json')
    r3['mapping'] = dict(r3.get('mapping') or {})
    r3['mapping']['bag_run_id'] = run_id
    _write(run_dir / 'r3_manifest.json', r3)
    plan = _read(source_run_dir / 'release_plan.json')
    plan['run_id'] = run_id
    plan['prepared_at_unix'] = time.time()
    _write(run_dir / 'release_plan.json', plan)

    commands = {
        'schema': 'gs-b5-commands-v1',
        'dataset': str(ROOT),
        'source_attempt': str(source_attempt),
        'arm': arm,
        'publisher': {run_id: publisher},
        'train': {run_id: train},
        'paths': {run_id: {
            'run_dir': str(run_dir),
            'model_dir': str(run_dir / 'model'),
            'out_dir': str(run_dir),
            'ready_dir': str(run_dir / 'ready'),
            'r4_dir': str(run_dir / 'r4'),
            'r3_manifest': str(run_dir / 'r3_manifest.json'),
            'bag_provenance': str(run_dir / 'bag_provenance.jsonl'),
            'release_plan': str(run_dir / 'release_plan.json'),
            'config': str(run_dir / 'model/slam_cfg.json'),
            'terminal_checkpoint_dir': str(run_dir / 'terminal_checkpoint'),
            'history_replay_log': str(history_log) if history_log else '',
        }},
    }
    _write(attempt_root / 'commands.json', commands)

    checks = []

    def check(name, ok, detail=None):
        checks.append(dict(name=name, ok=bool(ok), detail=detail))

    cfg = _read(source_run_dir / 'model/slam_cfg.json')
    check('source_attempt_is_s4', source_attempt.name == 'attempt_20261031T141012Z')
    check('r4_on', '--tmr_r4_dir' in train)
    check('lockfree_off', '--lockfree_dedup' not in train)
    check('exact_on_source_config', cfg.get('use_exact_vectorized_dedup') is True)
    check('lockfree_off_source_config', cfg.get('lockfree_dedup') is False)
    check('vectorized_off_source_config', cfg.get('use_vectorized_dedup') is False)
    check('no_loop_dedup', '--loop_dedup' not in train)
    check('no_d3_r3_only_gate', '--tmr_stop_gate_r3_only' not in train)
    check('no_d3_priority_without_r4',
          '--tmr_provider_priority_without_r4' not in train)
    check('rate_arg', abs(float(_flag_value(train, '--train_accept_min_interval_sec'))
                          - MIN_INTERVAL_SEC) < 1e-9)
    check('budget_target', _flag_value(publisher, '--target-progress') == '140.0')
    check('budget_hard', _flag_value(publisher, '--hard-limit') == '170.0')
    check('budget_deadline', _flag_value(publisher, '--deadline-offset-sec') == '160.0')
    check('ready_timeout', _flag_value(publisher, '--ready-timeout') == '120.0')
    check('normalized_bag_index',
          _flag_value(train, '--pair_live_bag_index') == str(
              ROOT / 'output/s6/tmr_preflight/kf_submit_pilot/inputs/bag_index_normalized.json'))
    check('seed0', _flag_value(train, '--seed') == '0')
    check('window32', _flag_value(train, '--window_size') == '32')
    check('priority1', _flag_value(train, '--provider_new_frame_priority_n') == '1')
    check('aux_skip', _flag_value(train, '--aux_depth_unknown_policy') == 'skip')
    check('reset01', _flag_value(train, '--opacity_reset_value') == '0.1')
    check('size_prune3000', _flag_value(train, '--size_prune_from_iter') == '3000')
    check('p1_calib', _flag_value(train, '--calib_yaml') == 'config/pinhole_m3dgr.yaml')
    check('stop_margin', _flag_value(train, '--tmr_stop_margin_sec') == '0.500000000')
    check('terminal_checkpoint_dir',
          _flag_value(train, '--tmr_terminal_checkpoint_dir')
          == commands['paths'][run_id]['terminal_checkpoint_dir'])
    check('train_script', any(token == str(train_script) for token in train))
    check('candidate_train_sha', _sha256(train_script) == CANDIDATE_TRAIN_SHA256,
          _sha256(train_script))
    scene_init = train_script.parent / 'scene/__init__.py'
    pool_path = train_script.parent / 'scene/representative_replay.py'
    check('candidate_scene_sha', _sha256(scene_init) == CANDIDATE_SCENE_SHA256,
          _sha256(scene_init))
    check('candidate_pool_sha', _sha256(pool_path) == CANDIDATE_POOL_SHA256,
          _sha256(pool_path))
    if arm == 'OFF':
        check('off_no_history_enabled', '--history_replay_enabled' not in train)
        check('off_no_history_probability', '--history_replay_probability' not in train)
        check('off_no_history_capacity', '--history_replay_capacity' not in train)
        check('off_no_history_log', '--history_replay_log' not in train)
    else:
        check('on_history_enabled', '--history_replay_enabled' in train)
        check('on_history_probability',
              abs(float(_flag_value(train, '--history_replay_probability')) - 0.3) < 1e-12)
        check('on_history_capacity',
              int(_flag_value(train, '--history_replay_capacity')) == 32)
        check('on_history_log',
              _flag_value(train, '--history_replay_log') == str(history_log))
    if not all(c['ok'] for c in checks):
        raise SystemExit('GS-B5 prepare checks failed: %s'
                         % [c['name'] for c in checks if not c['ok']])

    actual = ['# publisher', ' '.join(publisher), '', '# train', ' '.join(train), '']
    (attempt_root / 'actual_commands.txt').write_text('\n'.join(actual))
    report = dict(
        schema='gs-b5-prepare-v1',
        arm=arm,
        attempt_root=str(attempt_root),
        source_attempt=str(source_attempt),
        source_commands_sha256=_sha256(source_attempt / 'commands.json'),
        source_config_sha256=_sha256(source_run_dir / 'model/slam_cfg.json'),
        source_r3_sha256=_sha256(source_run_dir / 'r3_manifest.json'),
        source_release_plan_sha256=_sha256(source_run_dir / 'release_plan.json'),
        run_id=run_id,
        train_script=str(train_script),
        train_script_sha256=_sha256(train_script),
        history_replay=dict(enabled=(arm == 'ON'), probability=0.3,
                            capacity=32,
                            log=(str(history_log) if history_log else None)),
        min_interval_sec=MIN_INTERVAL_SEC,
        budget=dict(target_progress_sec=TARGET_SEC,
                    deadline_offset_sec=DEADLINE_OFFSET_SEC,
                    hard_limit_sec=HARD_LIMIT_SEC,
                    stop_margin_sec=STOP_MARGIN_SEC),
        commands=commands,
        checks=checks,
        ok=True,
    )
    _write(attempt_root / 'prepare.json', report)
    return report


class _ResourceMonitor(threading.Thread):
    """Small 5 s sampler for the train PID; no new training work."""

    def __init__(self, pid, path, interval=5.0):
        super().__init__(daemon=True)
        self.pid = int(pid)
        self.path = Path(path)
        self.interval = float(interval)
        self.stop_event = threading.Event()
        self.samples = []

    def run(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, 'w', newline='') as stream:
            writer = csv.DictWriter(
                stream, fieldnames=['wall_time', 'pid_mem_mb', 'device_mem_mb',
                                    'rss_mb'])
            writer.writeheader()
            while not self.stop_event.wait(self.interval):
                row = self._sample()
                writer.writerow(row)
                stream.flush()
                self.samples.append(row)

    def _sample(self):
        pid_mem = device_mem = rss = None
        try:
            out = subprocess.check_output(
                ['nvidia-smi', '--query-compute-apps=pid,used_memory',
                 '--format=csv,noheader,nounits'],
                text=True, stderr=subprocess.DEVNULL)
            for line in out.splitlines():
                parts = [part.strip() for part in line.split(',')]
                if len(parts) == 2 and parts[0].isdigit() and int(parts[0]) == self.pid:
                    pid_mem = float(parts[1])
        except Exception:
            pass
        try:
            out = subprocess.check_output(
                ['nvidia-smi', '--query-gpu=memory.used',
                 '--format=csv,noheader,nounits'],
                text=True, stderr=subprocess.DEVNULL)
            device_mem = float(out.strip().splitlines()[0])
        except Exception:
            pass
        try:
            for line in open('/proc/%d/status' % self.pid):
                if line.startswith('VmRSS:'):
                    rss = float(line.split()[1]) / 1024.0
                    break
        except Exception:
            pass
        return dict(wall_time=time.time(), pid_mem_mb=pid_mem,
                    device_mem_mb=device_mem, rss_mb=rss)

    def stop(self):
        self.stop_event.set()


def _launch(command, log_path, env=None):
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(log_path, 'ab')
    proc = subprocess.Popen(command, cwd=str(ROOT), stdout=handle,
                            stderr=subprocess.STDOUT, env=env)
    proc._gs_b5_log_handle = handle
    return proc


def run(attempt_root):
    attempt_root = Path(attempt_root).resolve()
    commands = _read(attempt_root / 'commands.json')
    run_id = next(iter(commands['train']))
    arm = commands.get('arm')
    paths = commands['paths'][run_id]
    import torch
    if not torch.cuda.is_available():
        raise SystemExit('CUDA is not available at GS-B5 entry')
    plan = _read(paths['release_plan'])
    if (float(plan['target_progress_sec']) != TARGET_SEC
            or float(plan['deadline_offset_sec']) != DEADLINE_OFFSET_SEC
            or float(plan['hard_limit_sec']) != HARD_LIMIT_SEC):
        raise SystemExit('budget mismatch at GS-B5 entry')
    if abs(float(_flag_value(commands['train'][run_id],
                             '--train_accept_min_interval_sec'))
           - MIN_INTERVAL_SEC) > 1e-9:
        raise SystemExit('rate interval mismatch at GS-B5 entry')
    if attempt_root == Path('/'):
        raise SystemExit('refusing attempt root /')
    train_script = Path(next(token for token in commands['train'][run_id]
                             if token.endswith('train_slam.py'))).resolve()
    scene_init = train_script.parent / 'scene/__init__.py'
    pool_path = train_script.parent / 'scene/representative_replay.py'
    runtime_sources = {
        'train_script': _sha256(train_script),
        'scene_init': _sha256(scene_init),
        'representative_replay': _sha256(pool_path),
        'train_rate_limit': _sha256(train_script.parent / 'scene/train_rate_limit.py'),
        'train_budget_priority': _sha256(
            train_script.parent / 'scene/train_budget_priority.py'),
        'gaussian_model': _sha256(train_script.parent / 'scene/gaussian_model.py'),
        'cameras': _sha256(train_script.parent / 'scene/cameras.py'),
        'utils_camera_history': _sha256(ROOT / 'utils/camera_history.py'),
        'utils_tmr_flow': _sha256(ROOT / 'utils/tmr_flow.py'),
    }
    env = dict(os.environ)
    env['PYTHONPATH'] = ':'.join([
        str(train_script.parent), str(ROOT), ROS_PYTHON,
        env.get('PYTHONPATH', '')]).rstrip(':')
    resolution = subprocess.check_output(
        [sys.executable, '-c',
         'import json, scene, scene.representative_replay; '
         'print(json.dumps({"scene": scene.__file__, '
         '"representative_replay": scene.representative_replay.__file__}))'],
        cwd=str(train_script.parent), env=env, text=True)
    _write(attempt_root / 'runtime_source_sha.json', dict(
        schema='gs-b5-runtime-source-v1', generated_utc=time.strftime(
            '%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        train_script=str(train_script),
        scene_init=str(scene_init),
        pool_path=str(pool_path),
        files=runtime_sources,
        import_resolution=json.loads(resolution),
        pythonpath=env['PYTHONPATH']))
    environment = dict(
        schema='gs-b5-environment-v1',
        generated_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        user=subprocess.check_output(['whoami'], text=True).strip(),
        uid=os.getuid(), cwd=os.getcwd(), attempt_root=str(attempt_root),
        cuda=dict(available=bool(torch.cuda.is_available()),
                  name=torch.cuda.get_device_name(0),
                  version=torch.version.cuda),
        budget=plan, min_interval_sec=MIN_INTERVAL_SEC, arm=arm,
    )
    _write(attempt_root / 'environment.json', environment)

    expected_total = int(base.published_window(base.load_bag_facts(), TARGET_SEC)
                         ['expected_published_total'])
    master = runner._start_task_master(attempt_root)
    # The task-local master mutates os.environ; the train/publisher snapshot was
    # taken before that, so refresh the three ROS variables explicitly.  Without
    # this the children would default to localhost:11311 and never reach the
    # isolated master (pre-training failure observed and retained).
    for key in ('ROS_MASTER_URI', 'ROS_HOME', 'ROS_LOG_DIR'):
        if key in os.environ:
            env[key] = os.environ[key]
    result = dict(schema='gs-b5-run-v1', execute=True, arm=arm,
                  attempt_root=str(attempt_root), run_id=run_id,
                  started_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                  no_retry=False)
    monitor = None
    try:
        publisher = _launch(commands['publisher'][run_id],
                            attempt_root / 'publisher.log', env=env)
        train = _launch(commands['train'][run_id], attempt_root / 'train.log',
                        env=env)
        monitor = _ResourceMonitor(train.pid, attempt_root / 'resources.csv')
        monitor.start()
        outcome = n5._supervise_with_grace(publisher, train)
        handshake = base.handshake_report_status(paths, expected_total)
        result.update(outcome)
        result['handshake'] = handshake
        result['finished_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        if result.get('status') == 'ok' and not handshake.get('ok'):
            result['status'] = 'handshake_invalid'
    finally:
        if monitor is not None:
            monitor.stop()
            monitor.join(timeout=10.0)
            if monitor.samples:
                pid = [row['pid_mem_mb'] for row in monitor.samples
                       if row['pid_mem_mb'] is not None]
                device = [row['device_mem_mb'] for row in monitor.samples
                          if row['device_mem_mb'] is not None]
                rss = [row['rss_mb'] for row in monitor.samples
                       if row['rss_mb'] is not None]
                result['resources'] = dict(
                    samples=len(monitor.samples),
                    pid_mem_mb_max=(max(pid) if pid else None),
                    device_mem_mb_max=(max(device) if device else None),
                    rss_mb_max=(max(rss) if rss else None),
                    path=str(attempt_root / 'resources.csv'))
        master.stop()
    _write(attempt_root / 'run_result.json', result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare', 'run'))
    parser.add_argument('--attempt-root', required=True)
    parser.add_argument('--run-id')
    parser.add_argument('--arm', choices=('OFF', 'ON'))
    parser.add_argument('--train-script')
    parser.add_argument('--source-attempt', default=str(SOURCE_ATTEMPT))
    args = parser.parse_args(argv)
    if args.mode == 'prepare':
        if not args.run_id or not args.arm or not args.train_script:
            raise SystemExit('--run-id, --arm and --train-script are required for prepare')
        result = prepare(args.attempt_root, args.run_id, args.arm,
                         args.train_script, source_attempt=args.source_attempt)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    result = run(args.attempt_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get('status') == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
