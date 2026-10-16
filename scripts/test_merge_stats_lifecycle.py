#!/usr/bin/env python3
"""T-M2 (plan.md 12.8.23.2) statistics-lifecycle gates.

Two defects were independently confirmed in the code (plan 12.8.22.1):

1. ``densify_and_prune()`` runs clone/split first, and each of them calls
   ``densification_postfix()``, which zeroes ``xyz_gradient_accum`` and ``denom``.
   The merge that runs right afterwards then reads those statistics and sees all
   zeros, so "only merge low-gradient groups" filters nothing at all.
2. The same postfix zeroes ``max_radii2D``, and the screen-size prune builds its
   mask from it afterwards, so the screen category can never fire.  This is why
   T-OR-2 measured ``n_prune_screen == 0`` in every run: the "size prune" was only
   ever the world-scale category.

Both fixes sit behind their own switch, both default to OFF, and this file checks
them separately because enabling the screen prune adds a pruning source.

Run with (torch + CUDA):

    python3 scripts/test_merge_stats_lifecycle.py
"""

import argparse
import sys
import types
from pathlib import Path

import numpy as np
import torch

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

if 'simple_knn' not in sys.modules:
    simple_knn_pkg = types.ModuleType('simple_knn')
    simple_knn_c = types.ModuleType('simple_knn._C')
    simple_knn_c.distCUDA2 = lambda x: torch.ones(x.shape[0], device=x.device)
    simple_knn_pkg._C = simple_knn_c
    sys.modules['simple_knn'] = simple_knn_pkg
    sys.modules['simple_knn._C'] = simple_knn_c

from arguments import OptimizationParams  # noqa: E402
from scene.gaussian_model import GaussianModel  # noqa: E402
from scene.dataset_readers import BasicPointCloud  # noqa: E402

VOXEL = 0.02
GRAD_THRESHOLD = 1e-3
failures = []


def check(name, condition, detail=''):
    print('[%s] %s%s' % ('PASS' if condition else 'FAIL', name,
                         '' if not detail else ' -- %s' % detail))
    if not condition:
        failures.append(name)


def opt_args(merge_gate=False, radii_gate=False):
    """Real OptimizationParams defaults, so no lr-schedule field can go missing."""
    parser = argparse.ArgumentParser()
    OptimizationParams(parser)
    args = parser.parse_args([])
    args.merge_pre_densify_stats = merge_gate
    args.screen_prune_pre_densify_radii = radii_gate
    return args


def build_model(n_per_group=3, merge_gate=False, radii_gate=False):
    """Three voxel groups: high-gradient, never-observed, and genuinely low-gradient.

    Group order is fixed: rows [0:3] high gradient, [3:6] zero observations,
    [6:9] low gradient with observations.
    """
    xyz = []
    for g in range(3):
        base = np.array([g * 1.0, 0.0, 0.0], dtype=np.float32)
        for i in range(n_per_group):
            xyz.append(base + np.array([i * 0.002, 0.0, 0.0], dtype=np.float32))
    xyz = np.stack(xyz)
    colors = np.tile(np.array([[0.5, 0.4, 0.3]], dtype=np.float32), (xyz.shape[0], 1))
    normals = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (xyz.shape[0], 1))
    model = GaussianModel(sh_degree=0)
    model.create_from_pcd(BasicPointCloud(xyz, colors, normals), spatial_lr_scale=1.0)
    model.training_setup(opt_args(merge_gate, radii_gate))
    n = xyz.shape[0]
    # What densification left behind: cleared statistics (the real post-densify state).
    model.xyz_gradient_accum = torch.zeros((n, 1), device='cuda')
    model.denom = torch.zeros((n, 1), device='cuda')
    model.max_radii2D = torch.zeros(n, device='cuda')
    # The statistics as they were BEFORE densification, kept by the T-M2 buffers.
    accum = torch.zeros((n, 1), device='cuda')
    denom = torch.zeros((n, 1), device='cuda')
    accum[0:n_per_group] = GRAD_THRESHOLD * 100.0   # group 0: high gradient
    denom[0:n_per_group] = 10.0
    denom[2 * n_per_group:] = 10.0                  # group 2: observed, low gradient
    model.merge_grad_accum = accum if merge_gate else None
    model.merge_grad_denom = denom if merge_gate else None
    return model, accum, denom


def merge_and_count(model, n_before):
    model.merge_close_points(voxel_size=VOXEL, grad_threshold=GRAD_THRESHOLD,
                             min_group_points=2, radius_scale=1.5,
                             max_spread_ratio=1.5, reset_momentum=False,
                             visible_mask=None)
    return n_before - model.get_xyz.shape[0]


def test_gate_a_off_reproduces_defect():
    """Without the gate every group merges, including the high-gradient one.

    Each 3-point group collapses to a single representative, so 9 -> 3 means all
    three groups merged; the high-gradient group is gone, which is the defect.
    """
    model, _, _ = build_model(merge_gate=False)
    merge_and_count(model, model.get_xyz.shape[0])
    check('U1-off gate OFF merges every group including the high-gradient one',
          model.get_xyz.shape[0] == 3,
          'survivors=%d (3 expected: one representative per group)'
          % model.get_xyz.shape[0])


def test_gate_a_rejects_high_gradient():
    """U1: with the gate on, a group whose pre-densification gradient is high stays."""
    model, _, _ = build_model(merge_gate=True)
    n_before = model.get_xyz.shape[0]
    n_group = 3
    merge_and_count(model, n_before)
    survivors = model.get_xyz.shape[0]
    # Expected: high-gradient group untouched (3) + unobserved group untouched (3)
    # + low-gradient group merged to 1 representative = 7.
    check('U1 gate ON rejects the high-gradient group',
          survivors == 2 * n_group + 1,
          'survivors=%d, expected %d (only the low-gradient group merges)'
          % (survivors, 2 * n_group + 1))


def test_gate_b_rejects_unobserved():
    """U2: denom == 0 means never observed, which is not evidence of stability."""
    model, _, _ = build_model(merge_gate=True)
    n_group = 3
    merge_and_count(model, model.get_xyz.shape[0])
    check('U2 gate ON refuses to merge the never-observed group',
          model.get_xyz.shape[0] == 2 * n_group + 1,
          'survivors=%d; the unobserved group must survive unmerged'
          % model.get_xyz.shape[0])


def test_gate_b_off_merges_unobserved():
    model, _, _ = build_model(merge_gate=False)
    merge_and_count(model, model.get_xyz.shape[0])
    check('U2-off gate OFF merges even never-observed groups',
          model.get_xyz.shape[0] == 3, 'survivors=%d' % model.get_xyz.shape[0])


def test_statistics_length_consistency():
    """U3: every parallel buffer keeps the point-set length across mutations."""
    model, _, _ = build_model(merge_gate=True, radii_gate=True)
    n = model.get_xyz.shape[0]
    with torch.no_grad():
        # Real gradients and real scales so clone AND split both actually run.
        model.xyz_gradient_accum = torch.full((n, 1), 1.0, device='cuda')
        model.denom = torch.full((n, 1), 10.0, device='cuda')
        model.max_radii2D = torch.zeros(n, device='cuda')
        model.max_radii2D[0] = 500.0
        scales = model.get_scaling.clone()
        scales[0] = torch.tensor([0.5, 0.5], device='cuda')      # big -> split
        model._scaling[0] = model.scaling_inverse_activation(scales[0])
        model.merge_grad_accum = torch.full((n, 1), 1e-5, device='cuda')
        model.merge_grad_denom = torch.full((n, 1), 5.0, device='cuda')

    model.densify_and_prune(max_grad=1e-6, min_opacity=0.0, extent=1e6,
                            max_screen_size=None)
    lengths = {
        'xyz': model.get_xyz.shape[0],
        'accum': model.xyz_gradient_accum.shape[0],
        'denom': model.denom.shape[0],
        'radii': model.max_radii2D.shape[0],
        'merge_accum': model.merge_grad_accum.shape[0],
        'merge_denom': model.merge_grad_denom.shape[0],
    }
    check('U3 statistics lengths all match the point count after clone+split',
          len(set(lengths.values())) == 1, str(lengths))
    check('U3 clone/split actually grew the point set',
          lengths['xyz'] > n, '%d -> %d' % (n, lengths['xyz']))

    # Map extension must keep the buffers aligned too.
    extra = BasicPointCloud(
        np.random.RandomState(0).uniform(-1, 1, (7, 3)).astype(np.float32),
        np.tile(np.array([[0.5, 0.4, 0.3]], dtype=np.float32), (7, 1)),
        np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (7, 1)))
    model.extend_xyz(extra, 1.0, opt_args(True, True))
    n_after = model.get_xyz.shape[0]
    check('U3 merge statistics stay aligned after extend_xyz',
          model.merge_grad_accum.shape[0] == n_after
          and model.merge_grad_denom.shape[0] == n_after,
          'points=%d accum=%d' % (n_after, model.merge_grad_accum.shape[0]))
    check('U3 extended points enter the merge statistics unobserved (denom 0)',
          float(model.merge_grad_denom[-7:].sum()) == 0.0)

    # And pruning.
    keep = torch.zeros(n_after, dtype=torch.bool, device='cuda')
    keep[:3] = True
    model.prune_points(keep)
    n_pruned = model.get_xyz.shape[0]
    check('U3 merge statistics stay aligned after prune_points',
          model.merge_grad_accum.shape[0] == n_pruned
          and model.merge_grad_denom.shape[0] == n_pruned,
          'points=%d accum=%d' % (n_pruned, model.merge_grad_accum.shape[0]))


def test_screen_prune_gate():
    """Gate B: the screen category fires on pre-clear radii, and stays dead without it."""
    # Gate OFF: max_radii2D is cleared by clone/split before the mask is built.
    model_off, _, _ = build_model(merge_gate=False, radii_gate=False)
    n = model_off.get_xyz.shape[0]
    radii = torch.full((n,), 500.0, device='cuda')
    model_off.max_radii2D = radii
    stats_off = model_off.densify_and_prune(max_grad=1e-9, min_opacity=0.0, extent=1.0,
                                            max_screen_size=20)
    check('B-off screen prune reads cleared radii and never fires (the defect)',
          stats_off['n_prune_screen'] == 0,
          'n_prune_screen=%d with all radii at 500' % stats_off['n_prune_screen'])

    # Gate ON: same starting state, snapshot taken before the clear.
    model_on, _, _ = build_model(merge_gate=False, radii_gate=True)
    n = model_on.get_xyz.shape[0]
    model_on.max_radii2D = torch.full((n,), 500.0, device='cuda')
    stats_on = model_on.densify_and_prune(max_grad=1e-9, min_opacity=0.0, extent=1.0,
                                          max_screen_size=20)
    check('B-on screen prune fires on the pre-densification snapshot',
          stats_on['n_prune_screen'] > 0,
          'n_prune_screen=%d' % stats_on['n_prune_screen'])
    check('B-on snapshot is released after the cycle',
          model_on.prune_radii is None, repr(model_on.prune_radii))
    check('B-on leaves max_radii2D cleared as before',
          float(model_on.max_radii2D.max()) == 0.0 if model_on.max_radii2D.numel() else True)


def test_stale_visible_mask_raises():
    """U4: the FOV merge gets a pre-densification visibility mask; a stale length must fail loudly."""
    model, _, _ = build_model(merge_gate=True)
    n = model.get_xyz.shape[0]
    stale = torch.zeros(n + 5, dtype=torch.bool, device='cuda')
    stale[:n] = True
    try:
        model.merge_close_points_FOV(voxel_size=VOXEL, grad_threshold=GRAD_THRESHOLD,
                                     min_group_points=2, radius_scale=1.5,
                                     max_spread_ratio=1.5, reset_momentum=False,
                                     visible_mask=stale)
    except RuntimeError as exc:
        check('U4 stale visible_mask raises instead of indexing wrong points',
                'visible_mask' in str(exc), str(exc)[:120])
        return
    check('U4 stale visible_mask raises instead of indexing wrong points', False,
          'no exception raised')


def test_gates_off_leaves_new_buffers_unused():
    """U5: with both gates OFF nothing new is allocated, so behaviour cannot drift."""
    model, _, _ = build_model(merge_gate=False, radii_gate=False)
    check('U5 merge buffers stay None with the gate OFF',
          model.merge_grad_accum is None and model.merge_grad_denom is None)
    n = model.get_xyz.shape[0]
    model.max_radii2D = torch.full((n,), 500.0, device='cuda')
    model.densify_and_prune(max_grad=1e-9, min_opacity=0.0, extent=1.0, max_screen_size=20)
    check('U5 prune_radii stays None with the gate OFF', model.prune_radii is None)
    check('U5 densify_and_prune still returns the legacy accounting keys',
          set(model.densify_and_prune(max_grad=1e-9, min_opacity=0.0, extent=1.0,
                                      max_screen_size=None).keys()) >=
          {'n_before', 'n_clone', 'n_split', 'n_prune_opacity', 'n_prune_screen',
           'n_prune_world', 'n_prune_union', 'n_after'})


def main():
    if not torch.cuda.is_available():
        print('CUDA is required: densification_postfix allocates on cuda directly.')
        return 1
    for test in [test_gate_a_off_reproduces_defect,
                 test_gate_a_rejects_high_gradient,
                 test_gate_b_rejects_unobserved,
                 test_gate_b_off_merges_unobserved,
                 test_statistics_length_consistency,
                 test_screen_prune_gate,
                 test_stale_visible_mask_raises,
                 test_gates_off_leaves_new_buffers_unused]:
        try:
            test()
        except Exception as exc:
            import traceback
            traceback.print_exc()
            check('%s raised' % test.__name__, False, repr(exc))
    print('\n%d check(s) failed.' % len(failures))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
