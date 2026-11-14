#!/usr/bin/env python3
"""GS-B6 integrity checks on the four actual run artifacts (read-only)."""
import argparse
import csv
import json
import math
import random
from collections import Counter
from pathlib import Path


def _rows(path):
    with open(path) as stream:
        return list(csv.DictReader(stream))


def _events(run_dir):
    return [json.loads(line) for line in open(Path(run_dir) / 'r4/events.jsonl')]


def _decisions(run_dir):
    out = []
    for line in open(Path(run_dir) / 'pair_live.jsonl'):
        try:
            row = json.loads(line)
        except Exception:
            continue
        if 'decision' in row:
            out.append(row)
    return out


def _identity_set(rows, split, accepted):
    out = set()
    for row in rows:
        if row.get('decision') != accepted:
            continue
        if str(row.get('split') or '') != split:
            continue
        out.add((row.get('camera_image_md5'),
                 round(float(row.get('camera_header_ts')), 6)))
    return out


def _run_dir(attempt):
    return next(path for path in Path(attempt).iterdir()
                if path.is_dir() and (path / 'r4/events.jsonl').exists())


def _check_pair(on_attempt, off_attempt, seed):
    on_run = _run_dir(on_attempt)
    off_run = _run_dir(off_attempt)
    rows = _rows(on_run / 'history_replay_log.csv')
    events = _events(on_run)
    selected = {int(row['iteration']): row for row in events
                if row.get('stage') == 'selected' and row.get('iteration') is not None}
    accept = [row for row in events if row.get('stage') == 'accept_train']
    accept_uids = {int(row['frame_uid']) for row in accept
                   if row.get('frame_uid') is not None}

    ref_p = random.Random(seed)
    ref_u = random.Random(seed + 1)
    p_ok = u_ok = hit_ok = index_ok = cap_ok = window_size_ok = True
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
            index_ok = index_ok and index == int(math.floor(
                float(row['u_draw']) * size))
            cap_ok = cap_ok and 0 < size <= 32 and int(
                row['pool_size_at_draw']) <= 32
            replay_uids.add(int(row['uid']))
        elif row['in_provider_window'] == 'False':
            original_outside += 1
        window_size_ok = window_size_ok and int(row['window_size']) <= 32

    off_decisions = _decisions(off_run)
    on_decisions = _decisions(on_run)
    train_off = _identity_set(off_decisions, 'train', 'accepted')
    train_on = _identity_set(on_decisions, 'train', 'accepted')
    test_off = _identity_set(off_decisions, 'test', 'accepted')
    test_on = _identity_set(on_decisions, 'test', 'accepted')
    off_reasons = Counter(row.get('reason') for row in off_decisions
                          if row.get('decision') == 'rejected')
    on_reasons = Counter(row.get('reason') for row in on_decisions
                         if row.get('decision') == 'rejected')
    off_flushed = Counter(row.get('decision') for row in off_decisions
                          if row.get('decision') == 'flushed')
    on_flushed = Counter(row.get('decision') for row in on_decisions
                         if row.get('decision') == 'flushed')

    history = dict(
        rows=len(rows),
        unique_iterations=len({int(row['iteration']) for row in rows}),
        exact_r4_selected_iterations=(
            {int(row['iteration']) for row in rows} == set(selected)),
        p_matches_seed=p_ok,
        u_matches_seed_plus_one=u_ok,
        hit_rule=hit_ok,
        sample_index_floor_rule=index_ok,
        capacity_ok=cap_ok,
        window_size_ok=window_size_ok,
        replay_uids_subset_accepted_train=replay_uids.issubset(accept_uids),
        original_path_outside_window=original_outside,
        draws=len(rows),
        replays=sum(1 for row in rows if row['replay'] == 'True'),
        zero_update_replays=None,
        seed=seed,
    )
    history['zero_update_replays'] = _zero_update_replays(
        on_run, rows, selected)
    identities = dict(
        accepted_train_off=len(train_off), accepted_train_on=len(train_on),
        accepted_train_equal=bool(train_off == train_on),
        accepted_test_off=len(test_off), accepted_test_on=len(test_on),
        accepted_test_equal=bool(test_off == test_on),
        rejected_reasons_off=dict(off_reasons),
        rejected_reasons_on=dict(on_reasons),
        flushed_off=dict(off_flushed), flushed_on=dict(on_flushed),
    )
    off_absent = dict(
        log_absent=not (off_run / 'history_replay_log.csv').exists(),
        summary_absent=not (off_run / 'model/history_replay_summary.json').exists(),
        b5_log_marker_absent=('[B5] history_replay_stats'
                              not in (Path(off_attempt) / 'train.log').read_text()),
    )
    ok = bool(
        history['exact_r4_selected_iterations'] and p_ok and u_ok and hit_ok
        and index_ok and cap_ok and window_size_ok
        and history['replay_uids_subset_accepted_train']
        and train_off == train_on and test_off == test_on
        and off_absent['log_absent'] and off_absent['summary_absent']
        and off_absent['b5_log_marker_absent'])
    return dict(seed=seed, history=history, identities=identities,
                off_history_absent=off_absent, ok=ok)


def _zero_update_replays(run_dir, rows, selected):
    events = _events(run_dir)
    valid = [row for row in events
             if row.get('stage') == 'optimizer_completed'
             and row.get('completion_evidence') == 'cuda_event_synchronize'
             and row.get('finite_loss') is True
             and row.get('effective_gradient') is True]
    tokens = {}
    for row in valid:
        tokens[row.get('step_token')] = row
    valid_pairs = {(int(row['iteration']), row.get('occurrence_id'))
                   for row in tokens.values()}
    count = 0
    for row in rows:
        if row['replay'] != 'True':
            continue
        sel = selected.get(int(row['iteration']))
        if sel is None or (int(row['iteration']), sel.get('occurrence_id')) not in valid_pairs:
            count += 1
    return count


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--pair0-on', required=True)
    parser.add_argument('--pair0-off', required=True)
    parser.add_argument('--pair1-on', required=True)
    parser.add_argument('--pair1-off', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    pair0 = _check_pair(args.pair0_on, args.pair0_off, 0)
    pair1 = _check_pair(args.pair1_on, args.pair1_off, 1)
    payload = dict(
        schema='gs-b6-integrity-v1',
        pair0=pair0,
        pair1=pair1,
        ok=bool(pair0['ok'] and pair1['ok']),
        note='Pair identity sets are compared by image_md5 + source_time. '
             'Rejection/flush counts are scheduling outcomes, not replay effects.',
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
