#!/usr/bin/env python3
"""Short synthetic ROS plumbing smoke test (not the real bag replay).

Starts a task-local ROS master, the real detector node and the real C++ core,
publishes three LIO layouts with a moving cluster, one same-stamp VIO layout and
identity odometry, then checks that the node published confirmed output and
rejected the VIO layout.  This is preparation only; the single 60 s bag replay
is a separate entrypoint and is not triggered here.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.tm_dynamic_cloud_d5.messages import header, lio_cloud, odom, vio_cloud  # noqa: E402
from scripts.tm_dynamic_cloud_d5.ros_env import (  # noqa: E402
    ros_env, start_roscore, stop_process,
)
from utils.tmr_handshake import BagRecord, BagRecordProvenanceWriter  # noqa: E402

RUN = 'd5-smoke'
BAG_SHA = 'b' * 64


def wall_points():
    ys = np.linspace(-2.0, 2.0, 41)
    zs = np.linspace(-1.0, 1.0, 21)
    return np.asarray([(5.0, float(y), float(z)) for y in ys for z in zs], dtype=np.float32)


def cluster(center):
    cx, cy, cz = center
    return np.asarray([(cx, cy, cz), (cx + 0.02, cy + 0.01, cz),
                       (cx - 0.01, cy - 0.02, cz + 0.01)], dtype=np.float32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--port', type=int, default=11331)
    ap.add_argument('--core-lib', required=True)
    ap.add_argument('--calib-yaml', required=True)
    args = ap.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    prov = out / 'provenance.jsonl'
    node_log = out / 'node.log'
    master_log = out / 'roscore.log'
    master, master_stream = start_roscore(args.port, master_log)
    env = ros_env(args.port)
    os.environ.update(env)
    node = None
    smoke_proc = None
    try:
        ready = out / 'node_ready.json'
        if ready.exists():
            ready.unlink()
        node = subprocess.Popen([
            sys.executable, str(ROOT / 'scripts/tm_dynamic_cloud_d5/detector_node.py'),
            '--run-id', RUN, '--core-lib', args.core_lib,
            '--calib-yaml', args.calib_yaml, '--provenance', str(prov),
            '--bag-sha256', BAG_SHA,
            '--output-jsonl', str(out / 'frames.jsonl'),
            '--summary-file', str(out / 'node_summary.json'),
            '--ready-file', str(ready),
        ], env=env, stdout=open(node_log, 'w'), stderr=subprocess.STDOUT,
            preexec_fn=os.setsid)
        deadline = time.monotonic() + 20.0
        while not ready.is_file():
            if time.monotonic() > deadline:
                raise RuntimeError('node did not become ready; see %s' % node_log)
            if node.poll() is not None:
                raise RuntimeError('node exited early; see %s' % node_log)
            time.sleep(0.05)

        import rospy
        from nav_msgs.msg import Odometry
        from sensor_msgs.msg import PointCloud2
        rospy.init_node('d5_smoke_publisher', anonymous=True, disable_signals=True)
        pub_cloud = rospy.Publisher('/cloud_registered', PointCloud2, queue_size=100)
        pub_odom = rospy.Publisher('/aft_mapped_to_init', Odometry, queue_size=100)
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if pub_cloud.get_num_connections() > 0 and pub_odom.get_num_connections() > 0:
                break
            time.sleep(0.05)
        if pub_cloud.get_num_connections() == 0 or pub_odom.get_num_connections() == 0:
            raise RuntimeError('detector subscriptions did not connect')
        writer = BagRecordProvenanceWriter(prov, run_id=RUN, bag_sha256=BAG_SHA,
                                           origin_sec=0.0)
        wall = wall_points()
        identity = (0.0, 0.0, 0.0, 1.0)
        seq = 0
        publish_rows = []

        def publish(points, t, kind='lio', same_stamp_vio=False):
            nonlocal seq
            h = header(t, seq)
            if kind == 'lio':
                msg = lio_cloud(points, h)
                topic = '/cloud_registered'
            else:
                msg = vio_cloud(points, h)
                topic = '/cloud_registered'
            wire_stamp = float(msg.header.stamp.to_sec())
            record = BagRecord(index=seq, topic=topic, bag_time_sec=wire_stamp,
                               header_time_sec=wire_stamp)
            impl = pub_cloud.impl
            with impl.c_lock:
                wire_seq = int(impl.seq) + 1
                writer.record(record, header_time_sec=wire_stamp, header_seq=wire_seq)
                pub_cloud.publish(msg)
                if int(msg.header.seq) != wire_seq:
                    raise RuntimeError('wire seq %r != %r' % (msg.header.seq, wire_seq))
            publish_rows.append(dict(kind=kind, seq=wire_seq, source_seq=seq,
                                     stamp=wire_stamp, n=int(len(points))))
            seq += 1
            if same_stamp_vio:
                hv = header(t, seq)
                vm = vio_cloud(points, hv)
                wire_stamp = float(vm.header.stamp.to_sec())
                rec = BagRecord(index=seq, topic=topic, bag_time_sec=wire_stamp,
                                header_time_sec=wire_stamp)
                impl = pub_cloud.impl
                with impl.c_lock:
                    wire_seq = int(impl.seq) + 1
                    writer.record(rec, header_time_sec=wire_stamp, header_seq=wire_seq)
                    pub_cloud.publish(vm)
                    if int(vm.header.seq) != wire_seq:
                        raise RuntimeError('wire seq %r != %r' % (vm.header.seq, wire_seq))
                publish_rows.append(dict(kind='vio_same_stamp', seq=wire_seq,
                                         source_seq=seq, stamp=wire_stamp,
                                         n=int(len(points))))
                seq += 1

        for k in range(2):
            t = 100.0 + 0.05 * k
            oh = header(t, seq)
            pub_odom.publish(odom((0, 0, 0), identity, oh))
            publish(wall, t)
            time.sleep(0.05)
        for k in range(4):
            t = 100.1 + 0.05 * k
            oh = header(t, seq)
            pub_odom.publish(odom((0, 0, 0), identity, oh))
            publish(np.vstack([wall, cluster((3.0, 0.0, 0.0))]), t,
                    same_stamp_vio=(k == 1))
            time.sleep(0.05)
        writer.close()
        time.sleep(0.8)
    finally:
        stop_process(node)
        stop_process(master)
        try:
            master_stream.close()
        except Exception:
            pass

    rows = []
    frames_path = out / 'frames.jsonl'
    if frames_path.is_file():
        rows = [json.loads(line) for line in frames_path.read_text().splitlines() if line.strip()]
    frames = [r for r in rows if r.get('kind') == 'frame']
    rejects = [r for r in rows if r.get('kind') == 'reject']
    confirmed = [r for r in frames if r.get('state') == 'confirmed']
    summary_path = out / 'node_summary.json'
    summary = json.loads(summary_path.read_text()) if summary_path.is_file() else {}
    checks = {
        'frames_processed': len(frames) >= 4,
        'confirmed_seen': len(confirmed) >= 1,
        'vio_rejected': any(r.get('layout') == 'vio' for r in rejects),
        'source_valid_on_all_frames': all(r.get('source', {}).get('valid') for r in frames),
        'node_counters': bool(summary.get('counters')),
    }
    payload = dict(schema='tmr-d5-ros-smoke-v1', ok=all(checks.values()), checks=checks,
                   publish_rows=publish_rows, n_frames=len(frames),
                   n_confirmed_frames=len(confirmed), n_rejects=len(rejects),
                   rejects=rejects[:5], summary=summary, node_log=str(node_log),
                   note='synthetic plumbing smoke only; not the 60 s bag replay')
    (out / 'smoke_result.json').write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
