#!/usr/bin/env python3
"""ROS-free checks for the SVC-A1 online FAST-LIVO2 source mode."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.tm_dynamic_cloud_d5.ingest import (  # noqa: E402
    SESSION_SCHEMA, IngestGate, OnlineSessionGate)


class Stamp:
    def __init__(self, value):
        self.value = float(value)

    def to_sec(self):
        return self.value


class Header:
    def __init__(self, seq, stamp, frame_id='camera_init'):
        self.seq = int(seq)
        self.stamp = Stamp(stamp)
        self.frame_id = frame_id


class Field:
    def __init__(self, name):
        self.name = name


class Msg:
    def __init__(self, seq=1, stamp=100.0, frame_id='camera_init', layout='lio'):
        self.header = Header(seq, stamp, frame_id)
        names = (['x', 'y', 'z', 'intensity', 'curvature'] if layout == 'lio'
                 else ['x', 'y', 'z', 'rgb'])
        self.fields = [Field(name) for name in names]


def heartbeat(sid='sess-a', started_mono=None, started_lidar=100.0,
              started_unix=100.0, **extra):
    now = time.monotonic_ns() if started_mono is None else int(started_mono)
    payload = dict(schema=SESSION_SCHEMA, session_id=sid,
                   map_frame='camera_init',
                   started_unix=float(started_unix),
                   started_mono_ns=now - 1000000,
                   started_lidar_stamp=float(started_lidar),
                   cloud_publish_count=1, cloud_seq_last=1,
                   cloud_stamp_last=float(started_lidar))
    payload.update(extra)
    return json.dumps(payload, sort_keys=True)


def main():
    checks = {}
    now = time.monotonic_ns()
    gate = IngestGate(source_mode='online', session_gate=OnlineSessionGate())
    no_session = gate.admit(Msg(seq=1, stamp=100.0), recv_mono_ns=now)
    checks['no_session_unknown'] = (
        not no_session['admitted'] and no_session['reason'] == 'source_unknown')

    sessions = OnlineSessionGate(max_silence_sec=0.5)
    checks['invalid_heartbeat'] = not sessions.update('{bad-json', now)
    checks['heartbeat_ok'] = sessions.update(heartbeat(started_mono=now), now, time.time())
    gate = IngestGate(source_mode='online', session_gate=sessions)
    first = gate.admit(Msg(seq=1, stamp=110.0), recv_mono_ns=now)
    checks['online_admitted'] = (
        first['admitted'] and first['source']['mode'] == 'online_session'
        and first['source']['session_id'] == 'sess-a'
        and tuple(first['source']['source_key'])[:3] == ('online', 'sess-a', 1))
    duplicate = gate.admit(Msg(seq=1, stamp=110.0), recv_mono_ns=now + 1000000)
    checks['online_duplicate'] = (
        not duplicate['admitted'] and duplicate['reason'] == 'same_source_scan')
    regressed = gate.admit(Msg(seq=0, stamp=111.0), recv_mono_ns=now + 2000000)
    checks['seq_regressed'] = (
        not regressed['admitted'] and regressed['reason'] == 'cloud_seq_regressed')
    wrong_frame = gate.admit(Msg(seq=2, stamp=112.0, frame_id='map'),
                             recv_mono_ns=now + 3000000)
    checks['frame_mismatch'] = (
        not wrong_frame['admitted'] and wrong_frame['reason'] == 'session_frame_mismatch')

    # A restart with a later start stamp rejects a late cloud from the old run.
    restarted = OnlineSessionGate(max_silence_sec=5.0)
    restarted.update(heartbeat(sid='sess-b', started_mono=now, started_lidar=200.0,
                               started_unix=200.0), now)
    old_cloud = IngestGate(source_mode='online', session_gate=restarted).admit(
        Msg(seq=9, stamp=150.0), recv_mono_ns=now + 1000000)
    checks['old_session_rejected'] = (
        not old_cloud['admitted'] and old_cloud['reason'] == 'cloud_before_session')

    stale = OnlineSessionGate(max_silence_sec=0.5)
    stale.update(heartbeat(started_mono=now), now)
    stale_gate = IngestGate(source_mode='online', session_gate=stale)
    stale_result = stale_gate.admit(Msg(seq=3, stamp=120.0),
                                    recv_mono_ns=now + 600000000)
    checks['stale_heartbeat_unknown'] = (
        not stale_result['admitted'] and stale_result['reason'] == 'source_unknown')

    # In online mode a sidecar reader must not be consulted or admit bypass.
    calls = []
    class Reader:
        def next(self, *args, **kwargs):
            calls.append(args)
            return None
    direct = IngestGate(reader=Reader(), source_mode='online', session_gate=None)
    direct_result = direct.admit(Msg(seq=4, stamp=130.0), recv_mono_ns=now)
    checks['online_never_reader_bypass'] = (
        not direct_result['admitted'] and not calls)

    payload = dict(schema='tmr-a1-online-source-test-v1',
                   ok=all(checks.values()), checks=checks)
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
