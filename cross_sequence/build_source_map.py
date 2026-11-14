#!/usr/bin/env python3
"""CROSS-C1: map every derived /rgb_img frame to its original source RGB.

The FAST-LIVO2 node publishes ``/rgb_img`` with ``header.stamp = now()`` (the
simulation clock), so the derived header is a publication time, not the source
camera time.  Identity must use the real source timestamp.  This CPU-only step
matches image content (coarse 32x32 signature + full-resolution refinement)
against the original compressed RGB stream and writes one row per derived RGB.

No estimator, no GPU, no new hash is used for identity; the row key is
(topic, source_ns, frame_index).
"""
import argparse
import json
import os
import sys

import numpy as np

SRC_TOPIC = '/camera/color/image_raw/compressed'
DST_TOPIC = '/rgb_img'


def _signature(image_bgr):
    import cv2
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    small -= small.mean()
    norm = float(np.linalg.norm(small))
    if norm <= 1e-9:
        return np.zeros(32 * 32, dtype=np.float32)
    return (small / norm).ravel()


def _decode_compressed(msg):
    import cv2
    raw = np.frombuffer(bytes(msg.data), dtype=np.uint8)
    image = cv2.imdecode(raw, cv2.IMREAD_UNCHANGED)
    if image is None:
        raise ValueError('JPEG decode failed')
    return image


def _decode_raw(msg):
    arr = np.frombuffer(bytes(msg.data), dtype=np.uint8)
    return arr.reshape(int(msg.height), int(msg.width), 3).copy()


def _header_sec(msg):
    return float(msg.header.stamp.to_sec())


def main(argv=None):
    parser = argparse.ArgumentParser(description='CROSS-C1 source RGB mapping')
    parser.add_argument('--source-bag', required=True)
    parser.add_argument('--derived-bag', required=True)
    parser.add_argument('--out-jsonl', required=True)
    parser.add_argument('--summary', required=True)
    args = parser.parse_args(argv)

    import rosbag
    import cv2

    source = []
    # Full-resolution source frames are kept in a disk-backed array so the
    # refinement pass does not hold ~4 GB of decoded 640x480 RGB in RAM.
    cache_path = os.path.join(os.path.dirname(os.path.abspath(args.out_jsonl)),
                              '_source_320_cache.npy')
    cache = None
    with rosbag.Bag(args.source_bag, 'r') as bag:
        source_total = int(bag.get_type_and_topic_info().topics[SRC_TOPIC].message_count)
        for ordinal, (_topic, msg, t) in enumerate(bag.read_messages(topics=[SRC_TOPIC])):
            image = _decode_compressed(msg)
            resized = cv2.resize(image, (320, 240), interpolation=cv2.INTER_LINEAR)
            if cache is None:
                cache = np.lib.format.open_memmap(
                    cache_path, mode='w+', dtype=np.uint8,
                    shape=(source_total, 240, 320, 3))
            cache[ordinal] = resized
            source.append(dict(
                ordinal=ordinal,
                record_sec=float(t.to_sec()),
                header_sec=_header_sec(msg),
                width=int(image.shape[1]), height=int(image.shape[0]),
                signature=_signature(image)))
    if cache is not None:
        cache.flush()

    derived = []
    with rosbag.Bag(args.derived_bag, 'r') as bag:
        for index, (topic, msg, t) in enumerate(bag.read_messages()):
            if topic != DST_TOPIC:
                continue
            image = _decode_raw(msg)
            derived.append(dict(
                record_index=index, record_sec=float(t.to_sec()),
                header_sec=_header_sec(msg),
                width=int(image.shape[1]), height=int(image.shape[0]),
                signature=_signature(image), image=image))

    if not source or not derived:
        raise SystemExit('empty source or derived RGB stream')

    src_sig = np.stack([row['signature'] for row in source])
    dst_sig = np.stack([row['signature'] for row in derived])
    cosine = dst_sig @ src_sig.T

    rows = []
    used = {}
    for frame_index, row in enumerate(derived):
        # top-5 coarse candidates; refine on full-resolution pixels
        top = np.argsort(cosine[frame_index])[-5:][::-1]
        best = None
        for cand in top:
            resized = cache[int(cand)]
            diff = resized.astype(np.float32) - row['image'].astype(np.float32)
            l2 = float(np.sqrt(np.mean(diff * diff)))
            if best is None or l2 < best['l2']:
                best = dict(source_ordinal=int(cand), l2=l2,
                            cosine=float(cosine[frame_index, int(cand)]))
        src = source[best['source_ordinal']]
        used.setdefault(best['source_ordinal'], []).append(frame_index)
        rows.append(dict(
            schema='cross-c1-source-map-v1',
            frame_index=frame_index,
            topic=DST_TOPIC,
            source_topic=SRC_TOPIC,
            source_ns=int(round(src['header_sec'] * 1e9)),
            source_header_sec=src['header_sec'],
            source_record_sec=src['record_sec'],
            source_ordinal=best['source_ordinal'],
            derived_record_index=row['record_index'],
            derived_header_sec=row['header_sec'],
            derived_record_sec=row['record_sec'],
            width=row['width'], height=row['height'],
            match_l2=best['l2'], match_cosine=best['cosine']))

    duplicates = {str(k): v for k, v in used.items() if len(v) > 1}
    l2_values = np.asarray([r['match_l2'] for r in rows], dtype=np.float64)
    cos_values = np.asarray([r['match_cosine'] for r in rows], dtype=np.float64)
    ordinals = [r['source_ordinal'] for r in rows]
    summary = {
        'schema': 'cross-c1-source-map-summary-v1',
        'source_bag': args.source_bag,
        'derived_bag': args.derived_bag,
        'source_topic': SRC_TOPIC,
        'derived_topic': DST_TOPIC,
        'source_count': len(source),
        'derived_count': len(derived),
        'matched_count': len(rows),
        'duplicate_source_ordinals': duplicates,
        'source_ordinal_strictly_increasing': all(
            b > a for a, b in zip(ordinals, ordinals[1:])),
        'source_ordinal_min': min(ordinals), 'source_ordinal_max': max(ordinals),
        'match_l2_max': float(l2_values.max()),
        'match_l2_mean': float(l2_values.mean()),
        'match_cosine_min': float(cos_values.min()),
        'match_cosine_mean': float(cos_values.mean()),
        'derived_size': [derived[0]['width'], derived[0]['height']],
        'source_size': [source[0]['width'], source[0]['height']],
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out_jsonl)), exist_ok=True)
    with open(args.out_jsonl, 'w') as stream:
        for row in rows:
            stream.write(json.dumps(row, sort_keys=True) + '\n')
    with open(args.summary, 'w') as stream:
        json.dump(summary, stream, indent=2, sort_keys=True)
        stream.write('\n')
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == '__main__':
    raise SystemExit(main())
