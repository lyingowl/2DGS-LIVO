"""Scan T4 on all four-gate-pass windows in user-static ranges; pick a spatially diverse pair."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from t3_window_registry import cam_center_w2c, WINDOW
from t4_split_geometry import audit

SCAN = Path('output/S1_1_static_baseline/t3_user_static_scan.json')
KF = Path('output/record_run_v3/recordings/run_003/keyframes')


def centers(start):
    cs = []
    for i in range(start, start + WINDOW):
        z = np.load(str(KF / f'{i:06d}.npz'), allow_pickle=True)
        cs.append(cam_center_w2c(z['pose']))
    return np.stack(cs)


def main():
    scan = json.loads(SCAN.read_text())
    t4_pass = []
    t4_fail = []
    for w in scan['windows']:
        start = int(w['kf_range'].split('-')[0])
        r = audit(w['kf_range'], str(KF), start)
        rec = {
            'kf_range': w['kf_range'],
            'user_range': w['user_range'],
            'min_center_dist_to_WA_m': w['min_center_dist_to_WA_m'],
            't4_pass': r['pass'],
            't4': r,
            'gates': w['gates'],
            'held_out_kf': w['held_out_kf'],
            'train_kf': w['train_kf'],
        }
        (t4_pass if r['pass'] else t4_fail).append(rec)
        print(f"T4 {w['kf_range']} pass={r['pass']} distWA={w['min_center_dist_to_WA_m']:.2f}", flush=True)

    print(f'\nT4 pass {len(t4_pass)}/{len(scan["windows"])}  fail={len(t4_fail)}', flush=True)
    # pairwise min camera-center distance among T4-passers
    cents = {r['kf_range']: centers(int(r['kf_range'].split('-')[0])) for r in t4_pass}
    best = None
    for i, a in enumerate(t4_pass):
        for b in t4_pass[i + 1:]:
            ca, cb = cents[a['kf_range']], cents[b['kf_range']]
            dmin = float(np.min(np.linalg.norm(ca[:, None, :] - cb[None, :, :], axis=2)))
            pair = (dmin, a, b)
            if best is None or dmin > best[0]:
                best = pair
    if best:
        dmin, a, b = best
        print(f'\nBEST PAIR dmin={dmin:.2f}m  {a["kf_range"]} ({a["user_range"]})  vs  {b["kf_range"]} ({b["user_range"]})', flush=True)
    out = {
        'n_t4_pass': len(t4_pass),
        'n_t4_fail': len(t4_fail),
        't4_pass_ranges': [r['kf_range'] for r in t4_pass],
        't4_fail_ranges': [r['kf_range'] for r in t4_fail],
        'best_pair': None if not best else {
            'min_center_dist_m': best[0],
            'A': best[1]['kf_range'],
            'B': best[2]['kf_range'],
        },
        'windows_t4_pass': [{k: r[k] for k in ('kf_range', 'user_range', 'min_center_dist_to_WA_m', 'held_out_kf', 'train_kf', 'gates')} | {'t4': {'pass': r['t4']['pass'], 'held_out_distances': r['t4']['held_out_distances']}} for r in t4_pass],
    }
    Path('output/S1_1_static_baseline/t4_user_range_scan.json').write_text(json.dumps(out, indent=2))
    print('wrote output/S1_1_static_baseline/t4_user_range_scan.json', flush=True)


if __name__ == '__main__':
    main()
