"""C-Y3 (plan.md §13.3, S3-Y1): run S3.1-Y/S3.2-Y/S3.3-Y ablation with
multiframe-integrated depth.

This closes the §13.5 delivery gap flagged for S3-Y1 (the original run was
executed step-by-step via t3_extract_masks.py + t3_eval_mask.py without a
single orchestrator).  Protocol identical to the executed S3-Y1 run:
  - reuse the existing D-01 model (output/S3_D01_train, iter1000, seed0) --
    depth source is observation-only in stage 3, so no re-training is needed;
  - extract residual/depth/combined masks with --depth_source
    multiframe_integrated (window 3.0 s);
  - evaluate each against the labelme reference (t3_eval_mask.py, pooled 15).

Outputs (plan §13.3):
  output/stage3_eval_y/s3_1y_residual.json
  output/stage3_eval_y/s3_2y_depth.json
  output/stage3_eval_y/s3_3y_combined.json
  output/stage3_eval_y/s3_y_run_summary.json
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from t5_run_baseline import REPLAY, git_state, gpu_name  # noqa: E402

MODEL = REPO / 'output/S3_D01_train'
EVAL_DIR = REPO / 'output/stage3_eval_y'
LABELS = REPO / 'output/stage3_annotation/frames'


def run(cmd, env=None):
    print('CMD', ' '.join(cmd), flush=True)
    return subprocess.run(cmd, cwd=REPO, env=env)


def main():
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env['ROS_HOSTNAME'] = '127.0.0.1'
    env['ROS_MASTER_URI'] = 'http://127.0.0.1:11311'
    t0 = time.time()

    masks_dir = EVAL_DIR / 's3_masks_mf'
    r = run([
        'conda', 'run', '--no-capture-output', '-n', 'gs_env', 'python', '-B',
        'scripts/t3_extract_masks.py',
        '--model_dir', str(MODEL),
        '--labels', str(LABELS),
        '--out_dir', str(masks_dir),
        '--iteration', '1000',
        '--depth_source', 'multiframe_integrated',
        '--integration_window_sec', '3.0',
    ], env=env)
    if r.returncode != 0:
        print('[t3-run-s3y] mask extraction failed', r.returncode, flush=True)
        return 1

    results = {}
    for sub, out_json in [
        ('residual', 's3_1y_residual.json'),
        ('depth', 's3_2y_depth.json'),
        ('combined', 's3_3y_combined.json'),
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
        'script': 't3_run_s3y',
        'date': time.strftime('%Y-%m-%d'),
        'model': str(MODEL),
        'depth_source': 'multiframe_integrated',
        'integration': {'window_sec': 3.0},
        'eval_json': results,
        'meta': {'git': git_state(), 'gpu': gpu_name()},
        'wall_time_s': round(time.time() - t0, 1),
    }
    (EVAL_DIR / 's3_y_run_summary.json').write_text(json.dumps(summary, indent=2, default=str))
    print('[t3-run-s3y] summary:', (EVAL_DIR / 's3_y_run_summary.json'), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
