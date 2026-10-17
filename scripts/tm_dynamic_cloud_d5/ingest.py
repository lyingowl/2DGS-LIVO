"""Ingest gate: LIO layout filter + exact provenance + duplicate scan.

Two source modes are supported:

* ``sidecar`` (default, historical D5 runs): exact wire-seq provenance comes
  from a bag-record sidecar.  A missing sidecar record is ``source_unknown``.
* ``online`` (SVC-A1 FAST-LIVO2 feedback): provenance comes from the live
  FAST-LIVO2 map-session heartbeat plus the actual cloud header seq/stamp.
  There is no bag record index and ``source_unknown`` is never admitted.

This module is deliberately ROS-message-light (it only reads
fields/header/data) so the minimal schema tests execute the same code the ROS
node uses.
"""
from __future__ import annotations

import json
import time

from scripts.tm_dynamic_cloud_d5.cloud_schema import classify_layout, source_key


SESSION_SCHEMA = 'tmr-fastlivo-map-session-v1'


def _header_stamp(msg):
    return float(msg.header.stamp.to_sec())


def _header_seq(msg):
    try:
        return int(msg.header.seq)
    except (AttributeError, TypeError, ValueError):
        return 0


def _header_frame(msg):
    return str(getattr(msg.header, 'frame_id', '') or '')


class OnlineSessionGate:
    """Validate the live FAST-LIVO2 map session that owns a cloud stream.

    The heartbeat is published by the same process that publishes
    ``/cloud_registered``.  Session identity is the process/session id; cloud
    identity is the actual header ``seq`` and ``stamp``.  A restart produces a
    new session id, so late clouds from the old session are rejected by the
    session start stamp/seq check.
    """

    def __init__(self, frame_id='camera_init', max_silence_sec=5.0):
        self.frame_id = frame_id
        self.max_silence_ns = int(round(float(max_silence_sec) * 1e9))
        self.session = None
        self.last_seq = None
        self.counts = dict(session_messages=0, session_invalid=0,
                           session_switches=0)

    def update(self, text, recv_mono_ns, recv_unix=None):
        self.counts['session_messages'] += 1
        try:
            payload = json.loads(text)
            sid = str(payload['session_id'])
            if not sid:
                raise ValueError('empty_session_id')
            if payload.get('schema') != SESSION_SCHEMA:
                raise ValueError('schema_mismatch')
            if str(payload.get('map_frame', '')) != self.frame_id:
                raise ValueError('map_frame_mismatch')
            started_mono_ns = int(payload['started_mono_ns'])
            started_unix = float(payload['started_unix'])
            if started_mono_ns <= 0 or started_unix <= 0:
                raise ValueError('bad_session_start')
            if started_mono_ns > int(recv_mono_ns):
                raise ValueError('session_from_future')
            started_lidar_stamp = float(payload.get('started_lidar_stamp', 0.0))
            record = dict(session_id=sid, started_mono_ns=started_mono_ns,
                          started_unix=started_unix,
                          started_lidar_stamp=started_lidar_stamp,
                          cloud_publish_count=int(payload.get('cloud_publish_count', 0)),
                          cloud_seq_last=int(payload.get('cloud_seq_last', -1)),
                          cloud_stamp_last=float(payload.get('cloud_stamp_last', 0.0)),
                          recv_mono_ns=int(recv_mono_ns),
                          recv_unix=(None if recv_unix is None else float(recv_unix)))
        except Exception:
            self.counts['session_invalid'] += 1
            return False
        old = self.session
        if old is None or old['session_id'] != sid:
            self.counts['session_switches'] += 1
            self.last_seq = None
        self.session = record
        return True

    def active(self, now_mono_ns):
        if self.session is None:
            return None
        if int(now_mono_ns) - int(self.session['recv_mono_ns']) > self.max_silence_ns:
            return None
        return self.session

    def source(self, msg, now_mono_ns):
        """Return the online source record for one cloud message."""
        stamp = _header_stamp(msg)
        seq = _header_seq(msg)
        frame = _header_frame(msg)
        base = dict(valid=False, mode='online_session', reason='source_unknown',
                    session_id=None, session_start_unix=None,
                    session_start_mono_ns=None, started_lidar_stamp=None,
                    header_ts=stamp, header_seq=seq, header_frame=frame)
        session = self.active(now_mono_ns)
        if session is None:
            return base
        base.update(session_id=session['session_id'],
                    session_start_unix=session['started_unix'],
                    session_start_mono_ns=session['started_mono_ns'],
                    started_lidar_stamp=session['started_lidar_stamp'])
        if frame and frame != self.frame_id:
            base['reason'] = 'session_frame_mismatch'
            return base
        if stamp <= 0.0:
            base['reason'] = 'invalid_cloud_stamp'
            return base
        # Cloud header stamps are ROS wall time (publish_frame_world sets
        # ros::Time::now()).  The session start_unix is from the same host wall
        # clock, so it is the correct restart boundary.  started_lidar_stamp is
        # the bag/data start and is kept only as evidence.
        if stamp + 1e-9 < session['started_unix']:
            base['reason'] = 'cloud_before_session'
            return base
        if self.last_seq is not None and seq < self.last_seq:
            base['reason'] = 'cloud_seq_regressed'
            return base
        base.update(valid=True, reason='online_session',
                    source_key=('online', session['session_id'], seq,
                                int(round(stamp * 1e9))))
        self.last_seq = seq
        return base


class IngestGate:
    def __init__(self, reader=None, cloud_topic='/cloud_registered',
                 source_mode='sidecar', session_gate=None):
        self.reader = reader
        self.cloud_topic = cloud_topic
        self.source_mode = source_mode
        self.session_gate = session_gate
        self.last_key = None
        self.counts = dict(vio_rejected=0, layout_unknown=0, lio=0,
                           source_unknown=0, duplicate=0, admitted=0)

    def admit(self, msg, recv_mono_ns=None):
        layout, layout_reason = classify_layout(msg.fields)
        stamp = _header_stamp(msg)
        seq = _header_seq(msg)
        base = dict(layout=layout, layout_reason=layout_reason,
                    header_ts=stamp, header_seq=seq)
        if layout == 'vio':
            self.counts['vio_rejected'] += 1
            return dict(admitted=False, kind='reject', reason=layout_reason, **base)
        if layout != 'lio':
            self.counts['layout_unknown'] += 1
            return dict(admitted=False, kind='reject', reason=layout_reason, **base)
        self.counts['lio'] += 1

        if self.source_mode == 'online':
            now_ns = time.monotonic_ns() if recv_mono_ns is None else int(recv_mono_ns)
            source = (self.session_gate.source(msg, now_ns)
                      if self.session_gate is not None else
                      dict(valid=False, mode='online_session',
                           reason='source_unknown', session_id=None,
                           header_ts=stamp, header_seq=seq,
                           source_key=None))
            if not source.get('valid'):
                self.counts['source_unknown'] += 1
                return dict(admitted=False, kind='unknown',
                            reason=source.get('reason', 'source_unknown'),
                            source=source, **base)
            skey = source.get('source_key')
            if skey == self.last_key:
                self.counts['duplicate'] += 1
                return dict(admitted=False, kind='duplicate',
                            reason='same_source_scan', source=source, **base)
            self.last_key = skey
            self.counts['admitted'] += 1
            return dict(admitted=True, kind='lio', reason='intensity_curvature',
                        source=source, provenance=None, **base)

        prov = None
        if self.reader is not None:
            prov = self.reader.next(self.cloud_topic, stamp, seq)
            if prov is None:
                # A just-flushed sidecar line may not be visible yet.  Retry
                # once; never fall back to per-topic arrival order.
                time.sleep(0.0005)
                prov = self.reader.next(self.cloud_topic, stamp, seq)
        source = dict(valid=prov is not None,
                      reason=None if prov else 'source_unknown',
                      mode='sidecar',
                      bag_record_index=(None if prov is None else int(prov['bag_record_index'])),
                      bag_time_sec=(None if prov is None else float(prov['publication_time'])),
                      header_ts=stamp, header_seq=seq,
                      source_key=source_key(prov, seq))
        if prov is None:
            self.counts['source_unknown'] += 1
            return dict(admitted=False, kind='unknown', reason='source_unknown',
                        source=source, **base)
        skey = source['source_key']
        if skey == self.last_key:
            self.counts['duplicate'] += 1
            return dict(admitted=False, kind='duplicate', reason='same_source_scan',
                        source=source, **base)
        self.last_key = skey
        self.counts['admitted'] += 1
        return dict(admitted=True, kind='lio', reason='intensity_curvature',
                    source=source, provenance=prov, **base)
