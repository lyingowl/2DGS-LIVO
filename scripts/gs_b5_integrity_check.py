#!/usr/bin/env python3
"""GS-B5 integrity checks on the actual run artifacts (read-only)."""
import argparse
import csv
import json
import math
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _rows(path):
    with open(path) as stream:
        return list(csv.DictReader(stream))


def _events(run_dir):
    return [json.loads(line) for line in open(Path(run_dir) / 'r4/events.jsonl')]


def _decisions(run_dir):
    rows = []
    for line in open(Path(run_dir) / 'pair_live.jsonl'):
        try:
            row = json.loads(line)
        except Exception:
            continue
        if 'decision' in row:
            rows.append(row)
    return rows


def _identity_set(rows, split, accepted):
    out = set()
    for row in rows:
        if row.get('decision') != accepted:
            continue
        if str(row.get('split') or '') != split:
            continue
        out.add((row.get('camera_image_md5'), round(float(row.get('camera_header_ts')), 6)))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--off-attempt', required=True)
    parser.add_argument('--on-attempt', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    off_run = next(path for path in Path(args.off_attempt).iterdir()
                   if path.is_dir() and (path / 'r4/events.jsonl').exists())
    on_run = next(path for path in Path(args.on_attempt).iterdir()
                  if path.is_dir() and (path / 'r4/events.jsonl').exists())
    rows = _rows(on_run / 'history_replay_log.csv')
    events = _events(on_run)
    selected = {int(row['iteration']): row for row in events
                if row.get('stage') == 'selected' and row.get('iteration') is not None}
    accept = [row for row in events if row.get('stage') == 'accept_train']
    accept_uids = {int(row['frame_uid']) for row in accept
                   if row.get('frame_uid') is not None}
    progress = {row.get('occurrence_id'): row.get('bag_progress_sec')
                for row in events if row.get('stage') == 'rgb_received'}

    ref_p = random.Random(0)
    ref_u = random.Random(1)
    p_ok = u_ok = True
    hit_ok = index_ok = cap_ok = window_size_ok = True
    replay_uids = set()
    original_outside = 0
    for row in rows:
        p_ok = p_ok and abs(float(row['p_draw']) - ref_p.random()) < 1e-15
        u_ok = u_ok and abs(float(row['u_draw']) - ref_u.random()) < 1e-15
        hit = row['hit'] == 'True'
        hit_ok = hit_ok and hit == (float(row['p_draw']) < 0.3)
        if row['replay'] == 'True':
            size = int(row['sample_pool_size'])
            index = int(row['sample_index'])
            index_ok = index_ok and index == int(math.floor(float(row['u_draw']) * size))
            cap_ok = cap_ok and 0 < size <= 32 and int(row['pool_size_at_draw']) <= 32
            replay_uids.add(int(row['uid']))
        else:
            if row['in_provider_window'] == 'False':
                original_outside += 1
        window_size_ok = window_size_ok and int(row['window_size']) <= 32

    off_decisions = _decisions(off_run)
    on_decisions = _decisions(on_run)
    train_off = _identity_set(off_decisions, 'train', 'accepted')
    train_on = _identity_set(on_decisions, 'train', 'accepted')
    test_off = _identity_set(off_decisions, 'test', 'accepted')
    test_on = _identity_set(on_decisions, 'test', 'accepted')
    from collections import Counter
    off_reasons = Counter(row.get('reason') for row in off_decisions
                          if row.get('decision') == 'rejected')
    on_reasons = Counter(row.get('reason') for row in on_decisions
                         if row.get('decision') == 'rejected')
    off_flushed = Counter(row.get('decision') for row in off_decisions
                          if row.get('decision') == 'flushed')
    on_flushed = Counter(row.get('decision') for row in on_decisions
                         if row.get('decision') == 'flushed')

    payload = dict(
        schema='gs-b5-integrity-v1',
        on_history=dict(
            rows=len(rows),
            unique_iterations=len({int(row['iteration']) for row in rows}),
            exact_r4_selected_iterations=(
                {int(row['iteration']) for row in rows} == set(selected)),
            p_matches_seed0=p_ok,
            u_matches_seed1=u_ok,
            hit_rule=hit_ok,
            sample_index_floor_rule=index_ok,
            capacity_ok=cap_ok,
            window_size_ok=window_size_ok,
            replay_uids_subset_accepted_train=replay_uids.issubset(accept_uids),
            original_path_outside_window=original_outside,
            draws=sum(1 for _ in rows),
        ),
        identities=dict(
            accepted_train_off=len(train_off), accepted_train_on=len(train_on),
            accepted_train_equal=bool(train_off == train_on),
            accepted_test_off=len(test_off), accepted_test_on=len(test_on),
            accepted_test_equal=bool(test_off == test_on),
            rejected_reasons_off=dict(off_reasons),
            rejected_reasons_on=dict(on_reasons),
            flushed_off=dict(off_flushed), flushed_on=dict(on_flushed),
        ),
        off_history_absent=dict(
            log_absent=not (off_run / 'history_replay_log.csv').exists(),
            summary_absent=not (off_run / 'model/history_replay_summary.json').exists(),
            b5_log_marker_absent=('[B5] history_replay_stats' not in
                                  (Path(args.off_attempt) / 'train.log').read_text()),
        ),
        note='The OFF/ON accepted train and test identity sets are compared by '
             'image_md5 + source_time. Rejection/flush counts are scheduling '
             'outcomes and are reported, not attributed to replay.',
    )
    payload['ok'] = bool(
        payload['on_history']['exact_r4_selected_iterations']
        and p_ok and u_ok and hit_ok and index_ok and cap_ok
        and window_size_ok
        and payload['on_history']['replay_uids_subset_accepted_train']
        and train_off == train_on and test_off == test_on
        and payload['off_history_absent']['log_absent']
        and payload['off_history_absent']['summary_absent']
        and payload['off_history_absent']['b5_log_marker_absent'])
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
