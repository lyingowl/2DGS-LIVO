"""T6 densify control (plan.md §7.11.6 T6 hyp.1).

Independent diagnostic: same frozen T5 CLI except densify_until_iter=500
so no densify_and_prune cycle fires (first cycle is iter 600).
Does NOT replace T5 baseline numbers.

Runs W-C seed0 and W-D seed0 into
output/S1_1_static_baseline/T6_densify500_{W-C,W-D}_seed0/
"""
import json
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from t5_run_baseline import (  # noqa: E402
    CALIB,
    OUT,
    REPLAY,
    TEST_ITERS,
    git_state,
    gpu_name,
    parse_eval_log,
    parse_loss_log,
    run_eval,
    sample_vram,
)

JOBS = [
    {'win': 'W-C', 'start': 201, 'seed': 0},
    {'win': 'W-D', 'start': 440, 'seed': 0},
]


def run_job(job):
    win, start, seed = job['win'], job['start'], job['seed']
    model = OUT / f'T6_densify500_{win}_seed{seed}'
    model.mkdir(parents=True, exist_ok=True)
    log_path = model / 'train.log'
    cmd = [
        'conda', 'run', '--no-capture-output', '-n', 'gs_env', 'python', '-u',
        'train_slam.py',
        '-s', 'dummy', '-m', str(model),
        '--calib_yaml', CALIB,
        '--offline_replay_dir', REPLAY,
        '--replay_start_keyframe', str(start),
        '--replay_max_keyframes', '32',
        '--img_width', '320', '--img_height', '240',
        '--seed', str(seed), '--iterations', '1000',
        '--test_every', '8', '--replay_ingest_every_n_iters', '0',
        '--test_iterations', *[str(i) for i in TEST_ITERS],
        '--save_iterations', '500', '1000',
        '--checkpoint_iterations', '1000',
        '--densify_until_iter', '500',
    ]
    env = os.environ.copy()
    env['ROS_HOSTNAME'] = '127.0.0.1'
    env['ROS_MASTER_URI'] = 'http://127.0.0.1:11311'
    print(f'\n===== T6 densify500 {win} seed{seed} =====', flush=True)
    print('CMD', ' '.join(cmd), flush=True)
    stop = threading.Event()
    vram = []
    th = threading.Thread(target=sample_vram, args=(stop, vram), daemon=True)
    th.start()
    t0 = time.time()
    fail = None
    with open(log_path, 'w') as logf:
        try:
            proc = __import__('subprocess').run(
                cmd, cwd=Path(__file__).resolve().parent.parent,
                env=env, stdout=logf, stderr=__import__('subprocess').STDOUT)
            rc = proc.returncode
        except Exception as e:
            rc = -1
            fail = str(e)
            logf.write(f'\n[t6] launcher exception: {e}\n')
    wall = time.time() - t0
    stop.set()
    th.join(timeout=2)
    peak_vram_mib = max(vram) if vram else None
    ply1000 = model / 'point_cloud' / 'iteration_1000' / 'point_cloud.ply'
    ckpt = model / 'chkpnt1000.pth'
    eval_curve = parse_eval_log(model / 'eval_log.csv')
    loss_stats = parse_loss_log(model / 'loss_log.csv')
    failures = []
    if rc != 0:
        failures.append(f'train_exit_{rc}')
    if fail:
        failures.append(fail)
    if not ply1000.exists():
        failures.append('missing_ply_1000')
    if not ckpt.exists():
        failures.append('missing_checkpoint_1000')
    if not eval_curve:
        failures.append('empty_eval_log')
    ssim500 = run_eval(str(model), start, 500) if (model / 'point_cloud/iteration_500/point_cloud.ply').exists() else {'ok': False}
    ssim1000 = run_eval(str(model), start, 1000) if ply1000.exists() else {'ok': False}
    rec = {
        'window': win,
        'seed': seed,
        'protocol': 'T6 densify_until_iter=500 diagnostic; not a T5 replacement',
        'replay_start_keyframe': start,
        'model_dir': str(model),
        'command': cmd,
        'returncode': rc,
        'wall_time_s': round(wall, 3),
        'peak_vram_mib': peak_vram_mib,
        'heldout_psnr_curve': eval_curve,
        'loss_stats': loss_stats,
        'ssim_lpips_iter500': ssim500.get('test') if ssim500.get('ok') else ssim500,
        'ssim_lpips_iter1000': ssim1000.get('test') if ssim1000.get('ok') else ssim1000,
        'failures': failures,
        'ok': rc == 0 and ply1000.exists() and bool(eval_curve) and not failures,
    }
    (model / 't6_run_metrics.json').write_text(json.dumps(rec, indent=2, default=str))
    p500 = (eval_curve.get(500) or eval_curve.get('500') or {}).get('psnr')
    p600 = (eval_curve.get(600) or eval_curve.get('600') or {}).get('psnr')
    p1000 = (eval_curve.get(1000) or eval_curve.get('1000') or {}).get('psnr')
    print(f'[T6 {win} seed{seed}] wall={wall:.1f}s psnr500={p500} psnr600={p600} psnr1000={p1000} fail={failures}', flush=True)
    return rec


def main():
    meta = {'git': git_state(), 'gpu': gpu_name(), 'replay': REPLAY}
    print(json.dumps(meta, indent=2, default=str), flush=True)
    runs = []
    for job in JOBS:
        model = OUT / f"T6_densify500_{job['win']}_seed{job['seed']}"
        metrics = model / 't6_run_metrics.json'
        if metrics.exists() and (model / 'chkpnt1000.pth').exists():
            rec = json.loads(metrics.read_text())
            print(f"[skip-retrain] {job['win']}", flush=True)
        else:
            rec = run_job(job)
        runs.append(rec)
    out = {
        'date': time.strftime('%Y-%m-%d'),
        'step': 'S1.1-R2/T6-densify-ablation',
        'meta': meta,
        'unique_variable': 'densify_until_iter=500 vs T5 default 15000',
        'runs': runs,
    }
    dest = OUT / 't6_densify_ablation.json'
    dest.write_text(json.dumps(out, indent=2, default=str))
    print('wrote', dest, flush=True)


if __name__ == '__main__':
    main()
