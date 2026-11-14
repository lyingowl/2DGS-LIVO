#!/usr/bin/env python3
"""GS-S2 read-only service/watermark ledger and subset-PSNR comparison.

Reuses the reviewed GS-Q2 read-only helpers (window, maturity, per-topic
watermark, RGB disposition, latency, checkpoint) instead of re-implementing
them.  Adds only the GS-S2 needs:

* an explicit per-stage RGB watermark record (received / synced / admitted /
  accept_train / optimizer_completed) plus cloud admission separately;
* a ``--watermark-out`` mode that emits the RGB admission cutoff before the
  existing offline subset render runs;
* a paired comparison with the Q2 25-frame diagnostic restricted to common
  image identities that lie inside each run's own RGB admission watermark.

No ROS, bag, GPU, training or rendering is started here.
"""
import argparse
import csv
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import gs_q2_ledger as q2  # noqa: E402
import tm_service_runtime as svc  # noqa: E402


def _read_json(path):
    return json.loads(Path(path).read_text())


def watermarks(attempt, rows):
    per_topic = q2._per_topic(Path(attempt), rows)
    rgb = per_topic['rgb_stage']
    ledger_inputs = per_topic['ledger_inputs']
    return dict(
        stages=dict(
            rgb_received=rgb.get('rgb_received', {}).get('progress_max'),
            rgb_synced=rgb.get('synced', {}).get('progress_max'),
            rgb_ledger_admitted=ledger_inputs.get('rgb:admitted', {}).get(
                'progress_max'),
            rgb_accept_train=rgb.get('accept_train', {}).get('progress_max'),
            rgb_optimizer_completed=rgb.get('optimizer_completed', {}).get(
                'progress_max'),
            cloud_ledger_admitted=ledger_inputs.get('cloud:admitted', {}).get(
                'progress_max'),
            odom_received=rgb.get('odom_received', {}).get('progress_max'),
        ),
        counts={key: value.get('count') for key, value in rgb.items()},
        ledger_input_counts={key: value.get('count')
                             for key, value in ledger_inputs.items()},
        note=('rgb_ledger_admitted is the dequeued admission watermark, before '
              'the low_motion filter; it is the independent RGB cutoff used for '
              'the subset render.  cloud_ledger_admitted is a separate topic '
              'and is never used as an RGB cutoff.'),
    )


def priority_selection_stats(rows, start_ns, finish_ns):
    """Count the minimal GS-S2 priority marker carried by ``selected``."""
    selected = [r for r in rows if r.get('stage') == 'selected']
    tagged = [r for r in selected
              if str(r.get('budget_tag') or '') == 'provider_priority']
    tagged_w = [r for r in tagged
                if start_ns <= int(r['monotonic_ns']) < finish_ns]
    first = {}
    for row in selected:
        oid = row.get('occurrence_id')
        if oid:
            first.setdefault(oid, row)
    first_tagged = {oid: str(row.get('budget_tag') or '')
                    for oid, row in first.items()}
    accepts = [r for r in rows if r.get('stage') == 'accept_train'
               and start_ns <= int(r['monotonic_ns']) < finish_ns]
    accept_oids = {r.get('occurrence_id') for r in accepts}
    return dict(
        selected_total=len(selected),
        selected_tagged_total=len(tagged),
        selected_tagged_in_window=len(tagged_w),
        accepted_in_window=len(accept_oids),
        accepted_first_selection_provider_priority=sum(
            1 for oid in accept_oids
            if first_tagged.get(oid) == 'provider_priority'),
        tag_counts=dict(Counter(str(r.get('budget_tag') or '<legacy>')
                                for r in selected)),
        note=('provider_priority marks only the GS-S2 priority selection; '
              'other tags/legacy are unchanged.  Counts are mechanism '
              'observations, not quality evidence.'),
    )


def _quality_rows(directory):
    path = Path(directory) / 'per_image.csv'
    if not path.is_file():
        return None
    with open(path, newline='') as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        row['psnr'] = float(row['psnr'])
        row['rgb_progress_sec'] = float(row['rgb_progress_sec'])
        row['ordinal'] = int(row['ordinal'])
    return rows


def quality_summary(rows):
    psnrs = [r['psnr'] for r in rows]
    return dict(
        n=len(rows), expected=40,
        psnr_mean=statistics.mean(psnrs),
        psnr_median=statistics.median(psnrs),
        psnr_min=min(psnrs), psnr_max=max(psnrs),
        rgb_progress_max=max(r['rgb_progress_sec'] for r in rows),
        identities=[dict(ordinal=r['ordinal'], image_md5=r['image_md5'],
                         rgb_progress_sec=r['rgb_progress_sec'],
                         psnr=r['psnr']) for r in rows],
    )


def compare_with_q2(s2_rows, s2_limit, q2_rows, q2_limit):
    s2 = {r['image_md5']: r for r in s2_rows
          if r['rgb_progress_sec'] <= s2_limit + 1e-9}
    old = {r['image_md5']: r for r in q2_rows
           if r['rgb_progress_sec'] <= q2_limit + 1e-9}
    common = sorted(set(s2) & set(old))
    pairs = []
    for md5 in common:
        pairs.append(dict(image_md5=md5,
                          rgb_progress_sec=s2[md5]['rgb_progress_sec'],
                          s2_psnr=s2[md5]['psnr'],
                          q2_psnr=old[md5]['psnr'],
                          delta_db=s2[md5]['psnr'] - old[md5]['psnr']))
    deltas = [p['delta_db'] for p in pairs]
    return dict(
        s2_n=len(s2), q2_n=len(old), common_n=len(common),
        s2_watermark_sec=s2_limit, q2_watermark_sec=q2_limit,
        delta_mean_db=(statistics.mean(deltas) if deltas else None),
        delta_median_db=(statistics.median(deltas) if deltas else None),
        pairs=pairs,
        note=('Only common image identities inside each run\'s own RGB '
              'admission watermark are paired; different subset means are not '
              'compared.'),
    )


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--watermark-out', default='')
    parser.add_argument('--quality-dir', default='')
    parser.add_argument('--q2-ledger', default='')
    parser.add_argument('--q2-quality-dir', default='')
    parser.add_argument('--review-evidence', default='')
    parser.add_argument('--table-out', default='')
    args = parser.parse_args(argv)

    attempt = Path(args.attempt).resolve()
    rows = svc._r4_rows(attempt)
    if not rows:
        raise SystemExit('no R4 events for %s' % attempt)
    window = q2._window(rows)
    if window is None:
        raise SystemExit('no ready/deadline rows; cannot build the ledger')
    marks = watermarks(attempt, rows)
    rgb_limit = marks['stages']['rgb_ledger_admitted']
    if rgb_limit is None or rgb_limit < 0:
        raise SystemExit('no verifiable RGB admission watermark')
    payload = dict(attempt=str(attempt), rgb_admission_watermark_sec=rgb_limit,
                   watermarks=marks)
    if args.watermark_out:
        Path(args.watermark_out).write_text(
            json.dumps(payload, indent=2, sort_keys=True) + '\n')
        print(json.dumps(payload, indent=2, sort_keys=True))
        if not args.quality_dir:
            return 0

    formal = svc._service_gate_95(rows)
    valid = [r for r in rows if r.get('stage') == 'optimizer_completed'
             and q2._valid(r)]
    total = [r for r in valid
             if window['ready_ns'] <= int(r['monotonic_ns'])
             <= window['deadline_ns']]
    in_window = [r for r in valid
                 if window['start_ns'] <= int(r['monotonic_ns'])
                 < window['finish_ns']]
    maturity = q2._maturity(rows, window['start_ns'], window['finish_ns'])
    latency = q2._latency_decomposition(rows, window['start_ns'],
                                        window['finish_ns'])
    disposition = q2._rgb_window_disposition(rows, window['start_ns'],
                                             window['finish_ns'])
    priority = priority_selection_stats(rows, window['start_ns'],
                                        window['finish_ns'])
    sync_lost = [r for r in rows if r.get('stage') == 'sync_observation_lost']
    sync_rgb = [r for r in sync_lost
                if ':rgb:' in (r.get('occurrence_id') or '')]
    checkpoint_path = None
    for candidate in ('ctl_s0/terminal_checkpoint',
                      'ctl_s0/model/terminal_checkpoint'):
        directory = attempt / candidate
        if directory.is_dir():
            files = sorted(directory.glob('terminal_*.pth'))
            if files:
                checkpoint_path = files[-1]
    checkpoint = q2._checkpoint_info(checkpoint_path)
    terminal_path = attempt / 'ctl_s0/model/tmr_r3/terminal/manifest.json'
    terminal = _read_json(terminal_path) if terminal_path.is_file() else {}
    cfg_path = attempt / 'ctl_s0/model/slam_cfg.json'
    cfg = _read_json(cfg_path) if cfg_path.is_file() else {}

    observed = dict(
        formal_status=formal.get('status'), formal_reason=formal.get('reason'),
        window_sec=window['window_sec'], window_complete=window['window_complete'],
        t0_definition='R4 ready + 5 s (frozen warm-up)',
        t1_definition='min(common deadline, measurement_stop, run_end)',
        numerator=len(in_window),
        rate_per_sec=(len(in_window) / window['window_sec']
                      if window['window_sec'] else None),
        warmup_excluded=len([r for r in valid
                             if int(r['monotonic_ns']) < window['start_ns']]),
        after_window=len([r for r in valid
                          if int(r['monotonic_ns']) >= window['finish_ns']]),
        first_update=dict(maturity),
    )

    quality = None
    comparison = None
    if args.quality_dir:
        s2_rows = _quality_rows(args.quality_dir)
        if s2_rows:
            quality = quality_summary(s2_rows)
            if quality['rgb_progress_max'] > rgb_limit + 1e-9:
                raise SystemExit('rendered frame exceeds the RGB watermark')
            if args.q2_quality_dir and args.q2_ledger:
                q2_dir = Path(args.q2_quality_dir)
                q2_rows = _quality_rows(q2_dir)
                q2_ledger = _read_json(args.q2_ledger)
                q2_limit = q2_ledger['gate_scalar']['rgb_admitted_progress_max']
                comparison = compare_with_q2(s2_rows, rgb_limit,
                                             q2_rows, q2_limit)
                with open(Path(args.out).parent / 'quality_compare.csv', 'w',
                          newline='') as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(
                        comparison['pairs'][0]) if comparison['pairs'] else
                        ['image_md5'])
                    writer.writeheader()
                    writer.writerows(comparison['pairs'])

    quality_strata = None
    if args.review_evidence:
        qpath = Path(args.review_evidence) / 'recompute_quality.json'
        if qpath.is_file():
            q = _read_json(qpath)
            quality_strata = dict(
                source=str(qpath.resolve()),
                all_common=q.get('paired_all_common'),
                in_training_span=q.get(
                    'paired_common_in_photometric_training_span_le_28_607'),
                out_of_training_span=q.get('paired_common_beyond_28_607'),
                note='read-only Reviewer artifact; no new statistics platform')

    integrity = None
    ipath = attempt / 'ctl_s0/r4/integrity_service.json'
    if ipath.is_file():
        svc_integrity = _read_json(ipath)
        checks = svc_integrity.get('checks') or {}
        integrity = dict(
            source=str(ipath.resolve()),
            status=(svc_integrity.get('integrity') or {}).get('status'),
            errors=len((svc_integrity.get('integrity') or {}).get('errors') or []),
            unknown=len((svc_integrity.get('integrity') or {}).get('unknown') or []),
            transport_drop=checks.get('transport_drop'),
            train_timely=checks.get('train_timely'),
            realtime_pass=svc_integrity.get('realtime_pass'),
            note='original R4 gate values; observed fields, not an ATS root cause')

    cloud_admitted_source = dict(
        sqlite=str((attempt / 'ctl_s0/model/tmr_r3/inputs.sqlite3').resolve()),
        table='inputs',
        sql=("SELECT MAX(json_extract(payload,'$.progress')) FROM inputs "
             "WHERE topic='cloud' AND status='admitted'"),
        rows=marks['ledger_input_counts'].get('cloud:admitted'),
        max_progress=marks['stages']['cloud_ledger_admitted'],
        note=('direct R3 input-admission field; cloud dequeued carries no bag '
              'progress and is not used'))

    q2_reference = None
    if args.q2_ledger and Path(args.q2_ledger).is_file():
        old = _read_json(args.q2_ledger)
        q2_reference = dict(
            valid_iter_per_sec=old['service']['observed']['rate_per_sec'],
            w_valid=old['service']['observed']['numerator'],
            window_sec=old['service']['observed']['window_sec'],
            timely=old['service']['observed']['first_update']['timely'],
            mature=old['service']['observed']['first_update']['mature'],
            ratio=old['service']['observed']['first_update']['ratio'],
            accept_to_first_selected_p50_sec=(
                old['latency_decomposition']['accept_to_first_selected']
                or {}).get('median_sec'),
            rgb_admitted_progress_max=(
                old['gate_scalar']['rgb_admitted_progress_max']),
            rgb_trained_progress_max=(
                old['gate_scalar']['rgb_trained_progress_max']),
            rgb_received_progress_max=(
                old['gate_scalar']['rgb_last_received_progress_max']),
            run_end_present=old['window'].get('run_end_present'),
            note='Q2 historical values; its formal run_end was missing.')

    ledger = dict(
        schema='gs-s2-ledger-v1',
        attempt=str(attempt),
        window=window,
        watermarks=marks,
        rgb_admission_watermark_sec=rgb_limit,
        config=dict(
            seed=cfg.get('seed'), window_size=cfg.get('window_size'),
            opacity_reset_value=cfg.get('opacity_reset_value'),
            aux_depth_unknown_policy=cfg.get('aux_depth_unknown_policy'),
            provider_new_frame_priority_n=cfg.get(
                'provider_new_frame_priority_n'),
            publish_dynamic_voxels=cfg.get('publish_dynamic_voxels'),
            tmr_time_alignment_mode=cfg.get('tmr_time_alignment_mode'),
            tmr_terminal_eval_manifest=cfg.get('tmr_terminal_eval_manifest'),
            dynamic_voxel_publish_interval=cfg.get(
                'dynamic_voxel_publish_interval')),
        total=dict(valid_updates=len(total),
                   unique_tokens=len({r.get('step_token') for r in total}),
                   all_valid_completions=len(valid),
                   definition='optimizer_completed with cuda_event_synchronize '
                              '+ finite_loss + effective_gradient, unique '
                              'step_token, ready <= t <= common deadline'),
        service=dict(formal=formal, observed=observed),
        priority_selection=priority,
        latency_decomposition=latency,
        rgb_window_disposition=disposition,
        sync_observation_lost=dict(
            total=len(sync_lost), rgb_total=len(sync_rgb),
            rgb_by_reason=dict(Counter(str(r.get('reason')) for r in sync_rgb
                                       if r.get('reason'))),
            note='receive-tap cache eviction / object-ID reuse; not proof of a '
                 'real dropped frame or backlog'),
        checkpoint=checkpoint,
        terminal=dict(iteration=terminal.get('iteration'),
                      n_gaussians=terminal.get('n_gaussians'),
                      consumed_progress_max=terminal.get(
                          'consumed_progress_max'),
                      admitted_progress_max=terminal.get(
                          'admitted_progress_max'),
                      stop_gate_valid=terminal.get('stop_gate_valid'),
                      run_end_present=any(r.get('stage') == 'run_end'
                                          for r in rows)),
        quality=quality,
        quality_strata=quality_strata,
        quality_comparison_q2=comparison,
        integrity=integrity,
        cloud_admitted_source=cloud_admitted_source,
        q2_reference=q2_reference,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(ledger, indent=2, sort_keys=True, allow_nan=False)
                   + '\n')

    if args.table_out:
        with open(args.table_out, 'w', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(['metric', 's2', 'q2_reference', 'note'])
            writer.writerow(['valid_iter_per_sec', observed['rate_per_sec'],
                             (q2_reference or {}).get('valid_iter_per_sec'),
                             'W = [ready+5s, end)'])
            writer.writerow(['first_update_within_1s',
                             '%s/%s' % (maturity['timely'], maturity['mature']),
                             '%s/%s' % ((q2_reference or {}).get('timely'),
                                        (q2_reference or {}).get('mature')),
                             'conditioned on accepted mature train frames'])
            writer.writerow(['accept_to_first_selected_p50_sec',
                             (latency['accept_to_first_selected'] or {}).get(
                                 'median_sec'),
                             (q2_reference or {}).get(
                                 'accept_to_first_selected_p50_sec'),
                             'accepted train frames in W'])
            writer.writerow(['rgb_admitted_progress_sec', rgb_limit,
                             (q2_reference or {}).get(
                                 'rgb_admitted_progress_max'),
                             'independent RGB cutoff'])
            writer.writerow(['rgb_trained_progress_sec',
                             marks['stages']['rgb_optimizer_completed'],
                             (q2_reference or {}).get(
                                 'rgb_trained_progress_max'),
                             'accept_train / optimizer_completed'])
            writer.writerow(['rgb_received_progress_sec',
                             marks['stages']['rgb_received'],
                             (q2_reference or {}).get(
                                 'rgb_received_progress_max'),
                             'last receive, not consumption'])
            writer.writerow(['total_valid_updates', len(total),
                             (q2_reference or {}).get('w_valid'),
                             'ready..deadline (Q2 shows W numerator)'])
            writer.writerow(['n_gaussians', checkpoint.get('n_gaussians'),
                             None, 'CPU checkpoint load'])
            writer.writerow(['subset_psnr_n', (quality or {}).get('n'),
                             (comparison or {}).get('q2_n'),
                             'inside each RGB watermark'])
            writer.writerow(['subset_psnr_mean', (quality or {}).get('psnr_mean'),
                             None, 'diagnostic subset, not full 40'])
            writer.writerow(['common_n', (comparison or {}).get('common_n'),
                             (comparison or {}).get('common_n'),
                             'common identities in both RGB watermarks'])
            writer.writerow(['paired_delta_mean_db',
                             (comparison or {}).get('delta_mean_db'), None,
                             'S2 - Q2 on common identities'])
            if quality_strata:
                for label, key in (
                        ('common_all_delta_mean_db', 'all_common'),
                        ('common_in_span_delta_mean_db', 'in_training_span'),
                        ('common_out_span_delta_mean_db', 'out_of_training_span')):
                    block = quality_strata.get(key) or {}
                    writer.writerow([label, block.get('mean'), None,
                                     'n=%s; Reviewer recompute_quality.json'
                                     % block.get('n')])
            if integrity:
                writer.writerow(['integrity_status', integrity.get('status'),
                                 None, integrity.get('note')])
                writer.writerow(['transport_drop_fail',
                                 '%s/%s' % (
                                     (integrity.get('transport_drop') or {}).get('numerator'),
                                     (integrity.get('transport_drop') or {}).get('denominator')),
                                 None, (integrity.get('transport_drop') or {}).get('status')])
                writer.writerow(['train_timely_fail',
                                 '%s/%s' % (
                                     (integrity.get('train_timely') or {}).get('numerator'),
                                     (integrity.get('train_timely') or {}).get('denominator')),
                                 None, (integrity.get('train_timely') or {}).get('status')])
            writer.writerow(['cloud_admitted_source',
                             (cloud_admitted_source or {}).get('max_progress'),
                             None, (cloud_admitted_source or {}).get('sql')])
    print(json.dumps(dict(window=window, watermarks=marks,
                          observed=observed, priority=priority,
                          checkpoint=checkpoint, quality=quality,
                          comparison=(comparison or {}).get('common_n')),
                     indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
