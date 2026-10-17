#!/usr/bin/env python3
"""SVC-D2: reconstructable cloud candidates in the single SVC-R attempt.

Reads only the existing attempt's R4 accept_train/source ledger and the real
BoundaryLedger inputs/provenance files.  It does not open the bag, start ROS,
or infer a global sampling frequency from 3 candidate times / 0.5 s.

The probe does not log ``input_provenance``/``evidence_id``, so this audit
cannot prove actual matched-cloud provenance identity or actual production
rejections.  It reports only: (a) candidates reconstructable from the probe's
matched-cloud source time plus one bag header, (b) header-ambiguous candidates,
and (c) candidate availability windows under the explicit ``[t, t+0.5)``
boundary and min_dt/minspan timing.  None of these is a cell confirmation.

Run:
    python scripts/s6_dynamic_order_window_audit.py \
      --attempt output/s6/tmr_preflight/service_runtime_r1/attempts/attempt_20261023T073003Z/ctl_s0
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import sqlite3
import statistics

WINDOW_SEC = 0.5
TARGET_PROGRESS_SEC = 140.0
MIN_OBSERVATION_DT_SEC = 0.01
MIN_OBSERVATION_SPAN_SEC = 0.05
WINDOW_BOUNDARY = '[t,t+0.5)'
MAP_CONFIRMATION_BOUNDARY = '[latest-0.5,latest] plus min_dt/minspan'


def _read_jsonl(path):
    rows = []
    with open(path, encoding='utf-8') as stream:
        for line in stream:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _finite(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def _load_cloud_provenance(attempt):
    rows = _read_jsonl(attempt / 'bag_provenance.jsonl')
    by_header = defaultdict(list)
    for row in rows:
        if row.get('topic_key') != 'cloud':
            continue
        header = row.get('header_time_sec')
        if not _finite(header):
            continue
        row = dict(row)
        row['admitted'] = (row.get('bag_progress_sec') is not None
                           and float(row['bag_progress_sec']) <= TARGET_PROGRESS_SEC)
        by_header[round(float(header), 6)].append(row)
    return by_header


def _ledger_counts(attempt):
    path = attempt / 'model/tmr_r3/inputs.sqlite3'
    if not path.exists():
        return {}
    db = sqlite3.connect(str(path))
    try:
        rows = db.execute(
            'select topic,status,count(*) from inputs group by topic,status'
        ).fetchall()
    finally:
        db.close()
    return {'%s:%s' % (topic, status): int(count)
            for topic, status, count in rows}


def _accepted_train(attempt):
    rows = _read_jsonl(attempt / 'r4/events.jsonl')
    return [row for row in rows if row.get('stage') == 'accept_train']


def _probe_frames(attempt):
    rows = _read_jsonl(attempt / 'model/frame_identity_probe.jsonl')
    by_uid = {}
    drops = Counter()
    for row in rows:
        if row.get('event') == 'frame':
            by_uid[int(row['uid'])] = row
        elif row.get('event') == 'drop':
            drops[str(row.get('reason'))] += 1
    return by_uid, drops


def _timing_eligible(members):
    """True if >=3 sorted times satisfy min_dt gaps and min span.

    This is a *candidate timing* check on reconstructed cloud source times,
    not a same-cell confirmation and not an admission decision.
    """
    times = sorted(float(t) for t in members)
    for i in range(len(times)):
        for j in range(i + 1, len(times)):
            if times[j] - times[i] < MIN_OBSERVATION_DT_SEC:
                continue
            for k in range(j + 1, len(times)):
                if (times[k] - times[j] >= MIN_OBSERVATION_DT_SEC
                        and times[k] - times[i] >= MIN_OBSERVATION_SPAN_SEC):
                    return True
    return False


def _windows(times):
    ordered = sorted(set(float(t) for t in times))
    rows = []
    for start in ordered:
        members = [t for t in ordered if start <= t < start + WINDOW_SEC]
        rows.append({
            'window_start_ts': start,
            'window_end_ts': start + WINDOW_SEC,
            'distinct_candidate_times': len(members),
            'span_sec': (max(members) - min(members)) if members else 0.0,
            'timing_eligible_ge3': bool(len(members) >= 3
                                        and _timing_eligible(members)),
        })
    return ordered, rows


def audit(attempt):
    attempt = Path(attempt)
    clouds = _load_cloud_provenance(attempt)
    probe, drops = _probe_frames(attempt)
    accepts = _accepted_train(attempt)
    candidate_observations = []
    ambiguous_candidates = []
    not_lidar_bound = []
    missing_probe = []
    for accept in accepts:
        uid = int(accept['frame_uid'])
        frame = probe.get(uid)
        if frame is None:
            missing_probe.append(uid)
            continue
        if frame.get('split') != 'train':
            continue
        if not bool(frame.get('lidar_depth_bound')):
            not_lidar_bound.append(uid)
            continue
        cloud_ts = frame.get('lidar_cloud_ts')
        if not _finite(cloud_ts):
            not_lidar_bound.append(uid)
            continue
        candidates = clouds.get(round(float(cloud_ts), 6), ())
        admitted = [row for row in candidates if row.get('admitted')]
        record = {
            'frame_uid': uid,
            'camera_header_ts': frame.get('header_ts'),
            'cloud_source_ts': float(cloud_ts),
            'matched_cloud_records': len(candidates),
            'admitted_cloud_records': len(admitted),
            'record_indices': sorted({int(row['bag_record_index'])
                                      for row in admitted}),
        }
        # A unique admitted record-level bag boundary is reconstructable from
        # the probe source time plus one bag header.  Multiple records at the
        # same header or no match are header-ambiguous candidates, not proof of
        # a production provenance rejection.
        if len(candidates) == 1 and len(admitted) == 1:
            candidate_observations.append(record)
        else:
            record['reason'] = ('no_cloud_provenance_match' if not candidates
                                else 'ambiguous_or_unknown_cloud_provenance')
            ambiguous_candidates.append(record)

    distinct_candidate = sorted({row['cloud_source_ts'] for row in candidate_observations})
    ordered, windows = _windows(distinct_candidate)
    counts = [row['distinct_candidate_times'] for row in windows]
    spans = [row['span_sec'] for row in windows]
    gaps = [b - a for a, b in zip(ordered, ordered[1:])]

    def summary(values):
        if not values:
            return {'n': 0}
        return {
            'n': len(values), 'min': min(values), 'max': max(values),
            'mean': statistics.fmean(values),
            'median': statistics.median(values),
            'p90': sorted(values)[max(0, math.ceil(0.9 * len(values)) - 1)],
        }

    accepted_train = len([a for a in accepts
                          if probe.get(int(a['frame_uid']), {}).get('split') == 'train'])
    timing_eligible_windows = sum(
        1 for row in windows if row['timing_eligible_ge3'])
    return {
        'schema': 'tmr-dynamic-order-window-audit-v2',
        'attempt': str(attempt),
        'inputs_read': [
            'r4/events.jsonl', 'model/frame_identity_probe.jsonl',
            'model/tmr_r3/inputs.sqlite3', 'bag_provenance.jsonl'],
        'bag_read': False,
        'window_sec': WINDOW_SEC,
        'window_boundary': WINDOW_BOUNDARY,
        'map_confirmation_boundary': MAP_CONFIRMATION_BOUNDARY,
        'min_observation_dt_sec': MIN_OBSERVATION_DT_SEC,
        'min_observation_span_sec': MIN_OBSERVATION_SPAN_SEC,
        'target_progress_sec': TARGET_PROGRESS_SEC,
        'candidate_kind': ('reconstructable from probe matched-cloud source time '
                           'plus a unique bag header; not actual matched-cloud '
                           'provenance identity'),
        'actual_input_provenance_available': False,
        'actual_evidence_id_available': False,
        'admitted_rule': 'bag_progress_sec <= target_progress_sec (no run/hash check)',
        'semantics': ('130-style counts are reconstructable candidate observations, '
                      '223-style counts are header-ambiguous candidates, and 5/130 '
                      'is a candidate availability window. They are not actual '
                      'matched-cloud provenance counts, not proven production '
                      'provenance rejections, and not same-cell 3-hit confirmation.'),
        'counts': {
            'accept_train_events': len(accepts),
            'accepted_train_frames': accepted_train,
            'reconstructable_candidate_observations': len(candidate_observations),
            'distinct_candidate_cloud_source_ts': len(distinct_candidate),
            'not_lidar_bound': len(not_lidar_bound),
            'header_ambiguous_candidates': len(ambiguous_candidates),
            'missing_probe_frame': len(missing_probe),
            'camera_probe_drops': dict(drops),
            'ledger_inputs': _ledger_counts(attempt),
        },
        'filter_coverage': {
            'low_motion_drops': int(drops.get('low_motion', 0)),
            'accepted_train_over_accepted_train_plus_low_motion': (
                float(accepted_train) /
                max(1, accepted_train + int(drops.get('low_motion', 0)))),
            'limitation': ('CameraProvider keyframe-level low-motion filtering removes '
                           'observations before dynamic admission. A stationary camera '
                           'watching a moving object can therefore yield no candidate '
                           'camera/cloud observation; the ordered channel does not '
                           'claim coverage beyond accepted keyframes.'),
        },
        'distinct_observation_gaps_sec': summary(gaps),
        'window_distinct_observations': summary(counts),
        'window_span_sec': summary(spans),
        'max_window': (max(windows, key=lambda row: (
            row['distinct_candidate_times'], row['span_sec']))
            if windows else None),
        'candidate_windows_ge3': sum(1 for c in counts if c >= 3),
        'candidate_windows_ge3_fraction': (
            sum(1 for c in counts if c >= 3) / len(counts) if counts else 0.0),
        'candidate_windows_ge3_timing_eligible': timing_eligible_windows,
        'candidate_windows_ge3_timing_eligible_fraction': (
            timing_eligible_windows / len(windows) if windows else 0.0),
        'window_boundary_note': ('[t,t+0.5) on distinct reconstructed candidate '
                                 'source timestamps; map confirmation uses '
                                 '[latest-0.5,latest] plus min_dt/minspan'),
        'reconstructable_candidates': candidate_observations,
        'header_ambiguous_candidates': ambiguous_candidates[:50],
        'not_claimed': [
            'any same-cell 3-hit confirmation or dynamic detection rate',
            'a global fixed sampling frequency derived from 3 candidate times / 0.5 s',
            'actual matched-cloud provenance identity (probe lacks the fields)',
            'actual production unknown-provenance rejection counts',
            'coverage for static-camera/moving-object scenes rejected by low-motion',
            'new ROS/GPU/bag execution',
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', required=True)
    parser.add_argument('--output', default='')
    args = parser.parse_args()
    result = audit(args.attempt)
    text = json.dumps(result, indent=2, sort_keys=True) + '\n'
    if args.output:
        Path(args.output).write_text(text, encoding='utf-8')
    print(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
