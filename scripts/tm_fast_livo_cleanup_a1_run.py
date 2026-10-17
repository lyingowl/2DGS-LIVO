#!/usr/bin/env python3
"""One-shot SVC-A1 30 s real FAST-LIVO2 + D5 run (no RViz, no GS training).

The script starts its own ROS master on an isolated port, starts the existing
FAST-LIVO2 launch with dynamic cleanup enabled, starts the existing D5 detector
in online-session mode, plays the first 30 s of the original Dynamic01 bag, and
stops only the processes it started.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FASTLIVO_WS = Path('/home/zcyf/Project/FAST_LIVO2_ws')
FASTLIVO = FASTLIVO_WS / 'src/FAST-LIVO2'
BAG = FASTLIVO / 'datasets/Dynamic01.bag'
D5_NODE = ROOT / 'scripts/tm_dynamic_cloud_d5/detector_node.py'
D5_CORE = ROOT / 'output/s6/tmr_preflight/dynamic_cloud_d5/bin/libdynamic_cloud_core.so'
D5_CALIB = FASTLIVO / 'config/m3dgr_mid360.yaml'
CODE_FILES = [
    ROOT / 'scripts/tm_dynamic_cloud_d5/ingest.py',
    ROOT / 'scripts/tm_dynamic_cloud_d5/detector_node.py',
    ROOT / 'scripts/tm_fast_livo_cleanup_a1_run.py',
    FASTLIVO / 'CMakeLists.txt',
    FASTLIVO / 'include/LIVMapper.h',
    FASTLIVO / 'include/voxel_map.h',
    FASTLIVO / 'include/dyn_cleanup.h',
    FASTLIVO / 'include/dyn_cleanup_core.h',
    FASTLIVO / 'src/LIVMapper.cpp',
    FASTLIVO / 'src/voxel_map.cpp',
    FASTLIVO / 'src/dyn_cleanup.cpp',
    FASTLIVO / 'src/dyn_cleanup_core.cpp',
    FASTLIVO / 'launch/mapping_m3dgr_mid360.launch',
    FASTLIVO / 'config/m3dgr_mid360.yaml',
]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def wait_cmd(cmd, env, timeout, interval=0.2):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        proc = subprocess.run(cmd, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True)
        last = (proc.returncode, proc.stdout, proc.stderr)
        if proc.returncode == 0:
            return True, last
        time.sleep(interval)
    return False, last


def start(cmd, env, log_path, cwd=None):
    log = open(log_path, 'w')
    proc = subprocess.Popen(cmd, env=env, cwd=cwd, stdout=log,
                            stderr=subprocess.STDOUT, start_new_session=True)
    proc._a1_log = log
    return proc


def stop(proc, sig=signal.SIGINT, timeout=8.0):
    if proc is None or proc.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), sig)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=3.0)
        except subprocess.TimeoutExpired:
            pass
    try:
        proc._a1_log.close()
    except Exception:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--duration', type=float, default=30.0)
    ap.add_argument('--port', type=int, default=11347)
    ap.add_argument('--run-id', default='a1-fastlivo-30s')
    ap.add_argument('--run-dir-name', default='run')
    args = ap.parse_args()

    out = Path(args.out).resolve()
    run_dir = out / args.run_dir_name
    run_dir.mkdir(parents=True, exist_ok=True)
    if not BAG.is_file() or not D5_NODE.is_file() or not D5_CORE.is_file():
        raise SystemExit('missing input: bag/d5 node/core')
    if not (FASTLIVO_WS / 'devel/setup.bash').is_file():
        raise SystemExit('missing FAST-LIVO2 devel setup')

    master_uri = 'http://127.0.0.1:%d' % args.port
    ros_home = run_dir / 'ros_home'
    ros_home.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update({
        'ROS_MASTER_URI': master_uri,
        'ROS_HOME': str(ros_home),
        'ROS_LOG_DIR': str(run_dir / 'ros_logs'),
        'PYTHONUNBUFFERED': '1',
    })
    (run_dir / 'ros_logs').mkdir(parents=True, exist_ok=True)

    d5_jsonl = run_dir / 'node_frames.jsonl'
    d5_summary = run_dir / 'node_summary.json'
    d5_ready = run_dir / 'node_ready.json'
    cleanup_log = run_dir / 'dyn_cleanup.jsonl'
    commands = {
        'schema': 'tmr-a1-run-commands-v1',
        'run_id': args.run_id,
        'duration_sec': args.duration,
        'master': 'roscore -p %d' % args.port,
        'launch': ('roslaunch fast_livo mapping_m3dgr_mid360.launch rviz:=false '
                   'play_bag:=false dyn_cleanup_enabled:=true '
                   'dyn_cleanup_log:=%s' % cleanup_log),
        'd5': ['/usr/bin/python3', str(D5_NODE),
               '--run-id', args.run_id, '--core-lib', str(D5_CORE),
               '--calib-yaml', str(D5_CALIB), '--source-mode', 'online',
               '--session-topic', '/slam_livo_map_session',
               '--session-max-silence', '5.0',
               '--output-jsonl', str(d5_jsonl),
               '--summary-file', str(d5_summary),
               '--ready-file', str(d5_ready),
               '--bag-sha256', sha(BAG)],
        'bag': ['rosbag', 'play', '--duration', str(args.duration), str(BAG)],
        'bag_sha256': sha(BAG),
        'd5_core_sha256': sha(D5_CORE),
        'd5_calib_sha256': sha(D5_CALIB),
        'run_dir_name': args.run_dir_name,
    }
    code_hashes = {str(path): sha(path) for path in CODE_FILES if path.is_file()}
    write(run_dir / 'code_hashes.json', dict(
        schema='tmr-a1-run-code-hashes-v1', run_id=args.run_id,
        files=code_hashes, run_dir_name=args.run_dir_name,
        two_dgs_head=subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=str(ROOT),
                                    stdout=subprocess.PIPE, text=True).stdout.strip(),
        fastlivo_head=subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=str(FASTLIVO),
                                     stdout=subprocess.PIPE, text=True).stdout.strip()))
    write(run_dir / 'commands.json', commands)
    write(run_dir / 'started_marker.json', dict(
        schema='tmr-a1-started-v1', run_id=args.run_id,
        started_unix=time.time(), master_uri=master_uri, out=str(out)))

    procs = {}
    started_at = time.time()
    try:
        procs['roscore'] = start(['roscore', '-p', str(args.port)], env,
                                 run_dir / 'roscore.log')
        ok, detail = wait_cmd(['rosnode', 'list'], env, 25.0)
        if not ok:
            raise RuntimeError('roscore did not start: %r' % (detail,))
        write(run_dir / 'roscore_ready.json', dict(ok=True, at_unix=time.time()))

        launch_cmd = ['bash', '-lc',
                      'source /opt/ros/noetic/setup.bash && '
                      'source %s && exec roslaunch fast_livo '
                      'mapping_m3dgr_mid360.launch rviz:=false play_bag:=false '
                      'dyn_cleanup_enabled:=true dyn_cleanup_log:=%s'
                      % (FASTLIVO_WS / 'devel/setup.bash', cleanup_log)]
        procs['fastlivo'] = start(launch_cmd, env, run_dir / 'fastlivo.log')

        # These topics exist as soon as the mapper initializes.
        ok, detail = wait_cmd(
            ['bash', '-lc', 'source /opt/ros/noetic/setup.bash && '
                            'rostopic list | grep -qx /slam_livo_map_session && '
                            'rostopic list | grep -qx /cloud_registered'],
            env, 30.0)
        if not ok:
            raise RuntimeError('FAST-LIVO2 topics not ready: %r' % (detail,))

        d5_cmd = ['bash', '-lc',
                  'source /opt/ros/noetic/setup.bash && exec '
                  + ' '.join(shlex.quote(x) for x in commands['d5'])]
        procs['d5'] = start(d5_cmd, env, run_dir / 'd5.log', cwd=str(ROOT))
        deadline = time.time() + 25.0
        while time.time() < deadline and not d5_ready.is_file():
            time.sleep(0.1)
        if not d5_ready.is_file():
            raise RuntimeError('D5 did not write ready file')

        # Let the latched session heartbeat reach D5 before the bag starts.
        time.sleep(1.0)
        procs['bag'] = start(['rosbag', 'play', '--quiet',
                              '--duration=%g' % args.duration, str(BAG)],
                             env, run_dir / 'bag.log')
        run_start = time.time()
        write(run_dir / 'run_window.json', dict(
            schema='tmr-a1-run-window-v1', bag_start_unix=run_start,
            duration_sec=args.duration, bag=str(BAG)))
        time.sleep(args.duration + 1.0)
    except Exception as exc:
        write(run_dir / 'run_error.json', dict(ok=False, error=str(exc),
                                               at_unix=time.time()))
        raise
    finally:
        # Stop the bag first; then drain/stop D5, the frontend and the master.
        stop(procs.get('bag'))
        time.sleep(1.0)
        stop(procs.get('d5'))
        stop(procs.get('fastlivo'))
        stop(procs.get('roscore'))
        write(run_dir / 'stopped_marker.json', dict(
            schema='tmr-a1-stopped-v1', stopped_unix=time.time(),
            wall_sec=time.time() - started_at,
            pids={k: v.pid for k, v in procs.items() if v is not None}))

    write(run_dir / 'run_result.json', dict(
        schema='tmr-a1-run-result-v1', ok=True, out=str(out),
        bag_sha256=commands['bag_sha256'],
        run_start_unix=run_start, ended_unix=time.time(),
        duration_sec=args.duration, cleanup_log=str(cleanup_log),
        d5_jsonl=str(d5_jsonl), d5_summary=str(d5_summary)))


if __name__ == '__main__':
    main()
