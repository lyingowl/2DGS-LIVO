"""Shared raw-row run integrity audit for TM1 and TM4; no metric inference."""
import csv
import os
from collections import defaultdict
import math
from utils.rgb_metrics import METRIC_SCHEMA, METRIC_VERSION

EVENT_SCHEMA = "1"
EVENT_VERSION = "lifecycle_events_v1"

def validate_identity_rows(rows, source, *, unique_image=False):
    """Validate raw records BEFORE constructing any lossy MD5 dictionary.

    Different phase/iteration events are legal. Same-content occurrences with
    distinct UIDs are ambiguous for MD5 pairing and are explicitly rejected.
    """
    errors, mapping, reverse, splits, events = [], {}, {}, defaultdict(set), set()
    for index, row in enumerate(rows):
        label = '%s:%d' % (source, index + 2)
        md5 = row.get('image_md5', '')
        uid = row.get('frame_uid', row.get('uid', ''))
        if not md5 or len(md5) != 32 or any(c not in '0123456789abcdefABCDEF' for c in md5):
            errors.append(label + ': missing/invalid image_md5')
            continue
        try:
            if int(uid) < 0:
                raise ValueError()
        except (ValueError, TypeError):
            errors.append(label + ': missing/invalid UID')
            continue
        uid = str(int(uid))
        split = row.get('split', '')
        if split == 'train_history':
            split = 'train'
        # fixed_set is an evaluation support domain, not a train/test assignment.
        if split in ('train', 'test'):
            splits[md5].add(split)
        elif split != 'fixed_set':
            errors.append(label + ': missing/invalid split')
        if md5 in mapping and mapping[md5] != uid:
            errors.append(label + ': ambiguous MD5 occurrence/UID drift')
        if uid in reverse and reverse[uid] != md5:
            errors.append(label + ': UID maps to multiple images')
        mapping[md5], reverse[uid] = uid, md5
        event = row.get('eval_event_id') or (row.get('phase', ''), row.get('iteration', ''), split, md5, uid)
        if unique_image:
            event = md5
        if event in events:
            errors.append(label + ': duplicate event/identity')
        events.add(event)
        for name in ('psnr', 'n_updates'):
            if name in row:
                try:
                    value = float(row[name])
                    if not math.isfinite(value) or (name == 'n_updates' and (value < 0 or value != int(value))):
                        raise ValueError()
                except (TypeError, ValueError):
                    errors.append(label + ': invalid ' + name)
    conflicts = sorted(m for m, values in splits.items() if len(values) > 1)
    errors += [source + ': train/test split conflict ' + m for m in conflicts]
    return {'errors': errors, 'mapping': mapping, 'splits': splits,
            'conflicts': conflicts, 'raw_rows': len(rows)}


def audit_run_integrity(run_dir, *, reload_dir=None, archived_uid_map=None,
                        require_first=False):
    """Audit whole current-run support, before quality filtering or MD5 pairing.

    Preferred: versioned lifecycle events (all events, contiguous run sequence).
    Compatibility: legacy prequential_outcomes.csv, one outcome per UID/iteration.
    Legacy lifecycle events without version cannot establish completeness. Never
    combine counters from two event streams or infer missing optimizer events.
    """
    errors, missing = [], []

    def load(path, required=True):
        if not os.path.isfile(path):
            if required:
                missing.append('missing artifact: ' + str(path))
            return []
        with open(path, newline='') as stream:
            rows = list(csv.DictReader(stream))
        if required and not rows:
            missing.append('empty artifact: ' + str(path))
        return rows

    life = load(os.path.join(run_dir, 'frame_lifecycle.csv'))
    evaluated = load(os.path.join(run_dir, 'eval_frames.csv'))
    sources = [('lifecycle', life, True), ('evaluation', evaluated, False)]
    if require_first:
        sources.append(('first', load(os.path.join(run_dir, 'prequential_eval.csv')), True))
    reload_rows, archived = [], []
    if reload_dir is not None:
        reload_rows = [r for r in load(os.path.join(reload_dir, 'eval_frames.csv'))
                       if r.get('phase') == 'reload']
        sources.append(('reload', reload_rows, False))
    if archived_uid_map is not None:
        archived = load(archived_uid_map)
        sources.append(('archived_uid_map', archived, True))
    checked = {}
    all_map, reverse, split_sets = {}, {}, defaultdict(set)
    run_ids = set()

    def register(name, rows, unique=False, historical=False):
        result = validate_identity_rows(rows, name, unique_image=unique)
        errors.extend(result['errors'])
        for md5, uid in result['mapping'].items():
            if md5 in all_map and all_map[md5] != uid:
                errors.append(name + ': cross-file MD5/UID mismatch: ' + md5)
            if uid in reverse and reverse[uid] != md5:
                errors.append(name + ': cross-file UID maps to multiple images: ' + uid)
            all_map[md5], reverse[uid] = uid, md5
        if not historical:
            for row in rows:
                # Reload is a separate reference run; only its identities and
                # split join this run, not its run_id clock/domain.
                if name != 'reload' and row.get('run_id'):
                    run_ids.add(row['run_id'])
            for md5, splits in result['splits'].items():
                split_sets[md5].update(splits)
        return result

    for name, rows, unique in sources:
        checked[name] = register(name, rows, unique, name == 'archived_uid_map')
        if require_first and name in ('first', 'evaluation') and any(
                str(r.get('metric_schema')) != str(METRIC_SCHEMA) or
                r.get('metric_version') != METRIC_VERSION for r in rows):
            missing.append(name + ': unsupported/missing metric contract version')
    life_map = checked['lifecycle']['mapping']
    life_by_md5 = {r.get('image_md5'): r for r in life}
    life_by_uid = {uid: life_by_md5[md5] for md5, uid in life_map.items()}
    train = {m for m, splits in split_sets.items() if 'train' in splits}
    test = {m for m, splits in split_sets.items() if 'test' in splits}

    def join(name, rows, expected):
        mapping = {r.get('image_md5') for r in rows}
        if mapping != set(expected):
            missing.append(name + ': incomplete lifecycle identity coverage/join')

    final = [r for r in evaluated if r.get('phase') == 'final']
    join('final', final, life_map)
    # Every current-run evaluation must identify an accepted occurrence.
    for name, rows, _ in sources:
        if name != 'lifecycle':
            extras = {r.get('image_md5') for r in rows} - set(life_map)
            if extras:
                missing.append(name + ': identities absent from lifecycle/join')
    if require_first:
        first = next(rows for name, rows, _ in sources if name == 'first')
        join('train first', [r for r in first if r.get('split') in ('train', 'train_history')],
             {r.get('image_md5') for r in life if r.get('split') == 'train'})
    if reload_dir is not None:
        join('reload', reload_rows, life_map)
    if archived_uid_map is not None:
        join('archived', archived, life_map)
    holdout = []
    for row in life:
        try:
            count = int(row['n_updates'])
            if count < 0:
                raise ValueError()
            if row.get('split') == 'test' and count:
                holdout.append(row.get('image_md5'))
        except (ValueError, KeyError, TypeError):
            errors.append('invalid lifecycle update count')
    if holdout:
        errors.append('test lifecycle has optimizer updates')

    event_path = os.path.join(run_dir, 'frame_lifecycle_events.csv')
    legacy_path = os.path.join(run_dir, 'prequential_outcomes.csv')
    mode = 'missing'
    outcomes = []
    if os.path.isfile(event_path):
        outcomes = load(event_path)
        mode = EVENT_VERSION
        if any(str(r.get('event_schema')) != EVENT_SCHEMA or
               r.get('event_version') != EVENT_VERSION for r in outcomes):
            missing.append('unversioned/unsupported lifecycle events; cannot establish completeness')
            mode = 'unsupported_lifecycle_events'
    elif os.path.isfile(legacy_path):
        outcomes = load(legacy_path)
        mode = 'legacy_prequential_outcomes_v0'
    else:
        missing.append('missing actual optimization events')
    counts, seen = defaultdict(int), set()
    optimized_steps = set()
    if mode == EVENT_VERSION:
        register('lifecycle_events', [dict(r, eval_event_id='lifecycle:' + str(r.get('event_seq', ''))) for r in outcomes])
        join('lifecycle events', outcomes, life_map)
    if mode in (EVENT_VERSION, 'legacy_prequential_outcomes_v0'):
        for index, row in enumerate(outcomes):
            uid_raw = row.get('frame_uid', row.get('uid', ''))
            try:
                uid = str(int(uid_raw))
                iteration = int(row['iteration'])
                if iteration < 0 and (mode != EVENT_VERSION or row.get('event') == 'optimized'):
                    raise ValueError()
            except (ValueError, TypeError, KeyError):
                errors.append('invalid optimizer event identity/iteration')
                continue
            if row.get('run_id'):
                run_ids.add(row['run_id'])
            if mode == EVENT_VERSION:
                try:
                    event_id = int(row['event_seq'])
                    if event_id != index + 1:
                        errors.append('noncontiguous lifecycle event sequence')
                except (KeyError, ValueError, TypeError):
                    event_id = None
                    errors.append('invalid lifecycle event sequence')
            else:
                event_id = (row.get('run_id', ''), uid, iteration)
            if event_id in seen:
                errors.append('duplicate optimization event at row %d' % (index + 2))
            seen.add(event_id)
            if uid not in life_by_uid:
                missing.append('optimization event has no lifecycle identity: ' + uid)
                continue
            lifecycle = life_by_uid[uid]
            md5 = lifecycle['image_md5']
            if row.get('image_md5') and row['image_md5'] != md5:
                errors.append('optimization MD5/UID mismatch: ' + uid)
            if row.get('split') and row['split'] != lifecycle.get('split'):
                errors.append('optimization split mismatch: ' + uid)
            allowed = ('entry', 'holdout', 'exit', 'in_window_at_end', 'selected', 'optimized') if mode == EVENT_VERSION else ('optimized', 'skipped')
            if row.get('event') not in allowed:
                errors.append('invalid optimization outcome')
                continue
            if row['event'] == 'optimized':
                step = (uid, iteration)
                if step in optimized_steps:
                    errors.append('duplicate UID optimizer step: ' + uid)
                optimized_steps.add(step)
                counts[uid] += 1
                if lifecycle.get('split') == 'test':
                    errors.append('test frame appears in actual optimization events')
            if mode == EVENT_VERSION:
                try:
                    if int(row['n_updates']) != counts[uid]:
                        errors.append('event cumulative optimizer count mismatch: ' + uid)
                except (ValueError, KeyError, TypeError):
                    errors.append('invalid event cumulative update count')
        for uid, row in life_by_uid.items():
            try:
                if counts[uid] != int(row['n_updates']):
                    errors.append('optimizer event/count mismatch: ' + row['image_md5'])
            except (ValueError, KeyError):
                pass
    if len(run_ids) > 1:
        errors.append('mixed run_id identity domains')
    conflicts = sorted(m for m, splits in split_sets.items() if len(splits) > 1)
    if conflicts:
        errors.append('cross-file train/test split conflict')
    status = 'invalid' if errors else ('insufficient' if missing else 'pass')
    return {'status': status, 'pass': status == 'pass', 'audit_version': 'run_integrity_v1',
            'event_format': mode, 'run_id': next(iter(run_ids)) if len(run_ids) == 1 else None,
            'frames_in_lifecycle': len(life_map), 'raw_lifecycle_rows': len(life),
            'mapping_compared_reload': len({r.get('image_md5') for r in final} & {r.get('image_md5') for r in reload_rows}),
            'mapping_compared_archived': len(set(life_map) & {r.get('image_md5') for r in archived}),
            'train_frames': len(train), 'test_frames': len(test),
            'train_test_intersection': len(conflicts), 'holdout_frames_with_updates': len(holdout),
            'optimization_events': len(outcomes), 'errors': sorted(set(errors)),
            'missing': sorted(set(missing)), 'leaked_md5': conflicts}
