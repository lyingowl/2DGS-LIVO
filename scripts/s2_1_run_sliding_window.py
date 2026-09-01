"""S2.1 (plan.md §8.2): camera sliding-window training, scheme A (point cloud frozen).

Unique variable vs S1.1-R2 static baseline: --replay_ingest_every_n_iters 34
(camera training-window entry/exit via ReplayCameraProvider.advance()).  Point
cloud is bootstrapped once and frozen; densify/prune still run (frozen T5
protocol).  Everything else is the frozen T5 CLI (W-C kf201-232 / W-D kf440-471,
320x240, 1000 iters, test_every=8, test_iterations every 100, save 500/1000).

Pacing rationale (N=34): with 32 keyframes (28 train + 4 held-out diverted by
test_every=8), advance() ingests one train frame per call but consumes held-out
frames inline (29 calls total to sweep all 32 cursor positions). 29*34=986 <=
1000, so all 4 held-out test cameras are present at iter 1000 and held-out
PSNR@1000 stays comparable to the T5 4-frame eval. All 28 train frames enter by
iter 28*34=952, so the window completes its slide within the 1000-iter budget.

Window entry/exit events and point-count freeze assertions are captured from the
train log / loss_log for the experiment record (plan §8.2 experiment task 3 and
code task 2).
"""
import csv
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from t5_run_baseline import (  # noqa: E402
    REPO, OUT as S1_OUT, REPLAY, CALIB, TEST_ITERS,
    git_state, gpu_name, sample_vram, parse_eval_log, parse_loss_log, run_eval,
)

S2_OUT = REPO / 'output/S2_1_sliding_window'
INGEST_EVERY_N_ITERS = 34          # pacing rationale above
JOBS = [{'win': 'W-C', 'start': 201, 'seed': s} for s in (0, 1, 2)] + \
       [{'win': 'W-D', 'start': 440, 'seed': s} for s in (0, 1, 2)]


def parse_point_series(loss_log_path):
    """Return [(iter, points, densify_merge_sec), ...] from loss_log.csv."""
    out = []
    if not Path(loss_log_path).exists():
        return out
    with open(loss_log_path, newline='') as f:
        for r in csv.DictReader(f):
            try:
                it = int(r['iteration'])
                pts = int(float(r.get('points') or 0))
                dens = float(r.get('densify_merge_sec') or 0)
            except (ValueError, KeyError):
                continue
            out.append((it, pts, dens))
    return out


def parse_window_events(log_path):
    """Extract [S2.1] window entry/exit + held-out events from the train log."""
    events = []
    if not Path(log_path).exists():
        return events
    for line in Path(log_path).read_text().splitlines():
        if '[ReplayCameraProvider][S2.1]' not in line:
            continue
        body = line.split('[S2.1]', 1)[1].strip()
        it = None
        for tok in body.split():
            if tok.startswith('iter='):
                it = int(tok.split('=')[1])
        if it is None:
            continue
        if 'test_holdout' in body:
            frame = None
            for tok in body.split():
                if tok.startswith('frame_'):
                    frame = int(tok.split('_')[1])
            events.append({'iter': it, 'type': 'holdout', 'frame': frame})
        else:
            frame = None
            for tok in body.split():
                if tok.startswith('frame_'):
                    frame = int(tok.split('_')[1])
            evicted = None
            if 'evicted_frame_' in body:
                for tok in body.split():
                    if tok.startswith('evicted_frame_'):
                        evicted = int(tok.split('_')[2])
            events.append({'iter': it, 'type': 'train', 'frame': frame,
                           'evicted': evicted})
    return events


def run_job(job):
    win, start, seed = job['win'], job['start'], job['seed']
    model = S2_OUT / f'{win}_seed{seed}'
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
        '--replay_ingest_every_n_iters', str(INGEST_EVERY_N_ITERS),
        '--img_width', '320', '--img_height', '240',
        '--seed', str(seed), '--iterations', '1000',
        '--test_every', '8',
        '--test_iterations', *[str(i) for i in TEST_ITERS],
        '--save_iterations', '500', '1000',
        '--checkpoint_iterations', '1000',
    ]
    env = os.environ.copy()
    env['ROS_HOSTNAME'] = '127.0.0.1'
    env['ROS_MASTER_URI'] = 'http://127.0.0.1:11311'
    print(f'\n===== S2.1 {win} seed{seed} =====', flush=True)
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
            logf.write(f'\n[s2.1] launcher exception: {e}\n')
    wall = time.time() - t0
    stop.set()
    th.join(timeout=2)
    peak_vram_mib = max(vram) if vram else None
    ply1000 = model / 'point_cloud' / 'iteration_1000' / 'point_cloud.ply'
    ckpt = model / 'chkpnt1000.pth'
    eval_curve = parse_eval_log(model / 'eval_log.csv')
    loss_stats = parse_loss_log(model / 'loss_log.csv')
    events = parse_window_events(log_path)

    # Code task 2: point-cloud freeze assertion.
    # Points must change ONLY via densify/prune (not extend).  We verify against
    # the loss_log: (a) every point-count change between logged rows must land on
    # an iteration that actually ran densify (densify_merge_sec > 0), and
    # (b) bootstrap count is constant up to the first change.  An 'extend' path
    # would produce a jump at an iteration with no densify; ReplayPointCloudProvider
    # also has no advance/_extend, so any such jump is a bug to flag.
    freeze_ok, freeze_note = None, 'not checked'
    points_at = loss_stats.get('points_at') or {}
    if loss_stats.get('points_start') is not None:
        try:
            series = parse_point_series(model / 'loss_log.csv')
        except Exception:
            series = []
        if series:
            bad = []
            for i in range(1, len(series)):
                it_prev, pts_prev, dens_prev = series[i - 1]
                it_cur, pts_cur, dens_cur = series[i]
                if pts_cur != pts_prev and dens_cur <= 0:
                    bad.append((it_prev, it_cur, pts_prev, pts_cur))
            freeze_ok = not bad
            freeze_note = (f'point changes outside densify iters: {bad}' if bad else
                           'points change only at densify/prune iterations (no extend jump)')
    # window events must show no 'extend' (ReplayPointCloudProvider has no extend)
    # and point count must not grow beyond densify-only scale.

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
        'replay_ingest_every_n_iters': INGEST_EVERY_N_ITERS,
        'model_dir': str(model),
        'command': cmd,
        'returncode': rc,
        'wall_time_s': round(wall, 3),
        'peak_vram_mib': peak_vram_mib,
        'heldout_psnr_curve': eval_curve,
        'loss_stats': loss_stats,
        'window_events': events,
        'n_window_events': len(events),
        'point_freeze': {'ok': freeze_ok, 'note': freeze_note,
                         'points_at': points_at},
        'ssim_lpips_iter500': ssim500.get('test') if ssim500.get('ok') else ssim500,
        'ssim_lpips_iter1000': ssim1000.get('test') if ssim1000.get('ok') else ssim1000,
        'failures': failures,
        'ok': rc == 0 and ply1000.exists() and bool(eval_curve) and not failures,
    }
    (model / 's2_run_metrics.json').write_text(json.dumps(rec, indent=2, default=str))
    print(f'[S2.1 {win} seed{seed}] wall={wall:.1f}s peak_vram={peak_vram_mib} '
          f'psnr1000={eval_curve.get(1000)} events={len(events)} fail={failures}', flush=True)
    return rec


def summarize(runs):
    t5 = json.loads((S1_OUT / 'summary_r2.json').read_text())
    t5_by = {(r['window'], r['seed']): r for r in t5['runs']}
    by_win = {}
    for r in runs:
        by_win.setdefault(r['window'], []).append(r)

    def g(d, k):
        return d.get(k, {}).get('psnr') if isinstance(d.get(k), dict) else None

    win_summary = {}
    for win, rs in by_win.items():
        s2_psnrs = [g(r.get('heldout_psnr_curve'), 1000) or g(r.get('heldout_psnr_curve'), '1000') for r in rs]
        s2_psnrs = [p for p in s2_psnrs if p is not None]
        # S1.1-R2 static means per window
        t5_psnrs = [g((t5_by[(win, s)] or {}).get('heldout_psnr_curve'), 1000)
                    or g((t5_by[(win, s)] or {}).get('heldout_psnr_curve'), '1000')
                    for s in (0, 1, 2) if (win, s) in t5_by]
        t5_psnrs = [p for p in t5_psnrs if p is not None]
        win_summary[win] = {
            's2_mean_psnr1000': round(float(sum(s2_psnrs) / len(s2_psnrs)), 4) if s2_psnrs else None,
            's2_seed_range_db': round(float(max(s2_psnrs) - min(s2_psnrs)), 4) if s2_psnrs else None,
            's2_psnrs': s2_psnrs,
            't5_static_mean_psnr1000': round(float(sum(t5_psnrs) / len(t5_psnrs)), 4) if t5_psnrs else None,
            't5_psnrs': t5_psnrs,
            'delta_mean_db': round(float(sum(s2_psnrs) / len(s2_psnrs) -
                                         sum(t5_psnrs) / len(t5_psnrs)), 4) if s2_psnrs and t5_psnrs else None,
        }
    n_ok = sum(1 for r in runs if r.get('ok'))
    out = {
        'date': time.strftime('%Y-%m-%d'),
        'step': 'S2.1 (plan §8.2, scheme A: camera sliding window, point cloud frozen)',
        'unique_variable_vs_s1_1': '--replay_ingest_every_n_iters 34',
        'pacing_rationale': ('29 ingest calls sweep all 32 cursor positions; 29*34=986<=1000, '
                             'so all 4 held-out test cameras present at iter 1000; all 28 train '
                             'frames enter by iter 28*34=952'),
        'meta': {'git': git_state(), 'gpu': gpu_name(), 'replay': REPLAY},
        'n_runs': len(runs),
        'n_ok': n_ok,
        'window_summary': win_summary,
        'runs': [{k: r[k] for k in (
            'window', 'seed', 'model_dir', 'returncode', 'wall_time_s',
            'peak_vram_mib', 'heldout_psnr_curve', 'window_events',
            'point_freeze', 'ssim_lpips_iter500', 'ssim_lpips_iter1000',
            'failures', 'ok')} for r in runs],
    }
    dest = S2_OUT / 'summary_s2.json'
    dest.write_text(json.dumps(out, indent=2, default=str))
    print('wrote', dest, flush=True)
    for win, ws in win_summary.items():
        print(f'[S2.1 {win}] mean {ws["t5_static_mean_psnr1000"]} -> {ws["s2_mean_psnr1000"]} '
              f'(delta {ws["delta_mean_db"]:+.3f} dB) range {ws["s2_seed_range_db"]} dB')


def main():
    S2_OUT.mkdir(parents=True, exist_ok=True)
    meta = {'git': git_state(), 'gpu': gpu_name(), 'replay': REPLAY}
    print(json.dumps(meta, indent=2), flush=True)
    runs = []
    for job in JOBS:
        model = S2_OUT / f"{job['win']}_seed{job['seed']}"
        metrics = model / 's2_run_metrics.json'
        if metrics.exists() and (model / 'chkpnt1000.pth').exists():
            rec = json.loads(metrics.read_text())
            print(f"[skip-retrain] S2.1 {job['win']} seed{job['seed']}", flush=True)
        else:
            rec = run_job(job)
        runs.append(rec)
    summarize(runs)


if __name__ == '__main__':
    main()
