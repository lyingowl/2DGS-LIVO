#!/usr/bin/env python3
"""SVC-D6 single 30 s / 1x cleanup run.

One arm only.  Reuses the reviewed D4 short-window entry (no fixed-40 endpoint,
short handshake, run_end) and changes the budget to 30 s, adds the default-off
external cleanup flags, and starts the independent D5 detector on the same bag.
The detector subscribes only to cloud+odom; it never waits for a training lock.
A started marker is written before any ROS/GPU process.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import signal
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

PACKAGE = ROOT / 'output/s6/tmr_preflight/dynamic_cleanup_d6'
ORIG = ROOT / 'output/s6/tmr_preflight/service_runtime_r1'
D2 = ROOT / 'output/s6/tmr_preflight/dynamic_order_live/revision3/source_contract.json'
SPLIT = ROOT / 'output/s6/tmr_preflight/m2v/identity/identity_split.json'
REF40 = ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json'
ALT = ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_pose_alternatives.json'
BAG = ROOT / 'output/s6_iso/derived_w1.bag'
ROI_JSON = PACKAGE / 'rois_d6.json'
D5_CORE = ROOT / 'output/s6/tmr_preflight/dynamic_cloud_d5/bin/libdynamic_cloud_core.so'
D5_NODE = ROOT / 'scripts/tm_dynamic_cloud_d5/detector_node.py'
D5_PYTHON = '/usr/bin/python3'
CALIB = ROOT / 'config/pinhole_m3dgr.yaml'
D5_CALIB = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/m3dgr_mid360.yaml')
ORIG_ANCHOR = 'c2aa56ae0908e8e0af1e414783cff159617ed34b85d4b11470ed7b1ccf100080'
FRAME_ID = 'camera_init'
MARGIN = 0.5
WALL_SEC = 30.0
ARM = 'ctl_s0'
MAX_FRACTION = 0.01
SNAPSHOT_CONFIG = ''


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _target_progress(facts):
    return float(facts['first_remaining_progress_sec']) + WALL_SEC


def _read(path):
    return json.loads(Path(path).read_text())


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _source_changes():
    base_sha = PACKAGE / 'baseline' / 'source_sha256_before_run.txt'
    wanted = {}
    if base_sha.is_file():
        for line in base_sha.read_text().splitlines():
            parts = line.split()
            if len(parts) == 2:
                digest, path = parts
                wanted[path.strip()] = digest
    changed = []
    for path, digest in wanted.items():
        current = _sha(ROOT / path) if (ROOT / path).is_file() else None
        if current != digest:
            changed.append(dict(path=path, baseline_sha256=digest,
                                current_sha256=current))
    return changed


def _check():
    facts = base.load_bag_facts()
    split = _read(SPLIT)
    d2 = _read(D2)
    checks = {}
    checks['bag_sha'] = _sha(BAG) == facts['bag_sha256'] == 'e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1'
    checks['split_bag'] = split['bag_sha256'] == facts['bag_sha256']
    checks['ref40_sha'] = _sha(REF40) == 'eb9b196ae22de52e6925ad356bc70cb855612a0f5e25175d2c753c3725d8d6e1'
    checks['alt_sha'] = _sha(ALT) == 'c693143831d806e054ae14fec55749b03ce5eb01f4f7d71e75ec2642ff427010'
    checks['d2_contract_present'] = bool(d2.get('program_sha256')) and bool(d2.get('required_files'))
    checks['stream'] = _read(ROOT / 'output/s6/tmr_preflight/pf1_current_bag/manifest.json')['topics']['cloud']['ros_topic'] == '/cloud_registered'
    checks['anchor'] = _sha(ORIG / 'freeze_anchor.json') == ORIG_ANCHOR
    checks['reference_files'] = REF40.is_file() and ALT.is_file() and SPLIT.is_file()
    checks['bag'] = BAG.is_file()
    checks['cuda'] = bool(__import__('torch').cuda.is_available())
    checks['roscore'] = bool(__import__('shutil').which('roscore'))
    checks['d5_core'] = D5_CORE.is_file()
    checks['d5_node'] = D5_NODE.is_file()
    checks['roi'] = ROI_JSON.is_file()
    checks['calib'] = CALIB.is_file()
    if SNAPSHOT_CONFIG:
        checks['snapshot_config'] = Path(SNAPSHOT_CONFIG).is_file()
    checks['d5_calib'] = D5_CALIB.is_file()
    if checks['roi']:
        roi = _read(ROI_JSON)
        checks['roi_bag_sha'] = roi.get('bag_sha256') == facts['bag_sha256']
        checks['roi_moving'] = len(roi.get('moving_rois', [])) == 2
        checks['roi_window'] = abs(float(roi['replay_start_progress_sec'])
                                   - float(facts['first_remaining_progress_sec'])) < 1e-6
    else:
        checks['roi_bag_sha'] = checks['roi_moving'] = checks['roi_window'] = False
    checks['target_budget_exact_ready_plus_30'] = math.isclose(
        (_target_progress(facts) - facts['first_remaining_progress_sec']),
        WALL_SEC, rel_tol=0.0, abs_tol=1e-9)
    changed = _source_changes()
    checks['d6_source_changes_recorded'] = bool(changed) and all(
        row['current_sha256'] for row in changed)
    missing = [item['path'] for item in d2.get('required_files', [])
               if not (ROOT / item['path']).is_file()]
    checks['d2_required_files_present'] = not missing
    if not all(checks.values()):
        raise SystemExit('D6 self-check failed: %r (missing=%r)' % (checks, missing))
    payload = dict(schema='tmr-d6-cleanup-self-check-v1', task='D6_CLEANUP_20261025',
                   ok=True, checks=checks, wall_budget_sec=WALL_SEC,
                   target_progress_sec=_target_progress(facts),
                   deadline_offset_sec=WALL_SEC, stop_margin_sec=MARGIN,
                   max_dynamic_cleanup_fraction=MAX_FRACTION,
                   frame_id=FRAME_ID, bag_sha256=facts['bag_sha256'],
                   split_sha256=_sha(SPLIT), d2_contract_sha256=_sha(D2),
                   roi_json=str(ROI_JSON), roi_sha256=_sha(ROI_JSON),
                   source_changes=changed, cwd=str(ROOT))
    _write(PACKAGE / 'self_check.json', payload)
    _write(PACKAGE / 'run_anchor.json', dict(
        schema='tmr-d6-cleanup-run-anchor-v1', task='D6_CLEANUP_20261025',
        head=subprocess.check_output(['git', 'rev-parse', 'HEAD'],
                                     cwd=ROOT).decode().strip(),
        d2_contract_sha256=_sha(D2), roi_sha256=_sha(ROI_JSON),
        self_check=payload))
    (PACKAGE / 'run_anchor.sha256').write_text(
        '%s  run_anchor.json\n' % _sha(PACKAGE / 'run_anchor.json'))
    return payload


def _prepare(target):
    shared = dict(terminal_eval_manifest=str(REF40),
                  pose_alternatives=str(ALT),
                  run_dir=str(PACKAGE / 'attempts' / ARM))
    commands = dict(schema='tmr-d6-cleanup-runner-commands-v1',
                    dataset=str(ROOT), train={}, publisher={},
                    paths={'ctl_s0': dict(shared), ARM: dict(shared)})
    _write(PACKAGE / 'commands.json', commands)


@contextlib.contextmanager
def _patches(target):
    old_cfg, old_arm, old_train = n5.arm_configs, runner._arm_cfg, runner._train_command
    old_n5_targets, old_n5_offset = n5.TARGETS_SEC, n5.DEADLINE_OFFSET_SEC
    old_r_targets, old_r_offset = runner.TARGETS_SEC, runner.DEADLINE_OFFSET_SEC
    old_handshake, old_fixed40 = base.handshake_report_status, runner._fixed40_side

    def arm_configs():
        cfg = old_cfg()
        cfg.update(tmr_submit_ledger=True, tmr_stop_gate=True,
                   tmr_stop_margin_sec=MARGIN,
                   dynamic_cleanup_external=True,
                   dynamic_order_live=False,
                   publish_dynamic_voxels=False,
                   prune_dynamic_gaussians=False)
        return cfg

    def arm_cfg(paths, run_id, cfg, dataset):
        arm = old_arm(paths, run_id, cfg, dataset)
        arm.update(tmr_submit_ledger=True, tmr_stop_gate=True,
                   tmr_stop_margin_sec=MARGIN,
                   dynamic_cleanup_external=True,
                   dynamic_cleanup_topic='/slam_dyn_cloud/status',
                   dynamic_cleanup_roi_json=str(ROI_JSON),
                   dynamic_cleanup_log=str(Path(paths['model_dir'])
                                          / 'dynamic_cleanup_log.csv'),
                   dynamic_cleanup_snapshot_config=SNAPSHOT_CONFIG,
                   dynamic_cleanup_frame_id=FRAME_ID,
                   dynamic_cleanup_voxel_size=0.1,
                   dynamic_cleanup_max_age_sec=0.1,
                   max_dynamic_cleanup_fraction=MAX_FRACTION,
                   dynamic_order_live=False,
                   publish_dynamic_voxels=False,
                   prune_dynamic_gaussians=False,
                   service_runtime_probe_dir=str(Path(paths['run_dir'])
                                                 / 'service_runtime'))
        return arm

    def train_command(dataset, paths, cfg, run_id):
        cmd = old_train(dataset, paths, cfg, run_id)
        drop_with_value = {'--tmr_terminal_eval_manifest',
                           '--tmr_terminal_eval_alternatives',
                           '--tmr_terminal_eval_dir'}
        cleaned = []
        i = 0
        while i < len(cmd):
            if cmd[i] in drop_with_value:
                i += 2
                continue
            cleaned.append(cmd[i])
            i += 1
        cmd = cleaned
        cmd += ['--tmr_submit_ledger', '--tmr_stop_gate',
                '--tmr_stop_margin_sec', '%.9f' % MARGIN,
                '--service_runtime_probe_dir',
                str(Path(paths['run_dir']) / 'service_runtime'),
                '--dynamic_cleanup_external',
                '--dynamic_cleanup_topic', '/slam_dyn_cloud/status',
                '--dynamic_cleanup_roi_json', str(ROI_JSON),
                '--dynamic_cleanup_log',
                str(Path(paths['model_dir']) / 'dynamic_cleanup_log.csv'),
                '--dynamic_cleanup_frame_id', FRAME_ID,
                '--dynamic_cleanup_voxel_size', '0.1',
                '--dynamic_cleanup_max_age_sec', '0.1',
                '--max_dynamic_cleanup_fraction', '%.9f' % MAX_FRACTION]
        if SNAPSHOT_CONFIG:
            cmd += ['--dynamic_cleanup_snapshot_config', str(SNAPSHOT_CONFIG)]
        return cmd

    def short_handshake(paths, expected_published_total):
        report_path = Path(paths['out_dir']) / 'handshake_report.json'
        plan = _read(Path(paths['release_plan']))
        target_progress = float(plan['target_progress_sec'])
        origin = float(plan['publication_origin_sec'])
        stop = origin + target_progress
        if not report_path.is_file():
            return dict(ok=False, report_path=str(report_path),
                        reason='missing handshake_report.json', short_window=True)
        try:
            report = _read(report_path)
        except Exception as exc:
            return dict(ok=False, report_path=str(report_path),
                        reason='unreadable handshake_report.json: %s' % exc,
                        short_window=True)
        expected = report.get('window_expected_published_total')
        checks = dict(
            phase_complete=report.get('phase') == 'complete',
            failure_clear=report.get('failure') in (None, ''),
            released=report.get('released') is True,
            window_stopped=report.get('window_stopped') is True,
            stop_matches=abs(float(report.get('stop_bag_time_sec', -1)) - stop) < 1e-6,
            published_short=(expected is not None
                             and report.get('published_total') == expected
                             and 0 < int(expected) < int(expected_published_total)),
        )
        reason = None if all(checks.values()) else '; '.join(
            key for key, passed in checks.items() if not passed)
        return dict(ok=all(checks.values()), report_path=str(report_path),
                    checks=checks, phase=report.get('phase'),
                    failure=report.get('failure'), released=report.get('released'),
                    published_total=report.get('published_total'),
                    expected_published_total=expected,
                    full_bag_record_count=int(expected_published_total),
                    window_stopped=report.get('window_stopped'),
                    short_window=True, reason=reason)

    def fixed40_skipped(*args, **kwargs):
        return dict(ok=True, skipped=True,
                    reason='D6 short window: fixed-40 endpoint skipped',
                    checks={}, reasons=[])

    n5.arm_configs, runner._arm_cfg, runner._train_command = arm_configs, arm_cfg, train_command
    base.handshake_report_status = short_handshake
    runner._fixed40_side = fixed40_skipped
    n5.TARGETS_SEC, n5.DEADLINE_OFFSET_SEC = (float(target),), WALL_SEC
    runner.TARGETS_SEC, runner.DEADLINE_OFFSET_SEC = (float(target),), WALL_SEC
    try:
        yield
    finally:
        n5.arm_configs, runner._arm_cfg, runner._train_command = old_cfg, old_arm, old_train
        base.handshake_report_status = old_handshake
        runner._fixed40_side = old_fixed40
        n5.TARGETS_SEC, n5.DEADLINE_OFFSET_SEC = old_n5_targets, old_n5_offset
        runner.TARGETS_SEC, runner.DEADLINE_OFFSET_SEC = old_r_targets, old_r_offset


class ResourceMonitor(threading.Thread):
    """Sample real train/detector CPU and RSS; stop only after the run."""

    def __init__(self, interval=0.5):
        super().__init__(name='d6-resource', daemon=True)
        self.interval = float(interval)
        self.lock = threading.Lock()
        self.pids = {}
        self.samples = []
        self.stop_event = threading.Event()
        self.hz = float(os.sysconf('SC_CLK_TCK'))
        self.started = time.time()
        self._last = {}

    def add(self, name, process):
        with self.lock:
            self.pids[name] = int(process.pid)

    def _read_proc(self, pid):
        stat = Path('/proc/%d/stat' % pid).read_text()
        # comm may contain spaces/parentheses: split from the last ')'.
        tail = stat[stat.rfind(')') + 2:].split()
        utime, stime = int(tail[11]), int(tail[12])
        status = Path('/proc/%d/status' % pid).read_text()
        rss = hwm = None
        for line in status.splitlines():
            if line.startswith('VmRSS:'):
                rss = int(line.split()[1])
            elif line.startswith('VmHWM:'):
                hwm = int(line.split()[1])
        return utime + stime, rss, hwm

    def run(self):
        self.started = time.time()
        while not self.stop_event.wait(self.interval):
            now = time.time()
            with self.lock:
                pids = dict(self.pids)
            for name, pid in pids.items():
                try:
                    cpu, rss, hwm = self._read_proc(pid)
                except OSError:
                    continue
                self.samples.append(dict(name=name, pid=pid, t=now,
                                         cpu_jiffies=cpu, rss_kb=rss, hwm_kb=hwm))

    def summary(self):
        self.stop_event.set()
        if self.is_alive():
            self.join(timeout=5.0)
        out = dict(schema='tmr-d6-resource-v1', interval_sec=self.interval,
                   wall_sec=time.time() - self.started, samples=len(self.samples),
                   processes={})
        names = sorted({row['name'] for row in self.samples})
        for name in names:
            rows = [row for row in self.samples if row['name'] == name]
            if not rows:
                continue
            peak_pct = 0.0
            prev = None
            for row in rows:
                if prev is not None and row['t'] > prev['t']:
                    d_cpu = row['cpu_jiffies'] - prev['cpu_jiffies']
                    pct = d_cpu / self.hz / (row['t'] - prev['t']) * 100.0
                    peak_pct = max(peak_pct, pct)
                prev = row
            out['processes'][name] = dict(
                pid=rows[0]['pid'], samples=len(rows),
                cpu_peak_percent=round(peak_pct, 3),
                cpu_seconds_total=round(
                    (rows[-1]['cpu_jiffies'] - rows[0]['cpu_jiffies']) / self.hz, 3),
                rss_peak_kb=max(row['hwm_kb'] or 0 for row in rows),
                rss_sampled_peak_kb=max(row['rss_kb'] or 0 for row in rows),
            )
        return out


class Detector:
    def __init__(self):
        self.proc = None
        self.dir = None

    def start(self, publisher_command):
        cmd = [str(x) for x in publisher_command]
        def value(flag):
            return cmd[cmd.index(flag) + 1]
        out_dir = Path(value('--out-dir'))
        provenance = Path(value('--provenance-file'))
        self.dir = out_dir.parent / 'detector'
        self.dir.mkdir(parents=True, exist_ok=True)
        ready = self.dir / 'detector_ready.json'
        args = [D5_PYTHON, str(D5_NODE),
                '--run-id', ARM,
                '--core-lib', str(D5_CORE),
                '--calib-yaml', str(D5_CALIB),
                '--provenance', str(provenance),
                '--bag-sha256', 'e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1',
                '--output-jsonl', str(self.dir / 'node_frames.jsonl'),
                '--summary-file', str(self.dir / 'node_summary.json'),
                '--ready-file', str(ready),
                '--frame-id', FRAME_ID,
                '--status-topic', '/slam_dyn_cloud/status']
        log = open(self.dir / 'node.log', 'w')
        self.proc = subprocess.Popen(args, cwd=str(ROOT), env=os.environ.copy(),
                                     stdout=log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            if ready.is_file():
                return
            if self.proc.poll() is not None:
                raise RuntimeError('D5 detector exited before ready')
            time.sleep(0.1)
        raise RuntimeError('D5 detector ready timeout')

    def stop(self):
        if self.proc is None or self.proc.poll() is not None:
            return
        self.proc.send_signal(signal.SIGINT)
        try:
            self.proc.wait(timeout=15.0)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                self.proc.kill()


DETECTOR = Detector()
MONITOR = ResourceMonitor()


class MasterWrapper:
    def __init__(self, inner):
        self.inner = inner
        self.uri = inner.uri

    def stop(self):
        DETECTOR.stop()
        MONITOR.stop_event.set()
        self.inner.stop()


def _master_factory(attempt_root):
    return MasterWrapper(runner._start_task_master(attempt_root))


def _launch(command, cwd):
    text = ' '.join(str(x) for x in command)
    if 'pf1_handshake.py' in text:
        DETECTOR.start(command)
        MONITOR.add('detector', DETECTOR.proc)
        MONITOR.start()
        process = subprocess.Popen(command, cwd=cwd)
        MONITOR.add('publisher', process)
        return process
    process = subprocess.Popen(command, cwd=cwd)
    if 'train_slam.py' in text:
        MONITOR.add('train', process)
    return process


def run(package=PACKAGE):
    package = Path(package).resolve()
    if (package / 'started_marker.json').is_file():
        raise SystemExit('refusing a second D6 cleanup attempt: started marker exists')
    checks = _check()
    facts = base.load_bag_facts()
    target = _target_progress(facts)
    _prepare(target)
    started = dict(schema='tmr-d6-cleanup-started-v1', task='D6_CLEANUP_20261025',
                   arm=ARM, target_progress_sec=target,
                   deadline_offset_sec=WALL_SEC,
                   command='%s scripts/tm_dynamic_cleanup_d6_run.py run'
                           % sys.executable,
                   started_unix=time.time(), started_monotonic_ns=time.monotonic_ns())
    _write(package / 'started_marker.json', started)
    with (package / 'started.log').open('a') as stream:
        stream.write(json.dumps(started, sort_keys=True) + '\n')
    try:
        with _patches(target):
            result = runner.run(package=package, execute=True, arm=ARM,
                                _launch=_launch, _master_factory=_master_factory)
    finally:
        DETECTOR.stop()
        MONITOR.stop_event.set()
    _write(package / 'run_result.json', result)
    _write(package / 'resource.json', MONITOR.summary())
    detector_summary = package / 'attempts'
    if DETECTOR.dir is not None and (DETECTOR.dir / 'node_summary.json').is_file():
        detector_summary = DETECTOR.dir / 'node_summary.json'
    _write(package / 'run_manifest.json', dict(
        schema='tmr-d6-cleanup-run-manifest-v1',
        self_check_sha256=_sha(package / 'self_check.json'),
        roi_sha256=_sha(ROI_JSON),
        run_result_sha256=_sha(package / 'run_result.json'),
        resource_sha256=_sha(package / 'resource.json'),
        detector_summary_sha256=(_sha(detector_summary)
                                 if Path(detector_summary).is_file() else None),
        started_marker_sha256=_sha(package / 'started_marker.json')))
    print(json.dumps(result, indent=2, sort_keys=True))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('check', 'run'))
    parser.add_argument('--package', default=str(PACKAGE))
    args = parser.parse_args(argv)
    if args.mode == 'check':
        print(json.dumps(_check(), indent=2, sort_keys=True))
        return 0
    run(Path(args.package))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
