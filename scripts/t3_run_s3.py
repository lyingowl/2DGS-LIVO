"""T3-4 (plan.md §9.5): run S3.1/S3.2/S3.3 mask ablations on the D-01 slice.

Protocol (user-confirmed 2026-09-01, single-model + post-hoc extraction):
  1. Train ONE model on the D-01 slice (kf150-299, 150 frames) with the frozen
     S1.1 CLI (1000 iters, 320x240, seed 0).  Funnel flags are observation-only
     in stage 3 (no --exclude_dynamic_from_rgb_loss), so enabling them does not
     change training numerics.
  2. At iter 1000, render every user-annotated frame and extract residual-only,
     depth-only, and combined (AND) masks with the exact training-time functions
     (scripts/t3_extract_masks.py).
  3. Evaluate each mask family against the labelme reference (scripts/t3_eval_mask.py)
     -> precision/recall/F1 per frame and pooled.

Outputs (plan §9.6):
  output/S3_D01_train/            model dir (checkpoint)
  output/stage3_eval/s3_masks/{residual,depth,combined}/kf*.png
  output/stage3_eval/s3_1_residual_only.json   # t3_eval_mask output
  output/stage3_eval/s3_2_depth_only.json
  output/stage3_eval/s3_3_combined.json
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from t5_run_baseline import REPO as T5_REPO, REPLAY, CALIB, git_state, gpu_name

D01_START = 150
D01_N_FRAMES = 150          # kf150-299
SEED = 0
ITERATIONS = 1000
OUT = REPO / 'output/S3_D01_train'
EVAL_DIR = REPO / 'output/stage3_eval'
LABELS = REPO / 'output/stage3_annotation/frames'


def run(cmd, cwd=None, env=None):
    print('CMD', ' '.join(cmd), flush=True)
    return subprocess.run(cmd, cwd=cwd or REPO, env=env)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env['ROS_HOSTNAME'] = '127.0.0.1'
    env['ROS_MASTER_URI'] = 'http://127.0.0.1:11311'

    t0 = time.time()
    # ---- step 1: train on D-01 slice ----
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
        '--test_iterations', '1000',
        '--save_iterations', '1000',
        '--checkpoint_iterations', '1000',
        # funnel flags are observation-only here (no loss exclusion)
        '--dynamic_mask_from_residual', '--dynamic_mask_from_depth',
        '--dynamic_mask_fuse', 'and',
    ]
    r = run(train_cmd, env=env)
    if r.returncode != 0:
        print('[t3-4] training failed', r.returncode, flush=True)
        return 1

    # ---- step 2: extract masks at iter 1000 ----
    masks_dir = EVAL_DIR / 's3_masks'
    r = run([
        'conda', 'run', '--no-capture-output', '-n', 'gs_env', 'python', '-B',
        'scripts/t3_extract_masks.py',
        '--model_dir', str(OUT),
        '--labels', str(LABELS),
        '--out_dir', str(masks_dir),
        '--iteration', '1000',
    ], env=env)
    if r.returncode != 0:
        print('[t3-4] mask extraction failed', r.returncode, flush=True)
        return 1

    # ---- step 3: evaluate each ablation ----
    results = {}
    for sub, out_json in [
        ('residual', 's3_1_residual_only.json'),
        ('depth', 's3_2_depth_only.json'),
        ('combined', 's3_3_combined.json'),
    ]:
        r = run([
            'conda', 'run', '-n', 'gs_env', 'python', '-B',
            'scripts/t3_eval_mask.py',
            '--pred_dir', str(masks_dir / sub),
            '--labels', str(LABELS),
            '--out', str(EVAL_DIR / out_json),
        ], env=env)
        results[sub] = str(EVAL_DIR / out_json)

    summary = {
        'script': 't3_run_s3',
        'date': time.strftime('%Y-%m-%d'),
        'train': {'window': f'kf{D01_START}-{D01_START + D01_N_FRAMES - 1}',
                  'seed': SEED, 'iterations': ITERATIONS, 'model_dir': str(OUT)},
        'extraction': {'iter': 1000, 'masks_dir': str(masks_dir)},
        'eval_json': results,
        'meta': {'git': git_state(), 'gpu': gpu_name()},
        'wall_time_s': round(time.time() - t0, 1),
    }
    (EVAL_DIR / 's3_run_summary.json').write_text(json.dumps(summary, indent=2, default=str))
    print('[t3-4] summary:', (EVAL_DIR / 's3_run_summary.json'), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
