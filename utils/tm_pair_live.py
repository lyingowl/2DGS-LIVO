"""PAIR-LIVE-1: production receive/pair provenance for the real ROS bridge.

This module is deliberately free of torch and of any training provider.  It
records *what the production ApproximateTimeSynchronizer actually selected* and
leaves the sensor message, its payload, header stamp and sequence untouched.

Two independent facts are kept separate:

* **runtime selection** -- the concrete Python message objects that the live
  ``sync_callback`` received, identified by a monotonically increasing run-local
  receive id and by a payload digest.
* **source-record identity** -- which record(s) in the frozen bag could have
  produced that payload.  Matching is done on
  ``topic + header stamp + payload fingerprint``.  A single header can map to
  several records (including byte-identical duplicates); those stay as a
  candidate set and are marked non-unique.  This module never guesses a
  ``record_index`` from arrival order and never picks the first/last candidate.

The bridge keeps only bounded metadata for recent message objects (default
4096 entries per channel).  No image array, torch tensor or device buffer is
retained.  Everything written by the recorder is CPU JSONL.
"""
from __future__ import annotations

from collections import Counter, OrderedDict
import atexit
import hashlib
import io
import json
import math
import os
from pathlib import Path
import threading
import time

import numpy as np

from utils.image_identity import image_md5_uint8, ros_image_to_rgb

SCHEMA_RECEIVE = 'tmr-pair-live-receive-v1'
SCHEMA_PAIR = 'tmr-pair-live-pair-v1'
SCHEMA_DECISION = 'tmr-pair-live-decision-v1'
SCHEMA_SUMMARY = 'tmr-pair-live-summary-v1'
SCHEMA_BAG_INDEX = 'tmr-pair-live-bag-index-v1'
DEFAULT_CACHE_PER_CHANNEL = 4096


def header_parts(msg):
    """Exact ROS header stamp as (sec, nsec, float, nanosecond key)."""
    stamp = msg.header.stamp
    sec = int(stamp.secs)
    nsec = int(stamp.nsecs)
    return sec, nsec, float(stamp.to_sec()), sec * 10**9 + nsec


def header_seq(msg):
    try:
        return int(msg.header.seq)
    except (AttributeError, TypeError, ValueError):
        return -1


def frame_id(msg):
    try:
        return str(msg.header.frame_id)
    except AttributeError:
        return ''


def child_frame_id(msg):
    try:
        return str(msg.child_frame_id)
    except AttributeError:
        return ''


def _odom_canonical_bytes(msg, *, ignore_header_seq=False):
    """Deterministic bytes for a nav_msgs/Odometry payload.

    ``genpy`` re-serialisation is used when available.  The fallback enumerates
    every field that can affect the derived pose so two different poses can
    never share a digest.  The message is only read, never modified.
    """
    serializer = getattr(msg, 'serialize', None)
    if serializer is not None:
        try:
            target = msg
            if ignore_header_seq:
                import copy
                target = copy.deepcopy(msg)
                target.header.seq = 0
            buffer = io.BytesIO()
            target.serialize(buffer)
            return buffer.getvalue()
        except Exception:
            pass
    pose = msg.pose.pose
    twist = msg.twist.twist
    pose_cov = list(getattr(pose, 'covariance', []) or [])
    twist_cov = list(getattr(twist, 'covariance', []) or [])
    values = [
        header_parts(msg)[0], header_parts(msg)[1],
        0 if ignore_header_seq else header_seq(msg), frame_id(msg),
        child_frame_id(msg),
        pose.position.x, pose.position.y, pose.position.z,
        pose.orientation.x, pose.orientation.y, pose.orientation.z, pose.orientation.w,
        pose_cov,
        twist.linear.x, twist.linear.y, twist.linear.z,
        twist.angular.x, twist.angular.y, twist.angular.z,
        twist_cov,
    ]
    return json.dumps(['nav_msgs/Odometry', values],
                      separators=(',', ':'), allow_nan=True).encode('utf-8')


def payload_bytes(kind, msg):
    """Serialized payload used for the source fingerprint.

    RGB: the declared pixel payload (``msg.data``), exactly the bytes the
    production converter reads.  Odom: deterministic message serialization.
    """
    kind = str(kind)
    if kind == 'rgb':
        return bytes(msg.data)
    if kind == 'odom':
        return _odom_canonical_bytes(msg)
    raise ValueError('unsupported pair-live channel kind: %r' % (kind,))


def payload_fingerprint(kind, msg):
    raw = payload_bytes(kind, msg)
    return dict(
        payload_bytes=len(raw),
        payload_md5=hashlib.md5(raw).hexdigest(),
        payload_sha256=hashlib.sha256(raw).hexdigest(),
    )


def normalized_payload_fingerprint(kind, msg):
    """Compact normalized fingerprint for a future source-chain comparison.

    The only normalization is header.seq for odom, which the publisher path can
    change without changing the pose.  Original payload hashes remain stored;
    this value never replaces them.
    """
    if str(kind) != 'odom':
        return None
    raw = _odom_canonical_bytes(msg, ignore_header_seq=True)
    return dict(
        payload_bytes_normalized=len(raw),
        payload_sha256_normalized=hashlib.sha256(raw).hexdigest(),
        normalization='header_seq_ignored',
        normalization_version='odom-full-v2',
    )


def resolve_output_path(path, model_path):
    """Resolve a PAIR-LIVE output path exactly once (absolute or relative)."""
    candidate = Path(str(path)).expanduser()
    if candidate.is_absolute():
        return str(candidate)
    return str(Path(str(model_path)) / candidate)


def _message_metadata(kind, msg):
    sec, nsec, stamp_float, header_nsec = header_parts(msg)
    meta = dict(
        kind=str(kind),
        header_sec=sec,
        header_nsec=nsec,
        header_time_sec=stamp_float,
        header_nsec_key=header_nsec,
        header_seq=header_seq(msg),
        frame_id=frame_id(msg),
    )
    if kind == 'rgb':
        meta.update(
            width=int(msg.width),
            height=int(msg.height),
            encoding=str(msg.encoding),
            step=int(getattr(msg, 'step', 0) or 0),
        )
    return meta


def bag_lookup_key(kind, header_nsec_key, payload_sha256):
    return '%s|%d|%s' % (str(kind), int(header_nsec_key), str(payload_sha256))


def _json_safe(value):
    """Convert non-finite floats to None so an evidence row is never dropped."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, np.generic):
        return _json_safe(value.item())
    return value


class BagSourceIndex:
    """Read-only sidecar built by ``scripts/tm_pair_live_bag_index.py``.

    The key is ``kind|header_nsec|payload_sha256``.  The value is a sorted list
    of bag record indices.  More than one index is a legitimate equivalence
    class (byte-identical messages published more than once), not an error.
    """

    def __init__(self, payload):
        if payload.get('schema') != SCHEMA_BAG_INDEX:
            raise ValueError('unexpected pair-live bag index schema: %r'
                             % payload.get('schema'))
        self.payload = payload
        self.bag_path = str(payload.get('bag', {}).get('path', ''))
        self.bag_sha256 = str(payload.get('bag', {}).get('sha256', ''))
        self.source_path = None
        self.source_sha256 = None
        self.lookup = payload.get('lookup') or {}
        self.lookup_normalized = payload.get('lookup_normalized') or {}
        self.normalized_version = payload.get('normalized_version')
        self.records = {int(row['record_index']): row
                        for row in payload.get('records') or []}

    @classmethod
    def load(cls, path, expected_bag_sha256=None):
        path = Path(path)
        payload = json.loads(path.read_text())
        index = cls(payload)
        index.source_path = str(path.resolve())
        index.source_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        if (expected_bag_sha256
                and index.bag_sha256
                and index.bag_sha256 != expected_bag_sha256):
            raise ValueError('bag index SHA256 mismatch: %s != %s'
                             % (index.bag_sha256, expected_bag_sha256))
        return index

    def describe(self, kind, header_nsec_key, payload_sha256,
                 normalized_payload_sha256=None):
        key = bag_lookup_key(kind, header_nsec_key, payload_sha256)
        candidates = [int(v) for v in (self.lookup.get(key) or [])]
        normalization = None
        if not candidates and normalized_payload_sha256:
            if (not getattr(self, 'lookup_normalized', None)
                    or not getattr(self, 'normalized_version', None)):
                return dict(
                    status='unknown_old_index',
                    candidate_record_indices=[],
                    source_record_unique=False,
                    equivalence='unknown',
                    match_protocol='normalized_full_odom_v2',
                    normalization='header_seq_ignored',
                    reason='index lacks normalized_version/lookup_normalized',
                )
            normalized = getattr(self, 'lookup_normalized', {})
            nkey = '%s|%d|%s' % (str(kind), int(header_nsec_key),
                                 str(normalized_payload_sha256))
            candidates = [int(v) for v in (normalized.get(nkey) or [])]
            if candidates:
                normalization = 'header_seq_ignored'
        if not candidates:
            return dict(
                status='unknown_no_bag_record',
                candidate_record_indices=[],
                source_record_unique=False,
                equivalence='unknown',
            )
        if len(candidates) == 1:
            status = ('normalized_header_seq_match' if normalization
                      else 'unique')
            equivalence = ('normalized_payload' if normalization else 'unique')
        else:
            status = 'duplicate_payload_candidates'
            equivalence = ('normalized_payload_equivalence_class' if normalization
                           else 'identical_payload_equivalence_class')
        return dict(
            status=status,
            candidate_record_indices=candidates,
            candidate_records=[self.records.get(i) for i in candidates],
            source_record_unique=(len(candidates) == 1 and normalization is None),
            equivalence=equivalence,
            lookup_key=key,
            normalization=normalization,
            match_protocol=('normalized_full_odom_v2' if normalization else 'raw_exact'),
        )


def _effective_intrinsics(intrinsics, image_width, image_height):
    """Scale the provider calibration to the observed image exactly as
    ``scene._keyframe_to_camera`` does.  Values are evidence, not a new rule."""
    if not intrinsics:
        return None
    width = int(intrinsics['width'])
    height = int(intrinsics['height'])
    sx = float(image_width) / float(width) if width > 0 else 1.0
    sy = float(image_height) / float(height) if height > 0 else 1.0
    return dict(
        source='provider_calibration_scaled_to_image',
        calib_width=width,
        calib_height=height,
        calib_fx=float(intrinsics['fx']),
        calib_fy=float(intrinsics['fy']),
        calib_cx=float(intrinsics['cx']),
        calib_cy=float(intrinsics['cy']),
        sx=sx,
        sy=sy,
        fx=float(intrinsics['fx']) * sx,
        fy=float(intrinsics['fy']) * sy,
        cx=float(intrinsics['cx']) * sx,
        cy=float(intrinsics['cy']) * sy,
        image_width=int(image_width),
        image_height=int(image_height),
    )


def camera_pose_from_w2c(w2c):
    w2c = np.asarray(w2c, dtype=np.float64)
    R = w2c[:3, :3].T
    T = w2c[:3, 3]
    return R.tolist(), T.tolist()


def _odom_pose_fields(msg):
    p = msg.pose.pose.position
    q = msg.pose.pose.orientation
    return dict(
        position_xyz=[float(p.x), float(p.y), float(p.z)],
        quaternion_xyzw=[float(q.x), float(q.y), float(q.z), float(q.w)],
    )


class PairLiveRecorder:
    """Bounded, thread-safe receive tap plus CPU pair/decision JSONL."""

    def __init__(self, path, bag_index=None, run_id='', intrinsics=None,
                 T_lidar_camera=None, pose_chain='lidar_legacy', T_imu_lidar=None,
                 cache_per_channel=DEFAULT_CACHE_PER_CHANNEL,
                 conflict_map_max=DEFAULT_CACHE_PER_CHANNEL,
                 clock=time.monotonic_ns, require_new_file=True):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if require_new_file and self.path.exists() and self.path.stat().st_size:
            raise FileExistsError('pair-live record already exists: %s' % self.path)
        self.run_id = str(run_id or self.path.stem)
        self.bag_index = bag_index
        self.intrinsics = dict(intrinsics) if intrinsics else None
        self.T_lidar_camera = (None if T_lidar_camera is None
                               else np.asarray(T_lidar_camera, dtype=np.float64))
        self.T_imu_lidar = (None if T_imu_lidar is None
                            else np.asarray(T_imu_lidar, dtype=np.float64))
        self.pose_chain = str(pose_chain)
        self.cache_per_channel = max(1, int(cache_per_channel))
        self.conflict_map_max = max(1, int(conflict_map_max))
        self.clock = clock
        self._lock = threading.RLock()
        self._write_lock = threading.Lock()
        self._file = open(self.path, 'a', encoding='utf-8', buffering=1)
        self._closed = False
        self._next_id = 0
        self._pair_seq = 0
        self._by_kind = {'rgb': OrderedDict(), 'odom': OrderedDict()}
        self._stats = Counter()
        self._stats['evidence_valid'] = True
        self._runtime_odom_by_image = OrderedDict()
        self._token_reuse_events = []
        self._write_jsonl(dict(
            schema='tmr-pair-live-meta-v1',
            run_id=self.run_id,
            recorder_path=str(self.path),
            cache_per_channel=self.cache_per_channel,
            conflict_map_max=self.conflict_map_max,
            bag_path=(None if bag_index is None
                      else getattr(bag_index, 'bag_path', None)),
            bag_sha256=(None if bag_index is None
                        else getattr(bag_index, 'bag_sha256', None)),
            bag_index_source_path=(None if bag_index is None
                                   else getattr(bag_index, 'source_path', None)),
            bag_index_sha256=(None if bag_index is None
                              else getattr(bag_index, 'source_sha256', None)),
            T_lidar_camera=(None if self.T_lidar_camera is None
                            else self.T_lidar_camera.tolist()),
            T_imu_lidar=(None if self.T_imu_lidar is None
                         else self.T_imu_lidar.tolist()),
            pose_chain=self.pose_chain,
            intrinsics=self.intrinsics,
            semantics=('runtime receive ids are run-local; source record indices '
                       'are matched by topic+header+payload fingerprint, never by '
                       'arrival order or a same-header guess'),
        ))
        atexit.register(self.close)

    # ── receive tap ────────────────────────────────────────────────────────
    def observe(self, kind, msg):
        kind = str(kind)
        if kind not in self._by_kind:
            raise ValueError('unsupported pair-live channel kind: %r' % (kind,))
        start = time.perf_counter_ns()
        fingerprint = payload_fingerprint(kind, msg)
        normalized = normalized_payload_fingerprint(kind, msg)
        if normalized:
            fingerprint.update(normalized)
        meta = _message_metadata(kind, msg)
        with self._lock:
            if self._closed:
                self._stats['observe_after_close'] += 1
                return None
            runtime_id = self._next_id
            self._next_id += 1
            record = dict(
                schema=SCHEMA_RECEIVE,
                runtime_recv_id=int(runtime_id),
                topic=kind,
                receive_monotonic_ns=int(self.clock()),
                **meta,
                **fingerprint,
            )
            channel = self._by_kind[kind]
            token = id(msg)
            if token in channel:
                # Python reused a live object id before its previous message was
                # selected or evicted.  The old association is unknowable; count
                # it and retain only compact receive ids/state, never payloads.
                previous = channel[token]
                self._stats['token_reused_' + kind] += 1
                self._stats['token_reused_total'] += 1
                self._token_reuse_events.append(dict(
                    kind=kind, runtime_recv_id=int(runtime_id),
                    previous_runtime_recv_id=previous.get('runtime_recv_id'),
                    previous_header_nsec_key=previous.get('header_nsec_key'),
                    new_header_nsec_key=meta.get('header_nsec_key'),
                    previous_state='cache_unselected_or_unevicted'))
                if len(self._token_reuse_events) > 64:
                    self._token_reuse_events = self._token_reuse_events[-64:]
            channel[token] = record
            while len(channel) > self.cache_per_channel:
                channel.popitem(last=False)
                self._stats['evicted_' + kind] += 1
                self._stats['evicted_total'] += 1
            self._stats['received_' + kind] += 1
            self._stats['received_total'] += 1
            elapsed_us = (time.perf_counter_ns() - start) // 1000
            self._stats['observe_us_last'] = elapsed_us
            self._stats['observe_us_total'] += elapsed_us
        return record

    def _take(self, kind, msg):
        with self._lock:
            record = self._by_kind[kind].pop(id(msg), None)
            if record is None:
                self._stats['unknown_' + kind] += 1
                self._stats['unknown_total'] += 1
            return record

    def cache_sizes(self):
        with self._lock:
            return {kind: len(channel) for kind, channel in self._by_kind.items()}

    # ── pair record ────────────────────────────────────────────────────────
    def record_pair(self, img_msg, odom_msg, image_rgb, w2c,
                    chosen_ts=None, recv_ts=None, time_mode='header'):
        """Called from the actual ``sync_callback`` before enqueue/low-motion.

        Returns the run-local pair id that follows the frame into the provider.
        Missing receive taps are recorded as ``unknown``; no runtime id is
        invented and no source record is guessed.
        """
        start = time.perf_counter_ns()
        rgb_record = self._take('rgb', img_msg)
        odom_record = self._take('odom', odom_msg)
        w2c_arr = np.asarray(w2c, dtype=np.float64)
        R, T = camera_pose_from_w2c(w2c_arr)
        with self._lock:
            self._pair_seq += 1
            pair_seq = self._pair_seq
        pair_id = '%s:pair:%08d' % (self.run_id, pair_seq)

        selected = {}
        for kind, record, msg in (('rgb', rgb_record, img_msg),
                                  ('odom', odom_record, odom_msg)):
            if record is None:
                selected[kind] = dict(
                    runtime_recv_id=None,
                    receive_monotonic_ns=None,
                    runtime_object_present=False,
                    source=dict(status='unknown_missing_receive_tap',
                                candidate_record_indices=[],
                                source_record_unique=False,
                                equivalence='unknown'),
                )
                continue
            source = dict(status='index_not_configured',
                          candidate_record_indices=[],
                          source_record_unique=False,
                          equivalence='unknown')
            if self.bag_index is not None:
                source = self.bag_index.describe(
                    kind, record['header_nsec_key'], record['payload_sha256'],
                    normalized_payload_sha256=record.get('payload_sha256_normalized'))
            entry = dict(record)
            entry.update(runtime_object_present=True, source=source)
            selected[kind] = entry

        conflict = False
        prior_odom_payload = None
        if rgb_record is not None and odom_record is not None:
            image_key = rgb_record['payload_sha256']
            odom_key = odom_record['payload_sha256']
            with self._lock:
                seen = self._runtime_odom_by_image.get(image_key)
                if seen is None:
                    seen = set()
                    self._runtime_odom_by_image[image_key] = seen
                    while len(self._runtime_odom_by_image) > self.conflict_map_max:
                        self._runtime_odom_by_image.popitem(last=False)
                        self._stats['conflict_map_evicted'] += 1
                else:
                    self._runtime_odom_by_image.move_to_end(image_key)
                conflict = bool(seen and odom_key not in seen)
                if conflict:
                    prior_odom_payload = sorted(seen)[0]
                seen.add(odom_key)
                self._stats['runtime_odom_conflicts'] += int(conflict)
            selected['runtime_odom_conflict'] = bool(conflict)
            selected['prior_odom_payload_sha256'] = prior_odom_payload
        else:
            selected['runtime_odom_conflict'] = None
            selected['prior_odom_payload_sha256'] = None

        image_asset = None
        if rgb_record is not None:
            image_md5 = image_md5_uint8(image_rgb)
            image_asset = dict(
                image_md5=image_md5,
                image_identity='utils.image_identity.image_md5_uint8',
                width=rgb_record['width'],
                height=rgb_record['height'],
                encoding=rgb_record['encoding'],
                step=rgb_record['step'],
                intrinsics=_effective_intrinsics(
                    self.intrinsics, rgb_record['width'], rgb_record['height']),
            )
            self._stats['frozen_identity_candidates'] += 1

        odom_asset = None
        if odom_record is not None:
            odom_asset = _odom_pose_fields(odom_msg)
            odom_asset.update(
                w2c=w2c_arr.tolist(),
                R=R,
                T=T,
                pose_source='ros_bridge.odom_to_matrix + compose pose chain',
                pose_chain=self.pose_chain,
            )

        event = dict(
            schema=SCHEMA_PAIR,
            pair_id=pair_id,
            pair_seq=int(pair_seq),
            run_id=self.run_id,
            pair_monotonic_ns=int(self.clock()),
            chosen_ts=(None if chosen_ts is None else float(chosen_ts)),
            recv_ts=(None if recv_ts is None else float(recv_ts)),
            time_mode=str(time_mode),
            runtime_recv_id_rgb=selected['rgb'].get('runtime_recv_id'),
            runtime_recv_id_odom=selected['odom'].get('runtime_recv_id'),
            runtime_object_present_rgb=selected['rgb'].get('runtime_object_present'),
            runtime_object_present_odom=selected['odom'].get('runtime_object_present'),
            source_record_unique_rgb=selected['rgb']['source'].get('source_record_unique'),
            source_record_unique_odom=selected['odom']['source'].get('source_record_unique'),
            source_equivalence_rgb=selected['rgb']['source'].get('equivalence'),
            source_equivalence_odom=selected['odom']['source'].get('equivalence'),
            source_candidate_records_rgb=selected['rgb']['source'].get('candidate_record_indices'),
            source_candidate_records_odom=selected['odom']['source'].get('candidate_record_indices'),
            runtime_odom_conflict=selected['runtime_odom_conflict'],
            prior_odom_payload_sha256=selected['prior_odom_payload_sha256'],
            rgb=selected['rgb'],
            odom=selected['odom'],
            image_asset=image_asset,
            odom_asset=odom_asset,
        )
        self._write_jsonl(event)
        with self._lock:
            self._stats['pairs'] += 1
            self._stats['pair_missing_runtime'] += int(
                rgb_record is None or odom_record is None)
            self._stats['pair_us_total'] += (time.perf_counter_ns() - start) // 1000
        return pair_id

    # ── decision association ───────────────────────────────────────────────
    def note_decision(self, pair_id, decision, reason=None, iteration=None,
                      uid=None, camera=None, extra=None):
        if not pair_id:
            return None
        event = dict(
            schema=SCHEMA_DECISION,
            pair_id=str(pair_id),
            decision=str(decision),
            reason=(None if reason is None else str(reason)),
            iteration=(None if iteration is None else int(iteration)),
            uid=(None if uid is None else int(uid)),
            decision_monotonic_ns=int(self.clock()),
        )
        if camera is not None:
            event.update(
                camera_image_md5=getattr(camera, 'image_md5', None),
                camera_header_ts=(None if not hasattr(camera, 'header_ts')
                                  else float(camera.header_ts)),
                camera_odom_header_ts=(None if not hasattr(camera, 'odom_header_ts')
                                       else float(camera.odom_header_ts)),
                camera_sync_delta_sec=(None if not hasattr(camera, 'sync_delta_sec')
                                       else float(camera.sync_delta_sec)),
                camera_fx=float(getattr(camera, 'fx', float('nan'))),
                camera_fy=float(getattr(camera, 'fy', float('nan'))),
                camera_cx=float(getattr(camera, 'cx', float('nan'))),
                camera_cy=float(getattr(camera, 'cy', float('nan'))),
                camera_image_width=int(getattr(camera, 'image_width_input', -1)),
                camera_image_height=int(getattr(camera, 'image_height_input', -1)),
            )
        if extra:
            event.update(extra)
        self._write_jsonl(event)
        with self._lock:
            self._stats['decisions'] += 1
            self._stats['decision_' + str(decision)] += 1
        return event

    # ── writing / summary ──────────────────────────────────────────────────
    def evidence_state(self):
        with self._lock:
            return dict(
                evidence_valid=bool(self._stats.get('evidence_valid', True)),
                recorder_errors=int(self._stats.get('recorder_errors', 0)),
                last_error=self._stats.get('last_error'),
            )

    def record_error(self, where, exc):
        """Mark the run's evidence invalid without ever raising.

        Used by the bridge/provider when a recorder call fails.  The original
        ATS/acceptance path must continue; the error is durable in the summary
        so a partially recorded run cannot be frozen as valid evidence.
        """
        try:
            with self._lock:
                self._stats['recorder_errors'] += 1
                self._stats['evidence_valid'] = False
                self._stats['last_error'] = '%s: %s: %s' % (
                    str(where), type(exc).__name__, str(exc)[:400])
        except Exception:
            pass
        return None

    def _write_jsonl(self, event, force=False):
        line = json.dumps(_json_safe(event), sort_keys=True, separators=(',', ':'),
                          allow_nan=False)
        with self._write_lock:
            if self._closed and not force:
                with self._lock:
                    self._stats['write_after_close'] += 1
                return False
            try:
                self._file.write(line + '\n')
                self._file.flush()
                return True
            except Exception:
                with self._lock:
                    self._stats['write_errors'] += 1
                return False

    def summary(self):
        with self._lock:
            stats = dict(self._stats)
            cache = {kind: len(channel)
                     for kind, channel in self._by_kind.items()}
            conflict_map_size = len(self._runtime_odom_by_image)
        stats['cache_sizes'] = cache
        stats['cache_per_channel'] = self.cache_per_channel
        stats['conflict_map_size'] = conflict_map_size
        stats['conflict_map_max'] = self.conflict_map_max
        stats['token_reuse_events'] = list(self._token_reuse_events)
        stats['closed'] = bool(self._closed)
        stats['path'] = str(self.path)
        stats['run_id'] = self.run_id
        stats['bag_path'] = (None if self.bag_index is None
                             else getattr(self.bag_index, 'bag_path', None))
        stats['bag_sha256'] = (None if self.bag_index is None
                               else getattr(self.bag_index, 'bag_sha256', None))
        stats['bag_index_source_path'] = (
            None if self.bag_index is None
            else getattr(self.bag_index, 'source_path', None))
        stats['bag_index_sha256'] = (
            None if self.bag_index is None
            else getattr(self.bag_index, 'source_sha256', None))
        pairs = max(1, int(stats.get('pairs', 0)))
        received = max(1, int(stats.get('received_total', 0)))
        stats['observe_us_mean'] = float(stats.get('observe_us_total', 0)) / received
        stats['pair_us_mean'] = float(stats.get('pair_us_total', 0)) / pairs
        return stats

    def close(self):
        with self._lock:
            if self._closed:
                return self.summary()
            # Flip the flag before emitting the terminal row so (a) late
            # observes stop touching the cache, (b) any writer that acquires
            # the write lock after this point is refused, and (c) the terminal
            # row truthfully reports closed=true.
            self._closed = True
        summary = self.summary()
        self._write_jsonl(dict(schema=SCHEMA_SUMMARY, **summary), force=True)
        try:
            self._file.close()
        except Exception:
            pass
        summary_path = Path(str(self.path) + '.summary.json')
        try:
            summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True,
                                               allow_nan=False) + '\n')
        except OSError:
            pass
        return summary
