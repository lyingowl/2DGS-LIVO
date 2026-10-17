#!/usr/bin/env python3
"""SVC-D5 single-attempt 60 s / 1x real replay runner.

Writes the started marker before the first ROS process, refuses a second
attempt, starts a task-local master, the standalone CPU detector and the
cloud+odom-only publisher, then stops.  It never trains, never publishes RGB,
never reruns the same configuration and never edits plan.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.tm_dynamic_cloud_d5.ros_env import (  # noqa: E402
    ros_env, start_roscore, stop_process,
)

PACKAGE = ROOT / 'output/s6/tmr_preflight/dynamic_cloud_d5'
BAG = ROOT / 'output/s6_iso/derived_w1.bag'
BAG_SHA_EXPECTED = 'e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1'
FASTLIVO = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/m3dgr_mid360.yaml')
CALIB_COMPAT = ROOT / 'config/pinhole_m3dgr_v2_imu.yaml'
CORE_SRC = ROOT / 'scripts/tm_dynamic_cloud_d5/dynamic_cloud_core.cpp'
CORE_LIB = PACKAGE / 'bin/libdynamic_cloud_core.so'
ROIS = PACKAGE / 'eval_rois.json'
TESTS = PACKAGE / 'tests'
RUN_ID = 'd5-20261025-single'
RUN_DIR = PACKAGE / 'run'
PORT = 11341
START_PROGRESS = 70.0
DURATION = 60.0


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    tmp.replace(path)


def read_json(path):
    return json.loads(Path(path).read_text())


def training_processes():
    out = []
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cmd = (entry / 'cmdline').read_bytes().replace(b'\x00', b' ').decode('utf-8', 'replace')
        except OSError:
            continue
        if ('train_slam.py' in cmd or 'train.py' in cmd) and 'dynamic_cloud_d5' not in cmd:
            out.append(dict(pid=int(entry.name), cmd=cmd.strip()))
    return out


def source_hashes():
    files = {
        'core_cpp': CORE_SRC,
        'core_header': ROOT / 'scripts/tm_dynamic_cloud_d5/dynamic_cloud_core.h',
        'core_binding': ROOT / 'scripts/tm_dynamic_cloud_d5/core_binding.py',
        'cloud_schema': ROOT / 'scripts/tm_dynamic_cloud_d5/cloud_schema.py',
        'ingest': ROOT / 'scripts/tm_dynamic_cloud_d5/ingest.py',
        'detector_node': ROOT / 'scripts/tm_dynamic_cloud_d5/detector_node.py',
        'replay_publish': ROOT / 'scripts/tm_dynamic_cloud_d5/replay_publish.py',
        'messages': ROOT / 'scripts/tm_dynamic_cloud_d5/messages.py',
        'ros_env': ROOT / 'scripts/tm_dynamic_cloud_d5/ros_env.py',
        'prepare_eval': ROOT / 'scripts/tm_dynamic_cloud_d5/prepare_eval.py',
        'test_core': ROOT / 'scripts/tm_dynamic_cloud_d5/test_core.py',
        'test_schema': ROOT / 'scripts/tm_dynamic_cloud_d5/test_schema.py',
        'smoke_ros': ROOT / 'scripts/tm_dynamic_cloud_d5/smoke_ros.py',
        'run_once': ROOT / 'scripts/tm_dynamic_cloud_d5/run_once.py',
    }
    return {name: dict(path=str(path.relative_to(ROOT)), sha256=sha(path))
            for name, path in files.items()}


def self_check():
    checks = {}
    checks['bag_exists'] = BAG.is_file()
    checks['bag_size'] = BAG.stat().st_size == 1501674370
    bag_hash = sha(BAG)
    checks['bag_sha'] = bag_hash == BAG_SHA_EXPECTED
    checks['core_lib'] = CORE_LIB.is_file()
    checks['core_source'] = CORE_SRC.is_file()
    checks['rois'] = ROIS.is_file()
    checks['tests'] = (TESTS / 'core_synthetic.json').is_file() and (TESTS / 'schema.json').is_file()
    checks['core_test_ok'] = read_json(TESTS / 'core_synthetic.json').get('ok') is True
    checks['schema_test_ok'] = read_json(TESTS / 'schema.json').get('ok') is True
    rois = read_json(ROIS)
    checks['roi_bag_sha'] = rois.get('bag_sha256') == bag_hash
    checks['roi_window'] = (abs(float(rois.get('replay_start_progress_sec', -1)) - START_PROGRESS) < 1e-9
                            and abs(float(rois.get('replay_duration_sec', -1)) - DURATION) < 1e-9)
    checks['roi_moving'] = len(rois.get('moving_rois', [])) >= 3
    checks['calib'] = FASTLIVO.is_file() and CALIB_COMPAT.is_file()
    # The FAST-LIVO2 config that produced the odometry and the repo compatibility
    # yaml must carry the same IMU->LiDAR translation.
    import yaml
    ext = yaml.safe_load(open(FASTLIVO))['extrin_calib']
    compat = yaml.safe_load(open(CALIB_COMPAT))
    t_a = [float(v) for v in ext['extrinsic_T']]
    t_b = [float(compat['T_imu_lidar'][i][3]) for i in range(3)]
    checks['calib_equal'] = max(abs(a - b) for a, b in zip(t_a, t_b)) < 1e-12
    checks['no_training'] = not training_processes()
    checks['no_previous_started_marker'] = not (RUN_DIR / 'started_marker.json').is_file()
    checks['no_previous_run_dir'] = not RUN_DIR.exists()
    return checks, bag_hash


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--execute', action='store_true')
    args = ap.parse_args()
    PACKAGE.mkdir(parents=True, exist_ok=True)
    if RUN_DIR.exists():
        raise SystemExit('run directory already exists; refusing a second attempt: %s' % RUN_DIR)
    checks, bag_hash = self_check()
    write_json(PACKAGE / 'self_check.json', dict(
        schema='tmr-d5-self-check-v1', task='D5_CLOUD_20261025',
        ok=all(checks.values()), checks=checks, bag_sha256=bag_hash,
        cwd=str(ROOT), python=sys.executable, checked_unix=time.time()))
    if not all(checks.values()):
        raise SystemExit('self-check failed: %r' % checks)
    if not args.execute:
        write_json(PACKAGE / 'prepared_only.json', dict(
            ok=True, executed=False, checks=checks, bag_sha256=bag_hash,
            note='prepare mode does not create run/ and does not start ROS'))
        print('prepared only; pass --execute for the single replay')
        return 0
    RUN_DIR.mkdir(parents=True, exist_ok=False)
    started = dict(
        schema='tmr-d5-started-marker-v1', task='D5_CLOUD_20261025',
        run_id=RUN_ID, attempt=1, previous_attempts=0,
        command='%s scripts/tm_dynamic_cloud_d5/run_once.py --execute' % sys.executable,
        started_unix=time.time(), started_monotonic_ns=time.monotonic_ns(),
        start_progress_sec=START_PROGRESS, duration_sec=DURATION, rate=1.0,
        bag=str(BAG), bag_sha256=bag_hash,
        started_marker_written_before_ros=True,
    )
    write_json(RUN_DIR / 'started_marker.json', started)
    with (RUN_DIR / 'started.log').open('a') as stream:
        stream.write(json.dumps(started, sort_keys=True) + '\n')
    commands = dict(
        schema='tmr-d5-commands-v1', run_id=RUN_ID,
        detector=[sys.executable, str(ROOT / 'scripts/tm_dynamic_cloud_d5/detector_node.py')],
        replay=[sys.executable, str(ROOT / 'scripts/tm_dynamic_cloud_d5/replay_publish.py')],
        master='roscore -p %d' % PORT,
        note='only /cloud_registered and /aft_mapped_to_init are published; rgb skipped',
    )
    write_json(RUN_DIR / 'commands.json', commands)
    write_json(RUN_DIR / 'source_hashes.json', dict(
        schema='tmr-d5-source-hashes-v1', git_head=subprocess.check_output(
            ['git', 'rev-parse', 'HEAD'], cwd=ROOT).decode().strip(),
        branch=subprocess.check_output(['git', 'branch', '--show-current'], cwd=ROOT).decode().strip(),
        plan_sha256=sha(ROOT / 'plan.md'),
        core_lib_sha256=sha(CORE_LIB), files=source_hashes(),
        bag_sha256=bag_hash, calib_fastlivo=dict(path=str(FASTLIVO), sha256=sha(FASTLIVO)),
        calib_compat=dict(path=str(CALIB_COMPAT), sha256=sha(CALIB_COMPAT)),
        rois_sha256=sha(ROIS),
        baseline=dict(
            git_status=sha(PACKAGE / 'baseline/git_status_before.txt'),
            tracked_diff=sha(PACKAGE / 'baseline/tracked_diff_before.patch'),
            untracked=sha(PACKAGE / 'baseline/untracked_before.txt'),
            plan=sha(PACKAGE / 'baseline/plan_sha_before.txt'),
        ),
    ))
    env = ros_env(PORT)
    os.environ.update(env)
    master = None
    master_stream = None
    node = None
    replay = None
    node_ready = RUN_DIR / 'node_ready.json'
    provenance = RUN_DIR / 'provenance.jsonl'
    try:
        master, master_stream = start_roscore(PORT, RUN_DIR / 'roscore.log')
        node = subprocess.Popen([
            sys.executable, str(ROOT / 'scripts/tm_dynamic_cloud_d5/detector_node.py'),
            '--run-id', RUN_ID, '--core-lib', str(CORE_LIB),
            '--calib-yaml', str(FASTLIVO), '--provenance', str(provenance),
            '--bag-sha256', bag_hash,
            '--output-jsonl', str(RUN_DIR / 'node_frames.jsonl'),
            '--summary-file', str(RUN_DIR / 'node_summary.json'),
            '--ready-file', str(node_ready),
        ], env=env, stdout=open(RUN_DIR / 'node.log', 'w'), stderr=subprocess.STDOUT,
            preexec_fn=os.setsid)
        deadline = time.monotonic() + 20.0
        while not node_ready.is_file():
            if node.poll() is not None:
                raise RuntimeError('detector exited before ready; see node.log')
            if time.monotonic() > deadline:
                raise RuntimeError('detector not ready after 20 s')
            time.sleep(0.05)
        replay_started = time.time()
        replay = subprocess.Popen([
            sys.executable, str(ROOT / 'scripts/tm_dynamic_cloud_d5/replay_publish.py'),
            '--bag', str(BAG), '--run-id', RUN_ID, '--bag-sha256', bag_hash,
            '--provenance', str(provenance),
            '--publish-log', str(RUN_DIR / 'replay_publish_log.jsonl'),
            '--summary-file', str(RUN_DIR / 'replay_summary.json'),
            '--node-ready', str(node_ready),
            '--start-progress', '%.9f' % START_PROGRESS, '--duration', '%.9f' % DURATION,
            '--rate', '1.0',
        ], env=env, stdout=open(RUN_DIR / 'replay.log', 'w'), stderr=subprocess.STDOUT,
            preexec_fn=os.setsid)
        deadline = time.monotonic() + DURATION + 40.0
        while replay.poll() is None:
            if time.monotonic() > deadline:
                raise RuntimeError('replay did not finish within %.1f s' % (DURATION + 40.0))
            time.sleep(0.2)
        replay_finished = time.time()
        time.sleep(1.0)
    finally:
        stop_process(node)
        stop_process(master)
        try:
            if master_stream:
                master_stream.close()
        except Exception:
            pass
    replay_rc = replay.returncode if replay is not None else None
    node_rc = node.returncode if node is not None else None
    summary = read_json(RUN_DIR / 'replay_summary.json') if (RUN_DIR / 'replay_summary.json').is_file() else {}
    node_summary = read_json(RUN_DIR / 'node_summary.json') if (RUN_DIR / 'node_summary.json').is_file() else {}
    result = dict(
        schema='tmr-d5-run-result-v1', task='D5_CLOUD_20261025', run_id=RUN_ID,
        attempt=1, replay_rc=replay_rc, node_rc=node_rc,
        replay_started_unix=replay_started, replay_finished_unix=replay_finished,
        replay_summary=summary, node_summary=node_summary,
        started_marker=str(RUN_DIR / 'started_marker.json'),
        ok=(replay_rc == 0 and bool(node_summary.get('counters'))
            and int(summary.get('counts', {}).get('cloud', 0)) > 0),
        no_rerun=True, training='off', rgb_published=False,
    )
    write_json(RUN_DIR / 'run_result.json', result)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
