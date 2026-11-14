#!/usr/bin/env python3
"""CROSS-C1 CPU export of the 40 fixed GT frames from the frozen derived bag."""
import argparse
import json
import os
import sys

import numpy as np


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--bag', required=True)
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--out-dir', required=True)
    args = parser.parse_args(argv)
    import rosbag
    from PIL import Image

    manifest = json.load(open(args.manifest))
    wanted = {int(c['record_index']): int(c['fixed_ordinal'])
              for c in manifest['cameras']}
    os.makedirs(os.path.join(args.out_dir, 'gt'), exist_ok=True)
    saved = {}
    with rosbag.Bag(args.bag, 'r') as bag:
        for index, (topic, msg, t) in enumerate(bag.read_messages()):
            if topic != '/rgb_img' or index not in wanted:
                continue
            arr = np.frombuffer(bytes(msg.data), dtype=np.uint8).reshape(
                int(msg.height), int(msg.width), 3).copy()
            if str(msg.encoding) == 'bgr8':
                arr = arr[:, :, ::-1]
            ordinal = wanted[index]
            stem = 'fixed_%02d' % ordinal
            np.save(os.path.join(args.out_dir, 'gt', stem + '.npy'), arr)
            Image.fromarray(arr).save(os.path.join(args.out_dir, 'gt', stem + '.png'))
            saved[ordinal] = {'record_index': index, 'header_sec': float(msg.header.stamp.to_sec()),
                              'width': int(msg.width), 'height': int(msg.height),
                              'encoding': str(msg.encoding)}
    payload = {'schema': 'cross-c1-fixed40-gt-v1', 'bag': args.bag,
               'manifest': args.manifest, 'count': len(saved),
               'images': {str(k): v for k, v in sorted(saved.items())}}
    with open(os.path.join(args.out_dir, 'gt_export.json'), 'w') as stream:
        json.dump(payload, stream, indent=2, sort_keys=True)
        stream.write('\n')
    print(json.dumps({'count': len(saved), 'out': args.out_dir}, indent=2))
    return 0 if len(saved) == 40 else 1


if __name__ == '__main__':
    raise SystemExit(main())
