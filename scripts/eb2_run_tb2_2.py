"""[T-B2-2, plan.md §11.4] Arm-1/2/3 official training runner (阶段 5 E-B2).

Base command is the frozen T-B2-1 template (from scratch, no --start_checkpoint),
with only the protection switch differing per arm:
  Arm-1 loss-mask  : --exclude_dynamic_from_rgb_loss
  Arm-2 soft decay : --prune_dynamic_gaussians --dynamic_opacity_decay
                     --dynamic_opacity_decay_rate 0.5 --dynamic_opacity_prune_threshold 0.005
  Arm-3 hard prune : --prune_dynamic_gaussians

Modes:
  --mode smoke : 3 iterations into output/eb2/tb2_2_smoke_<arm>/ (viability test)
  --mode run   : 1000 iterations into output/eb2/<arm>/ (official T-B2-2)

Outputs:
  <model>/train_stdout.log, loss_log.csv, eval_log.csv, eval_log_full.csv,
  slam_cfg.json, point_cloud/iteration_<iters>/, chkpnt<iters>.pth
  output/eb2/tb2_2_<mode>_summary.json (machine-readable execution record)

Usage (gs_env, CUDA):
  conda run --no-capture-output -n gs_env python -B scripts/eb2_run_tb2_2.py --mode smoke
  conda run --no-capture-output -n gs_env python -B scripts/eb2_run_tb2_2.py --mode run
"""
import argparse
import csv
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / 'output/eb2'
MASKS = REPO / 'output/ea1/yolo_masks/combined_d5'
REPLAY = 'output/record_run_v3/recordings/run_003'
CALIB = 'config/pinhole_m3dgr.yaml'

ARMS = {
    'arm1_loss_mask': ['--exclude_dynamic_from_rgb_loss'],
    'arm2_soft_decay': ['--prune_dynamic_gaussians', '--dynamic_opacity_decay',
                        '--dynamic_opacity_decay_rate', '0.5',
                        '--dynamic_opacity_prune_threshold', '0.005'],
    'arm3_hard_prune': ['--prune_dynamic_gaussians'],
}

NON_PROTECTION_KEYS = [
    'offline_replay_dir', 'replay_start_keyframe', 'replay_max_keyframes', 'window_size',
    'img_width', 'img_height', 'seed', 'iterations', 'test_every',
    'dynamic_mask_load_dir',
    'densify_from_iter', 'densification_interval', 'densify_until_iter',
    'densify_grad_threshold', 'opacity_reset_interval',
    'position_lr_init', 'position_lr_final', 'position_lr_max_steps',
    'feature_lr', 'opacity_lr', 'scaling_lr', 'rotation_lr',
    'lambda_dssim', 'lambda_normal', 'lambda_dist',
    'use_lidar_depth_loss', 'depth_source',
    'dynamic_mask_from_residual', 'dynamic_mask_from_depth', 'dynamic_mask_fuse',
    'dynamic_mask_dilate', 'dynamic_mask_quantile',
    'dynamic_detect_from_iter', 'replay_ingest_every_n_iters',
]

PROTECTION_KEYS = ['exclude_dynamic_from_rgb_loss', 'prune_dynamic_gaussians',
                   'dynamic_opacity_decay', 'dynamic_opacity_decay_rate',
                   'dynamic_opacity_prune_threshold']


def git_state():
    def run(args):
        return subprocess.run(args, cwd=str(REPO), capture_output=True, text=True).stdout.strip()
    return {'commit': run(['git', 'rev-parse', 'HEAD']),
            'status_short': run(['git', 'status', '--short'])}


def build_cmd(model_dir, iterations, arm_args, smoke=False):
    cmd = [
        'conda', 'run', '--no-capture-output', '-n', 'gs_env', 'python', '-u', 'train_slam.py',
        '-s', 'dummy', '-m', str(model_dir),
        '--calib_yaml', CALIB,
        '--offline_replay_dir', REPLAY,
        '--replay_start_keyframe', '150', '--replay_max_keyframes', '150', '--window_size', '150',
        '--img_width', '320', '--img_height', '240',
        '--seed', '0', '--iterations', str(iterations),
        '--test_every', '8', '--test_iterations', '1000',
        '--save_iterations', str(iterations), '--checkpoint_iterations', str(iterations),
        '--dynamic_mask_from_residual', '--dynamic_mask_from_depth', '--dynamic_mask_fuse', 'and',
        '--dynamic_mask_load_dir', str(MASKS),
    ]
    if smoke:
        cmd += ['--loss_log_interval', '1']
    return cmd + list(arm_args)


def read_csv_rows(path):
    if not path.exists():
        return []
    with open(path, newline='') as f:
        return list(csv.DictReader(f))


def inspect_arm(arm, model_dir, iterations):
    info = {'arm': arm, 'model_dir': str(model_dir)}
    cfg_path = model_dir / 'slam_cfg.json'
    info['slam_cfg_present'] = cfg_path.exists()
    if cfg_path.exists():
        cfg = json.loads(cfg_path.read_text())
        info['protection'] = {k: cfg.get(k) for k in PROTECTION_KEYS}
        info['non_protection'] = {k: cfg.get(k) for k in NON_PROTECTION_KEYS}
        info['start_checkpoint'] = cfg.get('start_checkpoint')
        info['model_path'] = cfg.get('model_path')
    rows = read_csv_rows(model_dir / 'loss_log.csv')
    info['loss_log_rows'] = len(rows)
    if rows:
        def nums(key):
            return [float(r[key]) for r in rows if r.get(key) not in (None, '')]
        pts = [int(r['points']) for r in rows]
        info['loss_log_first_iter'] = int(rows[0]['iteration'])
        info['loss_log_last_iter'] = int(rows[-1]['iteration'])
        info['points_first'] = pts[0]
        info['points_last'] = pts[-1]
        info['points_min'] = min(pts)
        info['points_drop_events'] = sum(1 for i in range(1, len(pts)) if pts[i] < pts[i - 1])
        losses = nums('loss')
        info['loss_nan_rows'] = sum(1 for v in losses if math.isnan(v) or math.isinf(v))
        info['loss_first'] = losses[0]
        info['loss_last'] = losses[-1]
        info['iter_total_sec_sum'] = round(sum(nums('iter_total_sec')), 3)
        info['dynamic_prune_sec_sum'] = round(sum(nums('dynamic_prune_sec')), 3)
        info['skipped_rows'] = sum(1 for r in rows if r.get('skipped') == 'True')
    eval_rows = read_csv_rows(model_dir / 'eval_log.csv')
    info['eval_log_rows'] = len(eval_rows)
    info['eval_log'] = eval_rows
    full_rows = read_csv_rows(model_dir / 'eval_log_full.csv')
    info['eval_log_full_rows'] = len(full_rows)
    info['eval_log_full'] = full_rows
    pc_dir = model_dir / 'point_cloud' / f'iteration_{iterations}'
    info['point_cloud_ply'] = str(pc_dir / 'point_cloud.ply')
    info['point_cloud_ply_present'] = (pc_dir / 'point_cloud.ply').exists()
    info['checkpoint_present'] = (model_dir / f'chkpnt{iterations}.pth').exists()
    info['stdout_log'] = str(model_dir / 'train_stdout.log')
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', choices=['smoke', 'run'], required=True)
    ap.add_argument('--only', type=str, default='', help='comma-separated arm names')
    args = ap.parse_args()

    iterations = 3 if args.mode == 'smoke' else 1000
    arms = {k: v for k, v in ARMS.items() if not args.only or k in args.only.split(',')}
    if not arms:
        print('[tb2-2] no arms selected', flush=True)
        return 1
    if not MASKS.is_dir():
        print(f'[tb2-2] mask dir missing: {MASKS}', flush=True)
        return 1
    for name, _ in arms.items():
        d = OUT / (f'tb2_2_smoke_{name}' if args.mode == 'smoke' else name)
        d.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env['ROS_HOSTNAME'] = '127.0.0.1'
    env['ROS_MASTER_URI'] = 'http://127.0.0.1:11311'

    summary = {'mode': args.mode, 'iterations': iterations,
               'date': time.strftime('%Y-%m-%d %H:%M:%S'), 'git': git_state(),
               'mask_dir': str(MASKS), 'arms': {}}
    t_all = time.time()
    for name, arm_args in arms.items():
        model_dir = OUT / (f'tb2_2_smoke_{name}' if args.mode == 'smoke' else name)
        cmd = build_cmd(model_dir, iterations, arm_args, smoke=(args.mode == 'smoke'))
        log_path = model_dir / 'train_stdout.log'
        print(f'[tb2-2] === {name} ({args.mode}) ===', flush=True)
        print('[tb2-2] CMD', ' '.join(cmd), flush=True)
        t0 = time.time()
        with open(log_path, 'w') as log:
            r = subprocess.run(cmd, cwd=str(REPO), env=env, stdout=log, stderr=subprocess.STDOUT)
        wall = round(time.time() - t0, 1)
        info = inspect_arm(name, model_dir, iterations)
        info.update({'returncode': r.returncode, 'wall_time_s': wall, 'cmd': cmd})
        summary['arms'][name] = info
        print(f'[tb2-2] {name}: rc={r.returncode} wall={wall}s '
              f'points={info.get("points_first")}->{info.get("points_last")} '
              f'loss_nan={info.get("loss_nan_rows")}', flush=True)
        if r.returncode != 0:
            break
    summary['wall_time_s'] = round(time.time() - t_all, 1)
    summary['all_returncodes_zero'] = all(
        a['returncode'] == 0 for a in summary['arms'].values())

    ref = None
    param_diffs = {}
    for name, info in summary['arms'].items():
        np_params = info.get('non_protection')
        if np_params is None:
            continue
        if ref is None:
            ref = np_params
            ref_arm = name
        else:
            diff = {k: (ref[k], np_params.get(k)) for k in ref if ref[k] != np_params.get(k)}
            param_diffs[f'{ref_arm}_vs_{name}'] = diff
    summary['non_protection_diffs'] = param_diffs

    out_json = OUT / f'tb2_2_{args.mode}_summary.json'
    out_json.write_text(json.dumps(summary, indent=2, default=str))
    print(f'[tb2-2] summary -> {out_json}', flush=True)
    params_ok = not any(param_diffs.values())
    return 0 if summary['all_returncodes_zero'] and params_ok else 1


if __name__ == '__main__':
    sys.exit(main())
