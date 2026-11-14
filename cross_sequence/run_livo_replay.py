#!/usr/bin/env python3
"""CROSS-C1 C1-0 causal FAST-LIVO2 replay (one run, CPU/estimator only).

Starts a private ROS master, the already-installed same-version FAST-LIVO2
node through a local launch file, records only the three derived topics, and
plays the original bag once at 1x with /clock.  The estimator is not modified.
All processes belong to this script (unique master port + PID groups), so no
other user's ROS process is touched.

Wall guard: 30 min (1800 s).  No retry: a failed replay is preserved and
reported.
"""
import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
DEFAULT_BAG = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Occlusion01.bag')
DEFAULT_LAUNCH = ROOT / 'output/stage_sota/cross_c1/config/cross_c1_replay.launch'
DERIVED_TOPICS = ('/rgb_img', '/aft_mapped_to_init', '/cloud_registered')
PLAY_TOPICS = ('/camera/color/image_raw/compressed',
               '/livox/mid360/lidar', '/livox/mid360/imu')


def _now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def _write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _run(argv, **kwargs):
    return subprocess.Popen(argv, **kwargs)


def _wait_master(port, timeout=20.0):
    env = dict(os.environ)
    env['ROS_MASTER_URI'] = 'http://127.0.0.1:%d' % port
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        proc = subprocess.run(['rosnode', 'list'], env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if proc.returncode == 0:
            return True
        time.sleep(0.25)
    return False


def _wait_node(node, port, timeout=60.0):
    env = dict(os.environ)
    env['ROS_MASTER_URI'] = 'http://127.0.0.1:%d' % port
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        proc = subprocess.run(['rosnode', 'list'], env=env, capture_output=True, text=True)
        if proc.returncode == 0 and node in proc.stdout.split():
            return True
        time.sleep(0.25)
    return False


def _topic_publishers(topic, port, timeout=60.0):
    env = dict(os.environ)
    env['ROS_MASTER_URI'] = 'http://127.0.0.1:%d' % port
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        proc = subprocess.run(['rostopic', 'info', topic], env=env,
                              capture_output=True, text=True)
        if proc.returncode == 0 and 'Publishers:' in proc.stdout:
            lines = proc.stdout.split('Publishers:', 1)[1].strip().splitlines()
            if lines and lines[0].strip():
                return True
        time.sleep(0.25)
    return False


def _stop(proc, log, name, timeout=15.0):
    if proc is None:
        return None
    if proc.poll() is not None:
        return proc.returncode
    try:
        proc.send_signal(signal.SIGINT)
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    if log is not None:
        log.write('%s stopped rc=%s at %s\n' % (name, proc.returncode, _now()))
        log.flush()
    return proc.returncode


def main(argv=None):
    parser = argparse.ArgumentParser(description='CROSS-C1 causal FAST-LIVO2 replay')
    parser.add_argument('--bag', default=str(DEFAULT_BAG))
    parser.add_argument('--launch', default=str(DEFAULT_LAUNCH))
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--port', type=int, default=11571)
    parser.add_argument('--wall-limit-sec', type=float, default=1800.0)
    parser.add_argument('--derived-name', default='derived_occlusion01.bag',
                        help='output bag name; C1 default kept for compatibility')
    parser.add_argument('--duration', type=float, default=None,
                        help='optional rosbag play duration in seconds; C1 default plays full bag')
    parser.add_argument('--schema-prefix', default='cross-c1',
                        help='label prefix for command/meta schema; C1 default kept')
    args = parser.parse_args(argv)

    bag = Path(args.bag).resolve()
    out = Path(args.out_dir).resolve()
    if not bag.is_file():
        raise SystemExit('bag missing: %s' % bag)
    if not Path(args.launch).is_file():
        raise SystemExit('launch missing: %s' % args.launch)
    out.mkdir(parents=True, exist_ok=True)
    derived = out / args.derived_name
    if derived.exists() or (out / 'run_meta.json').exists():
        raise SystemExit('refusing to reuse an existing replay directory: %s' % out)
    env = dict(os.environ)
    env['ROS_MASTER_URI'] = 'http://127.0.0.1:%d' % args.port
    env['ROS_HOME'] = str(out / 'ros_home')
    env['ROS_LOG_DIR'] = str(out / 'ros_log')
    (out / 'ros_home').mkdir(exist_ok=True)
    (out / 'ros_log').mkdir(exist_ok=True)

    commands = {
        'schema': args.schema_prefix + '-livo-replay-commands-v1',
        'bag': str(bag),
        'launch': str(Path(args.launch).resolve()),
        'master_uri': env['ROS_MASTER_URI'],
        'play_topics': list(PLAY_TOPICS),
        'record_topics': list(DERIVED_TOPICS),
        'roscore': ['roscore', '-p', str(args.port)],
        'roslaunch': ['roslaunch', str(Path(args.launch).resolve())],
        'record': ['rosbag', 'record', '-O', str(derived)] + list(DERIVED_TOPICS),
        'play': ['rosbag', 'play', '--clock', '--quiet', '--rate', '1.0',
                 '--bags=' + str(bag), '--topics'] + list(PLAY_TOPICS),
        'wall_limit_sec': args.wall_limit_sec,
        'generated_utc': _now(),
    }
    if args.duration is not None:
        commands['play'].insert(4, '--duration=%.3f' % float(args.duration))
        commands['duration_sec'] = float(args.duration)
    _write(out / 'commands.json', commands)
    (out / 'commands.txt').write_text('\n'.join(
        '# %s\n%s' % (k, ' '.join(v)) for k, v in commands.items()
        if isinstance(v, list)) + '\n')

    logs = {name: open(out / (name + '.log'), 'w') for name in
            ('roscore', 'roslaunch', 'record', 'play')}
    started = time.time()
    meta = {'schema': args.schema_prefix + '-livo-replay-v1', 'bag': str(bag),
            'started_unix': started, 'started_utc': _now(),
            'master_uri': env['ROS_MASTER_URI'], 'status': 'starting'}
    _write(out / 'run_meta.json', meta)
    procs = {}
    try:
        procs['roscore'] = _run(commands['roscore'], env=env,
                                stdout=logs['roscore'], stderr=subprocess.STDOUT,
                                start_new_session=True)
        if not _wait_master(args.port):
            raise RuntimeError('roscore did not become reachable')
        procs['roslaunch'] = _run(commands['roslaunch'], env=env,
                                  stdout=logs['roslaunch'], stderr=subprocess.STDOUT,
                                  start_new_session=True)
        if not _wait_node('/laserMapping', args.port, timeout=90.0):
            raise RuntimeError('FAST-LIVO2 /laserMapping node did not start')
        if not _topic_publishers('/camera/color/image_raw', args.port, timeout=60.0):
            raise RuntimeError('republished raw camera topic has no publisher')
        time.sleep(1.0)
        procs['record'] = _run(commands['record'], env=env,
                               stdout=logs['record'], stderr=subprocess.STDOUT,
                               start_new_session=True)
        time.sleep(2.0)
        procs['play'] = _run(commands['play'], env=env,
                             stdout=logs['play'], stderr=subprocess.STDOUT,
                             start_new_session=True)
        meta['status'] = 'playing'
        _write(out / 'run_meta.json', meta)
        deadline = time.monotonic() + float(args.wall_limit_sec)
        while procs['play'].poll() is None:
            if time.monotonic() >= deadline:
                raise RuntimeError('play exceeded wall limit %.0fs' % args.wall_limit_sec)
            time.sleep(0.5)
        meta['play_rc'] = procs['play'].returncode
        time.sleep(3.0)
        meta['record_rc'] = _stop(procs.pop('record'), logs['record'], 'record')
        meta['roslaunch_rc'] = _stop(procs.pop('roslaunch'), logs['roslaunch'], 'roslaunch')
        meta['status'] = ('ok' if meta.get('play_rc') == 0
                          and meta.get('record_rc') == 0 else 'failed')
    except BaseException as exc:
        meta['status'] = 'failed'
        meta['error'] = '%s: %s' % (type(exc).__name__, exc)
        raise
    finally:
        for name in ('record', 'roslaunch'):
            if name in procs:
                try:
                    meta[name + '_rc'] = _stop(procs.pop(name), logs[name], name)
                except BaseException:
                    pass
        if 'roscore' in procs:
            meta['roscore_rc'] = _stop(procs.pop('roscore'), logs['roscore'], 'roscore')
        meta['wall_sec'] = time.time() - started
        meta['finished_utc'] = _now()
        meta['derived_bag'] = str(derived)
        meta['derived_size_bytes'] = derived.stat().st_size if derived.exists() else None
        _write(out / 'run_meta.json', meta)
        for handle in logs.values():
            handle.close()
    return 0 if meta.get('status') == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
