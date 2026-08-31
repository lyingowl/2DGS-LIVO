"""R3a regression test (plan.md §8.0 R3a, blocking §8.1): online extend lifecycle.

T9 (`test_extend_optimizer_state.py`) only verified a SINGLE synthetic 64→96 point
extend.  Stage-2 sliding-window training calls `PointCloudProvider._extend()` many
times while the map keeps growing, so this test simulates >=10 extend rounds on
synthetic data (no ROS) and verifies the optimizer/accumulator state survives
multi-round growth:

  (a) after EACH round, every OLD Gaussian's exp_avg / exp_avg_sq is unchanged
      (row-by-row comparison against the pre-round snapshot)
  (b) after EACH round, every NEW Gaussian's exp_avg / exp_avg_sq is zero
  (c) xyz_gradient_accum / denom / max_radii2D grow correctly every round:
      shape increases by n_new, old rows' values are unchanged, new rows are zero
  (d) after every round, the total number of optimizer state parameter rows
      (per parameter group, exp_avg leading dim) strictly equals
      gaussians.get_xyz.shape[0]

Exit code 0 == PASS. Requires CUDA (distCUDA2 in create_from_pcd / extend_xyz).
"""
import sys
import types
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scene.dataset_readers import BasicPointCloud  # noqa: E402
from scene.gaussian_model import GaussianModel  # noqa: E402
from scene.masked_adam import MaskedAdam  # noqa: E402

N_ROUNDS = 12          # >= 10 required by §8.0 R3a
N0 = 64                # bootstrap size
N_PER_ROUND = 16       # points added per extend round
ROUNDS_BEFORE_STEP = 6  # rounds after which we run a real optimizer.step to
                        # make the "old rows unchanged" check non-trivial


def make_args(**overrides):
    args = types.SimpleNamespace(
        percent_dense=0.01,
        position_lr_init=1.6e-4,
        position_lr_final=1.6e-6,
        position_lr_delay_mult=0.01,
        position_lr_max_steps=3000,
        feature_lr=2.5e-3,
        opacity_lr=5e-2,
        scaling_lr=5e-3,
        rotation_lr=1e-3,
        use_masked_adam=True,
    )
    for k, v in overrides.items():
        setattr(args, k, v)
    return args


def state_snapshots(g):
    """Return per-group (exp_avg, exp_avg_sq) clones keyed by group name."""
    snap = {}
    for group in g.optimizer.param_groups:
        p = group['params'][0]
        st = g.optimizer.state.get(p)
        snap[group['name']] = (st['exp_avg'].clone() if st is not None else None,
                               st['exp_avg_sq'].clone() if st is not None else None)
    return snap


def optimizer_total_rows(g):
    """Per-group exp_avg leading dim; every point-param group must equal xyz count."""
    rows = {}
    for group in g.optimizer.param_groups:
        p = group['params'][0]
        st = g.optimizer.state.get(p)
        if st is not None:
            rows[group['name']] = st['exp_avg'].shape[0]
    return rows


def main():
    if not torch.cuda.is_available():
        print('SKIP: no CUDA')
        return 0
    torch.manual_seed(0)
    np.random.seed(0)

    # Bootstrap.
    pts0 = np.random.randn(N0, 3).astype(np.float32) * 0.5
    col0 = np.random.rand(N0, 3).astype(np.float32)
    nrm0 = np.zeros((N0, 3), dtype=np.float32)
    g = GaussianModel(sh_degree=3)
    g.create_from_pcd(BasicPointCloud(points=pts0, colors=col0, normals=nrm0), 1.0)
    args = make_args()
    g.training_setup(args)
    assert isinstance(g.optimizer, MaskedAdam), 'bootstrap optimizer must be MaskedAdam'

    # Populate non-trivial optimizer state for the initial points.
    for _ in range(3):
        for name in ('_xyz', '_features_dc', '_features_rest', '_opacity', '_scaling', '_rotation'):
            getattr(g, name).grad = torch.randn_like(getattr(g, name))
        g.optimizer.step()
        g.optimizer.zero_grad(set_to_none=True)

    # Non-trivial accumulator values for the initial points.
    g.xyz_gradient_accum[:] = torch.randn_like(g.xyz_gradient_accum)
    g.denom[:] = torch.rand_like(g.denom) + 1.0
    g.max_radii2D[:] = torch.rand_like(g.max_radii2D) * 5.0

    expected_total = N0
    for rnd in range(1, N_ROUNDS + 1):
        pre_pts = g.get_xyz.shape[0]
        # Snapshot old rows before this round's extend.
        pre_opt = state_snapshots(g)
        pre_accum = g.xyz_gradient_accum.detach().clone()
        pre_denom = g.denom.detach().clone()
        pre_radii = g.max_radii2D.detach().clone()

        # New points spatially offset so they are genuinely novel.
        offset = np.array([0.0, 0.0, 0.15 * rnd], dtype=np.float32)
        pts_new = (np.random.randn(N_PER_ROUND, 3).astype(np.float32) * 0.3 + offset)
        col_new = np.random.rand(N_PER_ROUND, 3).astype(np.float32)
        nrm_new = np.zeros((N_PER_ROUND, 3), dtype=np.float32)
        g.extend_xyz(BasicPointCloud(points=pts_new, colors=col_new, normals=nrm_new), 1.0, args)

        new_total = g.get_xyz.shape[0]
        assert new_total == pre_pts + N_PER_ROUND, \
            f'round {rnd}: xyz {pre_pts} -> {new_total}, expected +{N_PER_ROUND}'
        expected_total += N_PER_ROUND
        assert new_total == expected_total, f'round {rnd}: total {new_total} != {expected_total}'

        # (d) every point-param group's optimizer rows == get_xyz rows.
        opt_rows = optimizer_total_rows(g)
        for grp, rows in opt_rows.items():
            assert rows == new_total, \
                f'round {rnd}: optimizer group {grp} rows {rows} != xyz rows {new_total}'

        # (a) old rows' exp_avg / exp_avg_sq unchanged.
        post_opt = state_snapshots(g)
        for name in ('xyz', 'f_dc', 'f_rest', 'opacity', 'scaling', 'rotation'):
            b_ea, b_sq = pre_opt[name]
            a_ea, a_sq = post_opt[name]
            assert b_ea is not None and a_ea is not None, f'{name} missing state round {rnd}'
            old = slice(0, pre_pts)
            assert a_ea.shape[0] == new_total, f'{name} round {rnd}: size {a_ea.shape[0]} != {new_total}'
            assert torch.equal(a_ea[old], b_ea), \
                f'round {rnd} {name}: OLD exp_avg changed'
            assert torch.equal(a_sq[old], b_sq), \
                f'round {rnd} {name}: OLD exp_avg_sq changed'

        # (b) new rows zero-initialised.
        for name in ('xyz', 'f_dc', 'f_rest', 'opacity', 'scaling', 'rotation'):
            a_ea, a_sq = post_opt[name]
            new = slice(pre_pts, new_total)
            assert torch.count_nonzero(a_ea[new]) == 0, \
                f'round {rnd} {name}: NEW exp_avg not zero'
            assert torch.count_nonzero(a_sq[new]) == 0, \
                f'round {rnd} {name}: NEW exp_avg_sq not zero'

        # (c) accumulators grow: old rows unchanged, new rows zero, shape +n_new.
        assert g.xyz_gradient_accum.shape[0] == new_total, f'round {rnd}: accum shape'
        assert g.denom.shape[0] == new_total, f'round {rnd}: denom shape'
        assert g.max_radii2D.shape[0] == new_total, f'round {rnd}: radii shape'
        assert torch.equal(g.xyz_gradient_accum[:pre_pts], pre_accum), \
            f'round {rnd}: OLD xyz_gradient_accum changed'
        assert torch.equal(g.denom[:pre_pts], pre_denom), \
            f'round {rnd}: OLD denom changed'
        assert torch.equal(g.max_radii2D[:pre_pts], pre_radii), \
            f'round {rnd}: OLD max_radii2D changed'
        assert torch.count_nonzero(g.xyz_gradient_accum[pre_pts:]) == 0, \
            f'round {rnd}: NEW accum not zero'
        assert torch.count_nonzero(g.denom[pre_pts:]) == 0, \
            f'round {rnd}: NEW denom not zero'
        assert torch.count_nonzero(g.max_radii2D[pre_pts:]) == 0, \
            f'round {rnd}: NEW radii not zero'

        # Interleave real optimizer steps so old rows carry momentum for the
        # next round's "unchanged" assertion (non-trivial stress).
        if rnd >= ROUNDS_BEFORE_STEP:
            for name in ('_xyz', '_features_dc', '_features_rest', '_opacity', '_scaling', '_rotation'):
                getattr(g, name).grad = torch.randn_like(getattr(g, name))
            g.optimizer.step()
            g.optimizer.zero_grad(set_to_none=True)

        print(f'[r3a] round {rnd:2d}: {pre_pts} -> {new_total} pts, '
              f'opt_rows={opt_rows["xyz"]} ok')

    assert g.get_xyz.shape[0] == N0 + N_ROUNDS * N_PER_ROUND
    print(f'[r3a] PASS: {N_ROUNDS} extend rounds, final {g.get_xyz.shape[0]} pts, '
          f'optimizer rows == {optimizer_total_rows(g)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
