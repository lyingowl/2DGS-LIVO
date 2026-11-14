#!/usr/bin/env python3
"""GS-A5 A5-0: CPU-only bag record/header/source ordering check.

This script never launches ROS or training.  It reads the frozen bag directly
with rosbag and reports, for the two input topics:

* per-topic message count and first/last record_time and header.stamp,
* adjacent header-stamp deltas (source clock) and record-time deltas,
* record_time - header.stamp offset (clock/transport lag proxy),
* for every cloud, the nearest RGB header stamp (abs dt), whether that RGB
  record appears before/after the cloud record in bag order, and the nearest
  RGB that was already *recorded* before the cloud (causal by bag record).

Bag ``record_time`` is a transport/readout timestamp.  It is NOT the actual
ROS callback arrival or the moment a frame is observation-ready, so this check
can only bound the input clock relationship; it cannot certify online arrival.
"""
import argparse
import json
import math
import statistics
from pathlib import Path

import rosbag


def _pct(values, p):
    vals = sorted(values)
    if not vals:
        return None
    if len(vals) == 1:
        return vals[0]
    pos = p * (len(vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(vals) - 1)
    return vals[lo] * (1 - (pos - lo)) + vals[hi] * (pos - lo)


def _summary(values):
    vals = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    if not vals:
        return dict(n=0)
    return dict(n=len(vals), mean=statistics.mean(vals),
                p50=_pct(vals, 0.5), p90=_pct(vals, 0.9),
                p99=_pct(vals, 0.99), min=min(vals), max=max(vals))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--bag', required=True)
    parser.add_argument('--image-topic', default='/rgb_img')
    parser.add_argument('--cloud-topic', default='/cloud_registered')
    parser.add_argument('--out', required=True)
    parser.add_argument('--max-dt', type=float, default=0.1)
    args = parser.parse_args()

    image = []   # (record_time, header_stamp)
    cloud = []
    bag = rosbag.Bag(args.bag)
    try:
        for topic, msg, rec in bag.read_messages(
                topics=[args.image_topic, args.cloud_topic]):
            header = float(msg.header.stamp.to_sec())
            row = (float(rec.to_sec()), header)
            (image if topic == args.image_topic else cloud).append(row)
    finally:
        bag.close()

    image.sort(key=lambda r: r[0])
    cloud.sort(key=lambda r: r[0])
    img_headers = [r[1] for r in image]

    def adjacent(rows):
        return [rows[i + 1][1] - rows[i][1] for i in range(len(rows) - 1)]

    def record_adjacent(rows):
        return [rows[i + 1][0] - rows[i][0] for i in range(len(rows) - 1)]

    # nearest header for every cloud (source distance), and the bag-record
    # causal subset (RGB record_time <= cloud record_time).
    nearest_all = []
    nearest_causal = []
    causal_source_after = 0
    nearest_after_record = 0
    for rec, header in cloud:
        if not img_headers:
            continue
        j = min(range(len(image)), key=lambda k: abs(img_headers[k] - header))
        dt = img_headers[j] - header
        nearest_all.append(dt)
        if image[j][0] > rec:
            nearest_after_record += 1
        causal = [k for k in range(len(image)) if image[k][0] <= rec]
        if causal:
            k = min(causal, key=lambda z: abs(img_headers[z] - header))
            d = img_headers[k] - header
            nearest_causal.append(d)
            if abs(d) <= args.max_dt:
                pass
        else:
            nearest_causal.append(None)
        # source-order inversion: nearest image header after cloud header
        if dt > 0:
            causal_source_after += 1

    def match_rate(dts):
        vals = [d for d in dts if d is not None]
        return dict(denominator=len(dts), finite=len(vals),
                    within_max_dt=sum(1 for d in vals if abs(d) <= args.max_dt),
                    rate=(sum(1 for d in vals if abs(d) <= args.max_dt)
                          / len(dts) if dts else None))

    payload = dict(
        schema='gs-a5-bag-check-v1',
        bag=str(Path(args.bag).resolve()),
        bag_bytes=Path(args.bag).stat().st_size,
        topics={args.image_topic: len(image), args.cloud_topic: len(cloud)},
        image=dict(
            first_record=image[0][0] if image else None,
            last_record=image[-1][0] if image else None,
            first_header=image[0][1] if image else None,
            last_header=image[-1][1] if image else None,
            header_delta=_summary(adjacent(image)),
            record_delta=_summary(record_adjacent(image)),
            record_minus_header=_summary([r[0] - r[1] for r in image]),
        ),
        cloud=dict(
            first_record=cloud[0][0] if cloud else None,
            last_record=cloud[-1][0] if cloud else None,
            first_header=cloud[0][1] if cloud else None,
            last_header=cloud[-1][1] if cloud else None,
            header_delta=_summary(adjacent(cloud)),
            record_delta=_summary(record_adjacent(cloud)),
            record_minus_header=_summary([r[0] - r[1] for r in cloud]),
        ),
        cloud_to_image=dict(
            nearest_header_dt=_summary(nearest_all),
            nearest_header_abs_dt=_summary([abs(d) for d in nearest_all]),
            nearest_causal_header_dt=_summary(
                [d for d in nearest_causal if d is not None]),
            nearest_causal_header_abs_dt=_summary(
                [abs(d) for d in nearest_causal if d is not None]),
            match_nearest_all=match_rate(nearest_all),
            match_nearest_causal_record=match_rate(nearest_causal),
            nearest_image_record_after_cloud_record=nearest_after_record,
            nearest_image_header_after_cloud_header=causal_source_after,
            cloud_total=len(cloud),
        ),
        caveat=('bag record_time is not ROS callback arrival or observation '
                'ready; causal_record only bounds bag readout order.'),
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(dict(out=str(out), **{
        'clouds': len(cloud), 'images': len(image),
        'match_all': payload['cloud_to_image']['match_nearest_all'],
        'match_causal_record': payload['cloud_to_image'][
            'match_nearest_causal_record'],
        'nearest_abs_dt': payload['cloud_to_image'][
            'nearest_header_abs_dt'],
        'cloud_record_minus_header': payload['cloud']['record_minus_header'],
        'image_record_minus_header': payload['image']['record_minus_header'],
    }), indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
