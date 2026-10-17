#!/usr/bin/env python3
"""SVC-B1 paired OFF/ON runner (prepared in B1-P; executed only in B1-R).

Each arm starts a fresh ROS master, a fresh FAST-LIVO2 session and an empty
map, runs the same first 30 s of the original Dynamic01 bag at 1x, and keeps
D5 plus status parsing in both arms.  OFF sets dyn_cleanup_apply:=false so the
only difference is whether the LIO/VIO maps are actually mutated.

`--dry-run` writes the exact commands and hashes without starting ROS, rosbag
or any replay.  It is the only mode used by B1-P.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FASTLIVO = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2')
BAG = FASTLIVO / 'datasets/Dynamic01.bag'
D5_NODE = ROOT / 'scripts/tm_dynamic_cloud_d5/detector_node.py'
D5_CORE = ROOT / 'output/s6/tmr_preflight/dynamic_cloud_d5/bin/libdynamic_cloud_core.so'
D5_CALIB = FASTLIVO / 'config/m3dgr_mid360.yaml'
ROI = ROOT / 'output/s6/tmr_preflight/fast_livo_cleanup_b1/prepare/rois.json'
OUT_ROOT = ROOT / 'output/s6/tmr_preflight/fast_livo_cleanup_b1'

CODE_FILES = [
    ROOT / 'scripts/tm_dynamic_cloud_d5/ingest.py',
    ROOT / 'scripts/tm_dynamic_cloud_d5/detector_node.py',
    ROOT / 'scripts/tm_fast_livo_cleanup_b1_run.py',
    ROOT / 'scripts/tm_fast_livo_cleanup_b1_analyze.py',
    ROOT / 'scripts/tm_fast_livo_cleanup_b1_roi.py',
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
    FASTLIVO / 'config/camera_pinhole_m3dgr.yaml',
]

ARM = {
    'off': {'apply': 'false', 'port': 11351, 'run_id': 'b1-fastlivo-off'},
    'on': {'apply': 'true', 'port': 11352, 'run_id': 'b1-fastlivo-on'},
}


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def build_commands(arm: str, duration: float) -> dict:
    cfg = ARM[arm]
    run_dir = OUT_ROOT / arm
    cleanup = run_dir / 'dyn_cleanup.jsonl'
    census = run_dir / 'census.json'
    runtime = run_dir / 'runtime.jsonl'
    d5_jsonl = run_dir / 'node_frames.jsonl'
    d5_summary = run_dir / 'node_summary.json'
    d5_ready = run_dir / 'node_ready.json'
    launch = (
        'roslaunch fast_livo mapping_m3dgr_mid360.launch '
        'rviz:=false play_bag:=false '
        'dyn_cleanup_enabled:=true '
        'dyn_cleanup_apply:=%s '
        'dyn_cleanup_log:=%s '
        'dyn_cleanup_census:=%s '
        'dyn_cleanup_census_rois:=%s '
        'dyn_cleanup_runtime_log:=%s'
        % (cfg['apply'], cleanup, census, ROI, runtime)
    )
    d5 = [
        '/usr/bin/python3', str(D5_NODE), '--run-id', cfg['run_id'],
        '--core-lib', str(D5_CORE), '--calib-yaml', str(D5_CALIB),
        '--source-mode', 'online', '--session-topic', '/slam_livo_map_session',
        '--session-max-silence', '5.0', '--output-jsonl', str(d5_jsonl),
        '--summary-file', str(d5_summary), '--ready-file', str(d5_ready),
        '--bag-sha256', sha(BAG),
    ]
    return {
        'schema': 'tmr-b1-run-commands-v1',
        'arm': arm,
        'run_id': cfg['run_id'],
        'apply': cfg['apply'] == 'true',
        'duration_sec': duration,
        'master': 'roscore -p %d' % cfg['port'],
        'master_uri': 'http://127.0.0.1:%d' % cfg['port'],
        'launch': launch,
        'd5': d5,
        'bag': ['rosbag', 'play', '--quiet', '--duration=%g' % duration, str(BAG)],
        'bag_sha256': sha(BAG),
        'd5_core_sha256': sha(D5_CORE),
        'd5_calib_sha256': sha(D5_CALIB),
        'roi_file': str(ROI),
        'roi_sha256': sha(ROI) if ROI.is_file() else None,
        'cleanup_log': str(cleanup),
        'census_file': str(census),
        'runtime_log': str(runtime),
        'd5_jsonl': str(d5_jsonl),
        'd5_summary': str(d5_summary),
        'd5_ready': str(d5_ready),
        'run_dir': str(run_dir),
        'exit_rule': ('bag 30 s; after bag end wait at most 30 s for normal '
                      'FAST-LIVO2/D5 exit; then SIGTERM 5 s, then SIGKILL; '
                      'no retry, no segment replacement'),
    }


def code_hashes() -> dict:
    return {str(p): sha(p) for p in CODE_FILES if p.is_file()}


def input_hashes() -> dict:
    return {
        'bag': {'path': str(BAG), 'sha256': sha(BAG)},
        'd5_core': {'path': str(D5_CORE), 'sha256': sha(D5_CORE)},
        'd5_calib': {'path': str(D5_CALIB), 'sha256': sha(D5_CALIB)},
        'roi': {'path': str(ROI), 'sha256': sha(ROI) if ROI.is_file() else None},
        'labelme_uid31': {'path': str(ROOT / 'docs/stage6/s6_r3q1_calibration_pack/labelme/kf000031.json'),
                          'sha256': sha(ROOT / 'docs/stage6/s6_r3q1_calibration_pack/labelme/kf000031.json')},
        'labelme_uid79': {'path': str(ROOT / 'docs/stage6/s6_r3q1_calibration_pack/labelme/kf000079.json'),
                          'sha256': sha(ROOT / 'docs/stage6/s6_r3q1_calibration_pack/labelme/kf000079.json')},
        'r3q0_keyframe_31': {
            'path': str(ROOT / 'output/s6/r3q0_ctl001/replay/keyframes/000031.npz'),
            'sha256': sha(ROOT / 'output/s6/r3q0_ctl001/replay/keyframes/000031.npz')},
        'r3q0_keyframe_79': {
            'path': str(ROOT / 'output/s6/r3q0_ctl001/replay/keyframes/000079.npz'),
            'sha256': sha(ROOT / 'output/s6/r3q0_ctl001/replay/keyframes/000079.npz')},
        'static_roi_source': {
            'path': str(ROOT / 'output/s6/tmr_preflight/dynamic_cloud_d5/eval_rois.json'),
            'sha256': sha(ROOT / 'output/s6/tmr_preflight/dynamic_cloud_d5/eval_rois.json')},
    }


def dry_run(duration: float) -> None:
    prepare = OUT_ROOT / 'prepare'
    prepare.mkdir(parents=True, exist_ok=True)
    for arm in ('off', 'on'):
        write_json(prepare / f'commands_{arm}.json', build_commands(arm, duration))
    write_json(prepare / 'code_hashes.json', {
        'schema': 'tmr-b1-code-hashes-v1',
        'two_dgs_head': subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=str(ROOT),
                                       stdout=subprocess.PIPE, text=True).stdout.strip(),
        'fastlivo_head': subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=str(FASTLIVO),
                                        stdout=subprocess.PIPE, text=True).stdout.strip(),
        'files': code_hashes(),
    })
    write_json(prepare / 'input_hashes.json', {
        'schema': 'tmr-b1-input-hashes-v1', 'inputs': input_hashes()})
    write_json(prepare / 'dry_run.json', {
        'schema': 'tmr-b1-dry-run-v1', 'ok': True,
        'note': 'commands and hashes only; no ROS/rosbag/replay started',
        'generated_unix': time.time(),
        'roi_sha256': sha(ROI) if ROI.is_file() else None,
    })
    print(json.dumps({'dry_run': True, 'prepare': str(prepare),
                      'commands': {a: str(prepare / f'commands_{a}.json')
                                   for a in ('off', 'on')}}, indent=2))


def start(cmd, env, log_path: Path, cwd=None):
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = open(log_path, 'w')
    proc = subprocess.Popen(cmd, env=env, cwd=cwd, stdout=log,
                            stderr=subprocess.STDOUT, start_new_session=True)
    proc._b1_log = log
    return proc


def stop(proc, sig=signal.SIGINT, timeout=5.0) -> int:
    if proc is None:
        return -1
    if proc.poll() is not None:
        return proc.returncode
    try:
        os.killpg(os.getpgid(proc.pid), sig)
    except ProcessLookupError:
        return proc.poll() if proc.poll() is not None else -1
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            return proc.wait(timeout=3.0)
        except subprocess.TimeoutExpired:
            return -1


def wait_cmd(cmd, env, timeout: float, interval=0.2):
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


def read_proc(pid: int):
    try:
        stat = Path(f'/proc/{pid}/stat').read_text().split()
        utime, stime = int(stat[13]), int(stat[14])
        status = Path(f'/proc/{pid}/status').read_text()
        rss = 0
        for line in status.splitlines():
            if line.startswith('VmRSS:'):
                rss = int(line.split()[1])
                break
        return utime + stime, rss
    except Exception:
        return None


def descendants(pid: int) -> set[int]:
    out = set()
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / 'stat').read_text().split()
            ppid = int(stat[3])
        except Exception:
            continue
        if ppid == pid:
            out.add(int(entry.name))
            out |= descendants(int(entry.name))
    return out


def find_named(pid: int, needle: str):
    for child in descendants(pid):
        try:
            cmd = Path(f'/proc/{child}/cmdline').read_bytes().replace(b'\x00', b' ').decode(errors='ignore')
        except Exception:
            continue
        if needle in cmd:
            return child
    return None


class Sampler(threading.Thread):
    def __init__(self, pid_provider, d5_pid, path: Path, interval=0.5):
        super().__init__(daemon=True)
        self.pid_provider = pid_provider
        self.d5_pid = d5_pid
        self.path = path
        self.interval = interval
        self.stop_event = threading.Event()
        self.samples = []
        self.last = {}

    def run(self):
        while not self.stop_event.is_set():
            now = time.time()
            fast_pid = self.pid_provider()
            row = {'t_unix': now, 'fastlivo_pid': fast_pid, 'd5_pid': self.d5_pid}
            for name, pid in (('fastlivo', fast_pid), ('d5', self.d5_pid)):
                if not pid:
                    continue
                cur = read_proc(pid)
                if cur is None:
                    continue
                ticks, rss = cur
                prev = self.last.get(name)
                cpu = None
                if prev is not None:
                    dt = now - prev[0]
                    hz = os.sysconf('SC_CLK_TCK')
                    if dt > 0:
                        cpu = (ticks - prev[1]) / hz / dt * 100.0
                self.last[name] = (now, ticks)
                row[f'{name}_rss_kb'] = rss
                row[f'{name}_cpu_pct'] = cpu
            self.samples.append(row)
            self.stop_event.wait(self.interval)

    def finish(self):
        self.stop_event.set()
        self.join(timeout=2.0)
        with open(self.path, 'w') as f:
            for row in self.samples:
                f.write(json.dumps(row, sort_keys=True) + '\n')
        return self.samples


def archive_old_products(run_dir: Path):
    """Move any previous arm products aside so a stale census cannot pass."""
    prefixes = ('census.json', 'dyn_cleanup.jsonl', 'node_frames.jsonl',
                'node_summary.json', 'node_ready.json', 'runtime.jsonl',
                'resource_samples.jsonl', 'commands.json', 'code_hashes.json',
                'input_hashes.json', 'exit.json', 'run_window.json',
                'fastlivo_mat_out.txt', 'fastlivo_mat_pre.txt', 'fastlivo_imu.txt',
                'fastlivo.log', 'd5.log', 'bag.log', 'roscore.log',
                'roscore_ready.json', 'ros_home', 'ros_logs')
    existing = [p for p in run_dir.iterdir() if p.name in prefixes]
    if not existing:
        return None
    dest = run_dir / 'attempts' / ('previous_%d' % int(time.time()))
    dest.mkdir(parents=True, exist_ok=True)
    for path in existing:
        shutil.move(str(path), str(dest / path.name))
    return str(dest)


def execute(arm: str, duration: float, exit_timeout: float) -> dict:
    commands = build_commands(arm, duration)
    run_dir = Path(commands['run_dir'])
    run_dir.mkdir(parents=True, exist_ok=True)
    archived = archive_old_products(run_dir)
    write_json(run_dir / 'commands.json', commands)
    write_json(run_dir / 'code_hashes.json', {
        'schema': 'tmr-b1-code-hashes-v1', 'files': code_hashes(),
        'two_dgs_head': subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=str(ROOT),
                                       stdout=subprocess.PIPE, text=True).stdout.strip(),
        'fastlivo_head': subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=str(FASTLIVO),
                                        stdout=subprocess.PIPE, text=True).stdout.strip(),
    })
    write_json(run_dir / 'input_hashes.json', {'schema': 'tmr-b1-input-hashes-v1',
                                               'inputs': input_hashes()})
    env = dict(os.environ)
    env.update({
        'ROS_MASTER_URI': commands['master_uri'],
        'ROS_HOME': str(run_dir / 'ros_home'),
        'ROS_LOG_DIR': str(run_dir / 'ros_logs'),
        'PYTHONUNBUFFERED': '1',
    })
    (run_dir / 'ros_home').mkdir(exist_ok=True)
    (run_dir / 'ros_logs').mkdir(exist_ok=True)

    procs = {}
    started = time.time()
    result = {'schema': 'tmr-b1-run-result-v1', 'arm': arm, 'ok': False,
              'reason': None, 'commands': str(run_dir / 'commands.json'),
              'started_unix': started, 'archived_previous': archived}
    sampler = None
    try:
        procs['roscore'] = start(['roscore', '-p', str(ARM[arm]['port'])], env,
                                 run_dir / 'roscore.log')
        ok, detail = wait_cmd(['rosnode', 'list'], env, 25.0)
        if not ok:
            raise RuntimeError('roscore did not start: %r' % (detail,))
        write_json(run_dir / 'roscore_ready.json', {'ok': True, 'at_unix': time.time()})

        launch_cmd = ['bash', '-lc',
                      'source /opt/ros/noetic/setup.bash && source %s && exec %s'
                      % (Path('/home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash'),
                         commands['launch'])]
        procs['fastlivo'] = start(launch_cmd, env, run_dir / 'fastlivo.log')
        ok, detail = wait_cmd(
            ['bash', '-lc', 'source /opt/ros/noetic/setup.bash && '
                            'rostopic list | grep -qx /slam_livo_map_session && '
                            'rostopic list | grep -qx /cloud_registered'],
            env, 30.0)
        if not ok:
            raise RuntimeError('FAST-LIVO2 topics not ready: %r' % (detail,))

        d5_cmd = ['bash', '-lc', 'source /opt/ros/noetic/setup.bash && exec '
                  + ' '.join(shlex.quote(x) for x in commands['d5'])]
        procs['d5'] = start(d5_cmd, env, run_dir / 'd5.log', cwd=str(ROOT))
        deadline = time.time() + 25.0
        while time.time() < deadline and not Path(commands['d5_ready']).is_file():
            time.sleep(0.1)
        if not Path(commands['d5_ready']).is_file():
            raise RuntimeError('D5 did not write ready file')

        time.sleep(1.0)
        fast_pid = {'pid': None}
        sampler = Sampler(lambda: fast_pid['pid'], procs['d5'].pid,
                          run_dir / 'resource_samples.jsonl')
        sampler.start()

        def refresh_pid():
            fast_pid['pid'] = find_named(procs['fastlivo'].pid, 'fastlivo_mapping')
        refresh_pid()
        procs['bag'] = start(commands['bag'], env, run_dir / 'bag.log')
        write_json(run_dir / 'run_window.json', {
            'schema': 'tmr-b1-run-window-v1', 'bag_start_unix': time.time(),
            'duration_sec': duration, 'bag': str(BAG)})
        bag_deadline = time.time() + duration + 30.0
        while procs['bag'].poll() is None and time.time() < bag_deadline:
            if fast_pid['pid'] is None:
                refresh_pid()
            time.sleep(0.5)
        bag_timeout = procs['bag'].poll() is None
        bag_rc = stop(procs.get('bag'), signal.SIGINT, 5.0) if bag_timeout else procs['bag'].returncode
        # Drain the tail, then stop in the frozen order.
        time.sleep(1.0)
        d5_rc = stop(procs.get('d5'), signal.SIGINT, exit_timeout)
        fast_rc = stop(procs.get('fastlivo'), signal.SIGINT, exit_timeout)
        if bag_timeout:
            result['reason'] = 'bag did not exit normally within duration+30 s'
        if d5_rc == -9 and result.get('reason') is None:
            result['reason'] = 'D5 did not exit within timeout (SIGKILL)'
        elif d5_rc not in (0, -2, 130, None) and result.get('reason') is None:
            result['reason'] = 'D5 exit code %r' % d5_rc
        if fast_rc == -9 and result.get('reason') is None:
            result['reason'] = 'fastlivo did not exit within timeout (SIGKILL)'
        elif fast_rc not in (0, -2, 130, None) and result.get('reason') is None:
            result['reason'] = 'fastlivo exit code %r' % fast_rc
        # Preserve FAST-LIVO2's global logs for this arm before any next arm.
        for name, dst in (('mat_out.txt', 'fastlivo_mat_out.txt'),
                          ('mat_pre.txt', 'fastlivo_mat_pre.txt'),
                          ('imu.txt', 'fastlivo_imu.txt')):
            src = FASTLIVO / 'Log' / name
            if src.is_file():
                (run_dir / dst).write_bytes(src.read_bytes())
        # Flush the sampler before the success gate reads resource samples.  The
        # file used to be written only in finally(), after the gate had run.
        resource_samples = []
        if sampler is not None:
            resource_samples = sampler.finish() or []
            sampler = None
        result.update({'ok': Path(commands['census_file']).is_file() and result.get('reason') is None,
                       'fastlivo_exit_code': fast_rc,
                       'd5_exit_code': d5_rc,
                       'bag_exit_code': bag_rc,
                       'bag_timeout': bag_timeout,
                       'census_exists': Path(commands['census_file']).is_file(),
                       'ended_unix': time.time(),
                       'wall_sec': time.time() - started})
        if result['ok'] and bag_rc != 0:
            result.update({'ok': False, 'reason': 'bag exit code %r (expected 0)' % bag_rc})

        census = None
        d5_summary = None
        if result['ok']:
            try:
                census = json.loads(Path(commands['census_file']).read_text())
            except Exception as exc:
                result.update({'ok': False, 'reason': 'census parse failed: %s' % exc})
        if result['ok']:
            if float(census.get('census_unix', 0.0)) < started:
                result.update({'ok': False, 'reason': 'census is stale (older than this attempt)'})
            elif str(census.get('census_rois_ok')).lower() != 'true':
                result.update({'ok': False, 'reason': 'census ROI contract not loaded'})
            elif str(census.get('apply')).lower() != str(commands['apply']).lower():
                result.update({'ok': False, 'reason': 'census apply flag mismatch'})
            else:
                names = {r.get('name') for r in census.get('regions', [])}
                expected = {'person_uid31', 'person_uid79', 'static_sentinel'}
                if names != expected:
                    result.update({'ok': False,
                                   'reason': 'census regions %r != %r' % (sorted(names), sorted(expected))})
        if result['ok']:
            try:
                for key, minimum in (('cloud_publish_count', 1), ('map_processing_count', 1)):
                    if int(census.get(key, 0)) < minimum:
                        result.update({'ok': False, 'reason': 'census %s is zero' % key})
                        break
                for key in ('started_lidar_stamp', 'last_source_stamp'):
                    if float(census.get(key, 0.0)) <= 0.0 and result['ok']:
                        result.update({'ok': False, 'reason': 'census %s is missing' % key})
                if result['ok'] and int((census.get('totals') or {}).get('nodes', 0)) <= 0:
                    result.update({'ok': False, 'reason': 'endpoint map census is empty'})
                if result['ok'] and census.get('census_total_ms') is None:
                    result.update({'ok': False, 'reason': 'census_total_ms missing'})
            except Exception as exc:
                result.update({'ok': False, 'reason': 'census fields unreadable: %s' % exc})
        if result['ok']:
            try:
                d5_summary = json.loads(Path(commands['d5_summary']).read_text())
                counters = d5_summary.get('counters', {})
                if int(counters.get('cloud_messages', 0)) <= 0:
                    result.update({'ok': False, 'reason': 'no cloud input reached D5'})
                elif int(counters.get('processed', 0)) <= 0:
                    result.update({'ok': False, 'reason': 'D5 processed no frames'})
                elif int(counters.get('core_errors', 0)) != 0:
                    result.update({'ok': False, 'reason': 'D5 core_errors is nonzero'})
                elif int(counters.get('publish_errors', 0)) != 0:
                    result.update({'ok': False, 'reason': 'D5 publish_errors is nonzero'})
                else:
                    active = (d5_summary.get('session') or {}).get('active') or {}
                    d5_session = active.get('session_id')
                    if d5_session and census.get('run_id_session') != d5_session:
                        result.update({'ok': False,
                                       'reason': 'census session does not match D5 active session'})
            except Exception as exc:
                result.update({'ok': False, 'reason': 'D5 summary unreadable: %s' % exc})
        if result['ok']:
            runtime_lines = 0
            try:
                runtime_lines = sum(1 for line in
                                    (run_dir / 'runtime.jsonl').read_text().splitlines() if line.strip())
            except Exception:
                runtime_lines = 0
            if runtime_lines <= 0:
                result.update({'ok': False, 'reason': 'runtime.jsonl is missing or empty'})
        if result['ok']:
            samples = resource_samples if resource_samples is not None else []
            have_fast = any(s.get('fastlivo_pid') and s.get('fastlivo_rss_kb') is not None
                            for s in samples)
            have_d5 = any(s.get('d5_pid') and s.get('d5_rss_kb') is not None
                          for s in samples)
            if not have_fast:
                result.update({'ok': False, 'reason': 'FAST-LIVO2 resource samples missing'})
            elif not have_d5:
                result.update({'ok': False, 'reason': 'D5 resource samples missing'})
        if not result['ok'] and result['reason'] is None:
            result['reason'] = 'census file missing after normal exit'
    except Exception as exc:
        result.update({'ok': False, 'reason': str(exc), 'ended_unix': time.time(),
                       'wall_sec': time.time() - started})
    finally:
        if sampler is not None:
            sampler.finish()
        stop(procs.get('bag'), signal.SIGINT, 2.0)
        stop(procs.get('d5'), signal.SIGINT, 2.0)
        stop(procs.get('fastlivo'), signal.SIGINT, 5.0)
        stop(procs.get('roscore'), signal.SIGINT, 5.0)
        write_json(run_dir / 'exit.json', result)
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--arm', choices=('off', 'on', 'both'), default='both')
    ap.add_argument('--duration', type=float, default=30.0)
    ap.add_argument('--exit-timeout', type=float, default=30.0)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    if args.dry_run:
        dry_run(args.duration)
        return
    if args.arm == 'both':
        off = execute('off', args.duration, args.exit_timeout)
        results = [off]
        if not off.get('ok'):
            write_json(OUT_ROOT / 'pair_stopped.json', {
                'schema': 'tmr-b1-pair-stopped-v1',
                'ok': False,
                'reason': 'OFF failed; ON was not started',
                'off_exit': off.get('reason'),
                'stopped_unix': time.time(),
            })
            print(json.dumps(results, indent=2))
            sys.exit(1)
        results.append(execute('on', args.duration, args.exit_timeout))
    else:
        results = [execute(args.arm, args.duration, args.exit_timeout)]
    print(json.dumps(results, indent=2))
    sys.exit(0 if all(r.get('ok') for r in results) else 1)


if __name__ == '__main__':
    main()
