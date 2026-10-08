#!/usr/bin/env python3
"""T-S6-R3-Q1: run M-detector over the fixed derived bag (offline).

Starts roscore, the body-frame relay, M-detector (patched build) and replays
``output/s6_iso/derived_w1.bag`` with sim clock.  M-detector writes per-frame
point-out labels (``labels_origin/{idx:06d}.label``) and the relay writes the
matching body clouds (``body_clouds/clouds/{idx:06d}.npz``); the two are paired
1:1 by index and checked by ``scripts/s6_mdetector_convert_labels.py``.

Usage:
  conda run -n gs_env python scripts/s6_run_mdetector_replay.py \
      --bag output/s6_iso/derived_w1.bag \
      --out-dir output/s6/r3q1_mdetector
"""

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ROS_SETUP = '/opt/ros/noetic/setup.bash'
MDET_WS = '/home/zcyf/Project/mdetector_ws'
MDET_SETUP = f'{MDET_WS}/devel/setup.bash'
MDET_CONFIG = f'{MDET_WS}/src/M-detector/config/mid360/mid360.yaml'
BASE_ENV = dict(os.environ, ROS_HOSTNAME='127.0.0.1',
                ROS_MASTER_URI='http://127.0.0.1:11311')


def log(msg):
    print(f'[mdet-run] {time.strftime("%H:%M:%S")} {msg}', flush=True)


def spawn(cmd, log_path, env=None):
    f = open(log_path, 'w')
    p = subprocess.Popen(['bash', '-c', cmd], stdout=f, stderr=subprocess.STDOUT,
                         env=env or BASE_ENV, cwd=str(REPO), start_new_session=True)
    return {'cmd': cmd, 'proc': p, 'file': f, 'log': str(log_path)}


def stop(entry, name, timeout=8.0):
    if entry is None or entry['proc'].poll() is not None:
        return
    try:
        os.killpg(os.getpgid(entry['proc'].pid), signal.SIGINT)
    except ProcessLookupError:
        return
    t0 = time.time()
    while entry['proc'].poll() is None and time.time() - t0 < timeout:
        time.sleep(0.3)
    if entry['proc'].poll() is None:
        try:
            os.killpg(os.getpgid(entry['proc'].pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
    log(f'stopped {name} rc={entry["proc"].poll()}')
    try:
        entry['file'].close()
    except Exception:
        pass


def count_labels(d):
    if not os.path.isdir(d):
        return 0
    return len([f for f in os.listdir(d) if f.endswith('.label')])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bag', default=str(REPO / 'output/s6_iso/derived_w1.bag'))
    ap.add_argument('--out-dir', default=str(REPO / 'output/s6/r3q1_mdetector'))
    ap.add_argument('--config', default=MDET_CONFIG)
    ap.add_argument('--drain-timeout', type=float, default=240.0)
    ap.add_argument('--live', action='store_true', default=False,
                    help='Run FAST-LIVO2 (dense_map_en override) live on the raw bag '
                         'instead of replaying the derived bag.')
    ap.add_argument('--livo-launch', default='/tmp/opencode/mdet_dense_mapping.launch')
    ap.add_argument('--frame-dur', type=float, default=None,
                    help='Override M-detector dyn_obj/frame_dur (live dense ~0.1).')
    args = ap.parse_args()

    out = Path(args.out_dir)
    log_dir = out / 'logs'
    cloud_dir = out / 'body_clouds'
    labels_origin = out / 'labels_origin'
    labels_frame = out / 'labels_frame'
    for d in (out, log_dir, cloud_dir, labels_origin, labels_frame):
        d.mkdir(parents=True, exist_ok=True)
    if not Path(args.bag).exists():
        raise SystemExit(f'bag not found: {args.bag}')

    # temp param file: mid360 config + our topics and output paths
    import yaml
    with open(args.config) as f:
        cfg = yaml.safe_load(f)
    base = cfg.get('dyn_obj', {})
    # [local build patch, recorded] upstream mid360.yaml sets
    # cluster_Voxel_revolusion=0.1 while DynObjCluster::Init hardcodes a
    # 200x200x40 m map -> 1.6e9 voxels x 3 maps -> std::bad_alloc.  All other
    # upstream configs use 0.3; we use 0.3 and disable cluster coupled/future
    # (we only consume the per-point origin labels, not cluster tracking).
    params = {
        '/use_sim_time': True,
        'dyn_obj': {
            **base,
            'points_topic': '/cloud_registered_body',
            'odom_topic': '/m_detector_paired_odom',
            'out_file': str(labels_frame) + '/',
            'out_file_origin': str(labels_origin) + '/',
            'cluster_Voxel_revolusion': 0.3,
            'cluster_coupled': False,
            'cluster_future': False,
        },
    }
    if args.frame_dur is not None:
        params['dyn_obj']['frame_dur'] = float(args.frame_dur)
    param_path = out / 'mdetector_params.yaml'
    with open(param_path, 'w') as f:
        yaml.safe_dump(params, f)
    log(f'params written -> {param_path}')

    procs = {}
    try:
        procs['roscore'] = spawn(
            f'source {ROS_SETUP} && exec roscore', log_dir / 'roscore.log')
        time.sleep(3)
        procs['rosparam'] = spawn(
            f'source {ROS_SETUP} && rosparam load {param_path} / && sleep 1',
            log_dir / 'rosparam.log')
        procs['rosparam']['proc'].wait(timeout=30)
        if args.live:
            livo_setup = '/home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash'
            procs['livo'] = spawn(
                f'source {ROS_SETUP} && source {livo_setup} && '
                f'exec roslaunch {args.livo_launch} rviz:=false',
                log_dir / 'fastlivo.log')
            time.sleep(6)
        procs['mdet'] = spawn(
            f'source {ROS_SETUP} && source {MDET_SETUP} && '
            f'exec rosrun m_detector dynfilter',
            log_dir / 'mdetector.log')
        time.sleep(2)
        procs['relay'] = spawn(
            f'source {ROS_SETUP} && cd {REPO} && '
            f'conda run --no-capture-output -n gs_env python -u '
            f'scripts/mdetector_body_relay.py --out-clouds {cloud_dir}',
            log_dir / 'relay.log')
        time.sleep(2)
        procs['bag'] = spawn(
            f'source {ROS_SETUP} && exec rosbag play --clock -d 3 {args.bag}',
            log_dir / 'bag.log')
        t0 = time.time()
        bag_rc = procs['bag']['proc'].wait()
        log(f'bag finished rc={bag_rc} after {time.time() - t0:.1f}s')
        # drain: wait until label count stable
        stable_since, last = time.time(), count_labels(labels_origin)
        while time.time() - stable_since < 8.0:
            time.sleep(1.0)
            cur = count_labels(labels_origin)
            if cur != last:
                last, stable_since = cur, time.time()
            if time.time() - t0 > args.drain_timeout + 600:
                break
        log(f'drain done: labels={last}')
    finally:
        for name in ('bag', 'relay', 'mdet', 'livo', 'rosparam', 'roscore'):
            stop(procs.get(name), name)
        n_clouds = len(list((cloud_dir / 'clouds').glob('*.npz'))) \
            if (cloud_dir / 'clouds').exists() else 0
        n_labels = count_labels(str(labels_origin))
        n_frames = count_labels(str(labels_frame))
        summary = {
            'bag': args.bag,
            'out_dir': str(out),
            'params': params,
            'n_body_clouds': n_clouds,
            'n_labels_origin': n_labels,
            'n_labels_frame': n_frames,
            'pairing_ok': n_clouds == n_labels,
        }
        (out / 'run_summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True))
        log(json.dumps(summary, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
