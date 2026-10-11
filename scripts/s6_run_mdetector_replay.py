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
import hashlib
import json
import os
import re
import shlex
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
DEFAULT_FAST_LIVO2_CONFIG = ('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/'
                             'config/m3dgr_mid360.yaml')
LIVO_SETUP = '/home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash'
DEFAULT_LIVO_LAUNCH = '/tmp/opencode/mdet_dense_mapping.launch'
BASE_ENV = dict(os.environ, ROS_HOSTNAME='127.0.0.1',
                ROS_MASTER_URI='http://127.0.0.1:11311')


def precheck_inputs(bag, fast_livo2_config, livo_launch, live):
    """Return a list of error strings for missing inputs (empty list = OK).

    The launch file is only consumed with --live; the derived-bag replay
    path never touches it, so it is only required there.
    """
    errors = []
    if not os.path.isfile(bag):
        errors.append(f'bag not found: {bag}')
    if not os.path.isfile(fast_livo2_config):
        errors.append(f'fast-livo2 config not found: {fast_livo2_config}')
    if live and not os.path.isfile(livo_launch):
        errors.append(
            f'livo launch not found: {livo_launch} (default lives under /tmp and is lost '
            'on reboot; pass --livo-launch <existing dense-mapping launch>. '
            'No launch is generated automatically.)')
    return errors


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _resolve_find(pkg):
    """Resolve $(find pkg) via rospack (needs ROS + FAST-LIVO2 workspace)."""
    r = subprocess.run(
        ['bash', '-c', f'source {ROS_SETUP} && source {LIVO_SETUP} && rospack find {shlex.quote(pkg)}'],
        capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def launch_config_consistency(launch_path, relay_config, resolve_find=_resolve_find):
    """Compare yaml files loaded by <rosparam ... file=...> in the launch with relay_config.

    Returns dict(status, launch_rosparam_files, details); status is one of
    'same' (relay config realpath is among launch files), 'different',
    'unresolved' (a $(find ...) could not be resolved), 'no_rosparam_file'.
    """
    text = Path(launch_path).read_text()
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    files = re.findall(r'<rosparam\b[^>]*?\bfile="([^"]+)"', text)
    resolved, unresolved = [], []
    for f in files:
        m = re.search(r'\$\(find ([^)]+)\)', f)
        if m:
            root = resolve_find(m.group(1))
            if root is None:
                unresolved.append(f)
                continue
            f = f.replace(m.group(0), root)
        resolved.append(os.path.realpath(f))
    rc = os.path.realpath(relay_config)
    det = {'relay_config': rc, 'launch_rosparam_files': resolved,
           'unresolved': unresolved}
    if not files:
        return dict(status='no_rosparam_file', **det)
    # Only yaml that carries extrin_calib matters for the extrinsic.
    if rc in resolved:
        return dict(status='same', **det)
    if unresolved:
        return dict(status='unresolved', **det)
    det['sha256'] = {p: _sha256(p) for p in resolved + [rc] if os.path.isfile(p)}
    return dict(status='different', **det)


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
    ap.add_argument('--livo-launch', default=DEFAULT_LIVO_LAUNCH,
                    help='Only used (and only required) with --live.')
    ap.add_argument('--fast-livo2-config', default=DEFAULT_FAST_LIVO2_CONFIG,
                    help='FAST-LIVO2 config passed to the relay; recorded as extrinsic '
                         'provenance only (the relay applies no extrinsic).')
    ap.add_argument('--frame-dur', type=float, default=None,
                    help='Override M-detector dyn_obj/frame_dur (live dense ~0.1).')
    ap.add_argument('--bag-start', type=float, default=None,
                    help='rosbag play -s: seconds to skip from bag start (default: 0).')
    ap.add_argument('--bag-duration', type=float, default=None,
                    help='rosbag play -u: play only this many seconds (short window).')
    args = ap.parse_args()

    errors = precheck_inputs(args.bag, args.fast_livo2_config, args.livo_launch, args.live)
    if errors:
        for e in errors:
            print(f'[mdet-run] PRECHECK FAILED: {e}', file=sys.stderr, flush=True)
        return 2

    out = Path(args.out_dir)
    log_dir = out / 'logs'
    cloud_dir = out / 'body_clouds'
    labels_origin = out / 'labels_origin'
    labels_frame = out / 'labels_frame'
    for d in (out, log_dir, cloud_dir, labels_origin, labels_frame):
        d.mkdir(parents=True, exist_ok=True)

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

    consistency = None
    if args.live:
        consistency = launch_config_consistency(args.livo_launch, args.fast_livo2_config)
        log(f'launch/relay config consistency: {consistency["status"]}')
        if consistency['status'] != 'same':
            log('WARNING: relay --fast-livo2-config is NOT confirmed to be the config '
                f'loaded by the launch: {json.dumps(consistency)}')
    relay_py = (f'conda run --no-capture-output -n gs_env python -u '
                f'scripts/mdetector_body_relay.py --out-clouds {shlex.quote(str(cloud_dir))} '
                f'--fast-livo2-config {shlex.quote(args.fast_livo2_config)}')
    relay_cmd = f'source {ROS_SETUP} && cd {shlex.quote(str(REPO))} && {relay_py}'
    play_opts = '--clock -d 3'
    if args.bag_start is not None:
        play_opts += f' -s {args.bag_start:g}'
    if args.bag_duration is not None:
        play_opts += f' -u {args.bag_duration:g}'
    bag_cmd = f'source {ROS_SETUP} && exec rosbag play {play_opts} {shlex.quote(args.bag)}'
    provenance_path = cloud_dir / 'extrinsic_provenance.json'
    failures = []
    child_rc = {}
    bag_rc = None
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
            procs['livo'] = spawn(
                f'source {ROS_SETUP} && source {LIVO_SETUP} && '
                f'exec roslaunch {shlex.quote(args.livo_launch)} rviz:=false',
                log_dir / 'fastlivo.log')
            time.sleep(6)
        procs['mdet'] = spawn(
            f'source {ROS_SETUP} && source {MDET_SETUP} && '
            f'exec rosrun m_detector dynfilter',
            log_dir / 'mdetector.log')
        time.sleep(2)
        procs['relay'] = spawn(relay_cmd, log_dir / 'relay.log')
        time.sleep(2)
        procs['bag'] = spawn(bag_cmd, log_dir / 'bag.log')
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
        # rc of children *before* our own teardown: a non-None value means the
        # child exited on its own (crash or normal end), not because we stopped it.
        for name, e in procs.items():
            child_rc[name] = e['proc'].poll()
        for name in ('relay', 'mdet', 'livo', 'roscore'):
            if name in procs and child_rc.get(name) is not None:
                failures.append(f'{name} exited early on its own rc={child_rc[name]}')
        if bag_rc is not None and bag_rc != 0:
            failures.append(f'rosbag play rc={bag_rc}')
        for name in ('bag', 'relay', 'mdet', 'livo', 'rosparam', 'roscore'):
            stop(procs.get(name), name)
        n_clouds = len(list((cloud_dir / 'clouds').glob('*.npz'))) \
            if (cloud_dir / 'clouds').exists() else 0
        n_labels = count_labels(str(labels_origin))
        n_frames = count_labels(str(labels_frame))
        if n_clouds == 0:
            failures.append('no body clouds produced')
        if n_labels == 0:
            failures.append('no M-detector labels produced')
        if not provenance_path.exists():
            failures.append(f'extrinsic_provenance.json missing: {provenance_path}')
        summary = {
            'bag': args.bag,
            'bag_play_options': play_opts,
            'bag_cmd': bag_cmd,
            'relay_cmd': relay_cmd,
            'fast_livo2_config': args.fast_livo2_config,
            'extrinsic_provenance_json': str(provenance_path),
            'live': bool(args.live),
            'livo_launch': args.livo_launch if args.live else None,
            'launch_config_consistency': consistency,
            'child_rc_before_teardown': child_rc,
            'bag_rc': bag_rc,
            'failures': failures,
            'ok': not failures,
            'out_dir': str(out),
            'params': params,
            'n_body_clouds': n_clouds,
            'n_labels_origin': n_labels,
            'n_labels_frame': n_frames,
            'pairing_ok': n_clouds == n_labels,
        }
        (out / 'run_summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True))
        log(json.dumps(summary, indent=2))
    if failures:
        log('FAILED: ' + '; '.join(failures))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
