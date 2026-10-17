#!/usr/bin/env python3
"""PAIR-LIVE reference capture harness (real ROS transport + production ATS).

This is the *single* reference capture entry point.  It is deliberately not a
SimpleFilter/bag-order replay: it starts a **task-local** ROS master, publishes
the frozen bag with ``rosbag play`` at 1x, and lets the actual
``message_filters.ApproximateTimeSynchronizer`` in
``ros_bridge.SLAMDataBridge`` choose pairs.  The bridge also feeds the same
production ``CameraProvider`` so flush/low-motion/accept/reject decisions attach
to the pair records.

PAIR-LIVE-1 only prepares and dry-runs this script.  The real capture is
PAIR-LIVE-2 and must wait for independent reviewer sign-off.

Dry run (CPU only, no ROS master, no publisher):

    CUDA_VISIBLE_DEVICES= /usr/bin/python3 scripts/tm_pair_live_capture.py --dry-run

Real capture (after Review-2 approval; wrapper sources ROS + gs_env):

    CUDA_VISIBLE_DEVICES= scripts/tm_pair_live_capture.sh
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_BAG = ROOT / 'output/s6_iso/derived_w1.bag'
DEFAULT_INDEX = ROOT / 'output/s6/tmr_preflight/pair_live_prepare/bag_index.json'
DEFAULT_CALIB = ROOT / 'config/pinhole_m3dgr.yaml'
DEFAULT_FROZEN = ROOT / 'output/s6/tmr_preflight/post_n5/kf_e/frozen_test40.json'
DEFAULT_SPLIT = ROOT / 'output/s6/tmr_preflight/m2v/identity/identity_split.json'
DEFAULT_OUT = ROOT / 'output/s6/tmr_preflight/pair_live_prepare/reference'
RGB_TOPIC = '/rgb_img'
ODOM_TOPIC = '/aft_mapped_to_init'
CLOUD_TOPIC = '/cloud_registered'
ROS_SETUP = '/opt/ros/noetic/setup.bash'
MASTER_URI = 'http://127.0.0.1:11311'
ROS_HOSTNAME = '127.0.0.1'


def sha256_file(path, chunk=1 << 22):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        while True:
            block = stream.read(chunk)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def canonical_sha256(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(',', ':'),
                   allow_nan=False).encode()).hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True,
                               allow_nan=False) + '\n')


def load_calibration(path):
    import yaml
    raw = yaml.safe_load(Path(path).read_text()) or {}
    intr = raw.get('intrinsics') or {}
    required = ('fx', 'fy', 'cx', 'cy', 'width', 'height')
    missing = [key for key in required if key not in intr]
    if missing:
        raise SystemExit('calibration missing %s' % missing)
    matrix = raw.get('T_lidar_camera')
    if matrix is None or len(matrix) != 4 or any(len(row) != 4 for row in matrix):
        raise SystemExit('calibration T_lidar_camera is not 4x4')
    return dict(
        path=str(Path(path).resolve()),
        sha256=sha256_file(path),
        fx=float(intr['fx']), fy=float(intr['fy']),
        cx=float(intr['cx']), cy=float(intr['cy']),
        width=int(intr['width']), height=int(intr['height']),
        T_lidar_camera=[[float(v) for v in row] for row in matrix],
    )


def load_index(path):
    payload = json.loads(Path(path).read_text())
    if payload.get('schema') != 'tmr-pair-live-bag-index-v1':
        raise SystemExit('unexpected bag index schema: %r' % payload.get('schema'))
    return payload


def check_frozen(index, frozen_path, split_path=DEFAULT_SPLIT):
    """Validate the fixed-40 manifest against the bag index and fixed split.

    This runs before any publisher/ROS process starts.  A missing row, hash
    mismatch, duplicate candidate, or non-test split aborts the one-shot run.
    """
    frozen_path = Path(frozen_path)
    split_path = Path(split_path)
    frozen = json.loads(frozen_path.read_text())
    selected = frozen.get('selected') or []
    identities = frozen.get('identities') or []
    identity_by_record = {int(i['record_index']): i for i in identities}
    split = json.loads(split_path.read_text())
    split_by_record = {int(r['record_index']): r for r in split.get('records') or []}

    by_md5 = {}
    for row in index.get('records') or []:
        if row.get('kind') == 'rgb':
            by_md5.setdefault(row.get('image_md5'), []).append(row)

    rows = []
    missing = 0
    duplicate = 0
    mismatch = 0
    not_test = 0
    for item in selected:
        record_index = int(item['record_index'])
        image_md5 = item.get('image_md5')
        expected = identity_by_record.get(record_index) or {}
        expected_payload_md5 = item.get('payload_md5') or expected.get('payload_md5')
        candidates = by_md5.get(image_md5, [])
        matched = [
            row for row in candidates
            if int(row['record_index']) == record_index
            and row.get('payload_md5') == expected_payload_md5
            and abs(float(row.get('header_time_sec', -1))
                    - float(item.get('header_time_sec', -2))) < 1e-6
            and int(row.get('width', -1)) == int(item.get('width', -2))
            and int(row.get('height', -1)) == int(item.get('height', -2))
            and str(row.get('encoding', '')) == str(item.get('encoding', ''))
        ]
        if not candidates:
            status = 'missing_from_bag_index'
            missing += 1
        elif len(candidates) > 1:
            status = 'duplicate_payload_candidates'
            duplicate += 1
        elif not matched:
            status = 'frozen_row_index_mismatch'
            mismatch += 1
        else:
            status = 'present_unique'

        split_row = split_by_record.get(record_index)
        if split_row is None:
            split_status = 'missing_from_identity_split'
            not_test += 1
        elif split_row.get('image_md5') != image_md5:
            split_status = 'identity_split_md5_mismatch'
            not_test += 1
        elif split_row.get('split') != 'test':
            split_status = 'split_' + str(split_row.get('split'))
            not_test += 1
        else:
            split_status = 'test'

        source = matched[0] if matched else (candidates[0] if len(candidates) == 1 else None)
        rows.append(dict(
            record_index=record_index,
            ordinal=int(item.get('rgb_source_ordinal', -1)),
            image_md5=image_md5,
            payload_md5=expected_payload_md5,
            header_time_sec=float(item.get('header_time_sec', -1)),
            status=status,
            split_status=split_status,
            source_header_nsec_key=(
                int(source['header_nsec_key']) if source is not None else None),
            candidate_record_indices=[int(r['record_index']) for r in candidates],
            candidate_header_time_sec=[float(r['header_time_sec']) for r in candidates],
        ))

    frozen_sha = sha256_file(frozen_path)
    split_sha = sha256_file(split_path)
    identity_hash = canonical_sha256(identities)
    frozen_bag_sha = str(frozen.get('bag_sha256', ''))
    index_bag_sha = str(index.get('bag', {}).get('sha256', ''))
    watermarks = [row['source_header_nsec_key'] for row in rows
                  if row['source_header_nsec_key'] is not None]
    checks = dict(
        frozen_count_40=(len(selected) == 40
                         and int(frozen.get('frozen_count', -1)) == 40),
        bag_sha_matches_index=(bool(frozen_bag_sha)
                               and frozen_bag_sha == index_bag_sha),
        identity_list_sha_matches=(
            bool(frozen.get('identity_list_sha256'))
            and identity_hash == frozen.get('identity_list_sha256')),
        source_split_sha_matches=(
            bool(frozen.get('source_split_sha256'))
            and split_sha == frozen.get('source_split_sha256')),
        split_bag_sha_matches=(str(split.get('bag_sha256', '')) == index_bag_sha),
    )
    checks['all_rows_present'] = (missing == 0 and mismatch == 0
                                  and len(rows) == 40)
    checks['all_rows_unique'] = (duplicate == 0)
    checks['all_rows_fixed_test'] = (not_test == 0)
    ok = all(checks.values())
    return dict(
        ok=bool(ok),
        frozen_path=str(frozen_path.resolve()),
        frozen_sha256=frozen_sha,
        split_path=str(split_path.resolve()),
        split_sha256=split_sha,
        bag_sha256=frozen_bag_sha,
        identity_list_sha256=str(frozen.get('identity_list_sha256', '')),
        identity_list_sha256_recomputed=identity_hash,
        frozen_count=len(selected),
        present=len(selected) - missing - mismatch,
        missing=missing,
        row_mismatch=mismatch,
        duplicate=duplicate,
        not_test=not_test,
        max_frozen_rgb_header_nsec_key=(max(watermarks) if watermarks else None),
        checks=checks,
        rows=rows,
    )


def gpu_disabled_check():
    value = os.environ.get('CUDA_VISIBLE_DEVICES', None)
    return dict(
        CUDA_VISIBLE_DEVICES=value,
        ok=(value == ''),
        semantics='the capture path may receive/convert on CPU only',
    )


def port_free(port, host='127.0.0.1'):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, int(port)))
            return True
        except OSError:
            return False


def force_local_master_env():
    """Pin this process and all children to the task-local loopback master."""
    os.environ['ROS_MASTER_URI'] = MASTER_URI
    os.environ['ROS_HOSTNAME'] = ROS_HOSTNAME
    os.environ.pop('ROS_IP', None)
    return dict(ros_master_uri=os.environ['ROS_MASTER_URI'],
                ros_hostname=os.environ['ROS_HOSTNAME'])


def child_env():
    env = dict(os.environ)
    env['ROS_MASTER_URI'] = MASTER_URI
    env['ROS_HOSTNAME'] = ROS_HOSTNAME
    env.pop('ROS_IP', None)
    return env


def _wait_master(timeout=30.0, expected_uri=MASTER_URI, proc=None):
    """Wait for the task master and verify its URI before init_node."""
    import rosgraph
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            return dict(ok=False, uri=None, expected_uri=expected_uri,
                        error='roscore_exited_rc_%s' % (proc.returncode,))
        try:
            master = rosgraph.Master('/tm_pair_live_wait')
            uri = str(master.getUri()).rstrip('/')
            if uri != str(expected_uri).rstrip('/'):
                return dict(ok=False, uri=uri, expected_uri=expected_uri,
                            error='master_uri_mismatch')
            pid = master.getPid()
            return dict(ok=True, uri=uri, expected_uri=expected_uri,
                        master_pid=int(pid))
        except Exception as exc:
            last = repr(exc)
            time.sleep(0.25)
    return dict(ok=False, uri=None, expected_uri=expected_uri,
                error='master_not_ready: %s' % last)


def _stop_process(proc, name, timeout=8.0):
    """Best-effort child stop; cleanup must continue even if the child raced."""
    if proc is None:
        return None
    try:
        if proc.poll() is not None:
            return None
        proc.terminate()
        try:
            return proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            return proc.wait(timeout=5.0)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
        return None


def _provider_snapshot(provider):
    """Snapshot counts without letting a recorded ingest error skip cleanup."""
    try:
        return dict(
            train_window=len(provider.get_train_cameras()),
            test_cameras=len(provider.get_test_cameras()),
            has_cameras=bool(provider.has_cameras()))
    except Exception as exc:
        return dict(train_window=None, test_cameras=None, has_cameras=None,
                    error='%s: %s' % (type(exc).__name__, exc))


def summarize_pairs(pair_path, frozen_md5s):
    """Post-run source watermarks for the fixed identities (CPU, read-only)."""
    frozen_md5s = set(frozen_md5s or [])
    pairs = []
    decisions = {}
    path = Path(pair_path)
    if path.exists():
        for line in path.read_text().splitlines():
            try:
                event = json.loads(line)
            except Exception:
                continue
            if event.get('schema') == 'tmr-pair-live-pair-v1':
                pairs.append(event)
            elif event.get('schema') == 'tmr-pair-live-decision-v1':
                decisions.setdefault(event.get('pair_id'), []).append(
                    dict(decision=event.get('decision'), reason=event.get('reason')))
    per_image = {}
    max_rgb = None
    max_odom = None
    for pair in pairs:
        image = pair.get('image_asset') or {}
        md5 = image.get('image_md5')
        rgb = pair.get('rgb') or {}
        odom = pair.get('odom') or {}
        rgb_hk = rgb.get('header_nsec_key')
        odom_hk = odom.get('header_nsec_key')
        if rgb_hk is not None:
            max_rgb = rgb_hk if max_rgb is None else max(max_rgb, int(rgb_hk))
        if md5 in frozen_md5s:
            if odom_hk is not None:
                max_odom = (int(odom_hk) if max_odom is None
                            else max(max_odom, int(odom_hk)))
            row = per_image.setdefault(md5, dict(
                image_md5=md5, pair_ids=[], runtime_recv_id_rgb=[],
                runtime_recv_id_odom=[], source_candidate_records_rgb=[],
                source_candidate_records_odom=[],
                selected_odom_header_nsec_key=[], decisions=[]))
            row['pair_ids'].append(pair.get('pair_id'))
            row['runtime_recv_id_rgb'].append(pair.get('runtime_recv_id_rgb'))
            row['runtime_recv_id_odom'].append(pair.get('runtime_recv_id_odom'))
            row['source_candidate_records_rgb'].append(
                pair.get('source_candidate_records_rgb'))
            row['source_candidate_records_odom'].append(
                pair.get('source_candidate_records_odom'))
            row['selected_odom_header_nsec_key'].append(
                None if odom_hk is None else int(odom_hk))
            row['decisions'].append(decisions.get(pair.get('pair_id'), []))
    missing = sorted(frozen_md5s - set(per_image))
    return dict(
        pair_records=len(pairs),
        frozen_identities_seen=len(per_image),
        frozen_identities_missing=missing,
        runtime_odom_conflicts=sum(1 for pair in pairs
                                   if pair.get('runtime_odom_conflict')),
        max_selected_rgb_header_nsec_key=max_rgb,
        max_selected_odom_header_nsec_key=max_odom,
        per_frozen_image=[per_image[key] for key in sorted(per_image)],
    )


def dry_run(args):
    bag = Path(args.bag)
    index_path = Path(args.bag_index)
    out_dir = Path(args.out_dir)
    checks = {}
    checks['gpu'] = gpu_disabled_check()
    if not bag.exists():
        raise SystemExit('bag not found: %s' % bag)
    if not index_path.exists():
        raise SystemExit('bag index not found: %s (run scripts/tm_pair_live_bag_index.py)'
                         % index_path)
    index = load_index(index_path)
    bag_sha = sha256_file(bag)
    checks['bag'] = dict(
        path=str(bag.resolve()),
        sha256=bag_sha,
        index_sha256=index.get('bag', {}).get('sha256'),
        sha256_matches_index=(bag_sha == index.get('bag', {}).get('sha256')),
        size_bytes=bag.stat().st_size,
    )
    calib = load_calibration(args.calib)
    checks['calibration'] = calib
    frozen = check_frozen(index, args.frozen, args.split)
    checks['frozen40'] = frozen
    checks['index'] = dict(
        path=str(index_path.resolve()),
        sha256=sha256_file(index_path),
        record_count=index.get('record_count'),
        lookup_keys=len(index.get('lookup') or {}),
        ambiguous_lookup_keys=sum(
            1 for values in (index.get('lookup') or {}).values() if len(values) > 1),
        topics=index.get('topics'),
    )
    checks['ros'] = dict(
        master_port_11311_free=port_free(11311),
        master_uri=MASTER_URI,
        master_uri_is_loopback=True,
        publisher='rosbag play (real ROS transport; no SimpleFilter)',
        ats='production message_filters.ApproximateTimeSynchronizer(queue=10,slop=0.05)',
        use_sim_time=True,
    )
    ok = all([
        checks['gpu']['ok'],
        checks['bag']['sha256_matches_index'],
        frozen['ok'],
        checks['ros']['master_port_11311_free'],
    ])
    checks['verdict'] = 'ready_for_reviewer_signoff' if ok else 'blocked'
    checks['blocked_by'] = [name for name, passed in (
        ('gpu', checks['gpu']['ok']),
        ('bag_sha256', checks['bag']['sha256_matches_index']),
        ('frozen40', frozen['ok']),
        ('master_port', checks['ros']['master_port_11311_free']),
    ) if not passed]
    real_out = Path(args.real_out_dir)
    checks['real_capture_command'] = (
        'CUDA_VISIBLE_DEVICES= scripts/tm_pair_live_capture.sh '
        '--bag %s --bag-index %s --calib %s --frozen %s --split %s '
        '--out-dir %s --duration-sec %g --rate %g' % (
            bag.resolve(), index_path.resolve(), Path(args.calib).resolve(),
            Path(args.frozen).resolve(), Path(args.split).resolve(),
            real_out.resolve(), args.duration_sec, args.rate))
    checks['not_started_by_dry_run'] = [
        'roscore', 'rosbag play', 'ROS node', 'recorder', 'GPU']
    write_json(out_dir / 'dry_run.json', checks)
    print(json.dumps(dict(
        verdict=checks['verdict'],
        out=str(out_dir / 'dry_run.json'),
        frozen_present=frozen['present'],
        frozen_missing=frozen['missing'],
        frozen_duplicate=frozen['duplicate'],
        frozen_not_test=frozen['not_test'],
        bag_sha256=bag_sha,
        ambiguous_lookup_keys=checks['index']['ambiguous_lookup_keys'],
        real_capture_command=checks['real_capture_command'],
    ), indent=2, sort_keys=True))
    return 0 if ok else 2


# ── real capture (only after reviewer sign-off) ─────────────────────────────
def real_capture(args):
    out_dir = Path(args.out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise SystemExit('output directory already exists: %s' % out_dir)
    if not gpu_disabled_check()['ok']:
        raise SystemExit('CUDA_VISIBLE_DEVICES must be empty for the CPU reference capture')
    if not port_free(11311):
        raise SystemExit('ROS master port 11311 is already in use; refusing to interfere')

    index = load_index(args.bag_index)
    bag_sha = sha256_file(args.bag)
    if bag_sha != index.get('bag', {}).get('sha256'):
        raise SystemExit('current bag SHA256 does not match the source index')
    calib = load_calibration(args.calib)
    preflight = check_frozen(index, args.frozen, args.split)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / 'preflight.json', preflight)
    if not preflight['ok']:
        raise SystemExit('frozen-40/fixed-test preflight failed: %s'
                         % json.dumps(preflight['checks'], sort_keys=True))

    # F1: the current process and every child must use the task-local master.
    master_env = force_local_master_env()
    env = child_env()

    import rospy
    from scene import CameraProvider
    from ros_bridge import SLAMDataBridge
    from utils.tm_pair_live import BagSourceIndex, PairLiveRecorder

    index = BagSourceIndex.load(args.bag_index)
    if index.source_sha256 != sha256_file(args.bag_index):
        raise SystemExit('bag index changed between check and load')
    if index.bag_sha256 != bag_sha:
        raise SystemExit('current bag SHA256 does not match the source index')

    roscore = None
    bag = None
    recorder = None
    bridge = None
    provider = None
    roscore_log = None
    bag_log = None
    bag_rc = None
    recorder_summary = None
    provider_snapshot = {}
    provider_stopped = False
    provider_shutdown = False
    gate_stopped = False
    capture_error = None
    shutdown_errors = []
    master = {}
    started = time.time()

    try:
        roscore_log = open(out_dir / 'roscore.log', 'w')
        roscore = subprocess.Popen(['roscore'], stdout=roscore_log,
                                   stderr=subprocess.STDOUT, env=env,
                                   start_new_session=True)
        master = _wait_master(30.0, MASTER_URI, proc=roscore)
        if not master.get('ok'):
            raise SystemExit('task-local ROS master verification failed: %r'
                             % master)
        rospy.init_node('tm_pair_live_capture', anonymous=False)
        rospy.set_param('/use_sim_time', True)
        rospy.set_param('~image_topic', args.rgb_topic)
        rospy.set_param('~odom_topic', args.odom_topic)
        rospy.set_param('~cloud_topic', args.cloud_topic)
        rospy.set_param('~time_alignment_mode', 'header')
        rospy.set_param('~time_offset_sec', 0.0)

        recorder = PairLiveRecorder(
            out_dir / 'pair_live.jsonl', bag_index=index,
            run_id=args.run_id or ('pair_live_' + time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())),
            intrinsics=dict(fx=calib['fx'], fy=calib['fy'], cx=calib['cx'],
                            cy=calib['cy'], width=calib['width'],
                            height=calib['height']),
            T_lidar_camera=calib['T_lidar_camera'], pose_chain='lidar_legacy',
            cache_per_channel=args.cache_per_channel,
            conflict_map_max=args.conflict_map_max)
        bridge = SLAMDataBridge(
            T_lidar_camera=calib['T_lidar_camera'], verbose_logs=False,
            pose_chain='lidar_legacy', pair_live=recorder)
        provider = CameraProvider(
            keyframe_queue=bridge.keyframe_queue,
            model_path=str(out_dir / 'provider_model'),
            fx=calib['fx'], fy=calib['fy'], cx=calib['cx'], cy=calib['cy'],
            width=calib['width'], height=calib['height'],
            window_size=32, test_every=8,
            max_pose_step_m=2.0, max_pose_rot_deg=45.0,
            lidar_depth_max_dt=0.3, pair_live=recorder)
        # Deliberately do not attach the bridge: this CPU reference capture must
        # not call the CUDA LiDAR projection path.  Pair admission/pose
        # filtering is unchanged; only auxiliary depth binding is absent and is
        # reported as such.

        bag_cmd = ['rosbag', 'play', '--clock', '-d', '3', '-r', str(args.rate),
                   '-u', str(args.duration_sec), str(Path(args.bag).resolve())]
        bag_log = open(out_dir / 'bag.log', 'w')
        bag = subprocess.Popen(bag_cmd, stdout=bag_log, stderr=subprocess.STDOUT,
                               env=env, start_new_session=True)

        while True:
            bag_rc = bag.poll()
            if bag_rc is not None:
                break
            if time.time() - started > args.duration_sec + 60.0:
                bag_rc = 'timeout'
                break
            time.sleep(0.5)
        time.sleep(2.0)

        # Ordered shutdown: gate -> bag -> provider -> recorder -> roscore.
        try:
            bridge.stop_accepting(timeout=5.0)
            gate_stopped = True
        except Exception as exc:
            shutdown_errors.append('stop_accepting: %r' % (exc,))
        if bag.poll() is None:
            _stop_process(bag, 'bag')
        try:
            provider.stop_ingest(timeout=5.0)
            provider_stopped = True
        except Exception as exc:
            shutdown_errors.append('stop_ingest: %r' % (exc,))
        provider_snapshot = _provider_snapshot(provider)
        if provider_stopped:
            try:
                provider.shutdown()
                provider_shutdown = True
            except Exception as exc:
                shutdown_errors.append('provider_shutdown: %r' % (exc,))
            recorder_summary = recorder.close()
        else:
            # Never close the recorder while the provider thread may still
            # write decisions; leave the terminal row absent and mark evidence
            # invalid instead.
            recorder_summary = recorder.summary()
    except BaseException as exc:
        capture_error = '%s: %s' % (type(exc).__name__, exc)
    finally:
        if bridge is not None and not gate_stopped:
            try:
                bridge.stop_accepting(timeout=5.0)
                gate_stopped = True
            except Exception as exc:
                shutdown_errors.append('finally_stop_accepting: %r' % (exc,))
        if bag is not None and bag.poll() is None:
            _stop_process(bag, 'bag')
        if provider is not None:
            if not provider_stopped:
                try:
                    provider.stop_ingest(timeout=5.0)
                    provider_stopped = True
                except Exception as exc:
                    shutdown_errors.append('finally_stop_ingest: %r' % (exc,))
            if not provider_snapshot:
                provider_snapshot = _provider_snapshot(provider)
            if provider_stopped and not provider_shutdown:
                try:
                    provider.shutdown()
                    provider_shutdown = True
                except Exception as exc:
                    shutdown_errors.append('finally_provider_shutdown: %r' % (exc,))
        if recorder is not None:
            can_close = (provider is None) or provider_stopped
            if can_close and not recorder_summary:
                try:
                    recorder_summary = recorder.close()
                except Exception as exc:
                    shutdown_errors.append('finally_recorder_close: %r' % (exc,))
                    recorder_summary = recorder.summary()
            elif not can_close:
                recorder_summary = recorder.summary()
        try:
            rospy.signal_shutdown('pair_live_capture_done')
        except Exception:
            pass
        if roscore is not None:
            _stop_process(roscore, 'roscore')
        for stream in (bag_log, roscore_log):
            try:
                if stream is not None:
                    stream.close()
            except Exception:
                pass

    frozen_md5s = [row['image_md5'] for row in preflight['rows']]
    pair_summary = summarize_pairs(out_dir / 'pair_live.jsonl', frozen_md5s)
    recorder_evidence = bool((recorder_summary or {}).get('evidence_valid', False))
    terminal_closed = bool((recorder_summary or {}).get('closed', False))
    evidence_valid = bool(
        capture_error is None
        and bag_rc == 0
        and not shutdown_errors
        and terminal_closed
        and recorder_evidence
        and not (provider_snapshot or {}).get('error')
        and preflight['ok'])
    meta = dict(
        schema='tmr-pair-live-capture-v1',
        run_id=(None if recorder is None else recorder.run_id),
        started_at=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(started)),
        ended_at=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        bag=dict(path=str(Path(args.bag).resolve()), sha256=bag_sha,
                 publisher='rosbag play', rate=args.rate,
                 requested_duration_sec=args.duration_sec, return_code=bag_rc),
        bag_index=dict(path=str(Path(args.bag_index).resolve()),
                       sha256=sha256_file(args.bag_index),
                       bag_sha256=index.bag_sha256),
        calibration=calib,
        preflight=preflight,
        ros_master=dict(requested_uri=MASTER_URI,
                        environment=master_env,
                        verified=master),
        topics=dict(rgb=args.rgb_topic, odom=args.odom_topic,
                    cloud=args.cloud_topic),
        use_sim_time=True,
        cuda_visible_devices=os.environ.get('CUDA_VISIBLE_DEVICES'),
        auxiliary_lidar_depth_binding='disabled_for_cpu_reference_capture',
        provider_split_source='arrival_count/test_every=8 (decision bookkeeping only)',
        fixed_test_source='frozen_manifest',
        provider_snapshot=provider_snapshot,
        shutdown=dict(gate_stopped=gate_stopped,
                      provider_stopped=provider_stopped,
                      provider_shutdown=provider_shutdown,
                      errors=shutdown_errors,
                      capture_error=capture_error,
                      terminal_closed=terminal_closed),
        pair_evidence=pair_summary,
        recorder=recorder_summary,
        bridge_pair_live=bridge.pair_live_stats() if bridge is not None else None,
        bridge_kf_stats=bridge.kf_stats() if bridge is not None else None,
        bridge_callback_stats=bridge.callback_stats() if bridge is not None else None,
        evidence_valid=evidence_valid,
    )
    write_json(out_dir / 'capture_meta.json', meta)
    print(json.dumps(meta, indent=2, sort_keys=True))
    return 0 if evidence_valid else 3


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--bag', default=str(DEFAULT_BAG))
    parser.add_argument('--bag-index', default=str(DEFAULT_INDEX))
    parser.add_argument('--calib', default=str(DEFAULT_CALIB))
    parser.add_argument('--frozen', default=str(DEFAULT_FROZEN))
    parser.add_argument('--split', default=str(DEFAULT_SPLIT))
    parser.add_argument('--out-dir', default=str(DEFAULT_OUT))
    parser.add_argument('--real-out-dir', default=str(DEFAULT_OUT),
                        help='dry-run only: output directory printed in the real command')
    parser.add_argument('--duration-sec', type=float, default=140.0)
    parser.add_argument('--rate', type=float, default=1.0)
    parser.add_argument('--rgb-topic', default=RGB_TOPIC)
    parser.add_argument('--odom-topic', default=ODOM_TOPIC)
    parser.add_argument('--cloud-topic', default=CLOUD_TOPIC)
    parser.add_argument('--run-id', default='')
    parser.add_argument('--cache-per-channel', type=int, default=4096)
    parser.add_argument('--conflict-map-max', type=int, default=4096)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    if args.dry_run:
        return dry_run(args)
    return real_capture(args)


if __name__ == '__main__':
    sys.exit(main())
