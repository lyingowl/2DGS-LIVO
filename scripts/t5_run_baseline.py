"""T5 (plan.md §7.11.6): 2 windows × 3 seeds, frozen CLI, collect required artefacts.

Does not change training numerics. Adds --checkpoint_iterations 1000 solely so
the required optimizer checkpoint exists (no effect on forward/backward).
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

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / 'output/S1_1_static_baseline'
REPLAY = str(REPO / 'output/record_run_v3/recordings/run_003')
CALIB = 'config/pinhole_m3dgr.yaml'
TEST_ITERS = list(range(100, 1001, 100))

JOBS = [
    {'win': 'W-C', 'start': 201, 'seed': s} for s in (0, 1, 2)
] + [
    {'win': 'W-D', 'start': 440, 'seed': s} for s in (0, 1, 2)
]


def git_state():
    def run(cmd):
        return subprocess.check_output(cmd, cwd=REPO, text=True).strip()
    try:
        return {
            'commit': run(['git', 'rev-parse', 'HEAD']),
            'dirty': bool(run(['git', 'status', '--porcelain'])),
            'status_short': run(['git', 'status', '--porcelain']),
        }
    except Exception as e:
        return {'commit': 'unknown', 'dirty': None, 'error': str(e)}


def gpu_name():
    try:
        return subprocess.check_output(
            ['nvidia-smi', '--query-gpu=name,memory.total', '--format=csv,noheader'],
            text=True).strip()
    except Exception:
        return 'unknown'


def sample_vram(stop_evt, samples):
    while not stop_evt.is_set():
        try:
            out = subprocess.check_output(
                ['nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader,nounits'],
                text=True).strip()
            samples.append(float(out.split()[0]))
        except Exception:
            pass
        stop_evt.wait(0.2)


def parse_eval_log(path):
    rows = []
    if not Path(path).exists():
        return rows
    with open(path, newline='') as f:
        for r in csv.DictReader(f):
            rows.append(r)
    curve = {}
    for r in rows:
        if r.get('split') == 'test' and r.get('partition') == 'all':
            curve[int(r['iteration'])] = {
                'l1': float(r['l1']),
                'psnr': float(r['psnr']),
                'n_cameras': int(r['n_cameras']),
            }
    return curve


def parse_loss_log(path):
    iters, times, points, psnrs, nan_n = [], [], [], [], 0
    it_to_points = {}
    if not Path(path).exists():
        return {}
    with open(path, newline='') as f:
        for r in csv.DictReader(f):
            it = int(r['iteration'])
            iters.append(it)
            try:
                t = float(r.get('iter_total_sec') or 'nan')
            except ValueError:
                t = float('nan')
            times.append(t)
            try:
                pt = int(float(r.get('points') or 0))
            except ValueError:
                pt = 0
            points.append(pt)
            it_to_points[it] = pt
            try:
                p = float(r.get('train_psnr') or 'nan')
            except ValueError:
                p = float('nan')
            psnrs.append(p)
            if not (p == p) or not (t == t):
                nan_n += 1
    finite = [t * 1000.0 for t in times if t == t]
    finite.sort()
    def pct(xs, p):
        if not xs:
            return None
        k = (len(xs) - 1) * p / 100.0
        lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
        return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)
    # loss_log rows are sparse (e.g. logged every 10 iters); look points up by the
    # iteration column, using the last logged row at or below each TEST_ITER, and
    # always include the bootstrap/first-logged count for the freeze assertion.
    def points_at_or_before(target):
        pts = [pt for it, pt in sorted(it_to_points.items()) if it <= target]
        return pts[-1] if pts else None
    points_at = {str(i): points_at_or_before(i) for i in TEST_ITERS}
    points_at = {k: v for k, v in points_at.items() if v is not None}
    first_points = points[0] if points else None
    return {
        'n_iters_logged': len(iters),
        'iter_ms_p50': pct(finite, 50),
        'iter_ms_p95': pct(finite, 95),
        'points_start': first_points,
        'points_end': points[-1] if points else None,
        'points_at': points_at,
        'train_psnr_end': psnrs[-1] if psnrs else None,
        'nan_rows': nan_n,
    }


def run_eval(model_dir, start, iteration):
    cmd = [
        'conda', 'run', '-n', 'gs_env', 'python', '-u',
        str(REPO / 'scripts/s1_1_eval_ssim_lpips.py'),
        '--model_dir', model_dir,
        '--replay_dir', REPLAY,
        '--calib_yaml', CALIB,
        '--replay_start_keyframe', str(start),
        '--replay_max_keyframes', '32',
        '--iteration', str(iteration),
    ]
    print('EVAL', ' '.join(cmd), flush=True)
    r = subprocess.run(cmd, cwd=REPO)
    out = Path(model_dir) / f'eval_ssim_lpips_iter{iteration}.json'
    if r.returncode != 0 or not out.exists():
        return {'ok': False, 'returncode': r.returncode}
    return {'ok': True, **json.loads(out.read_text())}


def run_job(job):
    win, start, seed = job['win'], job['start'], job['seed']
    model = OUT / f'{win}_seed{seed}'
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
    ]
    env = os.environ.copy()
    env['ROS_HOSTNAME'] = '127.0.0.1'
    env['ROS_MASTER_URI'] = 'http://127.0.0.1:11311'
    print(f'\n===== {win} seed{seed} =====', flush=True)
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
            logf.write(f'\n[t5] launcher exception: {e}\n')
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
        'replay_start_keyframe': start,
        'replay_dir': REPLAY,
        'model_dir': str(model),
        'command': cmd,
        'returncode': rc,
        'wall_time_s': round(wall, 3),
        'peak_vram_mib': peak_vram_mib,
        'peak_vram_method': 'nvidia-smi --query-gpu=memory.used every 0.2s',
        'vram_samples': len(vram),
        'heldout_psnr_curve': eval_curve,
        'loss_stats': loss_stats,
        'ssim_lpips_iter500': ssim500.get('test') if ssim500.get('ok') else ssim500,
        'ssim_lpips_iter1000': ssim1000.get('test') if ssim1000.get('ok') else ssim1000,
        'ply_1000': str(ply1000) if ply1000.exists() else None,
        'checkpoint_1000': str(ckpt) if ckpt.exists() else None,
        'failures': failures,
        'ok': rc == 0 and ply1000.exists() and bool(eval_curve) and not failures,
    }
    (model / 't5_run_metrics.json').write_text(json.dumps(rec, indent=2, default=str))
    print(f'[{win} seed{seed}] wall={wall:.1f}s peak_vram={peak_vram_mib} MiB '
          f'psnr1000={eval_curve.get(1000)} fail={failures}', flush=True)
    return rec


def summarize(runs, meta):
    by_win = {}
    for r in runs:
        by_win.setdefault(r['window'], []).append(r)
    seed_spread = {}
    for win, rs in by_win.items():
        psnrs = []
        for r in rs:
            c = r.get('heldout_psnr_curve') or {}
            if 1000 in c:
                psnrs.append(c[1000]['psnr'])
            elif '1000' in c:
                psnrs.append(c['1000']['psnr'])
        seed_spread[win] = {
            'n': len(psnrs),
            'psnrs': psnrs,
            'range_db': (max(psnrs) - min(psnrs)) if psnrs else None,
            'reproducible_le_0.5': (max(psnrs) - min(psnrs) <= 0.5) if psnrs else False,
            'fail_gt_1.0': (max(psnrs) - min(psnrs) > 1.0) if psnrs else None,
        }
    n_ok = sum(1 for r in runs if r.get('ok'))
    verdict = 'pass' if n_ok >= 6 and all(
        (v['range_db'] is not None and v['range_db'] <= 0.5) for v in seed_spread.values()
    ) else ('fail' if any(v.get('fail_gt_1.0') for v in seed_spread.values()) or n_ok < 6
            else 'inconclusive')
    return {
        'date': time.strftime('%Y-%m-%d'),
        'step': 'S1.1-R2/T5',
        'meta': meta,
        'protocol_note': (
            'Frozen T5 CLI plus --checkpoint_iterations 1000 (artefact only). '
            'PSNR at 10 eval points from eval_log.csv; SSIM/LPIPS post-hoc at 500/1000 '
            '(PLY only saved at those iters per frozen --save_iterations).'
        ),
        'n_runs': len(runs),
        'n_ok': n_ok,
        'seed_spread_heldout_psnr_iter1000': seed_spread,
        'verdict': verdict,
        'runs': [{k: r[k] for k in (
            'window', 'seed', 'model_dir', 'returncode', 'wall_time_s',
            'peak_vram_mib', 'heldout_psnr_curve', 'loss_stats',
            'ssim_lpips_iter500', 'ssim_lpips_iter1000', 'failures', 'ok'
        )} for r in runs],
    }


def main():
    meta = {'git': git_state(), 'gpu': gpu_name(), 'replay': REPLAY}
    print(json.dumps(meta, indent=2), flush=True)
    runs = []
    for job in JOBS:
        runs.append(run_job(job))
    summary = summarize(runs, meta)
    out = OUT / 'summary_r2.json'
    out.write_text(json.dumps(summary, indent=2, default=str))
    print(f'\nT5 verdict={summary["verdict"]} n_ok={summary["n_ok"]}/6', flush=True)
    print(json.dumps(summary['seed_spread_heldout_psnr_iter1000'], indent=2), flush=True)
    print('wrote', out, flush=True)


if __name__ == '__main__':
    main()
