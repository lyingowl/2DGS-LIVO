#!/usr/bin/env python3
"""Extract only the D7-needed odom and source RGB frames from the bag.

Run with /usr/bin/python3 (rosbag).  The training/rendering environment does not
need rosbag; it reads this small cache.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'output/s6/tmr_preflight/dynamic_cleanup_render_d7'
OUT = PACKAGE / 'bag_cache'
BAG = ROOT / 'output/s6_iso/derived_w1.bag'
ROIS = PACKAGE / 'rois_d7.json'
CONFIG = PACKAGE / 'snapshot_capture_config.json'


def main():
    import rosbag
    from PIL import Image
    rois = json.loads(ROIS.read_text())
    cfg = json.loads(CONFIG.read_text())
    wanted = {}
    for row in rois['moving_rois']:
        wanted['uid%d' % row['uid']] = float(row['label_header_ts'])
    for group_dir in sorted((PACKAGE / 'snapshots').iterdir()):
        meta_path = group_dir / 'meta.json'
        if meta_path.is_file():
            meta = json.loads(meta_path.read_text())
            if meta.get('bag_time_sec') is not None:
                wanted[group_dir.name] = float(meta['bag_time_sec'])
    odom = []
    rgb_rows = []
    with rosbag.Bag(str(BAG), 'r') as bag:
        origin = bag.get_start_time()
        for topic, msg, t in bag.read_messages(topics=['/aft_mapped_to_init', '/rgb_img']):
            ts = float(t.to_sec())
            if topic == '/aft_mapped_to_init':
                p = msg.pose.pose.position
                q = msg.pose.pose.orientation
                odom.append((float(msg.header.stamp.to_sec()),
                             [p.x, p.y, p.z], [q.x, q.y, q.z, q.w]))
            else:
                rgb_rows.append((ts, msg))
    odom.sort(key=lambda row: row[0])
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez(OUT / 'odom.npz',
             times=np.asarray([r[0] for r in odom], dtype=np.float64),
             pos=np.asarray([r[1] for r in odom], dtype=np.float64),
             quat=np.asarray([r[2] for r in odom], dtype=np.float64))
    mapping = {}
    for name, ts in wanted.items():
        i = int(np.argmin([abs(row[0] - ts) for row in rgb_rows]))
        msg = rgb_rows[i][1]
        data = np.frombuffer(msg.data, dtype=np.uint8)
        if msg.encoding == 'bgr8':
            img = data.reshape(msg.height, msg.width, 3)[:, :, ::-1]
        elif msg.encoding == 'rgb8':
            img = data.reshape(msg.height, msg.width, 3)
        else:
            raise SystemExit('unsupported RGB encoding %r' % msg.encoding)
        path = OUT / ('rgb_%s.png' % name)
        Image.fromarray(img.astype(np.uint8)).save(path)
        mapping[name] = dict(requested_ts=ts, rgb_ts=rgb_rows[i][0], png=str(path))
    (OUT / 'index.json').write_text(json.dumps(dict(
        schema='tmr-d7-bag-cache-v1', bag=str(BAG), origin=origin,
        rgb=mapping, odom=str(OUT / 'odom.npz')), indent=2, sort_keys=True) + '\n')
    print(json.dumps(mapping, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
