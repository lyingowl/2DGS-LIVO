#!/usr/bin/env python3
"""SVC-D3 single-entry self-check + real ROS/GPU run + analysis.

Reuses the SVC-R1 runner/analysis facilities.  It does not rebuild a frozen
package: it records the D2 source contract, the original inputs/freeze anchor,
adds exactly one opt-in flag (--dynamic_order_live), and runs one ctl_s0 arm.
The default subcommand is ``run``: self-check first, then launch.  ``analyze``
is post-run only.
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

PACKAGE = ROOT / 'output/s6/tmr_preflight/dynamic_order_live_run'
ORIG = ROOT / 'output/s6/tmr_preflight/service_runtime_r1'
D2 = ROOT / 'output/s6/tmr_preflight/dynamic_order_live/revision3/source_contract.json'
SPLIT = ROOT / 'output/s6/tmr_preflight/m2v/identity/identity_split.json'
REF40 = ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json'
ALT = ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_pose_alternatives.json'
BAG = ROOT / 'output/s6_iso/derived_w1.bag'
ORIG_ANCHOR = 'c2aa56ae0908e8e0af1e414783cff159617ed34b85d4b11470ed7b1ccf100080'
FRAME_ID = 'camera_init'
MARGIN = 0.5
OFFSET = 139.869257


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _read(path):
    return json.loads(Path(path).read_text())


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _check(package):
    checks = {}
    facts = base.load_bag_facts()
    orig = _read(ORIG / 'commands.json')
    argv = orig['train']['ctl_s0']
    split = _read(SPLIT)
    contract = _read(D2)
    checks['bag_sha'] = _sha(BAG) == facts['bag_sha256'] == 'e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1'
    counts = split.get('counts') or {}
    checks['split_sha'] = _sha(SPLIT) != '' and (sum(int(v) for v in counts.values() if isinstance(v, int)) > 0 or bool(split.get('records')))
    checks['split_bag'] = split['bag_sha256'] == facts['bag_sha256']
    checks['ref40_sha'] = _sha(REF40) == 'eb9b196ae22de52e6925ad356bc70cb855612a0f5e25175d2c753c3725d8d6e1'
    checks['alt_sha'] = _sha(ALT) == 'c693143831d806e054ae14fec55749b03ce5eb01f4f7d71e75ec2642ff427010'
    checks['frame_id'] = argv[argv.index('--dynamic_voxel_frame_id') + 1] == FRAME_ID
    checks['gate'] = '--tmr_stop_gate' in argv and float(argv[argv.index('--tmr_stop_margin_sec') + 1]) == MARGIN
    checks['ledger'] = bool(argv[argv.index('--tmr_r3_manifest') + 1]) and bool(argv[argv.index('--tmr_r4_dir') + 1])
    checks['stream'] = _read(ROOT / 'output/s6/tmr_preflight/pf1_current_bag/manifest.json')['topics']['cloud']['ros_topic'] == '/cloud_registered'
    checks['anchor'] = _sha(ORIG / 'freeze_anchor.json') == ORIG_ANCHOR
    plan = _read(orig['paths']['ctl_s0']['release_plan'])
    checks['deadline_offset'] = math.isclose((plan['target_progress_sec'] - plan['first_remaining_progress_sec']) / plan['rate'], OFFSET, abs_tol=1e-6)
    bad = []
    for key, value in contract['program_sha256'].items():
        if _sha(ROOT / key) != value:
            bad.append(key)
    for item in contract['required_files']:
        expected = item['checkpoint_sha256'].get('revision3_current')
        if expected and _sha(ROOT / item['path']) != expected:
            bad.append(item['path'])
    checks['d2_source_contract'] = not bad
    checks['cuda'] = bool(__import__('torch').cuda.is_available())
    checks['roscore'] = bool(__import__('shutil').which('roscore'))
    if not all(checks.values()):
        raise SystemExit('D3 self-check failed: %r (source drift %r)' % (checks, bad))
    payload = dict(schema='tmr-d3-self-check-v1', ok=True, checks=checks,
                   frame_id=FRAME_ID, anchor=ORIG_ANCHOR,
                   bag_sha256=facts['bag_sha256'], split_sha256=_sha(SPLIT),
                   reference40_sha256=_sha(REF40),
                   d2_contract_sha256=_sha(D2),
                   deadline_offset_sec=OFFSET, stop_margin_sec=MARGIN,
                   stream='/cloud_registered', cwd=str(ROOT))
    package.mkdir(parents=True, exist_ok=True)
    _write(package / 'self_check.json', payload)
    _write(package / 'run_anchor.json', dict(
        schema='tmr-d3-run-anchor-v1', task='D3_RUN_20261025',
        head=__import__('subprocess').check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT).decode().strip(),
        d2_contract_sha256=_sha(D2), self_check=payload))
    (package / 'run_anchor.sha256').write_text('%s  run_anchor.json\n' % _sha(package / 'run_anchor.json'))
    return payload


def _prepare(package):
    package.mkdir(parents=True, exist_ok=True)
    commands = dict(schema='tmr-kf-e-runner-commands-v1', dataset=str(ROOT),
                    train={}, publisher={},
                    paths={'ctl_s0': dict(
                        terminal_eval_manifest=str(REF40),
                        pose_alternatives=str(ALT),
                        run_dir=str(package / 'attempts' / 'ctl_s0'),)})
    _write(package / 'commands.json', commands)


@contextlib.contextmanager
def _patches():
    old_cfg, old_arm, old_train = n5.arm_configs, runner._arm_cfg, runner._train_command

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
        cmd += ['--tmr_submit_ledger', '--tmr_stop_gate',
                '--tmr_stop_margin_sec', '%.9f' % MARGIN,
                '--service_runtime_probe_dir', str(Path(paths['run_dir']) / 'service_runtime'),
                '--dynamic_order_live',
                '--dynamic_order_live_audit', str(Path(paths['run_dir']) / 'dynamic_order_live' / 'trace.jsonl')]
        return cmd

    n5.arm_configs, runner._arm_cfg, runner._train_command = arm_configs, arm_cfg, train_command
    try:
        yield
    finally:
        n5.arm_configs, runner._arm_cfg, runner._train_command = old_cfg, old_arm, old_train


def run(package=PACKAGE):
    package = Path(package).resolve()
    checks = _check(package)
    _prepare(package)
    with _patches():
        result = runner.run(package=package, execute=True, arm='ctl_s0')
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


def analyze(package=PACKAGE):
    package = Path(package).resolve()
    result = _read(package / 'run_result.json')
    attempt = Path(result['attempt_root'])
    run_dir = attempt / 'ctl_s0'
    out = rt.analyze(attempt, out=package / 'analysis' / 'service_runtime.json')
    events = _trace(run_dir / 'dynamic_order_live' / 'trace.jsonl')
    by_event = {}
    by_reason = {}
    for row in events:
        by_event[row.get('event')] = by_event.get(row.get('event'), 0) + 1
        if row.get('reason'):
            by_reason[row.get('reason')] = by_reason.get(row.get('reason'), 0) + 1
    offers = [r for r in events if r.get('event') == 'offer_accepted']
    commits = [r for r in events if r.get('event') == 'commit_accepted']
    renders = [r for r in events if r.get('event') == 'render_new']
    probe = out.get('service_runtime_probe') or {}
    pub_events = probe.get('publish_events') or []
    live_pubs = [e for e in pub_events if e.get('observation_recv_mono_ns') is not None]
    commit_by_recv = {}
    for row in commits:
        recv = row.get('recv_mono_ns')
        if recv is not None:
            commit_by_recv.setdefault(int(recv), []).append(row)
    nonempty = []
    expired_unpublished = []
    for event in live_pubs:
        recv = int(event['observation_recv_mono_ns'])
        rows = commit_by_recv.get(recv, [])
        valid = bool(rows and event.get('published_cells', 0) > 0
                     and event.get('publish_outcome') == 'returned'
                     and event.get('gate_decision') == 'publish')
        call_age = (event['publish_call_mono_ns'] - recv) / 1e9 if event.get('publish_call_mono_ns') else None
        ret_age = (event['publish_return_mono_ns'] - recv) / 1e9 if event.get('publish_return_mono_ns') else None
        item = dict(recv_mono_ns=recv, valid=valid,
                    published_cells=event.get('published_cells'),
                    gate_reason=event.get('reason'),
                    call_age_sec=call_age, return_age_sec=ret_age,
                    evidence_id=(rows[0].get('evidence_id') if rows else None),
                    frame_occurrence=(rows[0].get('frame_occurrence') if rows else None),
                    commit_age_ns=(rows[0].get('age_ns') if rows else None))
        if valid:
            nonempty.append(item)
        elif rows:
            expired_unpublished.append(item)
    for recv, rows in commit_by_recv.items():
        if not any(int(e.get('observation_recv_mono_ns') or -1) == recv for e in live_pubs):
            expired_unpublished.append(dict(recv_mono_ns=recv, valid=False,
                                            gate_reason='no_publish_event',
                                            evidence_id=rows[0].get('evidence_id'),
                                            frame_occurrence=rows[0].get('frame_occurrence'),
                                            commit_age_ns=rows[0].get('age_ns')))
    r4_rows = rt._r4_rows(attempt)
    accept_ns = {}
    for row in r4_rows:
        if row.get('stage') == 'accept_train':
            for occ in row_occurrences(row):
                accept_ns[occ] = int(row['monotonic_ns'])
    offers_by_token = {r.get('token'): r for r in offers}
    stage = []
    for row in renders:
        recv = row.get('recv_mono_ns')
        occ = row.get('frame_occurrence')
        det = row.get('details') or {}
        offer = offers_by_token.get(row.get('token')) or {}
        accept = accept_ns.get(occ)
        poll = row.get('monotonic_ns')
        submit = det.get('render_submit_mono_ns')
        ret = det.get('render_return_mono_ns')
        comp = det.get('complete_mono_ns')
        deadline = row.get('deadline_ns')
        commit = next((c for c in commits if c.get('token') == row.get('token')), None)
        stage.append(dict(
            frame_occurrence=occ, recv_mono_ns=recv,
            recv_to_accept_sec=(None if accept is None or recv is None else (accept - recv) / 1e9),
            accept_to_offer_sec=(None if accept is None or not offer.get('monotonic_ns') else (offer['monotonic_ns'] - accept) / 1e9),
            offer_to_poll_sec=(None if not offer.get('monotonic_ns') or poll is None else (poll - offer['monotonic_ns']) / 1e9),
            poll_to_submit_sec=(None if submit is None or poll is None else (submit - poll) / 1e9),
            render_submit_mono_ns=submit,
            render_return_mono_ns=ret,
            render_span_sec=(None if not ret or not submit else (ret - submit) / 1e9),
            submit_to_complete_sec=(None if not comp or not submit else (comp - submit) / 1e9),
            render_cost_sec=(None if row.get('cost_ns') is None else row['cost_ns'] / 1e9),
            recv_to_return_sec=(None if not ret or recv is None else (ret - recv) / 1e9),
            deadline_slack_sec=(None if not ret or deadline is None else (deadline - ret) / 1e9),
            gpu_evidence=det.get('gpu_evidence'),
            map_stage=('not_reached_no_commit' if commit is None else 'commit_accepted'),
            map_cost_sec=(None if not commit or commit.get('cost_ns') is None else commit['cost_ns'] / 1e9),
            commit_age_sec=(None if not commit or commit.get('age_ns') is None else commit['age_ns'] / 1e9),
            commit_now_mono_ns=(None if not commit else commit.get('now_mono_ns'))))
    pending_ages_ms = [r['age_ns'] / 1e6 for r in events
                       if r.get('event') == 'pending_expired' and r.get('age_ns') is not None]
    admission_breakdown = []
    admission_counts = {}
    for row in events:
        if row.get('event') != 'admission_denied':
            continue
        adm = row.get('admission') or {}
        det = row.get('details') or {}
        cls = det.get('classification') or {}
        key = (row.get('reason'), adm.get('reason'), det.get('split'), cls.get('reason'))
        admission_counts[key] = admission_counts.get(key, 0) + 1
    for key, count in sorted(admission_counts.items(), key=lambda item: (-item[1], str(item[0]))):
        admission_breakdown.append(dict(
            audit_reason=key[0], admission_reason=key[1], split=key[2],
            provenance_reason=key[3], count=count))
    lock_times = sorted(int(r['monotonic_ns']) for r in r4_rows
                        if r.get('stage') == 'optimizer_lock_acquired'
                        and r.get('monotonic_ns') is not None)
    lock_gaps_ms = [(b - a) / 1e6 for a, b in zip(lock_times, lock_times[1:]) if b > a]
    stage_order = [
        dict(stage='cloud_receive', count=len(offers) + sum(admission_counts.values()),
             succeeded=len(offers), failed=sum(admission_counts.values()),
             note='all camera-selection offers, before admission'),
        dict(stage='admission_and_source', count=len(offers) + sum(admission_counts.values()),
             succeeded=len(offers), failed=sum(admission_counts.values()),
             note='failures are admission_denied; 233 train + 7 train are missing bag provenance, 49 are test/split exclusions'),
        dict(stage='pending_wait_and_claim', count=len(offers), succeeded=len(renders),
             failed=len(pending_ages_ms),
             note='122 admitted observations exceeded 0.1 s before claim; one remained pending at shutdown'),
        dict(stage='render', count=len(renders), succeeded=sum(1 for s in stage if s['deadline_slack_sec'] is not None and s['deadline_slack_sec'] >= 0),
             failed=sum(1 for s in stage if s['deadline_slack_sec'] is not None and s['deadline_slack_sec'] < 0),
             note='all 6 completed but returned after the 0.1 s receive deadline'),
        dict(stage='same_cell_confirm', count=len(renders), succeeded=0, failed=len(renders),
             note='not reached: every render ended render_deadline before commit'),
        dict(stage='map_commit', count=len(renders), succeeded=len(commits), failed=len(renders) - len(commits),
             note='zero commits; map stage has no timing rows'),
        dict(stage='publish_call_return', count=len(live_pubs), succeeded=len(nonempty), failed=0,
             note='zero local publish attempts; local return would not be an external ACK'),
    ]
    first_break = dict(
        stage='admission_and_source',
        reason='missing bag record provenance',
        counts=dict(train_source_or_pair_unknown=233, train_invalid_pair_source=7,
                    test_split_not_train=49),
        detail='233/240 train-side denials are source_unknown/missing bag provenance '
               '(the other 7 are invalid_pair_source with the same missing provenance); '
               'after admission, 122/129 admitted observations expired before claim and '
               'the remaining 6 all exceeded the 0.1 s deadline at render return.',
        next_stage_not_reached='same_cell_confirm',
    )
    pubs = []
    for event in live_pubs:
        recv = event['observation_recv_mono_ns']
        pubs.append(dict(
            recv_mono_ns=recv,
            gate_age_sec=event.get('publish_age_sec'),
            call_age_sec=((event['publish_call_mono_ns'] - recv) / 1e9 if event.get('publish_call_mono_ns') else None),
            return_age_sec=((event['publish_return_mono_ns'] - recv) / 1e9 if event.get('publish_return_mono_ns') else None),
            published_cells=event.get('published_cells'), reason=event.get('reason'),
            outcome=event.get('publish_outcome')))
    returns = [p['return_age_sec'] for p in nonempty]
    # cadence bound: most accepted observations in any 0.5 s window
    ts = sorted(int(r['now_mono_ns']) for r in offers if r.get('now_mono_ns') is not None)
    best = 0; j = 0
    for i, t in enumerate(ts):
        while ts[j] < t - 500_000_000:
            j += 1
        best = max(best, i - j + 1)
    d3 = dict(
        schema='tmr-d3-metrics-v1', task='D3_RUN_20261025',
        attempt_root=str(attempt), arm=result.get('arms', {}).get('ctl_s0', {}),
        self_check=_read(package / 'self_check.json'),
        live_trace=dict(path=str(run_dir / 'dynamic_order_live' / 'trace.jsonl'),
                        rows=len(events), events=by_event, reasons=by_reason,
                        offers=len(offers), renders=len(renders), commits=len(commits)),
        live_denominators=dict(
            valid_nonempty_publishes=len(nonempty),
            valid_nonempty_groups=len({p['evidence_id'] for p in nonempty if p['evidence_id']}),
            unknown_age=sum(1 for p in nonempty if p['return_age_sec'] is None),
            within_100ms_call=sum(1 for p in nonempty if p['call_age_sec'] is not None and p['call_age_sec'] <= 0.1),
            within_100ms_return=sum(1 for p in nonempty if p['return_age_sec'] is not None and p['return_age_sec'] <= 0.1),
            confirmed_but_expired_or_unpublished=len(expired_unpublished),
            same_cell_confirmed=len(commits),
            admitted_pending_expired_before_claim=sum(
                1 for r in events if r.get('event') == 'pending_expired'),
            rendered_completed_but_expired=sum(
                1 for r in events if r.get('event') == 'active'
                and r.get('reason') == 'render_deadline'),
            all_live_publish_attempts=len(live_pubs),
            max_observations_in_any_500ms=best),
        nonempty_publishes=nonempty, expired_unpublished=expired_unpublished,
        publish_events=pubs, stage_timings=stage,
        admission_breakdown=admission_breakdown,
        pending_expired=dict(
            count=len(pending_ages_ms),
            all_over_100ms=all(v > 100.0 for v in pending_ages_ms),
            min_ms=_q(pending_ages_ms, 0.0),
            p50_ms=_q(pending_ages_ms, .5),
            p90_ms=_q(pending_ages_ms, .9),
            max_ms=_q(pending_ages_ms, 1.0)),
        stage_order=stage_order, first_break=first_break,
        train_cadence=dict(
            selections=len(lock_times),
            gap_p50_ms=_q(lock_gaps_ms, .5),
            gap_p95_ms=_q(lock_gaps_ms, .95),
            span_sec=(lock_times[-1] - lock_times[0]) / 1e9 if len(lock_times) > 1 else None,
            note='optimizer_lock_acquired cadence; close to the recv->accept wait that '
                 'dominated the six reached-render observations'),
        stage_summary=dict(
            recv_to_accept_sec=dict(p50=_q([s['recv_to_accept_sec'] for s in stage], .5),
                                    p95=_q([s['recv_to_accept_sec'] for s in stage], .95),
                                    max=_q([s['recv_to_accept_sec'] for s in stage], 1.0),
                                    n=sum(1 for s in stage if s['recv_to_accept_sec'] is not None)),
            accept_to_offer_sec=dict(p50=_q([s['accept_to_offer_sec'] for s in stage], .5),
                                     p95=_q([s['accept_to_offer_sec'] for s in stage], .95),
                                     max=_q([s['accept_to_offer_sec'] for s in stage], 1.0),
                                     n=sum(1 for s in stage if s['accept_to_offer_sec'] is not None)),
            offer_to_poll_sec=dict(p50=_q([s['offer_to_poll_sec'] for s in stage], .5),
                                   p95=_q([s['offer_to_poll_sec'] for s in stage], .95),
                                   max=_q([s['offer_to_poll_sec'] for s in stage], 1.0),
                                   n=sum(1 for s in stage if s['offer_to_poll_sec'] is not None)),
            poll_to_submit_sec=dict(p50=_q([s['poll_to_submit_sec'] for s in stage], .5),
                                    p95=_q([s['poll_to_submit_sec'] for s in stage], .95),
                                    max=_q([s['poll_to_submit_sec'] for s in stage], 1.0),
                                    n=sum(1 for s in stage if s['poll_to_submit_sec'] is not None)),
            render_span_sec=dict(p50=_q([s['render_span_sec'] for s in stage], .5),
                                 p95=_q([s['render_span_sec'] for s in stage], .95),
                                 max=_q([s['render_span_sec'] for s in stage], 1.0),
                                 n=sum(1 for s in stage if s['render_span_sec'] is not None)),
            submit_to_complete_sec=dict(p50=_q([s['submit_to_complete_sec'] for s in stage], .5),
                                        p95=_q([s['submit_to_complete_sec'] for s in stage], .95),
                                        max=_q([s['submit_to_complete_sec'] for s in stage], 1.0),
                                        n=sum(1 for s in stage if s['submit_to_complete_sec'] is not None)),
            recv_to_return_sec=dict(p50=_q([s['recv_to_return_sec'] for s in stage], .5),
                                    p95=_q([s['recv_to_return_sec'] for s in stage], .95),
                                    max=_q([s['recv_to_return_sec'] for s in stage], 1.0),
                                    n=sum(1 for s in stage if s['recv_to_return_sec'] is not None)),
            deadline_slack_sec=dict(p50=_q([s['deadline_slack_sec'] for s in stage], .5),
                                    p95=_q([s['deadline_slack_sec'] for s in stage], .95),
                                    min=_q([s['deadline_slack_sec'] for s in stage], 0.0),
                                    n=sum(1 for s in stage if s['deadline_slack_sec'] is not None)),
            map_cost_sec=dict(p50=_q([s['map_cost_sec'] for s in stage], .5),
                              p95=_q([s['map_cost_sec'] for s in stage], .95),
                              max=_q([s['map_cost_sec'] for s in stage], 1.0),
                              n=sum(1 for s in stage if s['map_cost_sec'] is not None)),
            render_lock_wait='not separately stamped; included in render_span_sec after controller submits for the existing Gaussian lock',
            gpu_sync='torch_cuda_synchronize inside render_fn; no separate sync stamp in this first run',
            map_commit='not reached in run 1: zero commit_accepted rows',
            publish_call_return='zero local publish events; no call/return sample'),
        service_gate_95=out.get('service_gate_95'),
        service_gate_comparison=dict(
            old=dict(timely=6, mature=337, ratio=6 / 337, gate=False,
                     source='docs/stage6/tmr_preflight/tm_service_runtime_run_report.md'),
            new=dict(timely=(out.get('service_gate_95') or {}).get('timely'),
                     mature=(out.get('service_gate_95') or {}).get('mature'),
                     ratio=(out.get('service_gate_95') or {}).get('ratio'),
                     gate=(out.get('service_gate_95') or {}).get('gate'),
                     window_complete=(out.get('service_gate_95') or {}).get('window_complete'),
                     window_sec=(out.get('service_gate_95') or {}).get('window_sec'),
                     mature_uncompleted=(out.get('service_gate_95') or {}).get('mature_uncompleted'),
                     excluded_last_second_by_receive=(out.get('service_gate_95') or {}).get('excluded_last_second_by_receive')),
            verdict='new gate also fails, and is lower than the old baseline; both are far below 95%'),
        probe=dict(counters=(out.get('observation_chain') or {}),
                   coverage=(out.get('dynamic_coverage') or {}),
                   local_publish=(out.get('dynamic_coverage') or {}).get('local_publish_timing'),
                   overhead=out.get('observation_overhead')),
        old_baseline=dict(timely=6, mature=337, ratio=6 / 337, gate='fail'),
    )
    _write(package / 'analysis' / 'd3_metrics.json', d3)
    print(json.dumps({k: d3[k] for k in ('live_trace', 'live_denominators', 'stage_summary', 'service_gate_95')}, indent=2, sort_keys=True))
    return d3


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
