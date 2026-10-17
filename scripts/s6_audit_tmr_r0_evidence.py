#!/usr/bin/env python3
"""Read-only inventory of current T-M evidence; never reconstruct missing scores."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.s6_verify_tm1_acceptance import check_a3


def inventory(path):
    path = ROOT / path
    if not path.is_file():
        return {'path': str(path.relative_to(ROOT)), 'exists': False}
    data = path.read_bytes()
    return {'path': str(path.relative_to(ROOT)), 'exists': True,
            'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


def csv_inventory(path):
    info = inventory(path)
    if info['exists']:
        with (ROOT / path).open(newline='') as stream:
            reader = csv.DictReader(stream)
            rows = list(reader)
            info.update(columns=reader.fieldnames, rows=len(rows),
                        versioned_rows=sum(bool(r.get('metric_version')) for r in rows),
                        rows_with_sufficient_statistics=sum(all(r.get(k) not in (None, '')
                                                               for k in ('sse_rgb', 'n_elements', 'mse_rgb')) for r in rows))
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', default='docs/stage6/s6_tmr_r0_evidence_status.json')
    args = parser.parse_args()
    review_files = ['review.md', 'docs/stage6/e_s6_tm1_tm4_review_20261017.md',
                    'docs/stage6/tm_review_20261017/metric_counterexample.json',
                    'docs/stage6/tm_review_20261017/a3_counterexample.json',
                    'docs/stage6/tm_review_20261017/adoption_counterexample.json']
    report = {'schema': 'tmr_r0_evidence_status_v1', 'metric_version': 'rgb_sse_v1',
              'date': '2026-10-18', 'source_review': [inventory(p) for p in review_files],
              'scope': 'R0 only; no training, no retrospective promotion, no change to H6/Q1/stage status',
              'classification_policy': {
                  'retained_legacy': 'existing same-entry legacy result within reviewer accepted scope; never relabelled rgb_sse_v1',
                  'rerenderable_not_rerendered': 'model artifact exists but versioned scores require explicit later rendering',
                  'unrecoverable': 'available scalar-only records cannot recover missing event/model/statistics; no algebraic conversion',
                  'unverified': 'missing measurement or engineering prerequisite, no pass inferred'},
              'tm1': {}, 'tm2_tm3': {}, 'tm4_runs': {}}
    tm1_path = ROOT / 'output/s6/tmr_r0_delivery/tm1_reanalysis.json'
    tm1 = json.loads(tm1_path.read_text()) if tm1_path.exists() else {}
    report['tm1']['A1'] = {
        'status': 'failed_original_criterion', 'fallback': 'descriptive_only',
        'evidence': inventory('output/s6/tmr_r0_delivery/tm1_reanalysis.json'),
        'reason': 'original point trajectories differ; fallback does not establish default-OFF resource equivalence'}
    report['tm1']['A2'] = {
        'status': 'retained_legacy_checkpoint_roundtrip',
        'frames_compared': tm1.get('A2_reload_roundtrip', {}).get('frames_compared'),
        'max_abs_psnr_error': tm1.get('A2_reload_roundtrip', {}).get('max_abs_psnr_error'),
        'metric': 'legacy mean-channel-dB on CHW; not rgb_sse_v1',
        'new_metric_recovery': 'rerenderable_not_rerendered',
        'checkpoint_exists': (ROOT / 'output/s6/tm1_meas_s0/chkpnt5000.pth').is_file(),
        'PLY_roundtrip': 'unverified_R4'}
    report['tm1']['A3'] = check_a3(str(ROOT / 'output/s6/tm1_meas_s0'),
                                   str(ROOT / 'output/s6/tm1_reload_s0'),
                                   str(ROOT / 'docs/stage6/s6_r3q1_replay_raw_results/human_s0/prequential_uid_map.csv'))
    report['tm1']['A3']['retained_observation'] = '427 train / 61 test; raw split sets disjoint and lifecycle test updates zero; exact optimizer-event reconciliation missing'
    report['tm1']['A3']['archive_split_policy'] = 'archived prequential UID map supplies identities from another run, not the current split assignment'
    report['tm2_tm3'] = {
        'tm2': {'status': 'retained_legacy_same_entry_comparisons',
                'source': inventory('docs/stage6/s6_tm2_ablation.json'),
                'candidate_state': 'OFF / not adopted',
                'limits': ['mixed-unobserved group, cycle/reset/resume require R2',
                           'radiigate true exit regression remains unverified',
                           'absolute scores are legacy, no cross-version pooling']},
        'tm3': {'status': 'retained_legacy_same_entry_comparisons',
                'source': inventory('docs/stage6/s6_tm3_reset_check.json'),
                'default_opacity_reset_value': 0.1,
                'limits': ['Dynamic01 replay and first reset neighborhood only',
                           'no long-term/cross-scene/Q1 claim', 'absolute scores remain legacy']}}
    for arm in ('ctl', 'prio5', 'hr10', 'wrefresh'):
        for seed in (0, 1):
            name = f'tm4_{arm}_s{seed}'
            base = Path('output/s6') / name
            first = csv_inventory(base / 'prequential_eval.csv')
            frames = csv_inventory(base / 'eval_frames.csv')
            lifecycle = csv_inventory(base / 'frame_lifecycle.csv')
            with (ROOT / base / 'eval_frames.csv').open(newline='') as stream:
                rows = list(csv.DictReader(stream))
            checkpoints = [str(p.relative_to(ROOT)) for pattern in ('chkpnt*.pth', 'point_cloud/*/point_cloud.ply')
                           for p in (ROOT / base).glob(pattern)]
            report['tm4_runs'][name] = {
                'first': first, 'evaluation': frames, 'lifecycle': lifecycle,
                'direct_exit_rows': sum(r.get('phase') == 'exit' for r in rows),
                'wall_rows': sum(r.get('phase', '').startswith('wall') for r in rows),
                'saved_model_artifacts': checkpoints,
                'first_psnr': {'status': 'unrecoverable_as_versioned_event',
                               'reason': 'scalar-only first-event records; no archived first prediction/model snapshot or RGB SSE provenance contract'},
                'revised_G_D': {'status': 'unrecoverable',
                                'reason': 'true exit absent; old final-first mixes formulas and wall is not exit'},
                'wall': {'status': 'retained_legacy_descriptive_online_observation',
                         'not_a_frozen_batch': True},
                'end_to_end_realtime': 'unverified_R3_R4',
                'candidate_decision': 'old review not-adopted/OFF preserved; new metrics not backfilled',
                'reanalysis': inventory('output/s6/tmr_r0_delivery/tm4_reanalysis.json')}
    report['required_followups'] = ['R1 resource lifecycle', 'R2 statistics contracts',
                                    'R3 direct exit, immutable snapshots, event ordering and information watermarks',
                                    'R4 service event accounting and PLY roundtrip']
    report['r0_validation'] = {
        'corrected_cpu_regression': inventory('output/s6/tmr_r0_delivery/test_results.json'),
        'earlier_gpu_numerical_probe': inventory('output/s6/tmr_r0_delivery/test_results_gpu.json'),
        'gpu_scope': 'RGB metric implementation unchanged by p10 correction; earlier nearest-rank test is superseded by corrected CPU linear test'}
    output = ROOT / args.out
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + '\n')
    print(output.relative_to(ROOT))
    return 0


if __name__ == '__main__':
    sys.exit(main())
