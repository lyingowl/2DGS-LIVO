#!/usr/bin/env python3
"""CROSS-C1 run ledger analysis: completeness, leakage, service, unmasked ratio."""
import argparse
import collections
import csv
import json
import math
import os
import statistics

import numpy as np


def _read_jsonl(path):
    rows = []
    for line in open(path):
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def _pct(values, p):
    values = sorted(values)
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    pos = p * (len(values) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(values) - 1)
    return values[lo] * (1 - (pos - lo)) + values[hi] * (pos - lo)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', required=True)
    parser.add_argument('--identity', required=True)
    parser.add_argument('--fixed40', required=True)
    parser.add_argument('--eval-summary', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)

    att = args.attempt
    identity = json.load(open(args.identity))
    fixed = json.load(open(args.fixed40))
    records = identity['records']
    by_header = {round(float(r['derived_header_sec']), 9): r for r in records}
    train_headers = {round(float(r['derived_header_sec']), 9) for r in records
                     if r['split'] == 'train'}
    test_headers = {round(float(r['derived_header_sec']), 9) for r in records
                    if r['split'] == 'test'}
    fixed_headers = {round(float(c['derived_header_sec']), 9): c for c in fixed['cameras']}

    lifecycle = list(csv.DictReader(open(os.path.join(att, 'model/frame_lifecycle.csv'))))
    uid_split = {int(r['frame_uid']): r['split'] for r in lifecycle}
    lifecycle_by_header = {}
    for r in lifecycle:
        lifecycle_by_header.setdefault(round(float(r['header_ts']), 9), []).append(r)

    events = _read_jsonl(os.path.join(att, 'r4/events.jsonl'))
    stage = collections.Counter(e.get('stage') for e in events)
    occ_uid = {}
    for e in events:
        if e.get('stage') in ('accept_train', 'accept_test') and e.get('occurrence_id'):
            occ_uid[e['occurrence_id']] = int(e['frame_uid'])
    selected = [e for e in events if e.get('stage') == 'selected']
    completed = [e for e in events if e.get('stage') == 'optimizer_completed']
    completed_times = sorted(int(e['monotonic_ns']) for e in completed)
    span_sec = ((completed_times[-1] - completed_times[0]) / 1e9
                if len(completed_times) > 1 else None)
    selected_uids = {occ_uid.get(e.get('occurrence_id')) for e in selected}
    completed_uids = {occ_uid.get(e.get('occurrence_id')) for e in completed}
    selected_uids.discard(None)
    completed_uids.discard(None)

    # cloud lag / arrival->outcome
    recv = {e['occurrence_id']: e for e in events if e.get('stage') == 'cloud_received'}
    outc = {e['occurrence_id']: e for e in events if e.get('stage') == 'cloud_outcome'}
    lat = []
    committed_src = []
    for oid, e in outc.items():
        if oid in recv:
            lat.append((int(e['monotonic_ns']) - int(recv[oid]['monotonic_ns'])) / 1e6)
        if recv.get(oid, {}).get('source_time') is not None:
            committed_src.append(float(recv[oid]['source_time']))
    arrived_src = [float(e['source_time']) for e in recv.values()
                   if e.get('source_time') is not None]
    final_source_lag = (max(arrived_src) - max(committed_src)
                        if arrived_src and committed_src else None)

    # unmasked ROI ledger
    mask_all_rows = list(csv.DictReader(open(os.path.join(att, 'model/gs_a3_mask_frames.csv'))))
    mask_rows = [r for r in mask_all_rows if r.get('mode') not in ('summary', '')]
    mask_modes = collections.Counter(r['mode'] for r in mask_rows)
    mask_status = collections.Counter(r['cache_status'] for r in mask_rows)
    mask_pixels = sum(int(float(r['pixels'])) for r in mask_rows if r.get('pixels'))
    mask_total = sum(int(float(r['total'])) for r in mask_rows if r.get('total'))
    mask_roi = sum(int(float(r['roi_pixels'])) for r in mask_rows if r.get('roi_pixels'))
    mask_box = sum(int(float(r['box_pixels'])) for r in mask_rows if r.get('box_pixels'))
    mask_headers = {round(float(r['source_ts']), 9) for r in mask_rows if r.get('source_ts')}
    mask_non_train_headers = mask_headers - train_headers

    # observation metadata ledger
    obs = list(csv.DictReader(open(os.path.join(att, 'model/gs_a6_observations.csv'))))
    obs_outcome = collections.Counter(r['outcome'] for r in obs)
    obs_split_outcome = collections.Counter((r['split'], r['outcome']) for r in obs)

    # history replay
    hist = list(csv.DictReader(open(os.path.join(att, 'history_replay_log.csv'))))
    hist_hits = [r for r in hist if r.get('hit') == 'True' and r.get('replay') == 'True']
    hist_headers = {round(float(r['source_ts']), 9) for r in hist_hits}
    hist_non_train = hist_headers - train_headers

    # fixed40 exclusion
    fixed_missing = []
    fixed_not_test = []
    fixed_updates = []
    for hdr, cam in fixed_headers.items():
        rows = lifecycle_by_header.get(hdr, [])
        if not rows:
            fixed_missing.append(cam['fixed_ordinal'])
            continue
        for r in rows:
            if r['split'] != 'test':
                fixed_not_test.append(cam['fixed_ordinal'])
            fixed_updates.append(int(r['n_updates']))
    test_rows = [r for r in lifecycle if r['split'] == 'test']
    test_updates = sum(int(r['n_updates']) for r in test_rows)
    train_rows = [r for r in lifecycle if r['split'] == 'train']
    train_updates = sum(int(r['n_updates']) for r in train_rows)

    # resources
    res = list(csv.DictReader(open(os.path.join(att, 'resources.csv'))))
    gpu = [float(r['gpu_mem_mb']) for r in res if r.get('gpu_mem_mb') not in (None, '')]
    rss = [float(r['train_rss_mb']) for r in res if r.get('train_rss_mb') not in (None, '')]

    evalsum = json.load(open(args.eval_summary))
    handshake = json.load(open(os.path.join(att, 'handshake_report.json')))
    run_result = json.load(open(os.path.join(att, 'run_result.json')))
    stop = next((e for e in events if e.get('stage') == 'measurement_stop'), None)
    ready = next((e for e in events if e.get('stage') == 'ready'), None)
    deadline = next((e for e in events if e.get('stage') == 'deadline_bound'), None)
    a5 = json.load(open(os.path.join(att, 'model/gs_a5_runtime_summary.json')))

    payload = {
        'schema': 'cross-c1-analysis-v1',
        'attempt': att,
        'run_status': run_result.get('status'),
        'train_rc': run_result.get('train_rc'),
        'publisher_rc': run_result.get('publisher_rc'),
        'steps': {
            'terminal_iteration': int(evalsum['iteration']),
            'optimizer_completed_events': len(completed),
            'optimizer_step_verified': stage.get('optimizer_step_verified'),
            'optimizer_step_submitted': stage.get('optimizer_step_submitted'),
            'loss_log_rows': max(0, sum(1 for _ in open(os.path.join(att, 'model/loss_log.csv'))) - 1),
            'first_completed_monotonic_ns': completed_times[0] if completed_times else None,
            'last_completed_monotonic_ns': completed_times[-1] if completed_times else None,
            'completed_span_sec': span_sec,
            'effective_events_per_sec': (len(completed) / span_sec) if span_sec else None,
            'n_gaussians_terminal': int(evalsum['n_gaussians']),
        },
        'service': {
            'ready_startup_sec': ready.get('startup_elapsed_sec') if ready else None,
            'deadline_bound': deadline,
            'measurement_stop_monotonic_ns': stop.get('monotonic_ns') if stop else None,
            'stop_after_ready_sec': ((int(stop['monotonic_ns']) - int(ready['monotonic_ns'])) / 1e9
                                     if stop and ready else None),
            'accept_train': stage.get('accept_train'),
            'accept_test': stage.get('accept_test'),
            'policy_reject': stage.get('policy_reject'),
            'selected': stage.get('selected'),
            'cloud_received': stage.get('cloud_received'),
            'cloud_outcome': stage.get('cloud_outcome'),
            'cloud_arrival_to_outcome_ms': {
                'n': len(lat), 'median': _pct(lat, .5), 'p90': _pct(lat, .9),
                'max': max(lat) if lat else None},
            'final_cloud_source_lag_sec': final_source_lag,
            'lost_rgb_received_minus_synced': (stage.get('rgb_received', 0) -
                                              (stage.get('accept_train', 0) +
                                               stage.get('accept_test', 0) +
                                               stage.get('policy_reject', 0))),
            'source_to_publish_latency_sec': {
                'n': sum(1 for r in csv.DictReader(open(os.path.join(att, 'model/loss_log.csv')))
                         if r.get('source_to_publish_latency_sec') not in (None, '', 'nan')),
            },
            'cloud_ledger': a5.get('conservation') if isinstance(a5, dict) else None,
        },
        'resources': {
            'gpu_mem_mb_max': max(gpu) if gpu else None,
            'train_rss_mb_max': max(rss) if rss else None,
            'samples': len(res),
            'cuda_peak_allocated_mb_eval': evalsum.get('cuda_max_memory_allocated_mb'),
        },
        'mask': {
            'rows': len(mask_rows),
            'modes': dict(mask_modes),
            'cache_status': dict(mask_status),
            'mask_pixels_total': mask_pixels,
            'all_pixels_total': mask_total,
            'roi_pixels_total': mask_roi,
            'box_pixels_total': mask_box,
            'unmasked_ratio': (1.0 - mask_pixels / mask_total) if mask_total else None,
            'data_difference': ('Occlusion01 has no frozen ROI detector cache: '
                                '0 boxes, 0 ROI pixels, 0 excluded pixels; every '
                                'training frame uses the native full-frame branch.'),
            'training_frames_mapped_to_non_train_identity': len(mask_non_train_headers),
        },
        'identity_and_exclusion': {
            'identity_valid': identity['counts']['valid_rgb'],
            'identity_train': identity['counts']['train'],
            'identity_test': identity['counts']['test'],
            'lifecycle_train_frames': len(train_rows),
            'lifecycle_test_frames': len(test_rows),
            'lifecycle_train_updates': train_updates,
            'lifecycle_test_updates': test_updates,
            'test_update_violation': test_updates != 0,
            'selected_uids': len(selected_uids),
            'selected_test_uids': sorted(u for u in selected_uids
                                        if uid_split.get(u) == 'test'),
            'completed_uids': len(completed_uids),
            'completed_test_uids': sorted(u for u in completed_uids
                                         if uid_split.get(u) == 'test'),
            'history_replay_hits': len(hist_hits),
            'history_replay_non_train_headers': len(hist_non_train),
            'fixed40_frames_missing_from_lifecycle': fixed_missing,
            'fixed40_not_test': sorted(set(fixed_not_test)),
            'fixed40_updates_sum': sum(fixed_updates),
            'fixed40_count': len(fixed['cameras']),
            'observation_outcomes': dict(obs_outcome),
            'observation_split_outcomes': {'%s|%s' % k: v
                                           for k, v in obs_split_outcome.items()},
            'observation_stored_test_rows': obs_split_outcome.get(('test', 'stored'), 0),
        },
        'handshake': {
            'phase': handshake.get('phase'),
            'released_remaining': handshake.get('released_remaining'),
            'remaining_count': handshake.get('remaining_count'),
            'published_total': handshake.get('published_total'),
            'window_expected_published_total': handshake.get('window_expected_published_total'),
            'full_bag_record_count': handshake.get('full_bag_record_count'),
            'short_window': handshake.get('short_window'),
        },
        'eval': {
            'fixed40': evalsum['fixed40'],
            'checkpoint': evalsum['checkpoint'],
            'background': evalsum.get('background'),
            'elapsed_sec': evalsum.get('elapsed_sec'),
        },
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, 'w') as stream:
        json.dump(payload, stream, indent=2, sort_keys=True)
        stream.write('\n')
    print(json.dumps({'ok': payload['run_status'] == 'ok' and not payload[
        'identity_and_exclusion']['test_update_violation'], 'summary': {
            'steps': payload['steps']['optimizer_completed_events'],
            'span_sec': payload['steps']['completed_span_sec'],
            'rate': payload['steps']['effective_events_per_sec'],
            'N': payload['steps']['n_gaussians_terminal'],
            'fixed40_psnr': payload['eval']['fixed40']['psnr']['mean'],
            'fixed40_ssim': payload['eval']['fixed40']['ssim']['mean'],
            'test_updates': payload['identity_and_exclusion']['lifecycle_test_updates'],
            'selected_test_uids': payload['identity_and_exclusion']['selected_test_uids'],
            'completed_test_uids': payload['identity_and_exclusion']['completed_test_uids'],
        }}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
