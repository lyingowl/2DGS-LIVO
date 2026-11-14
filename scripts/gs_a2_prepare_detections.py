#!/usr/bin/env python3
"""GS-A2 prepare stage 1 (ROS system python): dump the 140 s RGB window to JPEG.

Read-only CPU pass over the reviewed derived bag; stores every /rgb_img frame
as a decodable JPEG plus one sidecar record (md5, source time).  No ROS node is
started, no training, no GS dependence.  Identity (md5) comes from the exact
uint8 payload like utils.image_identity.image_md5_uint8, so downstream lookups
match what train_slam logs in frame_identity_probe.jsonl.
"""
import hashlib
import json
import sys
from pathlib import Path

WORKTREE = Path('/home/zcyf/Project/2d-gaussian-splatting')
A2_ROOT = WORKTREE / 'output/stage_sota/gs_a2'
BAG = WORKTREE / 'output/s6_iso/derived_w1.bag'
BAG_SHA = 'e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1'
DUMP_DIR = Path('/tmp/opencode/gs_a2_frames')
WINDOW_SEC = 140.0


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def main(mode='dump'):
    import rosbag
    import cv2
    sys.path.insert(0, str(WORKTREE))
    from utils.image_identity import ros_image_to_rgb, image_md5_uint8
    if mode != 'dump':
        raise SystemExit('mode must be dump')
    if _sha256(BAG) != BAG_SHA:
        raise SystemExit('bag sha256 mismatch: refusing to build A2 inputs')
    DUMP_DIR.mkdir(parents=True, exist_ok=True)
    items = []
    with rosbag.Bag(str(BAG), 'r') as bag:
        for _, msg, _ in bag.read_messages(topics=['/rgb_img']):
            ts = float(msg.header.stamp.to_sec())
            rgb = ros_image_to_rgb(msg.height, msg.width, msg.data,
                                   msg.encoding, getattr(msg, 'step', None))
            md5 = image_md5_uint8(rgb)
            name = 'frame_%06d.jpg' % len(items)
            # cv2 wants BGR for display; identity stays keyed on canonical RGB.
            cv2.imwrite(str(DUMP_DIR / name), rgb[:, :, ::-1],
                        [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            items.append(dict(md5=md5, ts=ts, image=name))
    payload = dict(
        schema='gs-a2-dump-v1', bag=str(BAG), bag_sha256=_sha256(BAG),
        n=len(items), t0=min(it['ts'] for it in items),
        window_sec=WINDOW_SEC, dump_dir=str(DUMP_DIR), items=items)
    out = A2_ROOT / 'prepare/dump_detections.json'
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(dict(ok=True, out=str(out), n=payload['n'], t0=payload['t0'])))
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else 'dump'))
