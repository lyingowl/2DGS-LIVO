#!/usr/bin/env python3
"""Post-hoc CPU/RSS resource probe on the same 60 s source frames.

This is not a replay and produces no detection metrics: it reads the original
LIO clouds at full speed, calls the same C++ core with the same pose chain, and
reports process CPU time / peak RSS.  Publish cost is taken from the real run's
stage log instead.
"""
from __future__ import annotations

import argparse
import json
import math
import resource
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.tm_dynamic_cloud_d5.core_binding import DynamicCloudCore  # noqa: E402

START_PROGRESS = 70.0
DURATION = 60.0


def parse_cloud(msg):
    n = int(msg.width) * int(msg.height)
    raw = np.frombuffer(msg.data, dtype=np.uint8)
    rows = raw[:n * msg.point_step].reshape(n, msg.point_step)
    off = {f.name: f.offset for f in msg.fields}
    xyz = np.stack([np.ascontiguousarray(rows[:, off[k]:off[k] + 4]).view('<f4').reshape(-1)
                    for k in ('x', 'y', 'z')], 1)
    return xyz[np.isfinite(xyz).all(1)]


def quat_R(q):
    x, y, z, w = [float(v) for v in q]
    n = math.sqrt(x * x + y * y + z * z + w * w)
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([
        [1 - 2 * y * y - 2 * z * z, 2 * x * y - 2 * z * w, 2 * x * z + 2 * y * w],
        [2 * x * y + 2 * z * w, 1 - 2 * x * x - 2 * z * z, 2 * y * z - 2 * x * w],
        [2 * x * z - 2 * y * w, 2 * y * z + 2 * x * w, 1 - 2 * x * x - 2 * y * y],
    ])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bag', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    import rosbag
    import yaml
    ext = yaml.safe_load(open('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/m3dgr_mid360.yaml'))['extrin_calib']
    T_il = np.eye(4)
    T_il[:3, :3] = np.asarray(ext['extrinsic_R'], dtype=np.float64).reshape(3, 3)
    T_il[:3, 3] = np.asarray(ext['extrinsic_T'], dtype=np.float64).reshape(3)
    bag = rosbag.Bag(args.bag, 'r')
    origin = bag.get_start_time()
    window = [origin + START_PROGRESS, origin + START_PROGRESS + DURATION]
    odom = []
    clouds = []
    for topic, msg, t in bag.read_messages():
        ts = t.to_sec()
        if ts < window[0] - 1.0:
            continue
        if ts > window[1] + 1.0:
            break
        if topic == '/aft_mapped_to_init':
            p = msg.pose.pose.position
            q = msg.pose.pose.orientation
            odom.append((msg.header.stamp.to_sec(), np.array([p.x, p.y, p.z]),
                         np.array([q.x, q.y, q.z, q.w])))
        elif topic == '/cloud_registered':
            names = {f.name for f in msg.fields}
            if 'intensity' in names and 'curvature' in names and 'rgb' not in names:
                if window[0] <= ts <= window[1]:
                    clouds.append((msg.header.stamp.to_sec(), msg))
    bag.close()
    odom.sort(key=lambda row: row[0])
    times = np.array([row[0] for row in odom])

    def pose_at(t):
        i = int(np.searchsorted(times, t))
        a = max(0, min(i - 1, len(odom) - 1))
        b = min(len(odom) - 1, max(1, i))
        alpha = 0.0 if times[b] - times[a] < 1e-12 else float(np.clip(
            (t - times[a]) / (times[b] - times[a]), 0, 1))
        p = (1 - alpha) * odom[a][1] + alpha * odom[b][1]
        q = (1 - alpha) * odom[a][2] + alpha * odom[b][2]
        q = q / max(1e-12, np.linalg.norm(q))
        return quat_R(q), p

    core = DynamicCloudCore()
    core_ms = []
    parse_ms = []
    stage = dict(ray_ms=[], candidate_ms=[], confirm_ms=[])
    t_proc0 = time.process_time()
    t_wall0 = time.monotonic()
    for k, (ts, msg) in enumerate(clouds):
        p0 = time.monotonic()
        xyz = parse_cloud(msg)
        p1 = time.monotonic()
        R, t = pose_at(ts)
        org = R @ T_il[:3, 3] + t
        c0 = time.monotonic()
        r = core.process(xyz, org, ts, 500000 + k)
        c1 = time.monotonic()
        parse_ms.append((p1 - p0) * 1e3)
        core_ms.append((c1 - c0) * 1e3)
        for name in stage:
            stage[name].append(float(r['stats'][name]))
    t_proc1 = time.process_time()
    t_wall1 = time.monotonic()
    core.close()
    usage = resource.getrusage(resource.RUSAGE_SELF)
    vm = {}
    for line in Path('/proc/self/status').read_text().splitlines():
        if line.startswith(('VmHWM:', 'VmRSS:', 'VmPeak:')):
            key, value = line.split(':', 1)
            vm[key] = value.strip()
    def q(values, p):
        vals = sorted(values)
        if not vals:
            return None
        k = (len(vals) - 1) * p
        lo = int(math.floor(k)); hi = min(lo + 1, len(vals) - 1)
        return vals[lo] + (vals[hi] - vals[lo]) * (k - lo)
    payload = dict(
        schema='tmr-d5-resource-probe-v1',
        note=('post-hoc resource probe only; no ROS, no publish, no detection '
              'metrics; same LIO frames/pose/core as the single replay'),
        frames=len(clouds), wall_sec=t_wall1 - t_wall0,
        process_cpu_sec=t_proc1 - t_proc0,
        process_cpu_pct=100.0 * (t_proc1 - t_proc0) / max(1e-9, t_wall1 - t_wall0),
        cpu_utilization_of_one_core=(t_proc1 - t_proc0) / max(1e-9, t_wall1 - t_wall0),
        ru_maxrss_kb=int(usage.ru_maxrss),
        ru_maxrss_mb=usage.ru_maxrss / 1024.0,
        vm_status=vm,
        parse_ms=dict(p50=q(parse_ms, .5), p95=q(parse_ms, .95), max=max(parse_ms) if parse_ms else None),
        core_ms=dict(p50=q(core_ms, .5), p95=q(core_ms, .95), max=max(core_ms) if core_ms else None),
        core_stage_ms={name: dict(p50=q(v, .5), p95=q(v, .95), max=max(v) if v else None)
                       for name, v in stage.items()},
        publish_ms_from_real_run=0.16,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
