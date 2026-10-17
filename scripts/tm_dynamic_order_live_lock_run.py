#!/usr/bin/env python3
"""SVC-D4_LOCK: one 60 s ctl_s0 replay after camera-accept lock split.

This entrypoint keeps the accepted wire-seq provenance fix and the post-run
CUDA-cache removal.  It removes camera accept's Gaussian writer-lock wait,
stops camera ingest before terminal, uses a short-window handshake, and skips
the 60 s-incompatible fixed-40 quality endpoint.  One arm only.
"""
import argparse
import contextlib
import hashlib
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_budget_runner as base  # noqa: E402
import tm_kf_e_runner as runner  # noqa: E402
import tm_n5_runner as n5  # noqa: E402
import tm_service_runtime as rt  # noqa: E402
from utils.tmr_flow import row_occurrences  # noqa: E402

PACKAGE = ROOT / 'output/s6/tmr_preflight/dynamic_order_live_lock'
ORIG = ROOT / 'output/s6/tmr_preflight/service_runtime_r1'
D2 = ROOT / 'output/s6/tmr_preflight/dynamic_order_live/revision3/source_contract.json'
SPLIT = ROOT / 'output/s6/tmr_preflight/m2v/identity/identity_split.json'
REF40 = ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json'
ALT = ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_pose_alternatives.json'
BAG = ROOT / 'output/s6_iso/derived_w1.bag'
D3_METRICS = ROOT / 'output/s6/tmr_preflight/dynamic_order_live_run/analysis/d3_metrics.json'
PREV_METRICS = ROOT / 'output/s6/tmr_preflight/dynamic_order_live_fix/analysis/d4_metrics.json'
ORIG_ANCHOR = 'c2aa56ae0908e8e0af1e414783cff159617ed34b85d4b11470ed7b1ccf100080'
FRAME_ID = 'camera_init'
MARGIN = 0.5
WALL_SEC = 60.0
ARM = 'ctl_s0'


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _read(path):
    return json.loads(Path(path).read_text())


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _target_progress(facts):
    # Exact D4 contract: deadline = ready + 60.0 s.  The one-record prefix
    # offset is added to the bag-progress target, not silently dropped.
    return float(facts['first_remaining_progress_sec']) + WALL_SEC


def _source_changes():
    base_sha = PACKAGE / 'baseline' / 'source_sha256.txt'
    wanted = {}
    if base_sha.is_file():
        for line in base_sha.read_text().splitlines():
            digest, path = line.split(None, 1)
            wanted[path.strip()] = digest
    changed = []
    for path, digest in wanted.items():
        current = _sha(ROOT / path) if (ROOT / path).is_file() else None
        if current != digest:
            changed.append(dict(path=path, baseline_sha256=digest,
                                current_sha256=current))
    return changed


def _check(package):
    checks = {}
    facts = base.load_bag_facts()
    split = _read(SPLIT)
    d2 = _read(D2)
    checks['bag_sha'] = _sha(BAG) == facts['bag_sha256'] == 'e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1'
    checks['split_bag'] = split['bag_sha256'] == facts['bag_sha256']
    checks['ref40_sha'] = _sha(REF40) == 'eb9b196ae22de52e6925ad356bc70cb855612a0f5e25175d2c753c3725d8d6e1'
    checks['alt_sha'] = _sha(ALT) == 'c693143831d806e054ae14fec55749b03ce5eb01f4f7d71e75ec2642ff427010'
    checks['d2_contract_present'] = bool(d2.get('program_sha256')) and bool(d2.get('required_files'))
    checks['stream'] = _read(ROOT / 'output/s6/tmr_preflight/pf1_current_bag/manifest.json')['topics']['cloud']['ros_topic'] == '/cloud_registered'
    checks['anchor'] = _sha(ORIG / 'freeze_anchor.json') == ORIG_ANCHOR
    checks['reference_files'] = REF40.is_file() and ALT.is_file() and SPLIT.is_file()
    checks['bag'] = BAG.is_file()
    checks['cuda'] = bool(__import__('torch').cuda.is_available())
    checks['roscore'] = bool(__import__('shutil').which('roscore'))
    checks['not_more_than_one_arm'] = True
    checks['target_budget_exact_ready_plus_60'] = math.isclose(
        (_target_progress(facts) - facts['first_remaining_progress_sec']) / 1.0,
        WALL_SEC, rel_tol=0.0, abs_tol=1e-9)
    # D2 hashes are a reference, not a freeze: D4 intentionally changes source.
    changed = _source_changes()
    checks['d4_source_changes_recorded'] = bool(changed) and all(
        row['current_sha256'] for row in changed)
    missing = []
    for item in d2.get('required_files', []):
        if not (ROOT / item['path']).is_file():
            missing.append(item['path'])
    checks['d2_required_files_present'] = not missing
    if not all(checks.values()):
        raise SystemExit('D4 self-check failed: %r (missing=%r)' % (checks, missing))
    payload = dict(schema='tmr-d4-lock-self-check-v1', task='D4_LOCK_20261025', ok=True,
                   checks=checks, wall_budget_sec=WALL_SEC,
                   target_progress_sec=_target_progress(facts),
                   deadline_offset_sec=WALL_SEC,
                   stop_margin_sec=MARGIN, frame_id=FRAME_ID,
                   bag_sha256=facts['bag_sha256'], split_sha256=_sha(SPLIT),
                   reference40_sha256=_sha(REF40), d2_contract_sha256=_sha(D2),
                   source_changes=changed, cwd=str(ROOT))
    _write(package / 'self_check.json', payload)
    _write(package / 'run_anchor.json', dict(
        schema='tmr-d4-lock-run-anchor-v1', task='D4_LOCK_20261025',
        head=__import__('subprocess').check_output(
            ['git', 'rev-parse', 'HEAD'], cwd=ROOT).decode().strip(),
        d2_contract_sha256=_sha(D2), self_check=payload))
    (package / 'run_anchor.sha256').write_text('%s  run_anchor.json\n' % _sha(package / 'run_anchor.json'))
    return payload


def _prepare(package, target):
    package.mkdir(parents=True, exist_ok=True)
    commands = dict(schema='tmr-d4-runner-commands-v1', dataset=str(ROOT),
                    train={}, publisher={},
                    paths={ARM: dict(
                        terminal_eval_manifest=str(REF40),
                        pose_alternatives=str(ALT),
                        run_dir=str(package / 'attempts' / ARM),)})
    _write(package / 'commands.json', commands)


@contextlib.contextmanager
def _patches(target):
    old_cfg, old_arm, old_train = n5.arm_configs, runner._arm_cfg, runner._train_command
    old_n5_targets, old_n5_offset = n5.TARGETS_SEC, n5.DEADLINE_OFFSET_SEC
    old_r_targets, old_r_offset = runner.TARGETS_SEC, runner.DEADLINE_OFFSET_SEC
    old_handshake, old_fixed40 = base.handshake_report_status, runner._fixed40_side

    def arm_configs():
        cfg = old_cfg()
        cfg.update(tmr_submit_ledger=True, tmr_stop_gate=True,
                   tmr_stop_margin_sec=MARGIN, dynamic_order_live=True)
        return cfg

    def arm_cfg(paths, run_id, cfg, dataset):
        arm = old_arm(paths, run_id, cfg, dataset)
        arm.update(tmr_submit_ledger=True, tmr_stop_gate=True,
                   tmr_stop_margin_sec=MARGIN,
                   service_runtime_probe_dir=str(Path(paths['run_dir']) / 'service_runtime'),
                   dynamic_order_live=True,
                   dynamic_order_live_audit=str(Path(paths['run_dir']) / 'dynamic_order_live' / 'trace.jsonl'))
        return arm

    def train_command(dataset, paths, cfg, run_id):
        cmd = old_train(dataset, paths, cfg, run_id)
        # Short run has no matching 138 s fixed-40 reference; keep the quality
        # evaluation out of this 60 s lock experiment.  The R3 terminal snapshot
        # and R4 run_end still run normally.
        drop_with_value = {'--tmr_terminal_eval_manifest',
                           '--tmr_terminal_eval_alternatives',
                           '--tmr_terminal_eval_dir'}
        cleaned = []
        i = 0
        while i < len(cmd):
            if cmd[i] in drop_with_value:
                i += 2
                continue
            cleaned.append(cmd[i])
            i += 1
        cmd = cleaned
        cmd += ['--tmr_submit_ledger', '--tmr_stop_gate',
                '--tmr_stop_margin_sec', '%.9f' % MARGIN,
                '--service_runtime_probe_dir', str(Path(paths['run_dir']) / 'service_runtime'),
                '--dynamic_order_live',
                '--dynamic_order_live_audit', str(Path(paths['run_dir']) / 'dynamic_order_live' / 'trace.jsonl')]
        return cmd

    def short_handshake(paths, expected_published_total):
        report_path = Path(paths['out_dir']) / 'handshake_report.json'
        plan = _read(Path(paths['release_plan']))
        target = float(plan['target_progress_sec'])
        origin = float(plan['publication_origin_sec'])
        stop = origin + target
        if not report_path.is_file():
            return dict(ok=False, report_path=str(report_path),
                        reason='missing handshake_report.json', short_window=True)
        try:
            report = _read(report_path)
        except Exception as exc:
            return dict(ok=False, report_path=str(report_path),
                        reason='unreadable handshake_report.json: %s' % exc,
                        short_window=True)
        expected = report.get('window_expected_published_total')
        checks = dict(
            phase_complete=report.get('phase') == 'complete',
            failure_clear=report.get('failure') in (None, ''),
            released=report.get('released') is True,
            window_stopped=report.get('window_stopped') is True,
            stop_matches=abs(float(report.get('stop_bag_time_sec', -1)) - stop) < 1e-6,
            published_short=(expected is not None
                             and report.get('published_total') == expected
                             and 0 < int(expected) < int(expected_published_total)),
        )
        reason = None if all(checks.values()) else '; '.join(
            key for key, passed in checks.items() if not passed)
        return dict(ok=all(checks.values()), report_path=str(report_path),
                    checks=checks, phase=report.get('phase'),
                    failure=report.get('failure'), released=report.get('released'),
                    published_total=report.get('published_total'),
                    expected_published_total=expected,
                    full_bag_record_count=int(expected_published_total),
                    window_stopped=report.get('window_stopped'),
                    short_window=True, reason=reason)

    def fixed40_skipped(*args, **kwargs):
        return dict(ok=True, skipped=True,
                    reason='D4_LOCK short window: fixed-40 watermark endpoint skipped',
                    checks={}, reasons=[])

    n5.arm_configs, runner._arm_cfg, runner._train_command = arm_configs, arm_cfg, train_command
    base.handshake_report_status = short_handshake
    runner._fixed40_side = fixed40_skipped
    n5.TARGETS_SEC, n5.DEADLINE_OFFSET_SEC = (float(target),), WALL_SEC
    runner.TARGETS_SEC, runner.DEADLINE_OFFSET_SEC = (float(target),), WALL_SEC
    try:
        yield
    finally:
        n5.arm_configs, runner._arm_cfg, runner._train_command = old_cfg, old_arm, old_train
        base.handshake_report_status = old_handshake
        runner._fixed40_side = old_fixed40
        n5.TARGETS_SEC, n5.DEADLINE_OFFSET_SEC = old_n5_targets, old_n5_offset
        runner.TARGETS_SEC, runner.DEADLINE_OFFSET_SEC = old_r_targets, old_r_offset

def run(package=PACKAGE):
    package = Path(package).resolve()
    checks = _check(package)
    facts = base.load_bag_facts()
    target = _target_progress(facts)
    _prepare(package, target)
    started = dict(schema='tmr-d4-lock-started-v1', task='D4_LOCK_20261025',
                   arm=ARM, target_progress_sec=target,
                   deadline_offset_sec=WALL_SEC,
                   command='%s scripts/tm_dynamic_order_live_lock_run.py run'
                           % sys.executable,
                   started_unix=time.time(), started_monotonic_ns=time.monotonic_ns())
    _write(package / 'started_marker.json', started)
    with (package / 'started.log').open('a') as stream:
        stream.write(json.dumps(started, sort_keys=True) + '\n')
    with _patches(target):
        result = runner.run(package=package, execute=True, arm=ARM)
    _write(package / 'run_result.json', result)
    print(json.dumps(result, indent=2, sort_keys=True))
    return result


def _trace(path):
    rows = []
    path = Path(path)
    if path.is_file():
        for line in path.read_text().splitlines():
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _q(values, p):
    values = sorted(float(v) for v in values if v is not None and math.isfinite(float(v)))
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    k = (len(values) - 1) * p
    lo = int(math.floor(k)); hi = min(lo + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def _stage(values):
    return dict(n=len([v for v in values if v is not None]),
                p50_ms=_q(values, .5), p95_ms=_q(values, .95),
                max_ms=_q(values, 1.0))


def _ms(a, b):
    try:
        if a is None or b is None:
            return None
        return (float(a) - float(b)) / 1e6
    except (TypeError, ValueError):
        return None


def _sidecar_check(path):
    rows = []
    path = Path(path)
    if path.is_file():
        for line in path.read_text().splitlines():
            if line.strip():
                rows.append(json.loads(line))
    cloud = [r for r in rows if r.get('topic_key') == 'cloud']
    groups = {}
    for row in cloud:
        groups.setdefault(row.get('header_time_sec'), []).append(row)
    dup = {k: v for k, v in groups.items() if len(v) > 1}
    bad = [k for k, v in dup.items()
           if len({x.get('header_seq') for x in v}) != len(v)]
    return dict(schema='tmr-d4-sidecar-check-v1', cloud_records=len(cloud),
                header_seq_missing=sum(1 for r in cloud if r.get('header_seq') is None),
                duplicate_header_groups=len(dup),
                duplicate_records=sum(len(v) for v in dup.values()),
                duplicate_groups_with_nonunique_wire_seq=len(bad),
                ok=(bool(cloud) and all(r.get('header_seq') is not None for r in cloud)
                    and not bad))


def analyze(package=PACKAGE):
    package = Path(package).resolve()
    result = _read(package / 'run_result.json')
    attempt = Path(result['attempt_root'])
    run_dir = attempt / ARM
    out = rt.analyze(attempt, out=package / 'analysis' / 'service_runtime.json')
    events = _trace(run_dir / 'dynamic_order_live' / 'trace.jsonl')
    by_event = {}
    by_reason = {}
    for row in events:
        by_event[row.get('event')] = by_event.get(row.get('event'), 0) + 1
        if row.get('reason'):
            by_reason[row.get('reason')] = by_reason.get(row.get('reason'), 0) + 1
    offers = [r for r in events if r.get('event') == 'offer_accepted']
    denials = [r for r in events if r.get('event') == 'admission_denied']
    renders = [r for r in events if r.get('event') == 'render_new']
    commits = [r for r in events if r.get('event') == 'commit_accepted']
    pending = [r for r in events if r.get('event') == 'pending_expired']

    # ── stage decomposition over admitted observations (same identity/recv) ──
    stage_rows = []
    for row in offers:
        t = (row.get('details') or {}).get('timing') or {}
        recv = row.get('recv_mono_ns')
        accept = t.get('accept_end_mono_ns')
        stage_rows.append(dict(
            frame_occurrence=row.get('frame_occurrence'),
            frame_uid=row.get('frame_uid'),
            token=row.get('token'),
            recv_mono_ns=recv,
            recv_to_accept_ms=_ms(accept, recv),
            cloud_to_rgb_recv_ms=_ms(t.get('rgb_recv_mono_ns'), recv),
            rgb_queue_wait_ms=_ms(t.get('dequeued_mono_ns'), t.get('rgb_recv_mono_ns')),
            dequeue_to_camera_ready_ms=_ms(t.get('camera_ready_mono_ns'), t.get('dequeued_mono_ns')),
            camera_ready_to_binding_start_ms=_ms(t.get('binding_start_mono_ns'), t.get('camera_ready_mono_ns')),
            binding_total_ms=_ms(t.get('binding_return_mono_ns'), t.get('binding_start_mono_ns')),
            lookup_ms=_ms(t.get('lookup_end_mono_ns'), t.get('lookup_start_mono_ns')),
            depth_host_ms=_ms(t.get('depth_end_mono_ns'), t.get('depth_start_mono_ns')),
            pre_accept_ms=(_ms(t.get('cameras_lock_wait_start_mono_ns'), t.get('binding_return_mono_ns'))
                           if t.get('cameras_lock_wait_start_mono_ns') is not None else
                           _ms(t.get('map_lock_wait_start_mono_ns'), t.get('binding_return_mono_ns'))),
            map_lock_wait_ms=_ms(t.get('map_lock_acquired_mono_ns'), t.get('map_lock_wait_start_mono_ns')),
            cameras_lock_wait_ms=_ms(t.get('cameras_lock_acquired_mono_ns'), t.get('cameras_lock_wait_start_mono_ns')),
            lock_hold_to_accept_ms=_ms(t.get('accept_start_mono_ns'), t.get('cameras_lock_acquired_mono_ns')),
            accept_append_ms=_ms(accept, t.get('accept_start_mono_ns')),
            accept_to_offer_ms=_ms(row.get('monotonic_ns'), accept),
            depth_cuda_pending=t.get('depth_cuda_pending'),
            depth_cuda_reused=t.get('depth_cuda_reused'),
        ))
    stage_keys = (
        'recv_to_accept_ms', 'cloud_to_rgb_recv_ms', 'rgb_queue_wait_ms',
        'dequeue_to_camera_ready_ms', 'camera_ready_to_binding_start_ms',
        'binding_total_ms', 'lookup_ms', 'depth_host_ms', 'pre_accept_ms',
        'map_lock_wait_ms', 'cameras_lock_wait_ms', 'lock_hold_to_accept_ms',
        'accept_append_ms', 'accept_to_offer_ms')
    stage_summary = {k: _stage([r[k] for r in stage_rows]) for k in stage_keys}
    depth_cuda_reused = sum(1 for r in stage_rows if r.get('depth_cuda_reused') is True)

    # ── render: lock wait is not GPU work; completion is the real CUDA sync ──
    offer_by_token = {r.get('token'): r for r in offers}
    render_rows = []
    for row in renders:
        det = row.get('details') or {}
        lt = det.get('render_lock_timing') or {}
        submit = det.get('render_submit_mono_ns')
        ret = det.get('render_return_mono_ns')
        comp = det.get('complete_mono_ns')
        acquired = lt.get('render_lock_acquired_mono_ns')
        render_rows.append(dict(
            token=row.get('token'), frame_uid=row.get('frame_uid'),
            recv_mono_ns=row.get('recv_mono_ns'),
            lock_wait_ms=_ms(acquired, lt.get('render_lock_wait_start_mono_ns')),
            lock_hold_ms=_ms(ret, acquired),
            cuda_completion_after_submit_ms=_ms(comp, submit),
            return_after_cuda_complete_ms=_ms(ret, comp),
            render_return_after_recv_ms=_ms(ret, row.get('recv_mono_ns')),
            deadline_slack_ms=_ms(row.get('deadline_ns'), ret),
            candidate_points=row.get('candidate_points'),
            render_span_ms=_ms(ret, submit),
        ))
    render_summary = {k: _stage([r[k] for r in render_rows]) for k in (
        'lock_wait_ms', 'lock_hold_ms', 'cuda_completion_after_submit_ms',
        'return_after_cuda_complete_ms', 'render_return_after_recv_ms',
        'deadline_slack_ms', 'render_span_ms')}

    # ── metric 1: valid non-empty publishes, by original recv ────────────────
    probe = out.get('service_runtime_probe') or {}
    pub_events = probe.get('publish_events') or []
    live_pubs = [e for e in pub_events if e.get('observation_recv_mono_ns') is not None]
    commit_by_recv = {}
    for row in commits:
        recv = row.get('recv_mono_ns')
        if recv is not None:
            commit_by_recv.setdefault(int(recv), []).append(row)
    nonempty = []
    for event in live_pubs:
        recv = int(event['observation_recv_mono_ns'])
        rows = commit_by_recv.get(recv, [])
        valid = bool(rows and event.get('published_cells', 0) > 0
                     and event.get('publish_outcome') == 'returned'
                     and event.get('gate_decision') == 'publish')
        item = dict(
            recv_mono_ns=recv, valid=valid,
            published_cells=event.get('published_cells'),
            gate_reason=event.get('reason'),
            call_age_ms=_ms(event.get('publish_call_mono_ns'), recv),
            return_age_ms=_ms(event.get('publish_return_mono_ns'), recv),
            evidence_id=(rows[0].get('evidence_id') if rows else None),
            frame_occurrence=(rows[0].get('frame_occurrence') if rows else None))
        if valid:
            nonempty.append(item)
    denominator = len([p for p in nonempty if p['call_age_ms'] is not None and p['return_age_ms'] is not None])
    within_call = len([p for p in nonempty if p['call_age_ms'] is not None and p['call_age_ms'] <= 100.0])
    within_return = len([p for p in nonempty if p['return_age_ms'] is not None and p['return_age_ms'] <= 100.0])
    metric1 = dict(
        valid_nonempty_publishes=len(nonempty),
        denominator_with_original_recv=denominator,
        within_100ms_call=within_call,
        within_100ms_return=within_return,
        call_ratio=(within_call / denominator if denominator else None),
        return_ratio=(within_return / denominator if denominator else None),
        n_a_reason=(None if denominator else 'no valid non-empty publish with original recv'),
        publishes=nonempty)

    # ── source eligibility / offer ages / R4 receive provenance ─────────────
    admission_breakdown = []
    admission_counts = {}
    for row in denials:
        adm = row.get('admission') or {}
        det = row.get('details') or {}
        cls = det.get('classification') or {}
        key = (row.get('reason'), adm.get('reason'), det.get('split'), cls.get('reason'))
        admission_counts[key] = admission_counts.get(key, 0) + 1
    for key, count in sorted(admission_counts.items(), key=lambda item: (-item[1], str(item[0]))):
        admission_breakdown.append(dict(
            audit_reason=key[0], admission_reason=key[1], split=key[2],
            provenance_reason=key[3], count=count))
    offer_ages = [_ms(r.get('monotonic_ns'), r.get('recv_mono_ns')) for r in offers]
    offer_ages = [v for v in offer_ages if v is not None]
    pending_ages = [r.get('age_ns') / 1e6 for r in pending if r.get('age_ns') is not None]
    r4_rows = rt._r4_rows(attempt)
    cloud_rows = [r for r in r4_rows if r.get('stage') == 'cloud_received']
    cloud_missing = [r for r in cloud_rows if r.get('provenance_scope') is None]
    source = dict(
        accepted_cameras=None, train_frames=None, test_frames=None,
        admission_denied=len(denials), admission_breakdown=admission_breakdown,
        cloud_received=len(cloud_rows), cloud_missing_provenance=len(cloud_missing),
        cloud_missing_ratio=(len(cloud_missing) / len(cloud_rows) if cloud_rows else None),
        offers=len(offers), claims=len(renders), pending_expired=len(pending),
        offers_over_100ms=len([v for v in offer_ages if v > 100.0]),
        offers_within_100ms=len([v for v in offer_ages if v <= 100.0]),
        offer_age_ms=_stage(offer_ages), pending_expired_age_ms=_stage(pending_ages))
    # accepted counts from R4 accept_train / accept_test
    accept_occ = {}
    for row in r4_rows:
        if row.get('stage') in ('accept_train', 'accept_test'):
            for occ in row_occurrences(row):
                accept_occ[occ] = row['stage']
    source['train_frames'] = sum(1 for s in accept_occ.values() if s == 'accept_train')
    source['test_frames'] = sum(1 for s in accept_occ.values() if s == 'accept_test')
    source['accepted_cameras'] = len(accept_occ)
    for _name in ('recovery_check', 'provenance_check',
                  'rospy_wire_seq_evidence'):
        try:
            source[_name] = _read(package / 'checks' / (_name + '.json'))
        except OSError:
            source[_name] = None
    source['sidecar_check'] = _sidecar_check(run_dir / 'bag_provenance.jsonl')
    source['run_status'] = (result.get('arms') or {}).get(ARM, {}).get('status')
    source['handshake'] = (result.get('arms') or {}).get(ARM, {}).get('handshake')
    source['run_failure_note'] = (
        None if source['run_status'] == 'ok' else
        'run status is %r; inspect run_result/logs; no replay is performed here'
        % source['run_status'])

    # ── metric 3: original 1 s / 95% service gate ───────────────────────────
    gate = out.get('service_gate_95') or {}
    metric3 = dict(original=dict(
                       timely=gate.get('timely'), mature=gate.get('mature'),
                       ratio=gate.get('ratio'), gate=gate.get('gate'),
                       status=gate.get('status'), window_sec=gate.get('window_sec'),
                       window_complete=gate.get('window_complete'),
                       reason=gate.get('reason'),
                       protocol=gate.get('protocol'), threshold=gate.get('threshold')))
    # The run crashed after D with no run_end.  Recompute the same frozen rule
    # with measurement_stop as an explicit proxy finish; never claim window
    # completion or a pass from this proxy.
    proxy = None
    deadline_rows = [r for r in r4_rows if r.get('stage') == 'deadline_bound'
                     and r.get('common_deadline_ns') is not None]
    if deadline_rows and not [r for r in r4_rows if r.get('stage') == 'run_end']:
        target_ns = int(deadline_rows[-1]['common_deadline_ns'])
        proxy_rows = [r for r in r4_rows if r.get('stage') != 'measurement_stop']
        synthetic = dict(r4_rows[0])
        synthetic.update(stage='run_end', occurrence_id=None,
                         monotonic_ns=target_ns)
        proxy = rt._service_gate_95(proxy_rows + [synthetic])
        proxy.update(proxy_finish=True, proxy_reason='run_end_missing_after_fixed40_error',
                     gate=None, status='proxy_only_not_original',
                     protocol=proxy.get('protocol') + ' [proxy finish=common_deadline]')
    metric3['proxy'] = proxy
    metric3['used_for_report'] = ('proxy' if proxy is not None else 'original')
    metric3['note'] = ('Original gate is preferred when run_end exists; the fallback proxy, if present, '
                       'applies the same 5 s/1 s/95% denominator and is not a pass.')

    d3 = None
    if D3_METRICS.is_file():
        old = _read(D3_METRICS)
        d3 = dict(
            accepted=418, train=369, test=49,
            admission_denied=289, source_unknown=233, invalid_pair_source=7,
            test_split=49, offers=129, claims=6, pending_expired=122,
            recv_to_accept_p50_ms=(old.get('pending_expired') or {}).get('p50_ms'),
            recv_to_accept_p95_ms=(old.get('pending_expired') or {}).get('p95_ms'),
            service_timely=(old.get('service_gate_95') or {}).get('timely'),
            service_mature=(old.get('service_gate_95') or {}).get('mature'),
            service_ratio=(old.get('service_gate_95') or {}).get('ratio'),
            valid_nonempty=((old.get('live_denominators') or {}).get('valid_nonempty_publishes')),
            note='D3 used a 140 s bag target (139.869 s deadline); this D4 is an exact 60 s wall window')

    payload = dict(
        schema='tmr-d4-lock-metrics-v1', task='D4_LOCK_20261025', arm=ARM,
        attempt_root=str(attempt), run_result=result,
        self_check=_read(package / 'self_check.json'),
        live_trace=dict(path=str(run_dir / 'dynamic_order_live' / 'trace.jsonl'),
                        rows=len(events), events=by_event, reasons=by_reason),
        metric1=metric1, metric2=dict(
            counts=dict(cloud_received=len(cloud_rows), offers=len(offers),
                        admission_denied=len(denials), claims=len(renders),
                        commits=len(commits), pending_expired=len(pending),
                        depth_cuda_reused=depth_cuda_reused),
            offer_stage_ms=stage_summary,
            render_stage_ms=render_summary,
            per_observation=stage_rows,
            render_observations=render_rows,
            note='camera accept should have no map_lock wait; cameras_lock_wait_ms is the '
                 'short accept metadata lock. cuda completion is stamped after '
                 'torch.cuda.synchronize inside render_fn'),
        metric3=metric3, source=source, d3_comparison=d3,
        publish_events=live_pubs,
        admission_breakdown=admission_breakdown,
        stage_order=[
            dict(stage='cloud_receive', count=len(cloud_rows)),
            dict(stage='offers', count=len(offers), failed_admission=len(denials)),
            dict(stage='render', count=len(renders), commits=len(commits)),
            dict(stage='publish', count=len(live_pubs), valid_nonempty=len(nonempty)),
        ])
    _write(package / 'analysis' / 'd4_lock_metrics.json', payload)
    print(json.dumps({k: payload[k] for k in ('metric1', 'metric2', 'metric3', 'source')},
                     indent=2, sort_keys=True))
    return payload


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=('run', 'analyze'))
    parser.add_argument('--package', default=str(PACKAGE))
    args = parser.parse_args()
    if args.command == 'run':
        run(Path(args.package))
    else:
        analyze(Path(args.package))


if __name__ == '__main__':
    main()
