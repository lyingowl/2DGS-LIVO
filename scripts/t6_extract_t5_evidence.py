"""T6 helper: extract held-out degradation evidence from existing T5 artefacts.

No training. Writes output/S1_1_static_baseline/t6_existing_evidence.json
"""
import csv
import json
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / 'output/S1_1_static_baseline'
WINS = {
    'W-C': {'start': 201, 'seeds': (0, 1, 2)},
    'W-D': {'start': 440, 'seeds': (0, 1, 2)},
}


def eval_curve(path):
    test, train = {}, {}
    if not path.exists():
        return test, train
    with open(path, newline='') as f:
        for r in csv.DictReader(f):
            if r.get('partition') != 'all':
                continue
            it = int(r['iteration'])
            rec = {'l1': float(r['l1']), 'psnr': float(r['psnr']),
                   'n_cameras': int(r['n_cameras'])}
            if r['split'] == 'test':
                test[it] = rec
            elif r['split'] == 'train':
                train[it] = rec
    return test, train


def points_curve(path):
    pts = {}
    if not path.exists():
        return pts
    with open(path, newline='') as f:
        for r in csv.DictReader(f):
            it = int(r['iteration'])
            try:
                pts[it] = int(float(r.get('points') or 0))
            except ValueError:
                continue
    return pts


def per_cam(model, iteration):
    p = model / f'eval_ssim_lpips_iter{iteration}.json'
    if not p.exists():
        return None
    d = json.loads(p.read_text())
    return {
        'test': d.get('test'),
        'train_mean': {
            'psnr_mean': (d.get('train') or {}).get('psnr_mean'),
            'ssim_mean': (d.get('train') or {}).get('ssim_mean'),
            'lpips_mean': (d.get('train') or {}).get('lpips_mean'),
            'n': (d.get('train') or {}).get('n'),
        },
    }


def main():
    runs = {}
    for win, spec in WINS.items():
        for seed in spec['seeds']:
            model = OUT / f'{win}_seed{seed}'
            test, train = eval_curve(model / 'eval_log.csv')
            pts = points_curve(model / 'loss_log.csv')
            key_iters = [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]
            drop_500_600_test = None
            drop_500_600_train = None
            if 500 in test and 600 in test:
                drop_500_600_test = test[600]['psnr'] - test[500]['psnr']
            if 500 in train and 600 in train:
                drop_500_600_train = train[600]['psnr'] - train[500]['psnr']
            pts_500 = pts.get(500)
            pts_600 = pts.get(600)
            pts_1000 = pts.get(1000)
            cam500 = per_cam(model, 500)
            cam1000 = per_cam(model, 1000)
            per_frame_delta = []
            if cam500 and cam1000 and cam500.get('test') and cam1000.get('test'):
                a = {c['name']: c for c in cam500['test'].get('per_cam', [])}
                b = {c['name']: c for c in cam1000['test'].get('per_cam', [])}
                for name in a:
                    if name in b:
                        per_frame_delta.append({
                            'name': name,
                            'psnr_500': a[name]['psnr'],
                            'psnr_1000': b[name]['psnr'],
                            'd_psnr': b[name]['psnr'] - a[name]['psnr'],
                            'ssim_500': a[name]['ssim'],
                            'ssim_1000': b[name]['ssim'],
                            'd_ssim': b[name]['ssim'] - a[name]['ssim'],
                            'lpips_500': a[name]['lpips'],
                            'lpips_1000': b[name]['lpips'],
                            'd_lpips': b[name]['lpips'] - a[name]['lpips'],
                        })
            runs[f'{win}_seed{seed}'] = {
                'window': win,
                'seed': seed,
                'heldout_psnr': {str(i): test[i]['psnr'] for i in key_iters if i in test},
                'train_psnr': {str(i): train[i]['psnr'] for i in key_iters if i in train},
                'points': {str(i): pts.get(i) for i in key_iters},
                'd_heldout_500_600': drop_500_600_test,
                'd_train_500_600': drop_500_600_train,
                'd_heldout_500_1000': (test[1000]['psnr'] - test[500]['psnr']) if 500 in test and 1000 in test else None,
                'points_500_600_1000': [pts_500, pts_600, pts_1000],
                'delta_points_500_1000': (None if pts_500 is None or pts_1000 is None else pts_1000 - pts_500),
                'per_frame_test_500_vs_1000': per_frame_delta,
                'train_vs_test_gap_500': (train[500]['psnr'] - test[500]['psnr']) if 500 in train and 500 in test else None,
                'train_vs_test_gap_1000': (train[1000]['psnr'] - test[1000]['psnr']) if 1000 in train and 1000 in test else None,
            }
    schedule = {
        'iterations': 1000,
        'densify_from_iter': 500,
        'densify_until_iter': 15000,
        'densification_interval': 100,
        'first_densify_iter': 600,
        'opacity_reset_interval': 3000,
        'opacity_reset_fires': False,
        'lambda_normal_from_iter': 7000,
        'lambda_normal_active': False,
        'lambda_dist_from_iter': 3000,
        'lambda_dist_active': False,
        'position_lr_max_steps': 30000,
        'position_lr_progress_at_1000': 1000 / 30000,
        'sh_up_interval': 1000,
        'sh_degree_at_iter_999': 0,
        'sh_degree_at_iter_1000_start': 1,
        'cameras_extent_logged': 1.0,
        'cameras_extent_floor': 1.0,
        'note': (
            '32-frame local extent is clamped by max(mean_radius, 1.0) in '
            'replay_bridge._estimate_cameras_extent; densify/prune thresholds '
            'therefore use percent_dense*1.0=0.01 and 0.1*extent=0.1.'
        ),
    }
    out = {
        'step': 'S1.1-R2/T6-extract',
        'source': 'T5 artefacts under output/S1_1_static_baseline/{W-C,W-D}_seed{0,1,2}',
        'schedule': schedule,
        'runs': runs,
    }
    dest = OUT / 't6_existing_evidence.json'
    dest.write_text(json.dumps(out, indent=2))
    print('wrote', dest)
    for k, r in runs.items():
        print(f"{k}: d500-600 held={r['d_heldout_500_600']:+.3f} train={r['d_train_500_600']:+.3f} "
              f"dpts={r['delta_points_500_1000']} gap1000={r['train_vs_test_gap_1000']:.3f}")


if __name__ == '__main__':
    main()
