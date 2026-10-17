"""KF-D: reproduce zero-completion classes from an existing formal attempt.

Read-only over the attempt: events.sqlite3, frame_lifecycle.csv,
tmr_r3/inputs.sqlite3 and bag_provenance.jsonl.  Local frame UIDs are used only
inside one arm; content identity (image_md5) is never used to join arms.

Run (no GPU needed):
    CUDA_VISIBLE_DEVICES="" python scripts/tm_kf_d_diagnose.py \
        --attempt output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z \
        --out output/s6/tmr_preflight/post_n5/analysis/kf_d.json
"""
import argparse
import collections
import csv
import json
import math
from pathlib import Path
import sqlite3

BIN_SEC = 20.0
SERVICE_WARMUP_SEC = 5.0


def load_events(arm):
    db = sqlite3.connect(str(arm / 'r4' / 'events.sqlite3'))
    try:
        return [json.loads(row[0]) for row in
                db.execute('SELECT payload FROM events ORDER BY event_id')]
    finally:
        db.close()


def load_lifecycle(arm):
    with (arm / 'model' / 'frame_lifecycle.csv').open() as stream:
        return list(csv.DictReader(stream))


def load_inputs(arm):
    path = arm / 'model' / 'tmr_r3' / 'inputs.sqlite3'
    if not path.exists():
        return {}
    db = sqlite3.connect(str(path))
    try:
        status = collections.Counter()
        reasons = collections.Counter()
        for topic, state, payload in db.execute(
                'SELECT topic,status,payload FROM inputs'):
            status[(topic, state)] += 1
            if state in ('unknown', 'future', 'discarded'):
                reasons[(topic, state, json.loads(payload).get('reason'))] += 1
        return dict(status={f'{k[0]}:{k[1]}': v for k, v in sorted(status.items())},
                    reasons=[dict(topic=t, status=s, reason=r, count=n)
                             for (t, s, r), n in reasons.most_common()])
    finally:
        db.close()


def provenance_stats(arm):
    path = arm / 'bag_provenance.jsonl'
    if not path.exists():
        return None
    records = [json.loads(line) for line in path.read_text().splitlines()
               if line.strip()]
    by_topic = collections.defaultdict(list)
    for record in records:
        by_topic[record.get('topic_key', record.get('ros_topic'))].append(record)
    result = {}
    for topic, rows in sorted(by_topic.items()):
        header = collections.Counter(r.get('header_time_sec') for r in rows)
        duplicates = [key for key, count in header.items() if count > 1]
        result[topic] = dict(
            records=len(rows), unique_headers=len(header),
            duplicate_header_groups=len(duplicates),
            records_in_duplicate_groups=sum(header[k] for k in duplicates))
    return result


def classify_arm(attempt, arm_name):
    arm = attempt / arm_name
    rows = load_lifecycle(arm)
    events = load_events(arm)
    ready = next((e for e in events if e['stage'] == 'ready'), None)
    deadline = next((e for e in events if e['stage'] == 'deadline_bound'), None)
    ready_ns = None if ready is None else int(ready['monotonic_ns'])
    deadline_ns = (None if deadline is None
                   else int(deadline.get('common_deadline_ns')))
    by_occurrence = collections.defaultdict(list)
    accept_by_uid = collections.defaultdict(list)
    completed_occurrences = set()
    for event in events:
        oid = event.get('occurrence_id')
        if oid:
            by_occurrence[oid].append(event)
        if event['stage'] == 'accept_train':
            accept_by_uid[int(event['frame_uid'])].append(event)
        if event['stage'] == 'optimizer_completed' and oid:
            completed_occurrences.add(oid)

    train_rows = {int(r['frame_uid']): r for r in rows if r.get('split') == 'train'}
    zero = {uid: row for uid, row in train_rows.items()
            if row.get('n_updates') in ('0', 0) or int(row.get('n_updates', -1)) == 0}
    classes = collections.Counter()
    class_rows = {}
    skip_reasons = collections.Counter()
    exit_cross = collections.Counter()
    latency = []
    bins = collections.Counter()

    for uid, row in sorted(zero.items()):
        occurrences = accept_by_uid.get(uid, [])
        if not occurrences:
            label = 'U'
            reason = 'no accept_train event for lifecycle train UID'
            occurrences_view = []
        else:
            occurrences_view = []
            has_conflict = False
            selected_total = 0
            attempts = []
            for accept in occurrences:
                oid = accept['occurrence_id']
                stages = [e['stage'] for e in by_occurrence.get(oid, [])]
                selected = stages.count('selected')
                skipped = stages.count('skip')
                completed = stages.count('optimizer_completed')
                selected_total += selected
                attempts.append(dict(occurrence_id=oid, selected=selected,
                                     skipped=skipped, completed=completed,
                                     stages=stages))
                if completed:
                    has_conflict = True
                if selected:
                    for event in by_occurrence.get(oid, []):
                        if event['stage'] == 'skip':
                            skip_reasons[event.get('reason')] += 1
                if selected and not completed:
                    first_sel = next((e for e in by_occurrence.get(oid, [])
                                      if e['stage'] == 'selected'), None)
                    if first_sel is not None:
                        latency.append((first_sel['monotonic_ns']
                                        - accept['monotonic_ns']) / 1e9)
            occurrences_view = attempts
            if has_conflict:
                label, reason = 'U', 'optimizer_completed contradicts zero lifecycle updates'
            elif selected_total == 0:
                label, reason = 'A', 'accepted and fully logged, never selected'
            elif all(a['selected'] == a['skipped'] for a in attempts
                     if a['selected'] > 0):
                label, reason = 'B', 'every selected attempt has an explicit skip'
            else:
                label, reason = 'C', 'selected attempt has no terminal skip/completion'

        exit_iter = int(row.get('exit_iter', -1) or -1)
        exit_reason = (row.get('exit_reason') or '').strip()
        if exit_iter >= 0 and exit_reason:
            exit_state = 'left_window_before_end'
        elif exit_iter == -1:
            exit_state = 'in_window_at_end'
        else:
            exit_state = 'unknown'
        exit_cross[exit_state] += 1

        accept_ns = None
        if occurrences:
            accept_ns = min(int(a['monotonic_ns']) for a in occurrences)
        if accept_ns is not None and ready_ns is not None:
            bins[int(max(0.0, (accept_ns - ready_ns) / 1e9) // BIN_SEC)] += 1
        else:
            bins['unknown'] += 1

        classes[label] += 1
        class_rows[uid] = dict(
            frame_uid=uid, image_md5=row.get('image_md5'),
            n_selections=int(row.get('n_selections', -1) or -1),
            n_updates=int(row.get('n_updates', -1) or -1),
            primary_class=label, primary_reason=reason,
            exit_state=exit_state, exit_iter=exit_iter, exit_reason=exit_reason,
            entry_iter=int(row.get('entry_iter', -1) or -1),
            first_selection_iter=int(row.get('first_sel_iter', -1) or -1),
            accept_monotonic_ns=accept_ns,
            accept_bin_20s=(None if accept_ns is None or ready_ns is None
                            else int(max(0.0, (accept_ns - ready_ns) / 1e9) // BIN_SEC)),
            occurrences=occurrences_view)

    # Service-window denominator is reported separately from all accepted train.
    service_accept = 0
    if ready_ns is not None:
        start = ready_ns + int(SERVICE_WARMUP_SEC * 1e9)
        end = deadline_ns if deadline_ns is not None else None
        for events_for_uid in accept_by_uid.values():
            for accept in events_for_uid:
                ns = int(accept['monotonic_ns'])
                if ns >= start and (end is None or ns < end):
                    service_accept += 1

    total_zero = len(zero)
    if sum(classes.values()) != total_zero:
        raise AssertionError('KF-D classes do not conserve the denominator')
    return dict(
        arm=arm_name,
        lifecycle_train=len(train_rows),
        accept_train_events=sum(len(v) for v in accept_by_uid.values()),
        zero_completion=total_zero,
        classes=dict(classes),
        class_sum=sum(classes.values()),
        class_rows=class_rows,
        skip_reasons=dict(skip_reasons),
        exit_cross=dict(exit_cross),
        accept_bins_20s={str(k): v for k, v in sorted(bins.items(),
                                                       key=lambda kv: str(kv[0]))},
        first_selection_latency_sec=dict(
            count=len(latency),
            min=min(latency) if latency else None,
            p50=sorted(latency)[len(latency) // 2] if latency else None,
            max=max(latency) if latency else None),
        service_window_accept_train=service_accept,
        service_window=[None if ready_ns is None else ready_ns + int(SERVICE_WARMUP_SEC * 1e9),
                        deadline_ns],
        inputs=load_inputs(arm),
        provenance=provenance_stats(arm),
        source_fields=['frame_lifecycle.csv:frame_uid,image_md5,n_selections,n_updates,'
                       'entry_iter,first_sel_iter,exit_iter,exit_reason',
                       'events.sqlite3:accept_train.frame_uid, occurrence_id; '
                       'selected/skip/optimizer_completed.occurrence_id',
                       'inputs.sqlite3:topic,status,payload.reason',
                       'bag_provenance.jsonl:topic_key,header_time_sec'])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', required=True)
    parser.add_argument('--arms', nargs='+', default=['ctl_s0', 'n5_s0'])
    parser.add_argument('--appendix-arm', default='ctl_s1')
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    attempt = Path(args.attempt)
    output = dict(schema='tmr-kf-d-v1', attempt=str(attempt),
                  bin_sec=BIN_SEC, service_warmup_sec=SERVICE_WARMUP_SEC,
                  causal_scope=dict(
                      direct_per_occurrence=[
                          'selected -> skip with reason unknown_or_future_auxiliary_depth',
                          'no cloud future/pending/discarded rows in inputs.sqlite3',
                          'therefore the cloud status at the gate is unknown, not future',
                      ],
                      inferred_not_per_occurrence=[
                          'the specific cloud record behind each unknown provenance',
                          'duplicate-header -> _next_by_header None -> provenance None',
                          'not-yet-visible gap vs duplicate header is not separable from persisted data; reader summary counters are not written',
                      ],
                      missing_diagnostic='per-frame lidar_input_provenance status/reason in the skip event, plus BagRecordProvenanceReader.summary() at run end',
                  ),
                  arms={arm: classify_arm(attempt, arm) for arm in args.arms})
    appendix = attempt / args.appendix_arm
    if appendix.exists():
        output['appendix'] = {args.appendix_arm: classify_arm(attempt, args.appendix_arm)}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(output, indent=2, sort_keys=True, allow_nan=False) + '\n')
    summary = {arm: dict(zero=v['zero_completion'], classes=v['classes'],
                         service_window_accept_train=v['service_window_accept_train'])
               for arm, v in output['arms'].items()}
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
