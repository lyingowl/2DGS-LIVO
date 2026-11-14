#!/usr/bin/env python3
"""SVC-D5 independent CPU ROS node for /cloud_registered + /aft_mapped_to_init.

This process intentionally imports no CameraProvider, GaussianModel, torch,
renderer or train_slam.  ROS is the orchestrator; the C++ core in
``dynamic_cloud_core.cpp`` performs rays, sparse free/occupancy updates, seeds,
clustering and same-cell confirmation.
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import math
import os
import sys
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.tm_dynamic_cloud_d5.cloud_schema import parse_xyz, pose_origin  # noqa: E402
from scripts.tm_dynamic_cloud_d5.ingest import IngestGate, OnlineSessionGate  # noqa: E402
from scripts.tm_dynamic_cloud_d5.core_binding import DynamicCloudCore  # noqa: E402
from scripts.tm_dynamic_cloud_d5.recording import Recorder  # noqa: E402

STATUS_SCHEMA = 'tmr-d5-dynamic-cloud-status-v1'
FRAME_SCHEMA = 'tmr-d5-dynamic-cloud-frame-v1'
SUMMARY_SCHEMA = 'tmr-d5-dynamic-cloud-node-summary-v1'
WARMUP_SEC = 6.0


class WarmupGate:
    """One-session cold-start warm-up measured on source observation time.

    The timer is armed by the first admitted LIO scan that also has a resolved
    pose.  Node start-up and an idle topic therefore cannot consume it.  A new
    map-session id restarts the timer.
    """

    def __init__(self, seconds=WARMUP_SEC):
        self.seconds = float(seconds)
        self.session_id = None
        self.start_header_ts = None
        self.end_header_ts = None
        self.active = False
        self.frames = 0

    def update(self, header_ts, session_id=None):
        ts = float(header_ts)
        if session_id != self.session_id:
            self.session_id = session_id
            self.start_header_ts = None
            self.end_header_ts = None
            self.active = False
            self.frames = 0
        if self.start_header_ts is None:
            self.start_header_ts = ts
            self.active = True
            self.frames = 1
            return 'start'
        self.frames += 1
        if self.active and ts - self.start_header_ts >= self.seconds - 1e-9:
            self.active = False
            self.end_header_ts = ts
            return 'end'
        return 'active' if self.active else 'ready'

    def elapsed(self, header_ts):
        if self.start_header_ts is None:
            return None
        return float(header_ts) - self.start_header_ts



class PublishFreshness:
    """ROS-free freshness gate for one timely valid output group.

    The 100 ms deadline is anchored on the original cloud receive time, not on
    the publish time.  Only a timely valid confirmed/candidate group arms the
    gate; a fresh empty output disarms it; a late stale_drop must not extend or
    clear an older group's deadline.
    """

    def __init__(self, stale_sec=0.1, clock_ns=None):
        self.stale_ns = int(round(float(stale_sec) * 1e9))
        self.clock_ns = clock_ns or time.monotonic_ns
        self.valid_group = None
        self._lock = threading.Lock()

    def age_ms(self, recv_mono_ns, now_ns=None):
        now_ns = self.clock_ns() if now_ns is None else int(now_ns)
        return (now_ns - int(recv_mono_ns)) / 1e6

    def should_drop(self, recv_mono_ns, now_ns=None):
        return self.age_ms(recv_mono_ns, now_ns) > 100.0

    def arm(self, group):
        with self._lock:
            self.valid_group = dict(group)
            return self.valid_group

    def disarm(self):
        with self._lock:
            self.valid_group = None

    def expired_group(self, now_ns=None):
        with self._lock:
            if not self.valid_group:
                return None
            now_ns = self.clock_ns() if now_ns is None else int(now_ns)
            recv = int(self.valid_group['recv_mono_ns'])
            if now_ns - recv > self.stale_ns:
                group = self.valid_group
                self.valid_group = None
                return group
            return None


ZERO_COUNTS = dict(n_confirmed_cells=0, n_confirmed_points=0,
                   n_candidate_cells=0, n_candidate_points=0,
                   n_unknown_cells=0, n_seeds=0)


def zero_counts():
    return dict(ZERO_COUNTS)


def decide_output(freshness, recv_mono_ns, now_mono_ns, desired_state,
                  desired_reason, counts=None):
    """Pure pre-publish decision; no ROS and no wall-clock publishing."""
    if freshness.should_drop(recv_mono_ns, now_mono_ns):
        return dict(publish_valid=False, state='unknown', reason='stale_drop',
                    counts=zero_counts(),
                    dropped_counts=(None if counts is None else dict(counts)))
    if desired_state in ('confirmed', 'candidate'):
        return dict(publish_valid=True, state=desired_state, reason=desired_reason,
                    counts=(None if counts is None else dict(counts)),
                    dropped_counts=None)
    return dict(publish_valid=False, state='unknown', reason=desired_reason,
                counts=zero_counts(), dropped_counts=None)


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_imu_lidar(path):
    import yaml
    with open(path) as stream:
        cfg = yaml.safe_load(stream) or {}
    ext = cfg.get('extrin_calib') or {}
    if 'extrinsic_R' in ext and 'extrinsic_T' in ext:
        R = np.asarray(ext['extrinsic_R'], dtype=np.float64).reshape(3, 3)
        t = np.asarray(ext['extrinsic_T'], dtype=np.float64).reshape(3)
    elif 'T_imu_lidar' in cfg:
        M = np.asarray(cfg['T_imu_lidar'], dtype=np.float64)
        if M.shape != (4, 4):
            raise ValueError('T_imu_lidar is not 4x4: %s' % path)
        R, t = M[:3, :3], M[:3, 3]
    else:
        raise ValueError('no extrin_calib.extrinsic_R/T or T_imu_lidar in %s' % path)
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = t
    if abs(np.linalg.det(R) - 1.0) > 1e-3 or np.abs(R @ R.T - np.eye(3)).max() > 1e-3:
        raise ValueError('non-orthonormal extrinsic in %s' % path)
    return T


def quat_to_R(q):
    x, y, z, w = [float(v) for v in q]
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n <= 0:
        return np.eye(3)
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([
        [1 - 2 * y * y - 2 * z * z, 2 * x * y - 2 * z * w, 2 * x * z + 2 * y * w],
        [2 * x * y + 2 * z * w, 1 - 2 * x * x - 2 * z * z, 2 * y * z - 2 * x * w],
        [2 * x * z - 2 * y * w, 2 * y * z + 2 * x * w, 1 - 2 * x * x - 2 * y * y],
    ], dtype=np.float64)


def quat_slerp(q0, q1, alpha):
    a = np.asarray(q0, dtype=np.float64)
    b = np.asarray(q1, dtype=np.float64)
    a = a / max(1e-12, np.linalg.norm(a))
    b = b / max(1e-12, np.linalg.norm(b))
    d = float(np.dot(a, b))
    if d < 0.0:
        b = -b
        d = -d
    if d > 0.9995:
        out = a + alpha * (b - a)
        return out / max(1e-12, np.linalg.norm(out))
    theta0 = math.acos(max(-1.0, min(1.0, d)))
    theta = theta0 * alpha
    s0 = math.sin(theta0 - theta) / math.sin(theta0)
    s1 = math.sin(theta) / math.sin(theta0)
    return s0 * a + s1 * b


class PoseBuffer:
    def __init__(self, maxlen=600):
        self._rows = deque(maxlen=maxlen)
        self._times = deque(maxlen=maxlen)
        self._lock = threading.Lock()

    def add(self, header_ts, p, q):
        with self._lock:
            if self._times and header_ts < self._times[-1] - 1e-6:
                # Bag order is monotonic; an out-of-order sample is not guessed
                # into the interpolation chain.
                return False
            self._rows.append((float(header_ts), np.asarray(p, dtype=np.float64),
                               np.asarray(q, dtype=np.float64)))
            self._times.append(float(header_ts))
            return True

    def _lookup_once(self, t, max_dt):
        if not self._rows:
            return None
        times = list(self._times)
        rows = list(self._rows)
        i = bisect.bisect_left(times, t)
        before = i - 1 if i > 0 else None
        after = i if i < len(times) else None
        dt_b = None if before is None else t - times[before]
        dt_a = None if after is None else times[after] - t
        if before is not None and after is not None and dt_b <= max_dt and dt_a <= max_dt:
            span = times[after] - times[before]
            alpha = 0.0 if span <= 1e-12 else (t - times[before]) / span
            p0, q0 = rows[before][1], rows[before][2]
            p1, q1 = rows[after][1], rows[after][2]
            p = (1.0 - alpha) * p0 + alpha * p1
            q = quat_slerp(q0, q1, alpha)
            return dict(method='interp', R=quat_to_R(q), t=p, dt_before_ms=dt_b * 1e3,
                        dt_after_ms=dt_a * 1e3)
        cand = []
        if before is not None and dt_b <= max_dt:
            cand.append((dt_b, before))
        if after is not None and dt_a <= max_dt:
            cand.append((dt_a, after))
        if not cand:
            return None
        _, idx = min(cand, key=lambda x: x[0])
        return dict(method='nearest', R=quat_to_R(rows[idx][2]), t=rows[idx][1],
                    dt_before_ms=(None if dt_b is None else dt_b * 1e3),
                    dt_after_ms=(None if dt_a is None else dt_a * 1e3))

    def lookup(self, t, max_dt=0.05, wait_sec=0.005):
        deadline = time.monotonic() + max(0.0, wait_sec)
        while True:
            with self._lock:
                found = self._lookup_once(float(t), max_dt)
            if found is not None:
                return found
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.0005)


def make_cloud(header, points):
    from sensor_msgs.msg import PointCloud2, PointField
    msg = PointCloud2()
    msg.header = header
    pts = np.ascontiguousarray(points, dtype='<f4')
    msg.height = 1
    msg.width = int(pts.shape[0])
    msg.fields = [
        PointField('x', 0, PointField.FLOAT32, 1),
        PointField('y', 4, PointField.FLOAT32, 1),
        PointField('z', 8, PointField.FLOAT32, 1),
    ]
    msg.is_bigendian = False
    msg.point_step = 12
    msg.row_step = 12 * int(pts.shape[0])
    msg.is_dense = True
    msg.data = pts.tobytes()
    return msg


class Detector:
    def __init__(self, args):
        import rospy
        from std_msgs.msg import String
        from sensor_msgs.msg import PointCloud2
        self.rospy = rospy
        self.args = args
        self.run_id = args.run_id
        self.frame_id = args.frame_id
        self.output_path = Path(args.output_jsonl)
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self.ready_path = Path(args.ready_file)
        self.summary_path = Path(args.summary_file)
        self.core = DynamicCloudCore(lib_path=args.core_lib)
        self.T_imu_lidar = load_imu_lidar(args.calib_yaml)
        self.calib_sha = _sha(args.calib_yaml)
        self.prov = None
        if args.provenance:
            from utils.tmr_handshake import BagRecordProvenanceReader
            self.prov = BagRecordProvenanceReader(
                args.provenance, run_id=args.run_id, bag_sha256=args.bag_sha256)
        self.session_gate = None
        if args.source_mode == 'online':
            self.session_gate = OnlineSessionGate(
                frame_id=args.frame_id,
                max_silence_sec=args.session_max_silence)
        self.pose = PoseBuffer()
        self.gate = IngestGate(reader=self.prov, cloud_topic=args.cloud_topic,
                               source_mode=args.source_mode,
                               session_gate=self.session_gate)
        self.pending = None
        self.pending_lock = threading.Lock()
        self.stop_event = threading.Event()
        self.log_lock = threading.Lock()
        self.summary_lock = threading.Lock()
        self.last_output_mono = None
        self.last_state = None
        self.last_frame_id = self.frame_id
        self.last_header = None
        self.last_source = None
        self.counters = {
            'cloud_messages': 0, 'vio_rejected': 0, 'layout_unknown': 0,
            'lio_accepted': 0, 'source_unknown': 0, 'source_duplicate': 0,
            'pose_unknown': 0, 'processed': 0, 'confirmed_nonempty': 0,
            'confirmed_nonempty_timely': 0, 'timely': 0, 'late': 0,
            'pending_replaced': 0, 'stale_clears': 0, 'stale_drops': 0,
            'publish_errors': 0, 'core_errors': 0, 'odom_messages': 0,
            'odom_out_of_order': 0, 'session_messages': 0,
            'session_invalid': 0, 'session_switches': 0,
        }
        self.stage_ms = {'parse': [], 'pose': [], 'core': [], 'publish': [], 'total': []}
        self.last_source_key = None
        self.freshness = PublishFreshness()
        self.last_output_recv_mono_ns = None
        self.last_valid_group = None
        self.warmup = WarmupGate(WARMUP_SEC)
        self.recorder = None
        if getattr(args, 'record_dir', ''):
            self.recorder = Recorder(args.record_dir,
                                     manifest=self._recording_manifest())
        self.first_valid_header_ts = None
        self.first_valid_recv_unix = None
        self.last_valid_header_ts = None
        self.warmup_end_recv_unix = None
        self.warmup_suppressed = 0
        self.warmup_free_frames = 0
        self.warmup_rays_cast = 0
        self.warmup_ray_cells = 0
        self.warmup_clears = 0
        self.started_unix = time.time()
        self.started_mono_ns = time.monotonic_ns()
        self._log_stream = open(self.output_path, 'w')
        self.pub_conf = rospy.Publisher(args.confirmed_topic, PointCloud2, queue_size=1)
        self.pub_cand = rospy.Publisher(args.candidate_topic, PointCloud2, queue_size=1)
        self.pub_status = rospy.Publisher(args.status_topic, String, queue_size=1)
        self._worker = threading.Thread(target=self._worker_loop, name='d5-worker', daemon=True)
        self._stale = threading.Thread(target=self._stale_loop, name='d5-stale', daemon=True)
        self.sub_cloud = rospy.Subscriber(args.cloud_topic, PointCloud2, self.on_cloud,
                                          queue_size=1, buff_size=2 ** 26)
        self.sub_session = None
        if self.session_gate is not None:
            from std_msgs.msg import String as _String
            self.sub_session = rospy.Subscriber(
                args.session_topic, _String, self.on_session,
                queue_size=1, buff_size=2 ** 16)
        from nav_msgs.msg import Odometry
        self.sub_odom = rospy.Subscriber(args.odom_topic, Odometry, self.on_odom,
                                         queue_size=1, buff_size=2 ** 24)
        self._worker.start()
        self._stale.start()

    # ---- identity / pose -------------------------------------------------
    def _recording_manifest(self):
        return dict(
            run_id=self.run_id,
            frame_id=self.frame_id,
            source_mode=self.args.source_mode,
            warmup_seconds=float(self.warmup.seconds),
            detector=dict(
                pose_max_dt=float(self.args.pose_max_dt),
                pose_wait=float(self.args.pose_wait),
                session_max_silence=float(self.args.session_max_silence),
                session_topic=self.args.session_topic,
                cloud_topic=self.args.cloud_topic,
                odom_topic=self.args.odom_topic,
                confirmed_topic=self.args.confirmed_topic,
                candidate_topic=self.args.candidate_topic,
                status_topic=self.args.status_topic,
            ),
            core_config=self.core.config_dict(),
            core_lib=str(self.args.core_lib),
            core_sha256=_sha(self.args.core_lib),
            calib_yaml=str(self.args.calib_yaml),
            calib_sha256=self.calib_sha,
            bag_sha256=self.args.bag_sha256,
            provenance=self.args.provenance,
            source_time_note=('recv_unix is the original cloud receive wall time '
                              'used as obs_time by the core; header_ts is the '
                              'publication header and only drives warm-up.'),
        )

    def on_odom(self, msg):
        t_ns = time.monotonic_ns()
        p = msg.pose.pose.position
        q = msg.pose.pose.orientation
        ok = self.pose.add(float(msg.header.stamp.to_sec()),
                           (p.x, p.y, p.z), (q.x, q.y, q.z, q.w))
        with self.summary_lock:
            self.counters['odom_messages'] += 1
            if not ok:
                self.counters['odom_out_of_order'] += 1
        _ = t_ns

    def on_session(self, msg):
        if self.session_gate is None:
            return
        ok = self.session_gate.update(msg.data, time.monotonic_ns(), time.time())
        with self.summary_lock:
            self.counters['session_messages'] += 1
            if not ok:
                self.counters['session_invalid'] += 1
            else:
                self.counters['session_switches'] = self.session_gate.counts['session_switches']

    def on_cloud(self, msg):
        recv_mono_ns = time.monotonic_ns()
        recv_unix = time.time()
        self.counters['cloud_messages'] += 1
        decision = self.gate.admit(msg, recv_mono_ns=recv_mono_ns)
        stamp = decision['header_ts']
        seq = decision['header_seq']
        if not decision['admitted']:
            if self.recorder is not None:
                self.recorder.skip('gate_reject', decision, recv_unix, recv_mono_ns)
            if decision['kind'] == 'reject':
                if decision['layout'] == 'vio':
                    self.counters['vio_rejected'] += 1
                else:
                    self.counters['layout_unknown'] += 1
                self._write_log(dict(kind='reject', reason=decision['reason'],
                                     layout=decision['layout'], recv_unix=recv_unix,
                                     recv_mono_ns=recv_mono_ns,
                                     header_ts=stamp, header_seq=seq))
            elif decision['kind'] == 'duplicate':
                self.counters['source_duplicate'] += 1
                self._write_log(dict(kind='duplicate', reason=decision['reason'],
                                     source=decision['source'], recv_unix=recv_unix,
                                     recv_mono_ns=recv_mono_ns, header_ts=stamp))
            else:
                self.counters['source_unknown'] += 1
                self._emit_unknown(dict(kind='unknown', reason=decision['reason'],
                                        source=decision['source'], layout=decision['layout'],
                                        recv_unix=recv_unix, recv_mono_ns=recv_mono_ns,
                                        header_ts=stamp))
            return
        self.counters['lio_accepted'] += 1
        source = decision['source']
        layout = decision['layout']
        t_pose0 = time.monotonic_ns()
        pose = self.pose.lookup(stamp, max_dt=self.args.pose_max_dt,
                                wait_sec=self.args.pose_wait)
        pose_ms = (time.monotonic_ns() - t_pose0) / 1e6
        if pose is None:
            self.counters['pose_unknown'] += 1
            self._emit_unknown(dict(kind='unknown', reason='pose_unknown', source=source,
                                    layout=layout, recv_unix=recv_unix,
                                    recv_mono_ns=recv_mono_ns, header_ts=stamp))
            return
        origin = pose_origin(pose['R'], pose['t'], self.T_imu_lidar)
        item = dict(msg=msg, source=source, pose=pose, origin=origin,
                    recv_unix=recv_unix, recv_mono_ns=recv_mono_ns,
                    header_ts=stamp, layout=layout, pose_ms=pose_ms)
        with self.pending_lock:
            if self.pending is not None:
                self.counters['pending_replaced'] += 1
                if self.recorder is not None:
                    self.recorder.skip('pending_replaced', dict(
                        source=self.pending['source'],
                        header_ts=self.pending['header_ts'],
                        header_seq=(self.pending['source'] or {}).get('header_seq'),
                        reason='pending_replaced', replaced=self.pending['source']),
                        self.pending['recv_unix'], self.pending['recv_mono_ns'])
            self.pending = item

    # ---- processing ------------------------------------------------------
    def _worker_loop(self):
        while not self.stop_event.is_set():
            with self.pending_lock:
                item = self.pending
                self.pending = None
            if item is None:
                time.sleep(0.001)
                continue
            try:
                self._process(item)
            except Exception as exc:  # keep the node alive and record the reason
                self.counters['core_errors'] += 1
                self._write_log(dict(kind='error', reason='process_exception:%s' % exc,
                                     source=item['source'], recv_unix=item['recv_unix']))
        # drain one final item after a stop request
        with self.pending_lock:
            item = self.pending
            self.pending = None
        if item is not None:
            try:
                self._process(item)
            except Exception:
                pass

    def _process(self, item):
        t0 = time.monotonic_ns()
        t_parse0 = time.monotonic_ns()
        points = parse_xyz(item['msg'])
        t_parse1 = time.monotonic_ns()
        pose = item['pose']
        origin = item['origin']
        source = item['source']
        scan_id = source.get('bag_record_index')
        if scan_id is None:
            scan_id = int(source.get('header_seq', 0))
        state = self.warmup.update(item['header_ts'], source.get('session_id'))
        if state in ('start', 'end'):
            # Start also covers a new session; end drops cold-start votes while
            # keeping the free/occupancy history accumulated during warm-up.
            self.core.clear_dynamic()
            self.warmup_clears += 1
            if self.recorder is not None:
                self.recorder.warmup_clear(
                    state, item['header_ts'], scan_id,
                    self.warmup.elapsed(item['header_ts']))
        if state == 'start':
            self.first_valid_header_ts = float(item['header_ts'])
            self.first_valid_recv_unix = float(item['recv_unix'])
        elif state == 'end':
            self.warmup_end_recv_unix = float(item['recv_unix'])
        self.last_valid_header_ts = float(item['header_ts'])
        warmup_active = state in ('start', 'active')
        item['warmup'] = dict(
            active=warmup_active, state=state,
            elapsed_sec=self.warmup.elapsed(item['header_ts']),
            seconds=self.warmup.seconds,
            start_header_ts=self.warmup.start_header_ts,
            end_header_ts=self.warmup.end_header_ts)
        # The core call is the only heavy stage; all arrays are C-contiguous.
        t_core0 = time.monotonic_ns()
        # The online source has no bag record index; use the actual cloud
        # header sequence as the per-scan identity.  Sidecar runs keep the
        # historical record index.
        result = self.core.process(points, origin, item['recv_unix'], scan_id)
        t_core1 = time.monotonic_ns()
        stats = result['stats']
        self.counters['processed'] += 1
        if warmup_active:
            self.warmup_suppressed += 1
            self.warmup_rays_cast += int(stats.get('n_rays_cast', 0))
            self.warmup_ray_cells += int(stats.get('n_ray_cells', 0))
            if int(stats.get('n_ray_cells', 0)) > 0:
                self.warmup_free_frames += 1
        self.stage_ms['parse'].append((t_parse1 - t_parse0) / 1e6)
        self.stage_ms['pose'].append(float(item.get('pose_ms', 0.0)))
        self.stage_ms['core'].append((t_core1 - t_core0) / 1e6)
        self._publish(item, points, result, t_parse0, t_parse1, t0,
                      stage='processed', core_span=(t_core0, t_core1),
                      scan_id=scan_id)

    def _publish(self, item, points, result, t_parse0, t_parse1, t0,
                 stage='processed', core_span=None, scan_id=None):
        """Publish one processed frame.

        A valid confirmed/candidate group is armed only when the original cloud
        receive age at the decision point is <=100 ms.  A late result is
        published as an empty unknown with reason ``stale_drop``; the older
        valid group's deadline is neither extended nor refreshed.  The status
        and frame log share the same ``publish_return_mono_ns`` (return of the
        confirmed+candidate calls; the status call itself is not folded into
        the data latency).
        """
        import rospy as _rospy
        from std_msgs.msg import String
        header = item['msg'].header
        header.stamp = _rospy.Time.from_sec(float(item['header_ts']))
        header.frame_id = item['msg'].header.frame_id or self.frame_id
        self.last_frame_id = header.frame_id
        if result is None:
            conf = np.zeros((0, 3), dtype=np.float32)
            cand = np.zeros((0, 3), dtype=np.float32)
            counts = dict(n_confirmed_cells=0, n_confirmed_points=0,
                          n_candidate_cells=0, n_candidate_points=0,
                          n_unknown_cells=0, n_seeds=0)
            stats = dict()
            desired_state, desired_reason = 'unknown', 'processing'
        else:
            conf = result['confirmed_points']
            cand = result['candidate_points']
            stats = result['stats']
            counts = dict(
                n_confirmed_cells=int(stats['n_confirmed_cells']),
                n_confirmed_points=int(stats['n_confirmed_points']),
                n_candidate_cells=int(stats['n_candidate_cells']),
                n_candidate_points=int(stats['n_candidate_points']),
                n_unknown_cells=int(stats['n_unknown_cells']),
                n_seeds=int(stats['n_seeds']),
            )
            if counts['n_confirmed_cells'] > 0:
                desired_state, desired_reason = 'confirmed', 'confirmed_cells'
            elif counts['n_candidate_cells'] > 0:
                desired_state, desired_reason = 'candidate', 'candidate_only'
            else:
                desired_state, desired_reason = 'unknown', 'no_dynamic_evidence'
        raw_counts = dict(counts)
        warmup = item.get('warmup') or {}
        if result is not None and warmup.get('active'):
            # Warm-up still runs the core so free rays/occupancy accumulate,
            # but no dynamic candidate or confirmed group is released.
            conf = np.zeros((0, 3), dtype=np.float32)
            cand = np.zeros((0, 3), dtype=np.float32)
            counts = zero_counts()
            desired_state, desired_reason = 'unknown', 'warmup'

        now_before_ns = time.monotonic_ns()
        decision = decide_output(self.freshness, item['recv_mono_ns'],
                                 now_before_ns, desired_state, desired_reason,
                                 counts)
        dropped_counts = decision.get('dropped_counts')
        fresh_empty = False
        if decision['reason'] == 'stale_drop':
            self.counters['stale_drops'] += 1
            conf = np.zeros((0, 3), dtype=np.float32)
            cand = np.zeros((0, 3), dtype=np.float32)
            counts = decision['counts']
            state, reason, publish_valid = 'unknown', 'stale_drop', False
        elif decision['publish_valid']:
            state, reason, publish_valid = decision['state'], decision['reason'], True
            counts = decision['counts']
        else:
            state, reason, publish_valid = 'unknown', decision['reason'], False
            fresh_empty = True
            conf = np.zeros((0, 3), dtype=np.float32)
            cand = np.zeros((0, 3), dtype=np.float32)
            counts = decision['counts']

        conf_msg = make_cloud(header, conf)
        cand_msg = make_cloud(header, cand)
        if publish_valid:
            # Final pre-publish recheck after message construction: a result
            # that crossed 100 ms while building must not go out as valid.
            now_recheck_ns = time.monotonic_ns()
            if self.freshness.should_drop(item['recv_mono_ns'], now_recheck_ns):
                dropped_counts = dict(counts)
                self.counters['stale_drops'] += 1
                empty = np.zeros((0, 3), dtype=np.float32)
                conf_msg = make_cloud(header, empty)
                cand_msg = make_cloud(header, empty)
                counts = zero_counts()
                state, reason, publish_valid = 'unknown', 'stale_drop', False
                fresh_empty = False
        publish_call_ns = time.monotonic_ns()
        try:
            self.pub_conf.publish(conf_msg)
            self.pub_cand.publish(cand_msg)
            publish_return_ns = time.monotonic_ns()
            publish_unix = time.time()
            latency_ms = (publish_return_ns - item['recv_mono_ns']) / 1e6
            timely = latency_ms <= 100.0
            status = dict(
                schema=STATUS_SCHEMA, run_id=self.run_id, frame_id=header.frame_id,
                state=state, reason=reason, counts=counts,
                source=item['source'],
                pose=dict(method=item['pose']['method'],
                          dt_before_ms=item['pose']['dt_before_ms'],
                          dt_after_ms=item['pose']['dt_after_ms'],
                          origin=[float(v) for v in item['origin']]),
                recv_unix=item['recv_unix'], recv_mono_ns=item['recv_mono_ns'],
                header_ts=item['header_ts'],
                publish_call_mono_ns=publish_call_ns,
                publish_return_mono_ns=publish_return_ns,
                publish_unix=publish_unix,
                latency_ms=latency_ms, timely=timely, stage=stage,
                cleanup_schema='tmr-d6-cleanup-v1',
                cleanup_voxel_size=float(self.core.config.voxel_size),
                cleanup_cells=(
                    result['confirmed_cells'].astype('int64').tolist()
                    if (publish_valid and state == 'confirmed' and result is not None)
                    else []),
                warmup_active=bool(warmup.get('active')),
                warmup_elapsed_sec=warmup.get('elapsed_sec'),
            )
            if dropped_counts is not None:
                status['dropped_counts'] = dropped_counts
            status_call_ns = time.monotonic_ns()
            status['status_publish_call_mono_ns'] = status_call_ns
            self.pub_status.publish(String(data=json.dumps(status, sort_keys=True)))
            status_return_ns = time.monotonic_ns()
        except Exception:
            self.counters['publish_errors'] += 1
            raise

        if publish_valid and timely:
            group = dict(source=item['source'], recv_unix=item['recv_unix'],
                         recv_mono_ns=item['recv_mono_ns'],
                         header_ts=item['header_ts'], frame_id=header.frame_id,
                         state=state, latency_ms=latency_ms)
            self.freshness.arm(group)
            self.last_valid_group = dict(group)
            self.last_output_recv_mono_ns = item['recv_mono_ns']
        elif fresh_empty and timely:
            # A fresh empty output supersedes an older valid group; the stale
            # timer must not keep that older group alive.
            self.freshness.disarm()
            self.last_valid_group = None
            self.last_output_recv_mono_ns = None
        # stale_drop: leave an older armed group untouched (its own recv+100 ms
        # deadline remains in force).

        self.last_output_mono = publish_return_ns
        self.last_state = state
        if result is not None:
            if publish_valid and state == 'confirmed':
                self.counters['confirmed_nonempty'] += 1
                if timely:
                    self.counters['confirmed_nonempty_timely'] += 1
            if timely:
                self.counters['timely'] += 1
            else:
                self.counters['late'] += 1
        timings = dict(
            parse_ms=(t_parse1 - t_parse0) / 1e6,
            pose_ms=float(item.get('pose_ms', 0.0)),
            core_ms=(0.0 if core_span is None else (core_span[1] - core_span[0]) / 1e6),
            ray_ms=float(stats.get('ray_ms', 0.0)),
            candidate_ms=float(stats.get('candidate_ms', 0.0)),
            confirm_ms=float(stats.get('confirm_ms', 0.0)),
            publish_ms=(publish_return_ns - publish_call_ns) / 1e6,
            total_ms=(publish_return_ns - item['recv_mono_ns']) / 1e6,
        )
        self.stage_ms['publish'].append(timings['publish_ms'])
        self.stage_ms['total'].append(timings['total_ms'])
        log = dict(
            schema=FRAME_SCHEMA, kind='frame', run_id=self.run_id,
            frame_id=header.frame_id, source=item['source'],
            state=state, reason=reason, counts=counts,
            pose=dict(method=item['pose']['method'],
                      dt_before_ms=item['pose']['dt_before_ms'],
                      dt_after_ms=item['pose']['dt_after_ms'],
                      origin=[float(v) for v in item['origin']]),
            recv_unix=item['recv_unix'], recv_mono_ns=item['recv_mono_ns'],
            header_ts=item['header_ts'],
            publish_call_mono_ns=publish_call_ns,
            publish_return_mono_ns=publish_return_ns,
            status_publish_call_mono_ns=status_call_ns,
            status_publish_return_mono_ns=status_return_ns,
            publish_unix=publish_unix,
            latency_ms=latency_ms, timely=timely,
            score_effective=publish_valid,
            timings=timings,
            core={k: stats.get(k) for k in (
                'n_input_points', 'n_roi_points', 'n_seeds', 'n_candidate_cells',
                'n_confirmed_cells', 'n_candidate_points', 'n_confirmed_points',
                'n_unknown_cells', 'n_revoked', 'n_revoked_frame', 'n_evicted',
                'n_tracked_cells', 'n_occupied_cells', 'n_high_conf_free_cells',
                'n_rays_cast', 'n_ray_cells',
            )},
            confirmed_points=np.round(conf, 4).tolist(),
            candidate_points=np.round(cand, 4).tolist(),
            warmup=warmup,
        )
        if warmup.get('active'):
            log['warmup_core_counts'] = raw_counts
        if dropped_counts is not None:
            log['dropped_counts'] = dropped_counts
        self._write_log(log)
        if self.recorder is not None:
            published_cells = (result['confirmed_cells']
                               if (publish_valid and state == 'confirmed')
                               else [])
            self.recorder.frame(
                points=points, source=item['source'],
                scan_id=(int(scan_id) if scan_id is not None
                         else int(item['source'].get('header_seq', 0))),
                header_ts=item['header_ts'], origin=item['origin'],
                pose=dict(method=item['pose']['method'],
                          dt_before_ms=item['pose']['dt_before_ms'],
                          dt_after_ms=item['pose']['dt_after_ms']),
                recv_unix=item['recv_unix'], recv_mono_ns=item['recv_mono_ns'],
                warmup=warmup,
                core_stats=log['core'],
                core_confirmed_cells=result['confirmed_cells'],
                core_candidate_cells=result['candidate_cells'],
                published_state=state, published_reason=reason,
                published_valid=publish_valid,
                published_counts=counts,
                published_confirmed_cells=published_cells,
                published_timely=bool(timely),
                n_published_confirmed_points=len(conf),
            )

    def _emit_unknown(self, record):
        """One unknown/clear status for a rejected or unpaired LIO scan.

        This is a fresh unknown for the current scan; it never touches the
        freshness gate of an older valid group.  Status and log share the same
        call/return timestamps and the original source/recv/header identity.
        """
        import rospy as _rospy
        from std_msgs.msg import String
        header = _rospy.Header()
        if record.get('header_ts') is not None:
            header.stamp = _rospy.Time.from_sec(float(record['header_ts']))
        else:
            header.stamp = _rospy.Time.now()
        header.frame_id = record.get('frame_id') or self.frame_id
        self.last_frame_id = header.frame_id
        publish_call_ns = time.monotonic_ns()
        try:
            self.pub_conf.publish(make_cloud(header, np.zeros((0, 3), dtype=np.float32)))
            self.pub_cand.publish(make_cloud(header, np.zeros((0, 3), dtype=np.float32)))
            publish_return_ns = time.monotonic_ns()
            recv_ns = record.get('recv_mono_ns')
            latency_ms = (None if recv_ns is None
                          else (publish_return_ns - int(recv_ns)) / 1e6)
            status = dict(
                schema=STATUS_SCHEMA, run_id=self.run_id, frame_id=header.frame_id,
                state='unknown', reason=record.get('reason', 'unknown'),
                counts=dict(n_confirmed_cells=0, n_confirmed_points=0,
                            n_candidate_cells=0, n_candidate_points=0,
                            n_unknown_cells=0, n_seeds=0),
                source=record.get('source'),
                recv_unix=record.get('recv_unix'), recv_mono_ns=recv_ns,
                header_ts=record.get('header_ts'),
                publish_call_mono_ns=publish_call_ns,
                publish_return_mono_ns=publish_return_ns,
                publish_unix=time.time(),
                latency_ms=latency_ms,
                timely=bool(latency_ms is not None and latency_ms <= 100.0),
                stage='unknown',
                cleanup_schema='tmr-d6-cleanup-v1',
                cleanup_voxel_size=float(self.core.config.voxel_size),
                cleanup_cells=[],
            )
            status_call_ns = time.monotonic_ns()
            status['status_publish_call_mono_ns'] = status_call_ns
            self.pub_status.publish(String(data=json.dumps(status, sort_keys=True)))
            status_return_ns = time.monotonic_ns()
            record.update(dict(publish_call_mono_ns=status['publish_call_mono_ns'],
                               publish_return_mono_ns=status['publish_return_mono_ns'],
                               status_publish_call_mono_ns=status_call_ns,
                               status_publish_return_mono_ns=status_return_ns,
                               publish_unix=status['publish_unix'],
                               latency_ms=status['latency_ms'],
                               timely=status['timely'],
                               header_ts=status['header_ts'],
                               source=status['source'],
                               recv_unix=status['recv_unix'],
                               recv_mono_ns=status['recv_mono_ns']))
        except Exception:
            self.counters['publish_errors'] += 1
        self.last_state = 'unknown'
        record.setdefault('run_id', self.run_id)
        record.setdefault('frame_id', self.frame_id)
        self._write_log(record)

    def _stale_loop(self):
        """Clear an old valid group at its ORIGINAL recv +100 ms, once."""
        import rospy as _rospy
        from std_msgs.msg import String
        while not self.stop_event.is_set():
            time.sleep(0.005)
            group = self.freshness.expired_group(time.monotonic_ns())
            if group is None:
                continue
            header = _rospy.Header()
            header.stamp = _rospy.Time.from_sec(float(group['header_ts']))
            header.frame_id = group.get('frame_id') or self.last_frame_id
            publish_call_ns = time.monotonic_ns()
            try:
                self.pub_conf.publish(make_cloud(header, np.zeros((0, 3), dtype=np.float32)))
                self.pub_cand.publish(make_cloud(header, np.zeros((0, 3), dtype=np.float32)))
                publish_return_ns = time.monotonic_ns()
                latency_ms = (publish_return_ns - int(group['recv_mono_ns'])) / 1e6
                status = dict(
                    schema=STATUS_SCHEMA, run_id=self.run_id,
                    frame_id=header.frame_id, state='unknown',
                    reason='stale_output', counts=dict(
                        n_confirmed_cells=0, n_confirmed_points=0,
                        n_candidate_cells=0, n_candidate_points=0,
                        n_unknown_cells=0, n_seeds=0),
                    source=group.get('source'),
                    recv_unix=group.get('recv_unix'),
                    recv_mono_ns=group.get('recv_mono_ns'),
                    header_ts=group.get('header_ts'),
                    publish_call_mono_ns=publish_call_ns,
                    publish_return_mono_ns=publish_return_ns,
                    publish_unix=time.time(),
                    latency_ms=latency_ms, timely=False,
                    stale_age_ms=latency_ms, stage='stale_clear',
                    cleanup_schema='tmr-d6-cleanup-v1',
                    cleanup_voxel_size=float(self.core.config.voxel_size),
                    cleanup_cells=[],
                )
                status_call_ns = time.monotonic_ns()
                status['status_publish_call_mono_ns'] = status_call_ns
                self.pub_status.publish(String(data=json.dumps(status, sort_keys=True)))
                status_return_ns = time.monotonic_ns()
                self.counters['stale_clears'] += 1
                self.last_output_mono = publish_return_ns
                self.last_state = 'unknown'
                self._write_log(dict(status, kind='stale_clear',
                                     status_publish_call_mono_ns=status_call_ns,
                                     status_publish_return_mono_ns=status_return_ns))
            except Exception:
                self.counters['publish_errors'] += 1
                self._write_log(dict(kind='stale_clear', reason='stale_output',
                                     stale_age_ms=(time.monotonic_ns() - int(group['recv_mono_ns'])) / 1e6,
                                     run_id=self.run_id, frame_id=header.frame_id,
                                     source=group.get('source'),
                                     recv_unix=group.get('recv_unix'),
                                     recv_mono_ns=group.get('recv_mono_ns'),
                                     header_ts=group.get('header_ts'),
                                     publish_call_mono_ns=publish_call_ns,
                                     publish_return_mono_ns=time.monotonic_ns(),
                                     publish_unix=time.time(), latency_ms=None,
                                     timely=False))
            self.last_valid_group = None
            self.last_output_recv_mono_ns = None

    # ---- logging / lifecycle --------------------------------------------
    def _write_log(self, record):
        with self.log_lock:
            self._log_stream.write(json.dumps(record, sort_keys=True) + '\n')
            self._log_stream.flush()

    def write_ready(self):
        payload = dict(
            schema='tmr-d5-node-ready-v1', run_id=self.run_id, pid=os.getpid(),
            started_unix=self.started_unix, started_mono_ns=self.started_mono_ns,
            cloud_topic=self.args.cloud_topic, odom_topic=self.args.odom_topic,
            confirmed_topic=self.args.confirmed_topic,
            candidate_topic=self.args.candidate_topic, status_topic=self.args.status_topic,
            core_lib=str(self.args.core_lib), core_sha256=_sha(self.args.core_lib),
            calib_yaml=str(self.args.calib_yaml), calib_sha256=self.calib_sha,
            bag_sha256=self.args.bag_sha256, provenance=self.args.provenance,
            pose_max_dt=self.args.pose_max_dt, pose_wait=self.args.pose_wait,
            frame_id=self.frame_id, source_mode=self.args.source_mode,
            session_topic=self.args.session_topic,
            session_max_silence=self.args.session_max_silence,
            record_dir=(None if self.recorder is None
                        else str(self.recorder.directory)),
            record_manifest=(None if self.recorder is None
                             else str(self.recorder.directory / 'manifest.json')),
        )
        tmp = self.ready_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
        tmp.replace(self.ready_path)
        return payload

    def summary(self):
        def q(values, p):
            vals = sorted(values)
            if not vals:
                return None
            k = (len(vals) - 1) * p
            lo = int(math.floor(k)); hi = min(lo + 1, len(vals) - 1)
            return vals[lo] + (vals[hi] - vals[lo]) * (k - lo)
        prov_summary = self.prov.summary() if self.prov is not None else None
        return dict(
            schema=SUMMARY_SCHEMA, run_id=self.run_id, pid=os.getpid(),
            started_unix=self.started_unix, stopped_unix=time.time(),
            counters=dict(self.counters),
            stage_ms={k: dict(n=len(v), p50=q(v, .5), p95=q(v, .95),
                              max=(None if not v else max(v))) for k, v in self.stage_ms.items()},
            provenance=prov_summary,
            core_lib=str(self.args.core_lib), core_sha256=_sha(self.args.core_lib),
            calib_sha256=self.calib_sha, bag_sha256=self.args.bag_sha256,
            source_mode=self.args.source_mode,
            session_topic=self.args.session_topic,
            warmup=dict(
                seconds=self.warmup.seconds,
                session_id=self.warmup.session_id,
                start_header_ts=self.warmup.start_header_ts,
                end_header_ts=self.warmup.end_header_ts,
                first_valid_header_ts=self.first_valid_header_ts,
                first_valid_recv_unix=self.first_valid_recv_unix,
                last_valid_header_ts=self.last_valid_header_ts,
                end_recv_unix=self.warmup_end_recv_unix,
                observed_frames=self.warmup.frames,
                suppressed_frames=self.warmup_suppressed,
                free_frames=self.warmup_free_frames,
                rays_cast=self.warmup_rays_cast,
                ray_cells=self.warmup_ray_cells,
                clears=self.warmup_clears,
                active=self.warmup.active,
                end_condition='header_ts - start_header_ts >= %.3f s'
                % self.warmup.seconds,
                start_condition='first admitted LIO scan with resolved pose',
            ),
            session=(None if self.session_gate is None else dict(
                counts=self.session_gate.counts,
                active=(None if self.session_gate.session is None else
                        dict(self.session_gate.session)))),
            output_jsonl=str(self.output_path),
        )

    def shutdown(self):
        self.stop_event.set()
        if self.recorder is not None:
            # Recording only: let the worker finish the drained scan before the
            # append-only files are closed.  The default (no recorder) path is
            # unchanged.
            self._worker.join(timeout=2.0)
        try:
            with open(self.output_path, 'a') as stream:
                stream.write(json.dumps(dict(kind='node_stop', run_id=self.run_id,
                                             stopped_unix=time.time())) + '\n')
        except OSError:
            pass
        self._log_stream.close()
        summary = self.summary()
        self.summary_path.parent.mkdir(parents=True, exist_ok=True)
        self.summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
        if self.recorder is not None:
            self.recorder.close(summary=summary)
        self.core.close()
        return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-id', required=True)
    ap.add_argument('--core-lib', required=True)
    ap.add_argument('--calib-yaml', required=True)
    ap.add_argument('--provenance', default='')
    ap.add_argument('--bag-sha256', default='')
    ap.add_argument('--source-mode', choices=('sidecar', 'online'),
                    default='sidecar')
    ap.add_argument('--session-topic', default='/slam_livo_map_session')
    ap.add_argument('--session-max-silence', type=float, default=5.0)
    ap.add_argument('--output-jsonl', required=True)
    ap.add_argument('--summary-file', required=True)
    ap.add_argument('--ready-file', required=True)
    ap.add_argument('--cloud-topic', default='/cloud_registered')
    ap.add_argument('--odom-topic', default='/aft_mapped_to_init')
    ap.add_argument('--confirmed-topic', default='/slam_dyn_cloud/confirmed')
    ap.add_argument('--candidate-topic', default='/slam_dyn_cloud/candidate')
    ap.add_argument('--status-topic', default='/slam_dyn_cloud/status')
    ap.add_argument('--frame-id', default='camera_init')
    ap.add_argument('--pose-max-dt', type=float, default=0.05)
    ap.add_argument('--pose-wait', type=float, default=0.005)
    ap.add_argument('--record-dir', default='',
                    help='optional recording directory; disabled when empty')
    args = ap.parse_args()
    import rospy
    rospy.init_node('tm_dynamic_cloud_d5', anonymous=False)
    detector = Detector(args)
    payload = detector.write_ready()
    rospy.loginfo('[D5] ready %s', json.dumps(payload, sort_keys=True))
    try:
        rospy.spin()
    finally:
        summary = detector.shutdown()
        print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
