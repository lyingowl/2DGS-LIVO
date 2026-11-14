#!/usr/bin/env python3
"""CROSS-C1 single online attempt runner (TB-1 Q_clean).

One attempt only.  The script builds the exact publisher/train commands from the
frozen TB-1 command, starts a private ROS master, runs the PF1 handshake and
``train_slam.py``, samples GPU/RSS, and writes guard/attempt evidence.

``--dry-run`` writes the commands, R3 manifest and environment JSON and checks
preconditions on CPU only.  A real run is refused if optimization evidence
already exists or the zero-optimization launch-failure counter is at 3.

The scientific run is not restarted on failure: a zero-optimization launch
failure increments ``launch_failures.json`` (max 3); an attempt with any
optimization evidence is final and is not rerun.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
CROSS = ROOT / 'output/stage_sota/cross_c1'
REPO = CROSS / 'source/repo'
INPUT = CROSS / 'input'
CONFIG = CROSS / 'config'
PUBLISHER_PYTHON = '/usr/bin/python3'
TRAIN_PYTHON = '/home/zcyf/anaconda3/envs/gs_env/bin/python'
TARGET_PROGRESS = 140.0
DEADLINE_OFFSET = 160.0
HARD_LIMIT = 170.0
STOP_MARGIN = 0.5
SEED = 1
LATEST_MAX = 4
RUN_ID = 'cross_c1'

TRAIN_FLAGS = [
    '--calib_yaml', str(CONFIG / 'pinhole_m3dgr.yaml'),
    '--seed', str(SEED),
    '--window_size', '32',
    '--opacity_reset_value', '0.1',
    '--test_iterations', '999999999',
    '--dynamic_mask_from_depth', '--dynamic_mask_from_residual',
    '--dynamic_voxel_frame_id', 'camera_init',
    '--frame_lifecycle_csv',
    '--frame_lifecycle_run_id', RUN_ID,
    '--frame_identity_probe_path', 'frame_identity_probe.jsonl',
    '--frame_identity_probe_run_id', RUN_ID,
    '--eval_skip_lpips',
    '--tmr_handshake_run_id', RUN_ID,
    '--tmr_identity_split', str(INPUT / 'identity_split.json'),
    '--tmr_time_alignment_mode', 'recv',
    '--provider_new_frame_priority_n', '1',
    '--aux_depth_unknown_policy', 'skip',
    '--tmr_terminal_eval_manifest', '',
    '--tmr_terminal_eval_alternatives', '',
    '--tmr_submit_ledger',
    '--tmr_stop_gate',
    '--tmr_stop_margin_sec', '0.500000000',
    '--train_accept_min_interval_sec', '1.4285714286',
    '--lockfree_dedup',
    '--b8_unlock_lockfree_r4',
    '--b8_light_r4_audit',
    '--densification_interval', '280',
    '--opacity_reset_interval', '4800',
    '--size_prune_from_iter', '4800',
    '--history_replay_enabled',
    '--history_replay_probability', '0.3',
    '--history_replay_capacity', '32',
    '--gs_a3_scale_clamp',
    '--gs_a3_mask_enabled',
    '--gs_a5_latest_enabled',
    '--gs_a6_arm', 'Q_clean',
    '--gs_a3_detection_cache', str(INPUT / 'empty_detection_cache.json'),
    '--gs_a3_fixed40_manifest', str(INPUT / 'fixed40_eval_manifest.json'),
    '--gs_a5_latest_max', str(LATEST_MAX),
]


def _now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _read(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default


def _optimization_evidence(attempt):
    found = []
    for pattern in ('model/terminal_checkpoint/*.pth', 'terminal_checkpoint/*.pth',
                    'model/point_cloud/*.pth', 'model/point_cloud/*.ply'):
        found.extend(str(p) for p in Path(attempt).glob(pattern))
    loss = Path(attempt) / 'model/loss_log.csv'
    if loss.is_file() and len(loss.read_text().splitlines()) > 1:
        found.append(str(loss))
    events = Path(attempt) / 'r4/events.jsonl'
    if events.is_file():
        for line in events.read_text().splitlines():
            if '"optimizer_completed"' in line:
                found.append(str(events))
                break
    return sorted(found)


def _r3_manifest(attempt):
    return {
        'schema': 'tmr-r3b-manifest-v2',
        'target_progress_sec': TARGET_PROGRESS,
        'targets_sec': [TARGET_PROGRESS],
        'checkpoint_targets_sec': [TARGET_PROGRESS],
        'deadline_offset_sec': DEADLINE_OFFSET,
        'wall_budget_sec': DEADLINE_OFFSET,
        'terminal_snapshot': True,
        'terminal_watermark': 'actual consumed progress at capture; never target 140',
        'frozen_train_md5s': [],
        'expected_train40': 0,
        'train40_source': 'disabled: CROSS-C1 uses the frozen (topic, source_ns, frame_index) split; no MD5 domains',
        'train40_selected_count': 0,
        'cal21_md5s': [],
        'hist60_md5s': [],
        'frozen_holdout_md5s': [],
        'hist60_split_applicability': {'train': None, 'test': None},
        'identity_split_manifest': str(INPUT / 'identity_split.json'),
        'fixed40_manifest': str(INPUT / 'fixed40_eval_manifest.json'),
        'reference_camera_package': 'required; no frame deletion',
        'probe_protocol': 'disabled; no first/exit probe list in this version',
        'probe_selected_sha256': None,
        'evidence_kind': 'record-level derived bag boundary; source mapping frozen separately',
        'mapping': {
            'scope': 'bag_record',
            'bag_run_id': RUN_ID,
            'bag_sha256': '',
            'publication_origin_sec': _read(INPUT / 'derived_bag_manifest.json')['publication_origin_sec'],
            'topic_offsets_sec': {'rgb': 0.0, 'odom': 0.0, 'cloud': 0.0},
        },
        'support_domain_sources': {
            'service': 'R4 flow ledger',
            'terminal': 'actual admitted watermark',
            'terminal_test': 'frozen identity split; no MD5 domains',
        },
        'terminal_post_eval': {
            'denominator': 'fixed 40 pre-declared test identities',
            'identities': 'linspace over the frozen test split, before the GPU run',
            'primary_metric': 'whole-image PSNR (no mask, no hash)',
            'timing': 'post-deadline evaluation elapsed reported separately',
        },
    }


def build_commands(attempt):
    attempt = Path(attempt)
    publisher = [
        PUBLISHER_PYTHON, str(REPO / 'scripts/pf1_handshake.py'),
        '--bag', str(CROSS / 'replay/run/derived_occlusion01.bag'),
        '--manifest', str(INPUT / 'derived_bag_manifest.json'),
        '--bag-sha256', '',
        '--run-id', RUN_ID,
        '--out-dir', str(attempt),
        '--ready-dir', str(attempt / 'ready'),
        '--provenance-file', str(attempt / 'bag_provenance.jsonl'),
        '--rate', '1.0',
        '--target-progress', '%.6f' % TARGET_PROGRESS,
        '--hard-limit', '%.6f' % HARD_LIMIT,
        '--deadline-offset-sec', '%.6f' % DEADLINE_OFFSET,
        '--ready-timeout', '120.0',
        '--subscriber-timeout', '60.0',
    ]
    train = [
        TRAIN_PYTHON, str(REPO / 'train_slam.py'),
        '-s', str(ROOT),
        '-m', str(attempt / 'model'),
        *TRAIN_FLAGS,
        '--tmr_r4_dir', str(attempt / 'r4'),
        '--tmr_handshake_dir', str(attempt / 'ready'),
        '--bag_provenance_file', str(attempt / 'bag_provenance.jsonl'),
        '--tmr_release_plan', str(attempt / 'release_plan.json'),
        '--tmr_r3_manifest', str(attempt / 'r3_manifest.json'),
        '--tmr_terminal_eval_dir', str(attempt / 'terminal_fixed40'),
        '--tmr_terminal_checkpoint_dir', str(attempt / 'terminal_checkpoint'),
        '--history_replay_log', str(attempt / 'history_replay_log.csv'),
    ]
    return {'publisher': publisher, 'train': train}


def _env(attempt, port):
    env = dict(os.environ)
    env['ROS_MASTER_URI'] = 'http://127.0.0.1:%d' % port
    env['ROS_HOME'] = str(Path(attempt) / 'ros_home')
    env['ROS_LOG_DIR'] = str(Path(attempt) / 'ros_log')
    env['PYTHONUNBUFFERED'] = '1'
    return env


def preflight(attempt, execute):
    attempt = Path(attempt)
    problems = []
    evidence = _optimization_evidence(attempt)
    if evidence:
        problems.append('existing optimization/commit evidence: %s' % evidence[:5])
    state = _read(attempt / 'guard/state.json', {}) or {}
    if state.get('phase') in ('launched', 'running') and state.get('pid'):
        try:
            os.kill(int(state['pid']), 0)
            problems.append('guard pid %s is alive' % state['pid'])
        except OSError:
            pass
    counter_path = CROSS / 'runs/Q_clean/launch_failures.json'
    counter = _read(counter_path, {'count': 0}) or {'count': 0}
    if int(counter.get('count', 0)) >= 3:
        problems.append('zero-optimization launch failures reached 3')
    for path in (INPUT / 'identity_split.json', INPUT / 'fixed40_eval_manifest.json',
                 INPUT / 'derived_bag_manifest.json', INPUT / 'empty_detection_cache.json',
                 CONFIG / 'pinhole_m3dgr.yaml',
                 CROSS / 'replay/run/derived_occlusion01.bag'):
        if not path.exists():
            problems.append('missing input: %s' % path)
    if execute and not (REPO / 'train_slam.py').is_file():
        problems.append('frozen train_slam.py missing')
    return {'ok': not problems, 'problems': problems, 'evidence': evidence,
            'launch_failures': int(counter.get('count', 0))}


def _sample_resources(attempt, procs, stop):
    rows = [('epoch_sec', 'gpu_mem_mb', 'train_rss_mb', 'publisher_rss_mb')]
    path = Path(attempt) / 'resources.csv'
    with open(path, 'w', newline='') as stream:
        import csv
        writer = csv.writer(stream)
        writer.writerow(rows[0])
        while not stop.is_set():
            try:
                gpu = subprocess.run(
                    ['nvidia-smi', '--query-gpu=memory.used',
                     '--format=csv,noheader,nounits'],
                    capture_output=True, text=True, timeout=5).stdout.strip()
            except Exception:
                gpu = ''
            def rss(proc):
                try:
                    return int(Path('/proc/%d/status' % proc.pid).read_text()
                               .split('VmRSS:')[1].split()[0]) / 1024.0
                except Exception:
                    return None
            writer.writerow([time.time(), gpu, rss(procs['train']),
                             rss(procs['publisher'])])
            stream.flush()
            stop.wait(2.0)


def run(attempt, port):
    import threading
    attempt = Path(attempt)
    check = preflight(attempt, execute=True)
    if not check['ok']:
        raise SystemExit('preflight refused: %s' % check['problems'])
    attempt.mkdir(parents=True, exist_ok=True)
    (attempt / 'ros_home').mkdir(exist_ok=True)
    (attempt / 'ros_log').mkdir(exist_ok=True)
    _write(attempt / 'r3_manifest.json', _r3_manifest(attempt))
    commands = build_commands(attempt)
    _write(attempt / 'commands.json', commands)
    (attempt / 'actual_commands.txt').write_text(
        '# publisher\n%s\n\n# train\n%s\n' %
        (' '.join(commands['publisher']), ' '.join(commands['train'])))
    env = _env(attempt, port)
    _write(attempt / 'environment.json', {
        'schema': 'cross-c1-environment-v1', 'cwd': str(REPO),
        'master_uri': env['ROS_MASTER_URI'], 'frozen_repo': str(REPO),
        'train_python': TRAIN_PYTHON, 'publisher_python': PUBLISHER_PYTHON,
        'target_progress_sec': TARGET_PROGRESS,
        'deadline_offset_sec': DEADLINE_OFFSET, 'hard_limit_sec': HARD_LIMIT,
        'stop_margin_sec': STOP_MARGIN, 'generated_utc': _now()})
    _write(attempt / 'guard/state.json', {
        'schema': 'cross-c1-guard-v1', 'phase': 'launched',
        'pid': os.getpid(), 'started_utc': _now(), 'mode': 'foreground'})

    logs = {name: open(attempt / (name + '.log'), 'w') for name in
            ('roscore', 'publisher', 'train')}
    procs = {}
    stop = threading.Event()
    result = {'schema': 'cross-c1-run-v1', 'attempt_root': str(attempt),
              'run_id': RUN_ID, 'started_utc': _now()}
    try:
        procs['roscore'] = subprocess.Popen(
            ['roscore', '-p', str(port)], env=env, stdout=logs['roscore'],
            stderr=subprocess.STDOUT, start_new_session=True)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if subprocess.run(['rosnode', 'list'], env=env,
                              stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0:
                break
            time.sleep(0.25)
        else:
            raise RuntimeError('roscore did not become reachable')
        # train_slam's recv-clock preflight requires an explicit wall clock.
        rc = subprocess.run(['rosparam', 'set', '/use_sim_time', 'false'],
                            env=env, capture_output=True, text=True)
        if rc.returncode != 0:
            raise RuntimeError('rosparam set /use_sim_time false failed: %s %s'
                               % (rc.stdout, rc.stderr))
        procs['publisher'] = subprocess.Popen(
            commands['publisher'], env=env, cwd=str(REPO),
            stdout=logs['publisher'], stderr=subprocess.STDOUT,
            start_new_session=True)
        time.sleep(0.5)
        procs['train'] = subprocess.Popen(
            commands['train'], env=env, cwd=str(REPO),
            stdout=logs['train'], stderr=subprocess.STDOUT,
            start_new_session=True)
        _write(attempt / 'guard/state.json', {
            'schema': 'cross-c1-guard-v1', 'phase': 'running',
            'pid': os.getpid(), 'started_utc': _now(),
            'roscore_pid': procs['roscore'].pid,
            'publisher_pid': procs['publisher'].pid,
            'train_pid': procs['train'].pid})
        sampler = threading.Thread(target=_sample_resources,
                                   args=(attempt, procs, stop), daemon=True)
        sampler.start()
        wall_deadline = time.monotonic() + 260.0
        while procs['train'].poll() is None:
            if time.monotonic() > wall_deadline:
                procs['train'].send_signal(signal.SIGINT)
                break
            time.sleep(0.5)
        result['train_rc'] = procs['train'].wait(timeout=30)
        # Publisher stops by itself after the 140 s data window; give it a
        # bounded grace period, then interrupt.
        pub_deadline = time.monotonic() + 15.0
        while procs['publisher'].poll() is None and time.monotonic() < pub_deadline:
            time.sleep(0.25)
        if procs['publisher'].poll() is None:
            procs['publisher'].send_signal(signal.SIGINT)
        try:
            result['publisher_rc'] = procs['publisher'].wait(timeout=20)
        except subprocess.TimeoutExpired:
            procs['publisher'].kill()
            result['publisher_rc'] = procs['publisher'].wait()
    except BaseException as exc:
        result['error'] = '%s: %s' % (type(exc).__name__, exc)
    finally:
        stop.set()
        for name in ('publisher', 'train'):
            proc = procs.get(name)
            if proc is not None and proc.poll() is None:
                proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
        rosc = procs.get('roscore')
        if rosc is not None and rosc.poll() is None:
            rosc.send_signal(signal.SIGINT)
            try:
                rosc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                rosc.kill()
        for name, handle in logs.items():
            handle.flush()
            handle.close()
        evidence = _optimization_evidence(attempt)
        result['optimization_evidence'] = evidence
        result['finished_utc'] = _now()
        if result.get('train_rc') == 0 and evidence:
            result['status'] = 'ok'
        elif evidence:
            result['status'] = 'failed_after_optimization'
        else:
            result['status'] = 'launch_failure'
            counter_path = CROSS / 'runs/Q_clean/launch_failures.json'
            counter = _read(counter_path, {'count': 0}) or {'count': 0}
            counter['count'] = int(counter.get('count', 0)) + 1
            counter.setdefault('events', []).append({
                'attempt': str(attempt), 'utc': result['finished_utc'],
                'train_rc': result.get('train_rc')})
            _write(counter_path, counter)
            result['launch_failures'] = counter['count']
        _write(attempt / 'run_result.json', result)
        _write(attempt / 'guard/exit.json', {
            'schema': 'cross-c1-guard-exit-v1', 'status': result['status'],
            'train_rc': result.get('train_rc'),
            'publisher_rc': result.get('publisher_rc'),
            'finished_utc': result['finished_utc'],
            'optimization_evidence': evidence})
        _write(attempt / 'guard/state.json', {
            'schema': 'cross-c1-guard-v1', 'phase': 'finished',
            'pid': os.getpid(), 'finished_utc': result['finished_utc']})
    return 0 if result.get('status') == 'ok' else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description='CROSS-C1 single TB-1 attempt')
    parser.add_argument('--attempt-root', default='')
    parser.add_argument('--port', type=int, default=11581)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    attempt = Path(args.attempt_root) if args.attempt_root else (
        CROSS / 'runs/Q_clean/attempts' /
        (time.strftime('%Y%m%dT%H%M%SZ', time.gmtime()) + '_cross_c1'))
    attempt = attempt.resolve()
    if args.dry_run:
        check = preflight(attempt, execute=False)
        commands = build_commands(attempt)
        _write(attempt / 'r3_manifest.json', _r3_manifest(attempt))
        _write(attempt / 'commands.json', commands)
        (attempt / 'actual_commands.txt').write_text(
            '# publisher\n%s\n\n# train\n%s\n' %
            (' '.join(commands['publisher']), ' '.join(commands['train'])))
        _write(attempt / 'dry_run.json', {
            'schema': 'cross-c1-dry-run-v1', 'ok': check['ok'],
            'preflight': check, 'no_ros_no_gpu': True, 'generated_utc': _now()})
        print(json.dumps({'ok': check['ok'], 'problems': check['problems'],
                          'attempt': str(attempt)}, indent=2))
        return 0 if check['ok'] else 1
    return run(attempt, args.port)


if __name__ == '__main__':
    raise SystemExit(main())
