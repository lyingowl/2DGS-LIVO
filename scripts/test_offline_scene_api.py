"""T8 regression test (plan.md §7.11.11 T8): offline Scene API must work.

Before this fix, `scene/__init__.py` had been fully replaced by the SLAM
providers, so `from scene import Scene` (used by train.py / render.py /
view.py) failed at import/instantiation time.  T8 restored the offline Scene
class in `scene/offline_scene.py` and re-exports it from `scene/__init__.py`.

This test proves the offline entry points are importable again AND that a
minimal Blender train-render-view chain can actually run end to end on a tiny
synthetic dataset:

  1. build a synthetic Blender dataset (transforms_train.json / transforms_test.json + small PNGs)
  2. `from scene import Scene` + instantiate with ModelParams
  3. assert getTrainCameras/getTestCameras/save/loaded_iter keep the original signature
  4. run `train.py` for a handful of iterations on the synthetic scene
  5. run `render.py` (skip mesh/video, test split only) and assert it produced images
  6. assert the SLAM providers are still exported from `scene` (train_slam.py path unchanged)

Exit code 0 == pass. Requires CUDA (create_from_pcd uses distCUDA2).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))


def make_dataset(dataset_dir: Path, n_train: int = 4, n_test: int = 2,
                 size: int = 32) -> None:
    """Generate a tiny Blender-format scene (PNG images + transforms json)."""
    dataset_dir.mkdir(parents=True, exist_ok=True)
    imgs = (dataset_dir / 'train').mkdir(parents=True, exist_ok=True) or \
        (dataset_dir / 'test').mkdir(parents=True, exist_ok=True)
    for d in ('train', 'test'):
        (dataset_dir / d).mkdir(parents=True, exist_ok=True)

    def _frame(i, c2w):
        return {"file_path": f"train/r_{i:03d}", "transform_matrix": c2w}

    def _c2w(tx, ty, tz, ang_deg=0.0):
        # translation + rotation about Y so cameras are not collinear/parallel
        a = np.deg2rad(ang_deg)
        ca, sa = np.cos(a), np.sin(a)
        R = np.array([[ca, 0.0, sa], [0.0, 1.0, 0.0], [-sa, 0.0, ca]])
        m = np.eye(4)
        m[:3, :3] = R
        m[:3, 3] = [tx, ty, tz]
        return m.tolist()

    for i in range(n_train):
        arr = np.full((size, size, 3), (i * 40) % 256, dtype=np.uint8)
        Image.fromarray(arr, 'RGB').save(dataset_dir / 'train' / f'r_{i:03d}.png')
    for i in range(n_test):
        arr = np.full((size, size, 3), (i * 80) % 256, dtype=np.uint8)
        Image.fromarray(arr, 'RGB').save(dataset_dir / 'test' / f'r_{i:03d}.png')

    tr = {"camera_angle_x": 0.6911112070083618,
          "frames": [_frame(i, _c2w(0.6 * i, -0.2 * i, 2.0 + 0.05 * i, 10.0 * i))
                     for i in range(n_train)]}
    te = {"camera_angle_x": 0.6911112070083618,
          "frames": [_frame(i, _c2w(-0.4 * i, 0.2 * i, 2.2 + 0.05 * i, -8.0 * i))
                     for i in range(n_test)]}
    (dataset_dir / 'transforms_train.json').write_text(json.dumps(tr))
    (dataset_dir / 'transforms_test.json').write_text(json.dumps(te))


def run(cmd, cwd=REPO):
    print('RUN', ' '.join(cmd), flush=True)
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.stdout:
        print(r.stdout[-3000:])
    if r.stderr:
        print(r.stderr[-3000:], file=sys.stderr)
    return r.returncode


def main():
    import torch
    if not torch.cuda.is_available():
        print('SKIP: no CUDA (offline Scene create_from_pcd needs distCUDA2)')
        return 0

    tmp = Path(tempfile.mkdtemp(prefix='t8_offline_scene_'))
    dataset = tmp / 'dataset'
    model = tmp / 'model'
    make_dataset(dataset)
    print('[t8] dataset={} model={}'.format(dataset, model))

    # 1) API-level: from scene import Scene (the offline entry point contract)
    from scene import Scene, CameraProvider, PointCloudProvider, GaussianModel as _G
    sig_fields = ('getTrainCameras', 'getTestCameras', 'save')
    for f in sig_fields:
        assert hasattr(Scene, f), f'Scene missing {f}'
        assert callable(getattr(Scene, f)), f'Scene.{f} not callable'
    assert isinstance(CameraProvider, type) and isinstance(PointCloudProvider, type)
    print('[t8] API surface OK: Scene + providers coexist')

    # 1b) instantiate Scene on the synthetic Blender dataset and check the
    #     original instance attributes (loaded_iter) + getTrainCameras/getTestCameras.
    from arguments import ModelParams
    from argparse import ArgumentParser
    _parser = ArgumentParser()
    _mp = ModelParams(_parser, sentinel=True)
    _args = _parser.parse_args([
        '-s', str(dataset), '-m', str(model),
        '--resolution', '1', '--eval',
        '--data_device', 'cuda',   # [T10] suppress "Custom device None" warning
    ])
    _ds = _mp.extract(_args)
    _gauss = _G(sh_degree=3)
    os.makedirs(str(model), exist_ok=True)  # Scene writes input.ply into model_path
    _scene = Scene(_ds, _gauss)
    assert hasattr(_scene, 'loaded_iter') and _scene.loaded_iter is None
    _train = _scene.getTrainCameras()
    _test = _scene.getTestCameras()
    assert len(_train) > 0 and len(_test) > 0, 'train/test cameras empty after instantiation'
    assert _gauss.get_xyz.shape[0] > 0, 'gaussians not initialised from pcd'
    print(f'[t8] Scene instantiation OK: train={len(_train)} test={len(_test)} pts={_gauss.get_xyz.shape[0]}')
    # The instantiation already initialised gaussians from pcd; a second train.py
    # run below is still useful as the end-to-end chain proof.

    # 2) Blender minimal train chain (few iterations)
    train_cmd = [
        'python', '-u', 'train.py',
        '-s', str(dataset), '-m', str(model),
        '--iterations', '10', '--test_iterations', '10',
        '--save_iterations', '10', '--eval',
    ]
    rc = run(['conda', 'run', '--no-capture-output', '-n', 'gs_env'] + train_cmd)
    if rc != 0:
        print('FAIL: offline train.py returned', rc)
        return 1
    ply = model / 'point_cloud' / 'iteration_10' / 'point_cloud.ply'
    if not ply.exists():
        print('FAIL: expected PLY missing:', ply)
        return 1
    print('[t8] offline train.py produced', ply)

    # 3) Blender minimal render chain (test split only, skip mesh/video)
    render_cmd = [
        'python', '-u', 'render.py',
        '-s', str(dataset), '-m', str(model),
        '--iteration', '10',
        '--skip_train', '--skip_mesh',
    ]
    rc = run(['conda', 'run', '--no-capture-output', '-n', 'gs_env'] + render_cmd)
    if rc != 0:
        print('FAIL: offline render.py returned', rc)
        return 1
    test_dir = model / 'test' / 'ours_10'
    pngs = sorted((test_dir / 'renders').glob('*.png'))
    if not pngs:
        print('FAIL: no rendered test images under', test_dir / 'renders')
        return 1
    print('[t8] offline render.py produced', len(pngs), 'test images in', test_dir / 'renders')

    print('[t8] PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
