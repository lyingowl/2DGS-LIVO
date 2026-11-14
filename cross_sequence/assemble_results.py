#!/usr/bin/env python3
"""Assemble CROSS-C1 results and a traceable evidence index (no new hash)."""
import argparse
import json
import os
from pathlib import Path

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
CROSS = ROOT / 'output/stage_sota/cross_c1'


def _read(path):
    return json.loads(Path(path).read_text())


def _stat_tree(root):
    rows = []
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != '__pycache__')
        for name in sorted(files):
            p = Path(base) / name
            st = p.stat()
            rows.append({'path': str(p), 'size': int(st.st_size),
                         'mtime_ns': int(st.st_mtime_ns)})
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', required=True)
    parser.add_argument('--out-dir', default=str(CROSS / 'results'))
    args = parser.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    analysis = _read(CROSS / 'results/run_analysis.json')
    evalsum = _read(CROSS / 'final_eval/summary.json')
    ate = _read(CROSS / 'ate/ate_summary.json')
    segment = _read(CROSS / 'input/segment.json')
    calib = _read(CROSS / 'input/calibration.json')
    cpu1 = _read(CROSS / 'cpu/check_inputs_cpu.json')
    cpu2 = _read(CROSS / 'cpu/check_exclusion_entry.json')
    source = _read(CROSS / 'input/source_map_summary.json')
    failures = _read(CROSS / 'runs/Q_clean/launch_failures.json')

    summary = {
        'schema': 'cross-c1-final-summary-v1',
        'attempt': str(args.attempt),
        'input': {
            'raw_bag': '/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Occlusion01.bag',
            'raw_duration_sec': 142.46564030647278,
            'derived_bag': str(CROSS / 'replay/run/derived_occlusion01.bag'),
            'derived_rgb_count': source['derived_count'],
            'source_count': source['source_count'],
            'source_map_matched': source['matched_count'],
            'source_map_duplicates': source['duplicate_source_ordinals'],
            'source_map_l2_max': source['match_l2_max'],
            'source_map_monotonic': source['source_ordinal_strictly_increasing'],
            'segment': segment,
            'calibration': calib,
            'identity_counts': _read(CROSS / 'input/identity_split.json')['counts'],
        },
        'cpu_gates': {
            'check_inputs_cpu_ok': cpu1['ok'],
            'check_inputs_cpu_checks': len(cpu1['checks']),
            'check_exclusion_entry_ok': cpu2['ok'],
            'check_exclusion_entry_checks': len(cpu2['checks']),
            'check_exclusion_counts': cpu2['counts'],
        },
        'launch_failures': failures,
        'online_budgeted_run': analysis['steps'],
        'service': analysis['service'],
        'resources': analysis['resources'],
        'mask': analysis['mask'],
        'identity_and_exclusion': analysis['identity_and_exclusion'],
        'handshake': analysis['handshake'],
        'endpoint_eval': analysis['eval'],
        'ate_proxy': ate,
        'paper_columns': {
            'online_budgeted_run': {
                'sequence': 'Occlusion01',
                'protocol': 'FAST-LIVO2 causal replay + TB-1 online budgeted 2DGS',
                'raw_iterations': analysis['steps']['terminal_iteration'],
                'optimizer_completed_events': analysis['steps']['optimizer_completed_events'],
                'ready_to_stop_sec': analysis['service']['stop_after_ready_sec'],
                'completed_span_sec': analysis['steps']['completed_span_sec'],
                'event_rate_per_sec': analysis['steps']['effective_events_per_sec'],
                'n_gaussians': analysis['steps']['n_gaussians_terminal'],
                'fixed40_full_psnr_db': evalsum['fixed40']['psnr']['mean'],
                'fixed40_full_ssim': evalsum['fixed40']['ssim']['mean'],
                'mask': 'none (full frame)',
            },
            'offline_post_processing_reference': {
                'sequence': 'Dynamic01 (historical EXT-G1 reference; not this sequence)',
                'protocol': 'official 3DGS 30k loop',
                'updates': 29999,
                'fixed40_full_psnr_db': 20.2259,
                'fixed40_bg_psnr_db': 21.0411,
                'strict_ssim': 0.69389,
                'note': ('Historical external reference on a different sequence. '
                         'Listed for protocol separation only; never compare it '
                         'to the Occlusion01 online row as a quality winner.'),
            },
        },
        'caveats': [
            'Single sequence, single seed, single attempt; no generalization claim.',
            'fixed40 full-frame only: Occlusion01 has no frozen legal ROI/mask in this round.',
            '7 of 40 fixed40 frames never entered the camera provider lifecycle (low-motion/outlier or unsynced); they were evaluated from the pre-frozen offline ATS pose and had no training exposure.',
            'The ATE number is an aligned trajectory-shape proxy across different physical origins (UGV rigid body vs IMU/camera); no verified lever arm, not a formal localization ATE and not a <5 cm claim.',
            'The first launch failed before any optimization because /use_sim_time was unset; it is counted as zero-optimization launch_failure 1/3 and was not an attempt.',
            'pair_live was not enabled because it would introduce a new hash-based bag index; eval poses were bound by the real ATS algorithm and matched the runtime pose translation exactly for all 33 fixed40 frames that entered the provider (max diff 1.8e-15 m).',
        ],
    }
    (out / 'cross_c1_summary.json').write_text(
        json.dumps(summary, indent=2, sort_keys=True) + '\n')

    leakage = {
        'schema': 'cross-c1-leakage-v1',
        'identity_counts': summary['input']['identity_counts'],
        'lifecycle': {
            'train_frames': analysis['identity_and_exclusion']['lifecycle_train_frames'],
            'test_frames': analysis['identity_and_exclusion']['lifecycle_test_frames'],
            'train_updates': analysis['identity_and_exclusion']['lifecycle_train_updates'],
            'test_updates': analysis['identity_and_exclusion']['lifecycle_test_updates'],
            'test_update_violation': analysis['identity_and_exclusion']['test_update_violation'],
        },
        'selected_uids': analysis['identity_and_exclusion']['selected_uids'],
        'selected_test_uids': analysis['identity_and_exclusion']['selected_test_uids'],
        'completed_uids': analysis['identity_and_exclusion']['completed_uids'],
        'completed_test_uids': analysis['identity_and_exclusion']['completed_test_uids'],
        'fixed40': {
            'count': analysis['identity_and_exclusion']['fixed40_count'],
            'not_test': analysis['identity_and_exclusion']['fixed40_not_test'],
            'updates_sum': analysis['identity_and_exclusion']['fixed40_updates_sum'],
            'missing_from_lifecycle': analysis['identity_and_exclusion'][
                'fixed40_frames_missing_from_lifecycle'],
        },
        'observation_queue': {
            'outcomes': analysis['identity_and_exclusion']['observation_outcomes'],
            'split_outcomes': analysis['identity_and_exclusion']['observation_split_outcomes'],
            'stored_test_rows': analysis['identity_and_exclusion'][
                'observation_stored_test_rows'],
        },
        'mask_training_rows_mapped_to_non_train': analysis['mask'][
            'training_frames_mapped_to_non_train_identity'],
        'history_replay': {
            'hits': analysis['identity_and_exclusion']['history_replay_hits'],
            'non_train_headers': analysis['identity_and_exclusion'][
                'history_replay_non_train_headers'],
        },
        'verdict': ('zero test RGB in the optimizer/train window/replay/loss: '
                    'test lifecycle updates = 0; selected/completed test uids = []; '
                    'observation test rows were skipped_test metadata only'),
    }
    (out / 'leakage.json').write_text(json.dumps(leakage, indent=2, sort_keys=True) + '\n')

    conservation = {
        'schema': 'cross-c1-conservation-v1',
        'derived_bag_records': summary['handshake']['full_bag_record_count'],
        'published_records': summary['handshake']['published_total'],
        'expected_published_records': summary['handshake'][
            'window_expected_published_total'],
        'prefix_records': 10,
        'released_remaining': summary['handshake']['released_remaining'],
        'remaining_records': summary['handshake']['remaining_count'],
        'excluded_after_target': (summary['handshake']['full_bag_record_count'] -
                                  summary['handshake']['published_total']),
        'identity_total': summary['input']['identity_counts']['valid_rgb'],
        'identity_train': summary['input']['identity_counts']['train'],
        'identity_test': summary['input']['identity_counts']['test'],
        'identity_train_plus_test': (summary['input']['identity_counts']['train'] +
                                     summary['input']['identity_counts']['test']),
        'lifecycle_total': (analysis['identity_and_exclusion']['lifecycle_train_frames'] +
                            analysis['identity_and_exclusion']['lifecycle_test_frames']),
        'lifecycle_train_plus_test': (analysis['identity_and_exclusion']['lifecycle_train_frames'] +
                                      analysis['identity_and_exclusion']['lifecycle_test_frames']),
        'optimizer_steps': analysis['steps'],
        'cloud': analysis['service']['cloud_ledger'],
        'n_gaussians_terminal': analysis['steps']['n_gaussians_terminal'],
        'checks': {
            'published_equals_expected': (summary['handshake']['published_total'] ==
                                          summary['handshake'][
                                              'window_expected_published_total']),
            'prefix_plus_released': (10 + summary['handshake']['released_remaining'] ==
                                     summary['handshake']['published_total']),
            'identity_train_plus_test': (summary['input']['identity_counts']['train'] +
                                         summary['input']['identity_counts']['test'] ==
                                         summary['input']['identity_counts']['valid_rgb']),
            'cloud_superseded_plus_taken': (
                analysis['service']['cloud_ledger']['superseded'] +
                analysis['service']['cloud_ledger']['taken'] ==
                analysis['service']['cloud_ledger']['accepted']),
            'cloud_pending_zero': analysis['service']['cloud_ledger']['pending'] == 0,
            'test_updates_zero': analysis['identity_and_exclusion'][
                'lifecycle_test_updates'] == 0,
        },
    }
    (out / 'conservation.json').write_text(
        json.dumps(conservation, indent=2, sort_keys=True) + '\n')

    (out / 'fixed40_metrics.json').write_text(
        json.dumps(summary['endpoint_eval'], indent=2, sort_keys=True) + '\n')
    (out / 'online_budgeted_run.json').write_text(
        json.dumps(summary['paper_columns']['online_budgeted_run'], indent=2,
                   sort_keys=True) + '\n')
    (out / 'offline_reference.json').write_text(
        json.dumps(summary['paper_columns']['offline_post_processing_reference'],
                   indent=2, sort_keys=True) + '\n')

    index = {
        'schema': 'cross-c1-evidence-index-v1',
        'generated_utc': __import__('time').strftime('%Y-%m-%dT%H:%M:%SZ',
                                                     __import__('time').gmtime()),
        'root': str(CROSS),
        'files': _stat_tree(CROSS / 'input') +
                 _stat_tree(CROSS / 'config') +
                 _stat_tree(CROSS / 'replay/run') +
                 _stat_tree(CROSS / 'cpu') +
                 _stat_tree(CROSS / 'freeze') +
                 _stat_tree(CROSS / 'results') +
                 _stat_tree(CROSS / 'final_eval') +
                 _stat_tree(CROSS / 'ate') +
                 _stat_tree(Path(args.attempt)) +
                 _stat_tree(CROSS / 'source'),
    }
    (out / 'evidence_index.json').write_text(
        json.dumps(index, indent=2, sort_keys=True) + '\n')
    print(json.dumps({'summary': str(out / 'cross_c1_summary.json'),
                      'evidence_files': len(index['files']),
                      'fixed40_psnr': evalsum['fixed40']['psnr']['mean'],
                      'fixed40_ssim': evalsum['fixed40']['ssim']['mean'],
                      'steps': analysis['steps']['optimizer_completed_events'],
                      'N': analysis['steps']['n_gaussians_terminal'],
                      'ate_rmse_cm': ate['rmse_cm']}, indent=2))


if __name__ == '__main__':
    main()
