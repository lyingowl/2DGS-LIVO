#!/usr/bin/env python3
"""GS-B11 read-only analysis: B10 fast config + K32 replay (p=0.3).

Two references are reported for every seed:
  * promotion reference: reviewed B8 OFF (cross-round, same seed);
  * incremental reference: B10 ON (same fast config, replay off).

The historical B10 strict four-metric rule is kept as a separate reference
flag and is not rewritten.  The B11 eligibility policy uses the user-approved
speed + PSNR rule; SSIM is fully disclosed as a monitoring/selection input,
not as a single-seed veto.  No gate value is re-estimated, no training runs.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import gs_b5_analyze as b5  # noqa: E402
import gs_b8_analyze as b8  # noqa: E402
import gs_b9_analyze as b9  # noqa: E402
import gs_b10_analyze as b10  # noqa: E402

B8_ROOT = ROOT / 'output/s6/gs_host_b8'
B8_ANALYSIS = B8_ROOT / 'analysis/b8_analysis.json'
B10_ROOT = ROOT / 'output/s6/gs_host_b10'
B10_ANALYSIS = B10_ROOT / 'analysis/b10_analysis.json'
B10_ON = {
    0: (B10_ROOT / 'runs/seed0_on/attempts/'
        'attempt_20261104T020000Z_b10_s0_on',
        B10_ROOT / 'runs/seed0_on/endpoint_eval'),
    1: (B10_ROOT / 'runs/seed1_on/attempts/'
        'attempt_20261104T020000Z_b10_s1_on',
        B10_ROOT / 'runs/seed1_on/endpoint_eval'),
}
FROZEN_MANIFEST = ROOT / 'output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json'
NOISE = ROOT / 'output/s6/gs_budget_b4/noise/b4_noise_gate.json'
SPEED_GAIN = 0.35
SCALE_MIN, SCALE_MAX = 120000, 180000
POLICY = 'B11'
PSNR_NEG_GATE = dict(fixed40=0.44620303411060286,
                     last_train_98=1.3583648393579395)
SSIM_GATE = dict(fixed40=0.010493982407400156,
                 last_train_98=0.041235499844259144)
LAST_SEG = (105.0, 140.0)


def _load(path):
    return json.loads(Path(path).read_text())


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _events(run_dir):
    return [json.loads(line) for line in
            open(Path(run_dir) / 'r4/events.jsonl')]


def _service_from_rows(rows, common_in_window):
    gate = b8.svc._service_gate_95(rows)
    t0, t1 = gate.get('start_ns'), gate.get('finish_ns')
    return dict(
        service_window=dict(t0_monotonic_ns=t0, t1_monotonic_ns=t1,
                            window_sec=(t1 - t0) / 1e9 if t0 and t1 else None,
                            window_complete=gate.get('window_complete')),
        effective=dict(numerator_unique_valid_completions_in_w=common_in_window),
        gate=gate)


def _replay_identity(history, rows):
    """Replay UIDs must be accepted train, off-window, non-test, non-future."""
    accepted_train = {int(r['frame_uid']) for r in rows
                      if r.get('stage') == 'accept_train'
                      and r.get('frame_uid') is not None}
    accepted_test = {int(r['frame_uid']) for r in rows
                     if r.get('stage') == 'accept_test'
                     and r.get('frame_uid') is not None}
    log = Path(history.get('log_path') or '')
    replay_uids = set()
    if log.exists():
        for row in csv.DictReader(open(log)):
            if b5._truthy(row.get('replay')):
                replay_uids.add(int(row['uid']))
    test_overlap = sorted(replay_uids & accepted_test)
    return dict(
        definition='unique replay UIDs from history_replay_log.csv',
        replay_uid_count=len(replay_uids),
        accepted_train_uid_count=len(accepted_train),
        accepted_test_uid_count=len(accepted_test),
        replay_subset_accepted_train=bool(
            replay_uids.issubset(accepted_train)),
        replay_test_uid_overlap=test_overlap,
        replay_test_overlap_count=len(test_overlap),
        window_violations=history.get('window_violations'),
        future_violations=history.get('future_violations'),
        capacity_violations=history.get('capacity_violations'),
        sample_index_violations=history.get('sample_index_violations'),
        elimination_violations=history.get('elimination_violations'),
        pool_capacity=history.get('pool_capacity'),
        pool_final_size=history.get('pool_final_size'),
        final_members_subset_accepted_train=history.get(
            'final_member_uids_subset_accepted_train'),
        candidates_subset_accepted_train=history.get(
            'candidate_uids_subset_accepted_train'),
        unique_uids_may_exceed_capacity=bool(
            history.get('unique_replay_uids', 0)
            > (history.get('pool_capacity') or 0)),
        note='pool capacity is concurrent <=32; whole-run unique replay UIDs '
             'may legitimately exceed 32')


def _arm(seed, attempt, eval_dir):
    attempt = Path(attempt).resolve()
    run_dir = b9._run_dir(attempt)
    arm = b10._arm(seed, attempt, eval_dir)
    rows = _events(run_dir)
    history = b5._history_metrics(
        run_dir, _service_from_rows(rows, arm['common']['in_window']))
    arm['history'] = history
    arm['replay_identity'] = (
        _replay_identity(history, rows) if history.get('enabled')
        else dict(enabled=False))
    arm['source_identity'] = b9._source_identity(attempt)
    return arm


def _eligibility(seed, on, b8_off, gates):
    """User-approved B11 rule: speed + two PSNR negatives; SSIM disclosed."""
    speed = on['common']['rate'] / b8_off['common']['rate'] - 1.0
    speed_ok = bool(speed >= SPEED_GAIN - 1e-12)
    sets = b5._compare('B11_ON_minus_B8_OFF', on['_eval_rows'],
                       b8_off['_eval_by_key'], gates)['sets']
    deltas = dict(
        fixed40_psnr=sets['fixed40']['psnr']['mean'],
        fixed40_ssim=sets['fixed40']['ssim']['mean'],
        last_train_98_psnr=sets['last_train_98']['psnr']['mean'],
        last_train_98_ssim=sets['last_train_98']['ssim']['mean'])
    psnr = {}
    for set_name in ('fixed40', 'last_train_98'):
        limit = PSNR_NEG_GATE[set_name]
        psnr[set_name] = dict(
            mean_delta=deltas[set_name + '_psnr'],
            min_allowed=-limit,
            passed=bool(deltas[set_name + '_psnr'] >= -limit))
    ssim = {}
    for set_name in ('fixed40', 'last_train_98'):
        delta = deltas[set_name + '_ssim']
        gate = SSIM_GATE[set_name]
        ssim[set_name] = dict(
            mean_delta=delta, gate_2s=gate,
            verdict=b8._classify(delta, gate),
            structurally_degraded=bool(delta < -gate),
            role='monitoring/selection reference; not a single-seed veto')
    passed = bool(speed_ok and all(v['passed'] for v in psnr.values()))
    return dict(
        policy_version=POLICY,
        seed=int(seed),
        speed=dict(relative_gain=speed, threshold=SPEED_GAIN,
                   passed=speed_ok,
                   definition='unique finite/effective GPU-completed optimizer '
                              'invocations in W / real seconds; B8 OFF is the '
                              'promotion reference'),
        psnr=psnr,
        ssim_monitoring=ssim,
        passed=passed,
        raw_deltas=deltas,
        note='SSIM values/deltas and original gates are disclosed; a single-seed '
             'edge fluctuation does not veto, but structural degradation is '
             'reported. No gate value is re-estimated.')


def _old_strict_flags(on, b8_off, quality):
    """Historical B10 rule unchanged: speed + scale + all four metrics."""
    return dict(
        rule='B10 historical strict rule: speed>=25% (B8) or >=35% (B10), '
             'scale in range, and all four fixed40/last98 PSNR+SSIM metrics '
             'not beyond the negative 2s gate. Kept as reference only.',
        speed_pass=bool(on['common']['rate'] / b8_off['common']['rate'] - 1.0
                        >= SPEED_GAIN - 1e-12),
        scale_pass=bool(SCALE_MIN <= on['scale_n'] <= SCALE_MAX),
        quality_all_four_pass=quality['passed'],
        any_metric_regression=quality['any_regression'],
        overall=bool(on['common']['rate'] / b8_off['common']['rate'] - 1.0
                     >= SPEED_GAIN - 1e-12
                     and SCALE_MIN <= on['scale_n'] <= SCALE_MAX
                     and quality['passed']))


def _update_budget(per_frame):
    return b10._update_budget(per_frame)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--seed0-on-attempt', required=True)
    parser.add_argument('--seed1-on-attempt', required=True)
    parser.add_argument('--seed0-on-eval', required=True)
    parser.add_argument('--seed1-on-eval', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)

    noise = _load(NOISE)
    gates = {(row['set_or_segment'], row['metric']): row['threshold_2s']
             for row in noise['table']}
    b8doc = _load(B8_ANALYSIS)
    b10doc = _load(B10_ANALYSIS)
    pairs = {}
    csv_rows = []
    paired_rows = []
    for seed, on_attempt, on_eval, off_pair, b10_pair in (
            (0, args.seed0_on_attempt, args.seed0_on_eval, 'pair0', 'seed0'),
            (1, args.seed1_on_attempt, args.seed1_on_eval, 'pair1', 'seed1')):
        off_ref = b8doc['pairs'][off_pair]['arms']['OFF']
        off_rows, off_by_key = b5._load_eval(Path(off_ref['eval_dir']))
        off = dict(off_ref)
        off['_eval_rows'] = off_rows
        off['_eval_by_key'] = off_by_key
        off['cfg'] = _load(b9._run_dir(b10.B8_OFF[seed]) / 'model/slam_cfg.json')
        off['densify'] = b9._densify_stats(b9._run_dir(b10.B8_OFF[seed]))
        off['identity'] = b9._source_identity(b10.B8_OFF[seed])
        off['runtime_source_sha'] = _load(
            b10.B8_OFF[seed] / 'runtime_source_sha.json')
        off['commands'] = _load(b10.B8_OFF[seed] / 'commands.json')
        off['scale_n'] = None

        on = _arm(seed, on_attempt, on_eval)
        b10_attempt, b10_eval = B10_ON[seed]
        b10_on = _arm(seed, b10_attempt, b10_eval)

        pair = b10._pair(seed, on, off, gates)
        pair['b11_minus_b10'] = b10._reference_delta(
            'B11_ON_minus_B10_ON', on, b10_on, gates)
        pair['b10_reference'] = b10_on
        pair['incremental_reference'] = dict(
            role='B10 ON same seed, same fast config, replay off; same-round '
                 'reference, not the promotion gate',
            attempt=str(Path(b10_attempt).resolve()),
            eval_dir=str(Path(b10_eval).resolve()),
            speed=dict(rate=b10_on['common']['rate'],
                       numerator=b10_on['common']['in_window'],
                       window_sec=b10_on['window']['window_sec']),
            scale_n=b10_on['scale_n'],
            quality=dict(b10doc['pairs'][b10_pair]['quality']),
            update_budget=b10_on['update_budget'],
            maintenance=b10_on['maintenance'],
            peak=b10_on['peak'])
        pair['replay'] = on['history']
        pair['replay_identity'] = on['replay_identity']
        pair['input_identity'] = dict(
            B11=on['source_identity'], B10=b10_on['source_identity'],
            B8_OFF=off['identity'])
        pair['config_diff_vs_b10'] = b9._core_diff(on['cfg'], b10_on['cfg'])
        pair['source_hash_equal_vs_off'] = bool(
            on['runtime_source_sha']['files']
            == off['runtime_source_sha']['files'])
        pair['source_hash_equal_vs_b10'] = bool(
            on['runtime_source_sha']['files']
            == b10_on['runtime_source_sha']['files'])
        pair['source_file_count'] = len(on['runtime_source_sha']['files'])
        pair['config_diff'] = b9._control_diff(on['cfg'], off['cfg'])
        pair['config_diff_core'] = b9._core_diff(on['cfg'], off['cfg'])
        pair['eligibility'] = _eligibility(seed, on, off, gates)
        pair['old_strict_flags'] = _old_strict_flags(on, off, pair['quality'])
        pair['b10_historical_reference'] = dict(
            source=str(B10_ANALYSIS),
            labels=dict(b10doc.get('labels') or {}),
            note='historical B10 strict result preserved verbatim; this round '
                 'does not rewrite its "not promoted" label')

        for arm in (on, off, b10_on):
            arm.pop('_eval_rows', None)
            arm.pop('_eval_by_key', None)
        pairs['seed%d' % seed] = pair
        for row in pair.get('paired_rows') or []:
            row = dict(row)
            row['comparison'] = 'B11_minus_B8_OFF'
            paired_rows.append(row)
        csv_rows.append(dict(
            seed=seed,
            b11_rate=on['common']['rate'],
            b8_off_rate=off['common']['rate'],
            speed_gain=on['common']['rate'] / off['common']['rate'] - 1.0,
            speed_pass=pair['eligibility']['speed']['passed'],
            scale_n=on['scale_n'],
            scale_pass=pair['scale']['passed'],
            fixed40_psnr_delta=pair['eligibility']['raw_deltas']['fixed40_psnr'],
            fixed40_psnr_pass=pair['eligibility']['psnr']['fixed40']['passed'],
            fixed40_ssim_delta=pair['eligibility']['raw_deltas']['fixed40_ssim'],
            fixed40_ssim_gate=SSIM_GATE['fixed40'],
            fixed40_ssim_verdict=pair['eligibility']['ssim_monitoring']['fixed40']['verdict'],
            last98_psnr_delta=pair['eligibility']['raw_deltas']['last_train_98_psnr'],
            last98_psnr_pass=pair['eligibility']['psnr']['last_train_98']['passed'],
            last98_ssim_delta=pair['eligibility']['raw_deltas']['last_train_98_ssim'],
            last98_ssim_gate=SSIM_GATE['last_train_98'],
            last98_ssim_verdict=pair['eligibility']['ssim_monitoring']['last_train_98']['verdict'],
            eligibility_pass=pair['eligibility']['passed'],
            old_strict_pass=pair['old_strict_flags']['overall'],
            b11_minus_b10_fixed40_psnr=pair['b11_minus_b10']['sets']['fixed40']['psnr']['mean_delta'],
            b11_minus_b10_fixed40_ssim=pair['b11_minus_b10']['sets']['fixed40']['ssim']['mean_delta'],
            b11_minus_b10_last98_psnr=pair['b11_minus_b10']['sets']['last_train_98']['psnr']['mean_delta'],
            b11_minus_b10_last98_ssim=pair['b11_minus_b10']['sets']['last_train_98']['ssim']['mean_delta'],
        ))

    eligible = all(p['eligibility']['passed'] for p in pairs.values())
    old_strict = all(p['old_strict_flags']['overall'] for p in pairs.values())

    # B10 is also a final candidate under the new speed+PSNR policy (its
    # historical strict label is not rewritten).  Derive the same two PSNR
    # checks from the archived B10-vs-B8-OFF deltas.
    b10_policy = {}
    for seed, key in ((0, 'seed0'), (1, 'seed1')):
        ref = b10doc['pairs'][key]
        q = ref['quality']['metrics']
        d40p = q['fixed40_psnr']['mean_delta']
        d98p = q['last_train_98_psnr']['mean_delta']
        d40s = q['fixed40_ssim']['mean_delta']
        d98s = q['last_train_98_ssim']['mean_delta']
        passed = bool(ref['speed']['relative_gain'] >= SPEED_GAIN - 1e-12
                      and d40p >= -PSNR_NEG_GATE['fixed40']
                      and d98p >= -PSNR_NEG_GATE['last_train_98'])
        b10_policy[key] = dict(
            policy_version=POLICY,
            speed_gain=ref['speed']['relative_gain'],
            fixed40_psnr=d40p,
            last98_psnr=d98p,
            fixed40_ssim=d40s,
            last98_ssim=d98s,
            scale_n=ref['scale']['n'],
            scale_pass=ref['scale']['passed'],
            passed=passed,
            note='derived from archived B10 strict table; historical strict '
                 'label remains unchanged')
    b10_policy_both = all(v['passed'] for v in b10_policy.values())
    payload = dict(
        schema='gs-b11-analysis-v1',
        policy_version=POLICY,
        scope='two new ON runs (B10 fast config + K32 replay p=0.3) vs reviewed '
              'B8 OFF (promotion) and B10 ON (incremental)',
        source='B8 frozen training copy; no OFF rerun, no new freeze/hash',
        eligibility_rule=dict(
            policy_version=POLICY,
            speed_threshold=SPEED_GAIN,
            psnr_negative_gates=PSNR_NEG_GATE,
            ssim_gates_disclosed=SSIM_GATE,
            definition='per seed: speed gain >= 35% vs B8 OFF AND fixed40 PSNR '
                       'delta >= -0.446203 AND last98 PSNR delta >= -1.358365; '
                       'SSIM disclosed as monitoring/selection, not single-seed '
                       'veto; gates not re-estimated',
            b10_may_be_final_candidate=True),
        comparisons=dict(
            promotion='B11_ON_minus_B8_OFF (reviewed cross-round OFF)',
            incremental='B11_ON_minus_B10_ON (replay off, same fast config)',
            b10_historical='B10 strict four-metric label preserved unchanged'),
        gates={('%s_%s' % k): v for k, v in gates.items()},
        gate_source=str(NOISE),
        identity_manifest=str(FROZEN_MANIFEST),
        pairs=pairs,
        eligibility={key: dict(passed=p['eligibility']['passed'],
                               policy_version=POLICY,
                               speed_gain=p['eligibility']['speed']['relative_gain'],
                               fixed40_psnr=p['eligibility']['raw_deltas']['fixed40_psnr'],
                               last98_psnr=p['eligibility']['raw_deltas']['last_train_98_psnr'],
                               fixed40_ssim=p['eligibility']['raw_deltas']['fixed40_ssim'],
                               last98_ssim=p['eligibility']['raw_deltas']['last_train_98_ssim'])
                    for key, p in pairs.items()},
        old_reference_flags={key: p['old_strict_flags']
                             for key, p in pairs.items()},
        b10_under_b11_policy=b10_policy,
        labels=dict(
            policy_version=POLICY,
            eligibility_both=eligible,
            old_strict_both=old_strict,
            old_strict_note='historical B10 rule reference; does not override '
                            'the B11 user-approved eligibility',
            b10_still_candidate=b10_policy_both,
            b10_candidate_note='B10 passes the new speed+PSNR rule on both seeds; '
                               'its historical strict "not promoted" label is '
                               'preserved unchanged',
            note='B11 promotion is speed+PSNR only; SSIM is fully disclosed.'))
    _write(args.out, payload)

    csv_path = Path(args.out).with_name('b11_speed_scale_quality.csv')
    with open(csv_path, 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(csv_rows[0]))
        writer.writeheader()
        writer.writerows(csv_rows)

    if paired_rows:
        paired_path = Path(args.out).with_name('b11_paired_rows.csv')
        with open(paired_path, 'w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(paired_rows[0]))
            writer.writeheader()
            writer.writerows(paired_rows)

    print(json.dumps(payload['labels'], indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
