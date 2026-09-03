"""E-B1 C-B1-2 (plan.md §9.4): D-01 full-window training + 3-way mask extraction.

Protocol (single-model + post-hoc, mirrors t3_run_s3.py / S3_D01_train):
  1. Train ONE model on kf150-299 (150 frames) for 1000 iters, 320x240, seed 0,
     with depth_source=dense_lrru: the LRRU dense depth (C-B1-1) replaces the
     sparse single-frame LiDAR for BOTH the depth-loss supervision and the
     depth dynamic mask (the plan §9.3 "unique variable").
  2. At iter 1000, re-render the 15 annotated frames and extract residual-only
     (quantile 0.7), depth-only (dense-gated), combined (AND) masks.
  3. Record the training log (loss/PSNR/time) as C-B1-2_training_log.csv.

Usage (gs_env, CUDA):
  python scripts/eb1_run_cb12.py
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from t5_run_baseline import REPLAY, CALIB, git_state, gpu_name  # noqa: E402

D01_START = 150
D01_N_FRAMES = 150
SEED = 0
ITERATIONS = 1000
OUT = REPO / 'output/eb1/training/model'
MASKS_DIR = REPO / 'output/eb1/masks'
DENSE_DIR = REPO / 'output/eb1/dense_depth'
LABELS = REPO / 'output/stage3_annotation/frames'
LOG_CSV = REPO / 'output/eb1/C-B1-2_training_log.csv'


def run(cmd, cwd=None, env=None):
    print('CMD', ' '.join(cmd), flush=True)
    return subprocess.run(cmd, cwd=cwd or REPO, env=env)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    MASKS_DIR.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env['ROS_HOSTNAME'] = '127.0.0.1'
    env['ROS_MASTER_URI'] = 'http://127.0.0.1:11311'
    t0 = time.time()

    # ---- step 1: train with LRRU dense depth ----
    train_cmd = [
        'conda', 'run', '--no-capture-output', '-n', 'gs_env', 'python', '-u',
        'train_slam.py',
        '-s', 'dummy', '-m', str(OUT),
        '--calib_yaml', CALIB,
        '--offline_replay_dir', REPLAY,
        '--replay_start_keyframe', str(D01_START),
        '--replay_max_keyframes', str(D01_N_FRAMES),
        '--window_size', str(D01_N_FRAMES),
        '--img_width', '320', '--img_height', '240',
        '--seed', str(SEED), '--iterations', str(ITERATIONS),
        '--test_every', '8',
        '--test_iterations', str(ITERATIONS),
        '--save_iterations', str(ITERATIONS),
        '--checkpoint_iterations', str(ITERATIONS),
        '--depth_source', 'dense_lrru',
        '--dense_depth_dir', str(DENSE_DIR),
        '--dynamic_mask_from_residual', '--dynamic_mask_from_depth',
        '--dynamic_mask_fuse', 'and',
    ]
    r = run(train_cmd, env=env)
    if r.returncode != 0:
        print('[C-B1-2] training failed', r.returncode, flush=True)
        return 1

    # training log: train_slam writes eval_log_full.csv inside the model dir
    src_log = OUT / 'eval_log_full.csv'
    if src_log.exists():
        shutil.copy(src_log, LOG_CSV)
        print('[C-B1-2] training log ->', LOG_CSV, flush=True)

    # ---- step 2: extract masks at iter 1000 (depth gate on dense depth) ----
    r = run([
        'conda', 'run', '--no-capture-output', '-n', 'gs_env', 'python', '-B',
        'scripts/t3_extract_masks.py',
        '--model_dir', str(OUT),
        '--labels', str(LABELS),
        '--out_dir', str(MASKS_DIR),
        '--iteration', str(ITERATIONS),
        '--depth_source', 'dense_lrru',
        '--dense_depth_dir', str(DENSE_DIR),
    ], env=env)
    if r.returncode != 0:
        print('[C-B1-2] mask extraction failed', r.returncode, flush=True)
        return 1

    summary = {
        'script': 'eb1_run_cb12',
        'date': time.strftime('%Y-%m-%d'),
        'train': {'window': f'kf{D01_START}-{D01_START + D01_N_FRAMES - 1}',
                  'seed': SEED, 'iterations': ITERATIONS,
                  'depth_source': 'dense_lrru',
                  'dense_depth_dir': str(DENSE_DIR),
                  'model_dir': str(OUT)},
        'extraction': {'iter': ITERATIONS, 'masks_dir': str(MASKS_DIR)},
        'meta': {'git': git_state(), 'gpu': gpu_name()},
        'wall_time_s': round(time.time() - t0, 1),
    }
    (REPO / 'output/eb1/C-B1-2_run_summary.json').write_text(
        json.dumps(summary, indent=2, default=str))
    print('[C-B1-2] summary -> output/eb1/C-B1-2_run_summary.json', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
