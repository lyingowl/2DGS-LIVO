"""Write T3 registry + T4 split_geometry for W-C / W-D; fill s03 labels."""
import csv
import json
from pathlib import Path

import numpy as np
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from t4_split_geometry import audit

SCAN = json.loads(Path('output/S1_1_static_baseline/t3_user_static_scan.json').read_text())
T4S = json.loads(Path('output/S1_1_static_baseline/t4_user_range_scan.json').read_text())
REG = Path('output/S1_1_static_baseline/window_registry.json')
SPLIT = Path('output/S1_1_static_baseline/split_geometry.json')

WC_RANGE = '201-232'
WD_RANGE = '440-471'


def find(kf_range):
    return next(w for w in SCAN['windows'] if w['kf_range'] == kf_range)


def main():
    ranges = [(41, 74), (195, 233), (437, 529)]
    static = set()
    for a, b in ranges:
        static.update(range(a, b + 1))
    src = Path('output/S1_1_static_baseline/s03_visual_audit_template.csv')
    dst = Path('output/S1_1_static_baseline/s03_visual_audit_20260827.csv')
    with src.open(newline='', encoding='utf-8') as f:
        r = csv.DictReader(f)
        fields = r.fieldnames
        rows = []
        for row in r:
            i = int(row['kf_idx'])
            if i in static:
                row['label'] = 'static'
                row['reason'] = '用户2026-08-27口头确认全静止段'
            rows.append(row)
    with dst.open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f'labeled {sum(1 for r in rows if r["label"]=="static")}/{len(rows)} -> {dst}', flush=True)

    wc, wd = find(WC_RANGE), find(WD_RANGE)
    reg = json.loads(REG.read_text())
    wa_gates = reg['W_A_recheck']['gates']
    wa_t4 = audit('W-A', 'output/record_run_v2/recordings/run_002/keyframes', 374)
    wc_t4 = audit('W-C', 'output/record_run_v3/recordings/run_003/keyframes', 201)
    wd_t4 = audit('W-D', 'output/record_run_v3/recordings/run_003/keyframes', 440)

    reg.update({
        'date': '2026-08-27',
        'step': 'S1.1-R2/T3+T4',
        'user_run003_static_ranges': [
            {'start': 41, 'end': 74, 'n': 34, 'source': 'user oral 2026-08-27', 't4_pass_windows': 0},
            {'start': 195, 'end': 233, 'n': 39, 'source': 'user oral 2026-08-27', 't4_pass_windows': ['201-232', '202-233']},
            {'start': 437, 'end': 529, 'n': 93, 'source': 'user oral 2026-08-27', 't4_note': '13 T4-pass sliding windows; see t4_user_range_scan.json'},
        ],
        'run_003_user_range_scan': {
            'n_four_gate_pass': SCAN['n_pass'],
            'n_t4_pass': T4S['n_t4_pass'],
            'best_t4_pair': T4S['best_pair'],
        },
        'W_A_T4': {
            'pass': False,
            'blocker': 'kf389 nearest train kf387 dist=0.0448m < 0.05m; rot=6.90deg OK',
            'cannot_slide': 'user-static+LiDAR-qualified run_002 segment is exactly kf374-405',
            'status': 'prior-registered but T4-ineligible; excluded from T5',
        },
        'registered_windows': [
            {
                'id': 'W-C',
                'kf_range': WC_RANGE,
                'replay_dir': 'output/record_run_v3/recordings/run_003',
                'held_out_kf': wc['held_out_kf'],
                'train_kf': wc['train_kf'],
                'status': 'registered',
                'selection': 'user-static 195-233; T4 pass; member of max-separation T4 pair (3.87m vs W-D)',
                'gates': wc['gates'],
                'min_center_dist_to_WA_m': wc['min_center_dist_to_WA_m'],
                't4_pass': True,
            },
            {
                'id': 'W-D',
                'kf_range': WD_RANGE,
                'replay_dir': 'output/record_run_v3/recordings/run_003',
                'held_out_kf': wd['held_out_kf'],
                'train_kf': wd['train_kf'],
                'status': 'registered',
                'selection': 'user-static 437-529; T4 pass; farthest from W-C among T4-passers (3.87m). Overlaps W-A spatially (0.01m) but W-A is T4-ineligible.',
                'gates': wd['gates'],
                'min_center_dist_to_WA_m': wd['min_center_dist_to_WA_m'],
                't4_pass': True,
            },
        ],
        'not_registered': {
            'W-A': 'T4 fail, cannot resplit under frozen test_every=8',
            '41-74': 'four-gate pass but 0/3 sliding windows pass T4',
            '202-233': 'T4 pass, overlapping alternate of W-C, unused',
        },
        'verdict': 'second_and_third_window_registered_from_run_003',
        'no_conclusion_exit': False,
        'next': 'T5: W-C and W-D x seed {0,1,2}; do not train W-A',
    })
    REG.write_text(json.dumps(reg, indent=2, ensure_ascii=False))
    print('wrote', REG, flush=True)

    split = {
        'thresholds': {
            'translation_m': 0.05,
            'rotation_deg': 1.0,
            'rule': 'non-near-duplicate iff dist>=0.05m AND rot>=1.0deg (camera center)',
            'basis': 'plan.md §7.11.6 T4; W-A adjacent median 0.162m / 3.46deg, ~1/3 as lower bound',
            'metric': 'camera_center from w2c pose; rotation from relative R_w2c',
        },
        'W-A': {**wa_t4, 'status': 'T4_FAIL_excluded_from_T5'},
        'W-C': {**wc_t4, 'status': 'T4_PASS'},
        'W-D': {**wd_t4, 'status': 'T4_PASS'},
        'pair_min_center_dist_m': T4S['best_pair']['min_center_dist_m'],
        'overall_pass': bool(wc_t4['pass'] and wd_t4['pass']),
    }
    if SPLIT.exists():
        old = json.loads(SPLIT.read_text())
        if 'W2' in old or 'legacy_W2_W3_audit_only' in old:
            split['legacy_W2_W3_audit_only'] = old.get('legacy_W2_W3_audit_only') or {k: old[k] for k in ('W2', 'W3') if k in old}
    SPLIT.write_text(json.dumps(split, indent=2))
    print(f'T4 W-A={wa_t4["pass"]} W-C={wc_t4["pass"]} W-D={wd_t4["pass"]} overall={split["overall_pass"]}', flush=True)
    print('wrote', SPLIT, flush=True)


if __name__ == '__main__':
    main()
