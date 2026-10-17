#!/usr/bin/env python3
"""Minimal schema test: same-stamp LIO accepted, RGB VIO excluded, resend no hit."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.tm_dynamic_cloud_d5.cloud_schema import classify_layout, parse_xyz  # noqa: E402
from scripts.tm_dynamic_cloud_d5.ingest import IngestGate  # noqa: E402
from utils.tmr_handshake import (  # noqa: E402
    BAG_PROVENANCE_SCHEMA, BagRecord, BagRecordProvenanceReader,
    BagRecordProvenanceWriter,
)

STAMP = 1732437229.742853
RUN = 'd5-schema-test'
BAG_SHA = 'a' * 64


def _header(seq, stamp=STAMP):
    from std_msgs.msg import Header
    import rospy
    h = Header()
    h.seq = int(seq)
    h.stamp = rospy.Time.from_sec(float(stamp))
    h.frame_id = 'camera_init'
    return h


def _fields(spec):
    from sensor_msgs.msg import PointField
    return [PointField(name, offset, PointField.FLOAT32, 1) for name, offset in spec]


def lio_msg(seq=2, stamp=STAMP, points=((1.0, 2.0, 3.0), (4.0, 5.0, 6.0))):
    from sensor_msgs.msg import PointCloud2
    spec = [('x', 0), ('y', 4), ('z', 8), ('normal_x', 16), ('normal_y', 20),
            ('normal_z', 24), ('intensity', 32), ('curvature', 36)]
    n = len(points)
    raw = np.zeros((n, 48), dtype=np.uint8)
    for i, (x, y, z) in enumerate(points):
        raw[i, 0:4] = np.asarray([x], dtype='<f4').view(np.uint8)
        raw[i, 4:8] = np.asarray([y], dtype='<f4').view(np.uint8)
        raw[i, 8:12] = np.asarray([z], dtype='<f4').view(np.uint8)
        raw[i, 32:36] = np.asarray([0.5], dtype='<f4').view(np.uint8)
        raw[i, 36:40] = np.asarray([0.1], dtype='<f4').view(np.uint8)
    m = PointCloud2()
    m.header = _header(seq, stamp)
    m.height = 1
    m.width = n
    m.fields = _fields(spec)
    m.is_bigendian = False
    m.point_step = 48
    m.row_step = 48 * n
    m.is_dense = True
    m.data = raw.tobytes()
    return m


def vio_msg(seq=3, stamp=STAMP):
    from sensor_msgs.msg import PointCloud2
    spec = [('x', 0), ('y', 4), ('z', 8), ('rgb', 16), ('normal_x', 32),
            ('normal_y', 36), ('normal_z', 40)]
    n = 2
    raw = np.zeros((n, 48), dtype=np.uint8)
    raw[0, 0:12] = np.asarray([1.0, 2.0, 3.0], dtype='<f4').view(np.uint8)
    m = PointCloud2()
    m.header = _header(seq, stamp)
    m.height = 1
    m.width = n
    m.fields = _fields(spec)
    m.is_bigendian = False
    m.point_step = 48
    m.row_step = 48 * n
    m.is_dense = True
    m.data = raw.tobytes()
    return m


def write_sidecar(path, rows):
    writer = BagRecordProvenanceWriter(path, run_id=RUN, bag_sha256=BAG_SHA, origin_sec=0.0)
    for index, topic, stamp, seq in rows:
        writer.record(BagRecord(index=index, topic=topic, bag_time_sec=stamp,
                                header_time_sec=stamp),
                      header_time_sec=stamp, header_seq=seq)
    writer.close()


def main():
    out = Path(sys.argv[sys.argv.index('--out') + 1]) if '--out' in sys.argv else None
    tmp = Path(tempfile.mkdtemp(prefix='d5schema-'))
    side = tmp / 'prov.jsonl'
    write_sidecar(side, [
        (43, '/cloud_registered', STAMP, 3),   # VIO same stamp
        (42, '/cloud_registered', STAMP, 2),   # LIO same stamp
    ])
    reader = BagRecordProvenanceReader(side, run_id=RUN, bag_sha256=BAG_SHA)
    gate = IngestGate(reader=reader, cloud_topic='/cloud_registered')
    vio = vio_msg(3)
    lio = lio_msg(2)
    d_vio = gate.admit(vio)
    d_lio1 = gate.admit(lio)
    d_lio2 = gate.admit(lio)  # same message, no new sidecar line
    d_vio2 = gate.admit(vio)
    pts = parse_xyz(lio)
    checks = {
        'same_stamp': abs(vio.header.stamp.to_sec() - lio.header.stamp.to_sec()) < 1e-12,
        'layout_lio': classify_layout(lio.fields)[0] == 'lio',
        'layout_vio': classify_layout(vio.fields)[0] == 'vio',
        'vio_excluded': (not d_vio['admitted']) and d_vio['reason'] == 'rgb_layout_excluded',
        'lio_admitted': d_lio1['admitted'] and d_lio1['source']['bag_record_index'] == 42,
        'lio_source_key': tuple(d_lio1['source']['source_key']) == (42, 2),
        'resend_without_sidecar_no_hit': (not d_lio2['admitted']),
        'vio_excluded_again': (not d_vio2['admitted']),
        'parsed_xyz': bool(np.allclose(pts, np.asarray([[1, 2, 3], [4, 5, 6]], dtype=np.float32))),
    }
    # A real re-publish writes a fresh sidecar line carrying the same source
    # record+wire-seq.  The gate must report duplicate and never call the core.
    side_dup = tmp / 'prov_dup.jsonl'
    write_sidecar(side_dup, [(42, '/cloud_registered', STAMP, 2)])
    reader_dup = BagRecordProvenanceReader(side_dup, run_id=RUN, bag_sha256=BAG_SHA)
    gate_dup = IngestGate(reader=reader_dup, cloud_topic='/cloud_registered')
    d_dup1 = gate_dup.admit(lio)
    with open(side_dup, 'a') as stream:
        # Real re-publish: a new sidecar line with the same source record+seq.
        stream.write(json.dumps(dict(
            schema=BAG_PROVENANCE_SCHEMA, run_id=RUN, bag_sha256=BAG_SHA,
            bag_record_index=42, topic_key='cloud', ros_topic='/cloud_registered',
            bag_time_sec=STAMP, bag_progress_sec=STAMP,
            header_time_sec=STAMP, header_seq=2), sort_keys=True) + '\n')
    d_dup2 = gate_dup.admit(lio)
    checks['resend_duplicate'] = (d_dup1['admitted'] and not d_dup2['admitted']
                                  and d_dup2['reason'] == 'same_source_scan')
    checks['resend_duplicate_no_core'] = gate_dup.counts['admitted'] == 1
    # Missing provenance must be unknown, not guessed from arrival order.
    side2 = tmp / 'prov_missing.jsonl'
    write_sidecar(side2, [(44, '/cloud_registered', STAMP + 1.0, 9)])
    reader2 = BagRecordProvenanceReader(side2, run_id=RUN, bag_sha256=BAG_SHA)
    gate2 = IngestGate(reader=reader2, cloud_topic='/cloud_registered')
    d_missing = gate2.admit(lio_msg(seq=10, stamp=STAMP + 2.0))
    checks['missing_source_unknown'] = (not d_missing['admitted']) and d_missing['reason'] == 'source_unknown'
    payload = dict(schema='tmr-d5-schema-test-v1', ok=all(checks.values()),
                   checks=checks, decisions=dict(vio=d_vio, lio_first=d_lio1,
                                                 lio_resend=d_lio2, vio_again=d_vio2,
                                                 missing=d_missing),
                   counters=gate.counts, sidecar=str(side),
                   sidecar_sha256=__import__('hashlib').sha256(side.read_bytes()).hexdigest())
    text = json.dumps(payload, indent=2, sort_keys=True) + '\n'
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)
    print(text)
    return 0 if payload['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
