#!/usr/bin/env python3
"""KF-OBS-P one-arm submit/lock observation pilot (prepare/dry-run/run).

Only ``ctl_s0`` is ever prepared or run.  It reuses the reviewed KF-E runner
supervision and does not change training/loss/algorithm code.  ``run`` requires
an explicit ``--execute``; prepare/dry-run never start ROS or a training child.
"""
import argparse
import hashlib
import json
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_budget_runner as base  # noqa: E402
import tm_budget_v2_runner as v2  # noqa: E402
import tm_kf_e_runner as runner  # noqa: E402
import tm_n5_runner as n5  # noqa: E402
from utils import terminal_eval as te  # noqa: E402

PACKAGE = ROOT / 'output/s6/tmr_preflight/kf_submit_pilot'
ARM = 'ctl_s0'
INDEX = PACKAGE / 'inputs/bag_index_normalized.json'
TERMINAL = (ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
            'fixed40_eval_manifest.json')
ALTERNATIVES = (ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
                'fixed40_pose_alternatives.json')
SCHEMA_PREPARE = 'tmr-kf-submit-pilot-prepare-v1'
SCHEMA_DRYRUN = 'tmr-kf-submit-pilot-dryrun-v1'


def _read(path):
    return json.loads(Path(path).read_text())


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@contextmanager
def _pilot_patches(index):
    old_index = runner.PAIR_BAG_INDEX
    old_train = runner._train_command
    old_cfg = runner.n5.arm_configs

    def train_command(dataset, paths, cfg, run_id):
        cmd = old_train(dataset, paths, cfg, run_id)
        cmd += ['--tmr_submit_ledger']
        return cmd

    def arm_configs():
        cfg = old_cfg()
        cfg['tmr_submit_ledger'] = True
        return cfg

    runner.PAIR_BAG_INDEX = Path(index)
    runner._train_command = train_command
    runner.n5.arm_configs = arm_configs
    try:
        yield
    finally:
        runner.PAIR_BAG_INDEX = old_index
        runner._train_command = old_train
        runner.n5.arm_configs = old_cfg


def _check_index(index):
    try:
        payload = _read(index)
    except (OSError, ValueError) as exc:
        raise SystemExit('normalized bag index missing/unreadable: %s' % exc)
    if payload.get('schema') != 'tmr-pair-live-bag-index-v1':
        raise SystemExit('unsupported normalized bag index schema')
    if payload.get('normalized_version') != 'odom-full-v2':
        raise SystemExit('normalized index missing odom-full-v2 version')
    if not payload.get('lookup_normalized'):
        raise SystemExit('normalized index has no lookup_normalized')
    if payload.get('bag', {}).get('sha256') != \
            'e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1':
        raise SystemExit('normalized index bag hash mismatch')
    return payload


def _preflight_run(package, index, commands=None, prepare_payload=None):
    """Validate frozen inputs/sources/argv before creating master or attempt."""
    package = Path(package).resolve()
    index = Path(index).resolve()
    commands = commands if commands is not None else _read(package / 'commands.json')
    prepare_payload = (prepare_payload if prepare_payload is not None
                       else _read(package / 'prepare.json'))
    if set(commands.get('train', {})) != {ARM} or set(commands.get('publisher', {})) != {ARM}:
        raise SystemExit('pilot preflight: package must contain ctl_s0 only')
    source_map = dict(
        runner=Path(runner.__file__), pilot=Path(__file__),
        train_slam=ROOT / 'train_slam.py',
        terminal_eval=ROOT / 'utils/terminal_eval.py',
        tm_pair_live=ROOT / 'utils/tm_pair_live.py',
        submit_ledger=ROOT / 'utils/submit_ledger.py',
        tmr_boundary=ROOT / 'utils/tmr_boundary.py',
        tm_n5_runner=ROOT / 'scripts/tm_n5_runner.py',
        tm_budget_runner=ROOT / 'scripts/tm_budget_runner.py',
        tm_budget_v2_runner=ROOT / 'scripts/tm_budget_v2_runner.py',
        bag_index_builder=ROOT / 'scripts/tm_pair_live_bag_index.py')
    frozen_sources = prepare_payload.get('source_sha256', {})
    for key, path in source_map.items():
        if key not in frozen_sources:
            raise SystemExit('pilot preflight: prepare lacks source hash %s' % key)
        if _sha(path) != frozen_sources[key]:
            raise SystemExit('pilot preflight: source changed: %s' % path)
    for key, expected in (('terminal_eval', prepare_payload.get('terminal_eval', {}).get('sha256')),
                          ('pose_alternatives', prepare_payload.get('pose_alternatives', {}).get('sha256')),
                          ('normalized_index', prepare_payload.get('normalized_index', {}).get('sha256'))):
        path = {'terminal_eval': prepare_payload.get('terminal_eval', {}).get('manifest'),
                'pose_alternatives': prepare_payload.get('pose_alternatives', {}).get('manifest'),
                'normalized_index': prepare_payload.get('normalized_index', {}).get('path')}[key]
        if not path or not Path(path).is_file() or _sha(path) != expected:
            raise SystemExit('pilot preflight: frozen input missing/changed: %s' % key)
    _check_index(index)
    idx = _read(index)
    if prepare_payload.get('normalized_index', {}).get('sha256') != _sha(index):
        raise SystemExit('pilot preflight: index hash differs from prepare')
    argv = commands['train'][ARM]
    required = ('--tmr_submit_ledger', '--tmr_r3_manifest',
                '--tmr_terminal_eval_manifest', '--tmr_terminal_eval_alternatives')
    for flag in required:
        if flag not in argv:
            raise SystemExit('pilot preflight: argv lacks %s' % flag)
    if Path(argv[argv.index('--pair_live_bag_index') + 1]).resolve() != index:
        raise SystemExit('pilot preflight: argv index differs from frozen index')
    cfg = _read(package / 'runs' / ARM / 'slam_cfg.json')
    if cfg.get('tmr_submit_ledger') is not True:
        raise SystemExit('pilot preflight: config lacks tmr_submit_ledger=true')
    generated = prepare_payload.get('generated_files', {})
    for rel, expected in generated.items():
        path = package / rel
        if not path.is_file() or _sha(path) != expected:
            raise SystemExit('pilot preflight: generated file missing/changed: %s' % rel)
    return dict(package=str(package), index=str(index),
                source_count=len(frozen_sources),
                generated_count=len(generated), arm=ARM)


def prepare(package=PACKAGE, dataset=ROOT, index=INDEX,
            terminal=TERMINAL, alternatives=ALTERNATIVES):
    package = Path(package).resolve()
    index = Path(index).resolve()
    _check_index(index)
    terminal_payload = te.load_manifest(terminal, frozen_manifest=runner.FROZEN40,
                                        verify_images=True)
    te.load_alternatives(alternatives, terminal_payload,
                         frozen_manifest=runner.FROZEN40)
    facts = base.load_bag_facts()
    identity = n5.load_identity(facts)
    cfg = n5.arm_configs()
    cfg.update(aux_depth_unknown_policy='skip',
               tmr_terminal_eval_manifest=str(Path(terminal).resolve()),
               tmr_terminal_eval_alternatives=str(Path(alternatives).resolve()),
               tmr_submit_ledger=True)
    package.mkdir(parents=True, exist_ok=True)
    with _pilot_patches(index):
        written = runner.write_armed_runs((ARM,), cfg, facts, dataset,
                                          package / 'runs', identity)
        written[ARM]['terminal_eval_manifest'] = str(Path(terminal).resolve())
        written[ARM]['pose_alternatives'] = str(Path(alternatives).resolve())
        commands = runner.build_commands(written, facts, dataset)
    if set(commands['train']) != {ARM} or set(commands['publisher']) != {ARM}:
        raise SystemExit('pilot package must contain ctl_s0 only')
    for cmd in commands['train'].values():
        if '--tmr_submit_ledger' not in cmd:
            raise SystemExit('pilot train argv lacks --tmr_submit_ledger')
    report = dict(
        schema=SCHEMA_PREPARE, arm=ARM, run_ids=[ARM],
        facts=facts, commands=commands,
        identity_split_sha256=_sha(runner.IDENTITY),
        frozen40=dict(manifest=str(runner.FROZEN40),
                      identity_list_sha256=te.EXPECTED_IDENTITY_SHA256,
                      manifest_sha256=_sha(runner.FROZEN40)),
        terminal_eval=dict(manifest=str(Path(terminal).resolve()),
                           sha256=_sha(terminal)),
        pose_alternatives=dict(manifest=str(Path(alternatives).resolve()),
                               sha256=_sha(alternatives)),
        normalized_index=dict(path=str(index), sha256=_sha(index),
                              normalized_version=_check_index(index)['normalized_version']),
        source_sha256=dict(runner=_sha(Path(runner.__file__)),
                           pilot=_sha(Path(__file__)),
                           train_slam=_sha(ROOT / 'train_slam.py'),
                           terminal_eval=_sha(ROOT / 'utils/terminal_eval.py'),
                           tm_pair_live=_sha(ROOT / 'utils/tm_pair_live.py'),
                           submit_ledger=_sha(ROOT / 'utils/submit_ledger.py'),
                           tmr_boundary=_sha(ROOT / 'utils/tmr_boundary.py'),
                           tm_n5_runner=_sha(ROOT / 'scripts/tm_n5_runner.py'),
                           tm_budget_runner=_sha(ROOT / 'scripts/tm_budget_runner.py'),
                           tm_budget_v2_runner=_sha(ROOT / 'scripts/tm_budget_v2_runner.py'),
                           bag_index_builder=_sha(ROOT / 'scripts/tm_pair_live_bag_index.py')),
        policy=dict(N=0, window=32, opacity_reset=0.1,
                    aux_depth_unknown_policy='skip',
                    time_alignment_mode='recv', deadline_offset_sec=139.869257,
                    publisher_rate=1.0, hard_limit_sec=150.0,
                    publisher_grace_sec=10.0, submit_ledger=True,
                    r3_present=True),
        execution=dict(mode='single_arm', arm=ARM, requires_execute=True,
                       no_fallback_to_four_arms=True),
    )
    (package / 'commands.json').write_text(json.dumps(commands, indent=2, sort_keys=True) + '\n')
    (package / 'bag_facts.json').write_text(json.dumps(facts, indent=2, sort_keys=True) + '\n')
    generated = {}
    for rel in ('commands.json', 'bag_facts.json', 'runs/ctl_s0/slam_cfg.json',
                'runs/ctl_s0/r3_manifest.json', 'runs/ctl_s0/release_plan.json'):
        generated[rel] = _sha(package / rel)
    report['generated_files'] = generated
    (package / 'prepare.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    return report


def dry_run(package=PACKAGE):
    package = Path(package).resolve()
    commands = _read(package / 'commands.json')
    if set(commands['train']) != {ARM} or set(commands['publisher']) != {ARM}:
        raise AssertionError('pilot commands are not single-arm ctl_s0')
    effective = v2._train_effective_args(commands['train'][ARM][2:])
    checks = dict(
        single_arm=set(commands['train']) == {ARM},
        explicit_execute=('refusing to start submit pilot without --execute'
                          in Path(__file__).read_text()),
        submit_ledger=bool(effective.get('tmr_submit_ledger')),
        r3_manifest=bool(effective.get('tmr_r3_manifest')),
        policy_skip=effective.get('aux_depth_unknown_policy') == 'skip',
        n0=effective.get('provider_new_frame_priority_n') == 0,
        window=effective.get('window_size') == 32,
        reset=abs(float(effective.get('opacity_reset_value', -1)) - 0.1) < 1e-12,
        recv=effective.get('tmr_time_alignment_mode') == 'recv',
        lidar_dt=abs(float(effective.get('lidar_depth_max_dt', -1)) - 0.1) < 1e-12,
        terminal_manifest=Path(effective.get('tmr_terminal_eval_manifest', '')).resolve() == TERMINAL.resolve(),
        alternatives=Path(effective.get('tmr_terminal_eval_alternatives', '')).resolve() == ALTERNATIVES.resolve(),
        bag_index=Path(effective.get('pair_live_bag_index', '')).resolve() == INDEX.resolve(),
        isolated=str(Path(commands['paths'][ARM]['run_dir'])).startswith(str(package)),
    )
    if not all(checks.values()):
        raise AssertionError('pilot dry-run failed: %r' % (checks,))
    idx = _check_index(INDEX)
    result = dict(schema=SCHEMA_DRYRUN, ok=True, arm=ARM, checks=checks,
                  effective_argv=commands['train'][ARM],
                  normalized_index=dict(path=str(INDEX), sha256=_sha(INDEX),
                                        normalized_version=idx['normalized_version'],
                                        lookup_normalized=len(idx['lookup_normalized'])),
                  execution=dict(requires_execute=True, single_arm=True,
                                 no_fallback_to_four_arms=True))
    (package / 'dry_run.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    return result


def run(package=PACKAGE, execute=False, _launch=None, _master_factory=None,
        index=INDEX):
    if not execute:
        raise SystemExit('refusing to start submit pilot without --execute')
    package = Path(package).resolve()
    commands = _read(package / 'commands.json')
    _preflight_run(package, index, commands=commands)
    with _pilot_patches(index):
        return runner.run(package=package, execute=True, arm=ARM,
                          _launch=_launch, _master_factory=_master_factory)


def _r4_events(db_path):
    db_path = Path(db_path)
    if not db_path.is_file():
        raise FileNotFoundError('R4 events sqlite missing: %s' % db_path)
    con = sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True)
    try:
        columns = [row[1] for row in con.execute('PRAGMA table_info(events)')]
        if not {'stage', 'monotonic_ns', 'payload'}.issubset(columns):
            raise ValueError('R4 events schema lacks stage/monotonic_ns/payload: %r' % columns)
        rows = []
        for event_id, stage, monotonic_ns, payload in con.execute(
                'SELECT event_id, stage, monotonic_ns, payload FROM events ORDER BY event_id'):
            item = json.loads(payload)
            item['stage'] = stage
            item['monotonic_ns'] = int(monotonic_ns)
            item['_event_id'] = int(event_id)
            rows.append(item)
        return rows
    finally:
        con.close()


def _r3_events(path):
    rows = []
    with open(path) as stream:
        for line in stream:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _percentiles(values):
    values = np.asarray(values, dtype=float)
    if not len(values):
        return dict(n=0, p50_ms=None, p95_ms=None, p99_ms=None, max_ms=None, min_ms=None)
    return dict(n=int(len(values)),
                p50_ms=float(np.percentile(values, 50)),
                p95_ms=float(np.percentile(values, 95)),
                p99_ms=float(np.percentile(values, 99)),
                max_ms=float(values.max()), min_ms=float(values.min()))


def _scope(records, key, token_key, ready_ns, deadline_ns):
    eligible = [r for r in records
                if r.get(key) is not None and ready_ns <= int(r[key]) < deadline_ns]
    ordered = sorted(eligible, key=lambda r: (int(r[key]), str(r.get(token_key, ''))))
    return dict(full_window=eligible,
                last20s=[r for r in eligible if int(r[key]) >= deadline_ns - 20 * 10**9],
                last20events=ordered[-20:])


def _durations(records, start_key, end_key, token_key):
    values, missing = [], []
    for r in records:
        if r.get(start_key) is None or r.get(end_key) is None:
            missing.append(str(r.get(token_key, '')))
        else:
            values.append((int(r[end_key]) - int(r[start_key])) / 1e6)
    return values, missing


def analyze(attempt, out=None):
    attempt = Path(attempt).resolve()
    r4_path = attempt / 'ctl_s0/r4/events.sqlite3'
    r3_path = attempt / 'ctl_s0/model/tmr_r3/events.jsonl'
    terminal_path = attempt / 'ctl_s0/model/tmr_r3/terminal/manifest.json'
    fixed40_path = attempt / 'ctl_s0/terminal_fixed40/manifest.json'
    if not fixed40_path.is_file():
        fixed40_path = attempt / 'ctl_s0/model/terminal_fixed40/manifest.json'
    r4 = _r4_events(r4_path)
    r3 = _r3_events(r3_path) if r3_path.is_file() else []
    terminal = json.loads(terminal_path.read_text()) if terminal_path.is_file() else None
    ready_events = [e for e in r4 if e.get('stage') == 'ready']
    deadline_events = [e for e in r4 if e.get('stage') == 'deadline_bound']
    ready_ns = int(ready_events[0]['monotonic_ns']) if ready_events else None
    deadline_values = sorted({int(e.get('common_deadline_ns'))
                              for e in deadline_events if e.get('common_deadline_ns') is not None})
    deadline_ns = deadline_values[0] if len(deadline_values) == 1 else None
    terminal_deadline = (None if terminal is None
                         else terminal.get('common_deadline_monotonic_ns'))
    r3_manifest_path = attempt / 'ctl_s0/model/tmr_r3/manifest.json'
    r3_manifest = json.loads(r3_manifest_path.read_text()) if r3_manifest_path.is_file() else None
    r3_ready = None if r3_manifest is None else r3_manifest.get('ready_monotonic_ns')
    r3_deadline = (None if r3_manifest is None
                   else r3_manifest.get('common_deadline_monotonic_ns'))
    anchor_reasons = []
    if ready_ns is None:
        anchor_reasons.append('missing_r4_ready')
    if deadline_ns is None:
        anchor_reasons.append('missing_or_conflicting_r4_deadline_bound')
    if terminal_deadline is None:
        anchor_reasons.append('missing_terminal_deadline')
    if r3_ready is None:
        anchor_reasons.append('missing_r3_ready')
    if r3_deadline is None:
        anchor_reasons.append('missing_r3_deadline')
    if ready_ns is not None and r3_ready is not None and int(ready_ns) != int(r3_ready):
        anchor_reasons.append('r3_r4_ready_conflict')
    if deadline_ns is not None and terminal_deadline is not None and int(deadline_ns) != int(terminal_deadline):
        anchor_reasons.append('r4_terminal_deadline_conflict')
    if deadline_ns is not None and r3_deadline is not None and int(deadline_ns) != int(r3_deadline):
        anchor_reasons.append('r3_r4_deadline_conflict')
    budget_offset_ns = (None if ready_ns is None or deadline_ns is None
                        else int(deadline_ns) - int(ready_ns) - 139869257000)
    if budget_offset_ns is not None and abs(budget_offset_ns) > 10**6:
        anchor_reasons.append('budget_offset_from_139.869257s')
    anchor = dict(ready_ns=ready_ns, deadline_ns=deadline_ns,
                  terminal_deadline_ns=terminal_deadline,
                  r3_ready_ns=r3_ready, r3_deadline_ns=r3_deadline,
                  ready_source='r4:ready;r3:manifest.ready_monotonic_ns',
                  deadline_source='r4:deadline_bound;terminal/r3 common_deadline',
                  ready_delta_ns=(None if ready_ns is None or r3_ready is None
                                  else int(r3_ready)-int(ready_ns)),
                  deadline_delta_ns=(None if deadline_ns is None or terminal_deadline is None
                                     else int(terminal_deadline)-int(deadline_ns)),
                  budget_offset_ns=budget_offset_ns,
                  budget_semantics='window [ready,deadline); target 139.869257 s with 1 ms tolerance for known scheduling/progress anchor',
                  valid=not anchor_reasons, reasons=anchor_reasons)

    req = [e for e in r4 if e.get('stage') == 'optimizer_submit_request']
    acq = [e for e in r4 if e.get('stage') == 'optimizer_lock_acquired']
    sub = [e for e in r4 if e.get('stage') == 'optimizer_step_submitted']
    comp = [e for e in r4 if e.get('stage') == 'optimizer_sync_completed']
    rej = [e for e in r4 if e.get('stage') == 'optimizer_submit_rejected']
    can = [e for e in r4 if e.get('stage') == 'optimizer_submit_cancelled']
    drain = [e for e in r4 if e.get('stage') == 'optimizer_submit_drained']

    def _by_token(rows):
        out = {}
        duplicate = 0
        duplicate_tokens = set()
        for row in sorted(rows, key=lambda r: int(r['_event_id'])):
            token = row.get('token')
            if token is None:
                continue
            if token in out:
                duplicate += 1
                duplicate_tokens.add(str(token))
                continue
            out[str(token)] = row
        return out, duplicate, duplicate_tokens

    req_t, dup_req, dup_req_tokens = _by_token(req)
    acq_t, dup_acq, dup_acq_tokens = _by_token(acq)
    sub_t, dup_sub, dup_sub_tokens = _by_token(sub)
    comp_t, dup_comp, dup_comp_tokens = _by_token(comp)
    rej_t, dup_rej, dup_rej_tokens = _by_token(rej)
    can_t, dup_can, dup_can_tokens = _by_token(can)

    def _event_ns(row, field, fallback='monotonic_ns'):
        if row is None:
            return None
        value = row.get(field)
        if value is None:
            value = row.get(fallback)
        return None if value is None else int(value)

    def _record(token):
        r, a, sbm = req_t.get(token), acq_t.get(token), sub_t.get(token)
        c, rj, cn = comp_t.get(token), rej_t.get(token), can_t.get(token)
        request_ns = _event_ns(r, 'request_monotonic_ns')
        acquire_ns = _event_ns(a, 'acquire_monotonic_ns')
        submit_ns = _event_ns(sbm, 'submit_monotonic_ns')
        completion_ns = _event_ns(c, 'completion_monotonic_ns')
        if r is None and sbm is not None:
            status = 'orphan_submit'
        elif r is None and c is not None:
            status = 'orphan_completion'
        elif r is None and a is not None:
            status = 'orphan_acquire'
        elif r is not None and sbm is not None and c is not None:
            status = 'paired'
        elif r is not None and sbm is not None:
            status = 'missing_completion'
        elif r is not None and rj is not None:
            status = 'rejected'
        elif r is not None and cn is not None:
            status = 'cancelled'
        elif r is not None:
            status = 'missing_submit'
        else:
            status = 'orphan_other'
        invalid = []
        if token in (dup_req_tokens | dup_acq_tokens | dup_sub_tokens
                     | dup_comp_tokens | dup_rej_tokens | dup_can_tokens):
            invalid.append('duplicate_token_event')
        if request_ns is not None and acquire_ns is not None and acquire_ns < request_ns:
            invalid.append('negative_lock_duration')
        if request_ns is not None and submit_ns is not None and submit_ns < request_ns:
            invalid.append('negative_request_to_submit')
        if submit_ns is not None and completion_ns is not None and completion_ns < submit_ns:
            invalid.append('negative_submit_to_completion')
        return dict(token=token, request_ns=request_ns, acquire_ns=acquire_ns,
                    submit_ns=submit_ns, completion_ns=completion_ns,
                    status=status, invalid=invalid,
                    rejected_reason=(None if rj is None else rj.get('reason')),
                    cancelled_reason=(None if cn is None else cn.get('reason')))

    tokens = sorted(set(req_t) | set(acq_t) | set(sub_t) | set(comp_t) | set(rej_t) | set(can_t))
    records = [_record(token) for token in tokens]
    paired = [r for r in records if r['status'] == 'paired' and not r['invalid']]
    missing_submit = [r['token'] for r in records if r['status'] == 'missing_submit']
    missing_completion = [r['token'] for r in records
                          if r['status'] == 'missing_completion']
    rejected = [r['token'] for r in records if r['status'] == 'rejected']
    cancelled = [r['token'] for r in records if r['status'] == 'cancelled']
    orphans = {kind: [r['token'] for r in records if r['status'] == kind]
               for kind in ('orphan_submit', 'orphan_completion', 'orphan_acquire', 'orphan_other')}
    invalid_records = {r['token']: r['invalid'] for r in records if r['invalid']}
    scopes = (_scope(paired, 'submit_ns', 'token', ready_ns, deadline_ns)
              if anchor['valid'] else dict(full_window=[], last20s=[], last20events=[]))
    opt_values = {}
    for name, rows in (('full_window', scopes['full_window']),
                       ('last20s', scopes['last20s']),
                       ('last20events', scopes['last20events'])):
        vals, miss = _durations(rows, 'submit_ns', 'completion_ns', 'token')
        opt_values[name] = dict(_percentiles(vals), missing=len(miss),
                                contaminated=sum(1 for r in rows
                                                 if r['completion_ns'] is not None
                                                 and r['completion_ns'] >= deadline_ns),
                                token_order=[r['token'] for r in rows]
                                if name == 'last20events' else None)
    lock_values = {}
    lock_records = [r for r in records
                    if r['request_ns'] is not None and r['acquire_ns'] is not None
                    and 'negative_lock_duration' not in r['invalid']]
    lscopes = (_scope(lock_records, 'request_ns', 'token', ready_ns, deadline_ns)
               if anchor['valid'] else dict(full_window=[], last20s=[], last20events=[]))
    for name, rows in (('full_window', lscopes['full_window']),
                       ('last20s', lscopes['last20s']),
                       ('last20events', lscopes['last20events'])):
        vals, miss = _durations(rows, 'request_ns', 'acquire_ns', 'token')
        lock_values[name] = dict(_percentiles(vals), missing=len(miss))

    map_rows = []
    for e in r3:
        if e.get('event') != 'map_mutation':
            continue
        start = e.get('submit_monotonic_ns', e.get('start_monotonic_ns'))
        map_rows.append(dict(token=str(e.get('event_seq')), kind=e.get('kind'),
                             start_ns=(None if start is None else int(start)),
                             completion_ns=(None if e.get('completion_monotonic_ns') is None
                                            else int(e['completion_monotonic_ns']))))
    map_invalid = [r['token'] for r in map_rows
                   if r['start_ns'] is not None and r['completion_ns'] is not None
                   and r['completion_ns'] < r['start_ns']]
    valid_map = [r for r in map_rows if r['start_ns'] is not None
                 and r['completion_ns'] is not None
                 and r['completion_ns'] >= r['start_ns']]
    map_scopes = (_scope(valid_map,
                         'start_ns', 'token', ready_ns, deadline_ns)
                  if anchor['valid'] else dict(full_window=[], last20s=[], last20events=[]))
    map_values = {}
    for name, rows in (('full_window', map_scopes['full_window']),
                       ('last20s', map_scopes['last20s']),
                       ('last20events', map_scopes['last20events'])):
        vals, miss = _durations(rows, 'start_ns', 'completion_ns', 'token')
        map_values[name] = dict(_percentiles(vals), missing=len(miss),
                                contaminated=sum(1 for r in rows
                                                 if r['completion_ns'] is not None
                                                 and r['completion_ns'] >= deadline_ns),
                                kinds={k: sum(1 for r in rows if r['kind'] == k)
                                       for k in sorted({r['kind'] for r in rows})},
                                invalid=len(map_invalid),
                                token_order=[r['token'] for r in rows]
                                if name == 'last20events' else None)
    missing_map = [r['token'] for r in map_rows
                   if r['start_ns'] is None or r['completion_ns'] is None]
    fixed40 = json.loads(fixed40_path.read_text()) if fixed40_path.is_file() else None
    quality_reasons = []
    if terminal is None:
        quality_reasons.append('missing_terminal')
    else:
        if terminal.get('overrun_contaminated'):
            quality_reasons.append('terminal_overrun_contaminated')
        if terminal.get('receipt_status') != 'complete':
            quality_reasons.append('receipt_incomplete')
    if fixed40 is None:
        quality_reasons.append('missing_fixed40_manifest')
    elif fixed40.get('status') != 'valid' or int(fixed40.get('n', -1)) != 40:
        quality_reasons.append('fixed40_invalid')
    observation_valid = bool(anchor['valid'] and paired and not missing_submit
                             and not missing_completion and not invalid_records
                             and not any(orphans.values()))
    result = dict(
        schema='tmr-kf-submit-pilot-analysis-v1', attempt=str(attempt), arm='ctl_s0',
        inputs=dict(r4_events=str(r4_path), r3_events=str(r3_path),
                    terminal_manifest=str(terminal_path),
                    fixed40_manifest=str(fixed40_path)),
        anchor=anchor,
        optimizer=dict(
            counts=dict(request=len(req), lock_acquired=len(acq), submitted=len(sub),
                        completed=len(comp), rejected=len(rej), cancelled=len(can),
                        drained=len(drain), duplicate_request_token=dup_req,
                        duplicate_acquire_token=dup_acq, duplicate_submit_token=dup_sub,
                        duplicate_completion_token=dup_comp, duplicate_reject_token=dup_rej,
                        duplicate_cancel_token=dup_can, paired=len(paired)),
            missing_submit=missing_submit, missing_completion=missing_completion,
            rejected=rejected, cancelled=cancelled, orphans=orphans,
            invalid_records=invalid_records,
            pending_requests=len(missing_submit) + len(missing_completion),
            drained_pending=(sum(int(e.get('pending', 0)) for e in drain) if drain else None),
            scopes=opt_values, lock_request_to_acquire=lock_values),
        map_writes=dict(source='r3:map_mutation', rows=len(map_rows),
                        missing_start_or_completion=missing_map,
                        invalid_negative_duration=map_invalid,
                        scopes=map_values,
                        map_write_queue_depth=None,
                        map_write_queue_depth_status='unknown_no_evidence'),
        pending_semantics='optimizer submit requests; not a pointcloud/map-write queue',
        observation_valid=observation_valid,
        observation_reasons=([] if observation_valid else
                             (anchor['reasons'] + (['missing_submit'] if missing_submit else [])
                              + (['missing_completion'] if missing_completion else [])
                              + (['orphan_tokens'] if any(orphans.values()) else [])
                              + (['invalid_records'] if invalid_records else [])
                             + (['invalid_map_duration'] if map_invalid else []))),
        quality_endpoint=dict(legal=not quality_reasons, reasons=quality_reasons),
        quality_endpoint_semantics='legal only if terminal receipt/overrun and fixed-40 are valid; '
                                   'ledger diagnostics do not make a failed endpoint legal',
        statistics_semantics=dict(optimizer_scope_key='submit_ns',
                                  map_scope_key='submit_ns_or_start_ns',
                                  last20events_order='ascending scope time then token; last 20',
                                  last20s='scope time >= deadline-20s',
                                  full_window='ready <= scope time <= deadline'),
        guard_band=None,
        guard_band_status='not_estimated; no submit-derived guard from proxy or percentiles',
    )
    if out is None:
        out = attempt.parent.parent / 'analysis/submit_observation.json'
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    result['output'] = str(out)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare', 'dry-run', 'run', 'analyze'))
    parser.add_argument('--package', default=str(PACKAGE))
    parser.add_argument('--dataset', default=str(ROOT))
    parser.add_argument('--bag-index', default=str(INDEX))
    parser.add_argument('--terminal-eval-manifest', default=str(TERMINAL))
    parser.add_argument('--pose-alternatives', default=str(ALTERNATIVES))
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--attempt', default='')
    parser.add_argument('--out', default='')
    args = parser.parse_args(argv)
    if args.mode == 'prepare':
        report = prepare(Path(args.package), args.dataset, Path(args.bag_index),
                         Path(args.terminal_eval_manifest), Path(args.pose_alternatives))
    elif args.mode == 'dry-run':
        report = dry_run(Path(args.package))
    elif args.mode == 'analyze':
        attempt = Path(args.attempt) if args.attempt else None
        if attempt is None:
            result = json.loads((Path(args.package) / 'run_result.json').read_text())
            attempt = Path(result['latest_attempt_root'])
        report = analyze(attempt, Path(args.out) if args.out else None)
    else:
        report = run(Path(args.package), execute=args.execute)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
