"""T7 rerun (plan.md §7.11.11 T7): held-out/init point-cloud isolation, W-C/W-D.

Pre-registered choice (before training): **RGB-only generalization path**
(option 1 in plan §7.11.11 T7) — the initialisation map must not contain
geometry/colour observed at held-out instants.  Two isolation modes are run:

  - mode=exclude : drop point clouds within --replay_holdout_cloud_margin_sec
                   of any held-out frame timestamp (geometry + colour removed)
  - mode=neutral : keep the geometry but neutralise the RGB to grey (only the
                   colour leakage is removed, isolating colour-vs-geometry)

The causal time-split (option 2) is NOT used: these are static-snapshot windows
with interleaved held-out frames, so a causal split is not the right framing.

Unique variable vs T5: only the isolation mode is added.  Everything else is
the frozen T5 CLI (W-C kf201-232 / W-D kf440-471, 320x240, 1000 iters,
test_every=8, test_iterations every 100, no dynamic/robust/mixed features).

Outputs land in output/S1_1_static_baseline/T7_{mode}_{W-C,W-D}_seed0/ plus a
machine-readable summary output/S1_1_static_baseline/t7_holdout_rerun.json.
"""
import csv
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from t5_run_baseline import (  # noqa: E402
    REPO, OUT, REPLAY, CALIB, TEST_ITERS,
    git_state, gpu_name, sample_vram, parse_eval_log, parse_loss_log, run_eval,
)

MODES = ['exclude', 'neutral']          # pre-registered RGB-only path modes
JOBS = [{'win': w, 'start': s, 'mode': m, 'seed': 0}
        for w, s in (('W-C', 201), ('W-D', 440)) for m in MODES]


def run_job(job):
    win, start, mode, seed = job['win'], job['start'], job['mode'], job['seed']
    model = OUT / f"T7_{mode}_{win}_seed{seed}"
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
        '--replay_holdout_cloud_mode', mode,
        '--replay_holdout_cloud_margin_sec', '0.2',
        '--img_width', '320', '--img_height', '240',
        '--seed', str(seed), '--iterations', '1000',
        '--test_every', '8', '--replay_ingest_every_n_iters', '0',
        '--test_iterations', *[str(i) for i in TEST_ITERS],
        '--save_iterations', '500', '1000',
        '--checkpoint_iterations', '1000',
    ]
    env = os.environ.copy()
    env['ROS_HOSTNAME'] = '127.0.0.1'
    env['ROS_MASTER_URI'] = 'http://127.0.0.1:11311'
    print(f'\n===== T7 {mode} {win} seed{seed} =====', flush=True)
    print('CMD', ' '.join(cmd), flush=True)
    stop = threading.Event()
    vram = []
    th = threading.Thread(target=sample_vram, args=(stop, vram), daemon=True)
    th.start()
    t0 = time.time()
    fail = None
    with open(log_path, 'w') as logf:
        try:
            proc = subprocess.run(cmd, cwd=REPO, env=env, stdout=logf, stderr=subprocess.STDOUT)
            rc = proc.returncode
        except Exception as e:
            rc = -1
            fail = str(e)
            logf.write(f'\n[t7] launcher exception: {e}\n')
    wall = time.time() - t0
    stop.set()
    th.join(timeout=2)
    peak_vram_mib = max(vram) if vram else None
    ply1000 = model / 'point_cloud' / 'iteration_1000' / 'point_cloud.ply'
    ckpt = model / 'chkpnt1000.pth'
    eval_curve = parse_eval_log(model / 'eval_log.csv')
    loss_stats = parse_loss_log(model / 'loss_log.csv')
    # holdout isolation stats are echoed by the train log; parse them out.
    iso = None
    if log_path.exists():
        with open(log_path) as f:
            for line in f:
                if 'holdout_isolation' in line and iso is None:
                    iso = line.strip()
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
        'mode': mode,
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
        'holdout_isolation_log': iso,
        'failures': failures,
        'ok': rc == 0 and ply1000.exists() and bool(eval_curve) and not failures,
    }
    (model / 't7_run_metrics.json').write_text(json.dumps(rec, indent=2, default=str))
    print(f'[T7 {mode} {win} seed{seed}] wall={wall:.1f}s psnr1000={eval_curve.get(1000)} fail={failures}', flush=True)
    return rec


def summarize(runs):
    # Compare against frozen T5 seed0 numbers (from summary_r2.json).
    t5 = json.loads((OUT / 'summary_r2.json').read_text())
    t5_by = {(r['window'], r['seed']): r for r in t5['runs']}
    rows = []
    for r in runs:
        t5r = t5_by.get((r['window'], r['seed']), {})
        c = r.get('heldout_psnr_curve') or {}
        t5c = t5r.get('heldout_psnr_curve') or {}
        def g(d, k):
            return d.get(k, {}).get('psnr') if isinstance(d.get(k), dict) else None
        rows.append({
            'window': r['window'], 'mode': r['mode'], 'seed': r['seed'],
            'ok': r['ok'],
            't5_psnr1000': g(t5c, 1000) or g(t5c, '1000'),
            't7_psnr1000': g(c, 1000) or g(c, '1000'),
            't5_psnr500': g(t5c, 500) or g(t5c, '500'),
            't7_psnr500': g(c, 500) or g(c, '500'),
            't5_ssim1000': (t5r.get('ssim_lpips_iter1000') or {}).get('psnr_mean')
                           if isinstance(t5r.get('ssim_lpips_iter1000'), dict) else None,
            't7_ssim1000': (r.get('ssim_lpips_iter1000') or {}).get('psnr_mean')
                           if isinstance(r.get('ssim_lpips_iter1000'), dict) else None,
        })
    out = {
        'date': time.strftime('%Y-%m-%d'),
        'step': 'S1.1-R2/T7',
        'pre_registered_choice': (
            'RGB-only generalization path (option 1).  Initialisation map must '
            'not contain geometry/colour at held-out instants.  causal time-split '
            '(option 2) rejected because W-C/W-D are interleaved static-snapshot '
            'windows, not streaming sequences.'),
        'unique_variable_vs_t5': 'replay_holdout_cloud_mode in {exclude, neutral}; frozen T5 CLI otherwise',
        'meta': {'git': git_state(), 'gpu': gpu_name(), 'replay': REPLAY},
        'runs': rows,
    }
    dest = OUT / 't7_holdout_rerun.json'
    dest.write_text(json.dumps(out, indent=2, default=str))
    print('wrote', dest, flush=True)
    for row in rows:
        d500 = None
        if row.get('t7_psnr500') is not None and row.get('t5_psnr500') is not None:
            d500 = row['t7_psnr500'] - row['t5_psnr500']
        d1000 = None
        if row.get('t7_psnr1000') is not None and row.get('t5_psnr1000') is not None:
            d1000 = row['t7_psnr1000'] - row['t5_psnr1000']
        print(f"[T7 {row['window']} {row['mode']}] ok={row['ok']} "
              f"psnr500 {row.get('t5_psnr500')}->{row.get('t7_psnr500')} (d={d500:+.3f}) "
              f"psnr1000 {row.get('t5_psnr1000')}->{row.get('t7_psnr1000')} (d={d1000:+.3f})")


def main():
    meta = {'git': git_state(), 'gpu': gpu_name(), 'replay': REPLAY}
    print(json.dumps(meta, indent=2), flush=True)
    runs = []
    for job in JOBS:
        model = OUT / f"T7_{job['mode']}_{job['win']}_seed{job['seed']}"
        metrics = model / 't7_run_metrics.json'
        if metrics.exists() and (model / 'chkpnt1000.pth').exists():
            rec = json.loads(metrics.read_text())
            print(f"[skip-retrain] T7 {job['mode']} {job['win']}", flush=True)
        else:
            rec = run_job(job)
        runs.append(rec)
    summarize(runs)


if __name__ == '__main__':
    main()
