"""Evaluate user-declared run_003 static ranges against §7.11.3 four gates."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from t3_window_registry import (
    load_kfs, load_cloud_index, eval_window, cam_center_w2c, WINDOW,
)

RANGES = [(41, 74), (195, 233), (437, 529)]
RUN = Path('output/record_run_v3/recordings/run_003')
WA_DIR = Path('output/record_run_v2/recordings/run_002/keyframes')


def main():
    print('loading run_003...', flush=True)
    kfs = load_kfs(RUN)
    pc_ts, pc_cnt, pc_paths = load_cloud_index(RUN)
    print(f'kfs={len(kfs)} clouds={len(pc_ts)}', flush=True)

    wa = []
    for i in range(374, 406):
        z = np.load(str(WA_DIR / f'{i:06d}.npz'), allow_pickle=True)
        wa.append(cam_center_w2c(z['pose']))
    wa = np.stack(wa)

    results = []
    for lo, hi in RANGES:
        n = hi - lo + 1
        print(f'\n=== user-static {lo}-{hi} ({n} frames) ===', flush=True)
        labels = {i: 'static' for i in range(lo, hi + 1)}
        for start in range(lo, hi - WINDOW + 2):
            rec = eval_window(start, kfs, pc_ts, pc_cnt, pc_paths, labels, compute_near8=True)
            if rec is None:
                print(f'  {start}-{start + 31} MISSING kfs', flush=True)
                continue
            c = np.stack([cam_center_w2c(kfs[i]['pose']) for i in range(start, start + WINDOW)])
            dmin = float(np.min(np.linalg.norm(c[:, None, :] - wa[None, :, :], axis=2)))
            rec['min_center_dist_to_WA_m'] = dmin
            rec['user_range'] = f'{lo}-{hi}'
            results.append(rec)
            g = rec['gates']
            print(
                f'  {rec["kf_range"]} pass={rec["pass"]} fail={rec["fail_reasons"]} '
                f'dt={g["lidar_time"]["n_dt_le_0.3s"]}/32 maxdt={g["lidar_time"]["max_dt_s"]:.4f} '
                f'union={g["lidar_density"]["union_points"]} min8={g["lidar_density"]["min_near8m"]} '
                f'depth={g["depth"]["n_with_lidar_depth"]}/32 distWA={dmin:.2f}m',
                flush=True,
            )

    passed = [r for r in results if r['pass']]
    print(f'\nPASS {len(passed)}/{len(results)}', flush=True)
    if passed:
        passed_sorted = sorted(passed, key=lambda r: -r['min_center_dist_to_WA_m'])
        print('pass sorted by dist to W-A:', flush=True)
        for r in passed_sorted:
            print(
                f'  {r["kf_range"]} distWA={r["min_center_dist_to_WA_m"]:.2f} '
                f'union={r["gates"]["lidar_density"]["union_points"]} '
                f'min8={r["gates"]["lidar_density"]["min_near8m"]}',
                flush=True,
            )
    out = Path('output/S1_1_static_baseline/t3_user_static_scan.json')
    slim = []
    for r in results:
        slim.append({
            'kf_range': r['kf_range'],
            'user_range': r['user_range'],
            'pass': r['pass'],
            'fail_reasons': r['fail_reasons'],
            'held_out_kf': r['held_out_kf'],
            'train_kf': r['train_kf'],
            'gates': r['gates'],
            'min_center_dist_to_WA_m': r.get('min_center_dist_to_WA_m'),
        })
    out.write_text(json.dumps({'n': len(slim), 'n_pass': len(passed), 'windows': slim}, indent=2))
    print(f'wrote {out}', flush=True)


if __name__ == '__main__':
    main()
