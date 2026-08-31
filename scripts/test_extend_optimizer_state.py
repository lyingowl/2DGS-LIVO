"""T9 regression test (plan.md §7.11.11 T9): extend must not rebuild optimizer state.

Before this fix, GaussianModel.extend_xyz() concatenated the new parameters and
then called training_setup(), which re-created ALL Adam/MaskedAdam state (old
Gaussians lost their exp_avg/exp_avg_sq momentum) and, because the caller passed
plain opt without use_masked_adam, silently flipped MaskedAdam back to Adam on
the first extend.  This test verifies:

  1. bootstrap via create_from_pcd + training_setup(use_masked_adam=True)
  2. run a few optimizer steps so exp_avg is non-zero
  3. call extend_xyz with new points
  4. assert old rows' exp_avg / exp_avg_sq are preserved (not reset)
  5. assert new rows' exp_avg is zero-initialised
  6. assert the optimizer is still a MaskedAdam (class preserved)
  7. assert the LR scheduler object is preserved (continuity), i.e.
     xyz_scheduler_args is the same object and produces the same LR as before
     the extend.

Exit code 0 == pass. Requires CUDA (distCUDA2 in create_from_pcd).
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


def make_args(**overrides):
    args = types.SimpleNamespace(
        percent_dense=0.01,
        position_lr_init=1.6e-4,
        position_lr_final=1.6e-6,
        position_lr_delay_mult=0.01,
        position_lr_max_steps=1000,
        feature_lr=2.5e-3,
        opacity_lr=5e-2,
        scaling_lr=5e-3,
        rotation_lr=1e-3,
        use_masked_adam=False,
    )
    for k, v in overrides.items():
        setattr(args, k, v)
    return args


def main():
    if not torch.cuda.is_available():
        print('SKIP: no CUDA')
        return 0
    torch.manual_seed(0)
    np.random.seed(0)

    n0, n1 = 64, 32
    pts0 = np.random.randn(n0, 3).astype(np.float32) * 0.5
    col0 = np.random.rand(n0, 3).astype(np.float32)
    nrm0 = np.zeros((n0, 3), dtype=np.float32)
    pts1 = np.random.randn(n1, 3).astype(np.float32) * 0.5 + 0.1
    col1 = np.random.rand(n1, 3).astype(np.float32)
    nrm1 = np.zeros((n1, 3), dtype=np.float32)

    g = GaussianModel(sh_degree=3)
    g.create_from_pcd(BasicPointCloud(points=pts0, colors=col0, normals=nrm0), 1.0)

    args = make_args(use_masked_adam=True)
    g.training_setup(args)
    assert isinstance(g.optimizer, MaskedAdam), 'bootstrap optimizer must be MaskedAdam'

    # Run a few steps so the optimizer state is populated (non-zero exp_avg).
    for _ in range(5):
        for name in ('_xyz', '_features_dc', '_features_rest', '_opacity', '_scaling', '_rotation'):
            p = getattr(g, name)
            p.grad = torch.randn_like(p)
        g.optimizer.step()
        g.optimizer.zero_grad(set_to_none=True)

    old_opt = g.optimizer
    old_sched = g.xyz_scheduler_args
    old_xyz = g.get_xyz.detach().clone()

    def state_snapshots():
        snap = {}
        for group in g.optimizer.param_groups:
            p = group['params'][0]
            st = g.optimizer.state.get(p)
            snap[group['name']] = (st['exp_avg'].clone() if st is not None else None,
                                   st['exp_avg_sq'].clone() if st is not None else None)
        return snap

    before = state_snapshots()

    g.extend_xyz(BasicPointCloud(points=pts1, colors=col1, normals=nrm1), 1.0, args)

    after = state_snapshots()

    # 6) optimizer class preserved
    assert isinstance(g.optimizer, MaskedAdam), 'extend flipped optimizer class away from MaskedAdam'
    assert g.optimizer is old_opt, 'extend created a NEW optimizer object'
    print('[t9] optimizer object + class preserved:', type(g.optimizer).__name__)

    # 7) scheduler continuity: same object, same LR output at a future iteration
    assert g.xyz_scheduler_args is old_sched, 'extend re-created the LR scheduler'
    lr_before = old_sched(42)
    lr_after = g.xyz_scheduler_args(42)
    assert abs(lr_before - lr_after) < 1e-12, f'scheduler output changed: {lr_before} vs {lr_after}'
    print(f'[t9] LR scheduler preserved (obj identity + value {lr_after:.3e})')

    # 4) old rows preserved
    for name in ('xyz', 'f_dc', 'f_rest', 'opacity', 'scaling', 'rotation'):
        b_ea, b_sq = before[name]
        a_ea, a_sq = after[name]
        assert b_ea is not None and a_ea is not None, f'{name} missing state'
        old_slice = slice(0, n0)
        assert torch.allclose(a_ea[old_slice], b_ea), f'{name}: old exp_avg was reset'
        assert torch.allclose(a_sq[old_slice], b_sq), f'{name}: old exp_avg_sq was reset'
        assert a_ea.shape[0] == n0 + n1, f'{name}: exp_avg size {a_ea.shape} != {n0}+{n1}'
    print('[t9] old rows exp_avg / exp_avg_sq preserved after extend')

    # 5) new rows zero-initialised
    for name in ('xyz', 'f_dc', 'f_rest', 'opacity', 'scaling', 'rotation'):
        a_ea, a_sq = after[name]
        new_slice = slice(n0, n0 + n1)
        assert torch.count_nonzero(a_ea[new_slice]) == 0, f'{name}: new exp_avg not zero'
        assert torch.count_nonzero(a_sq[new_slice]) == 0, f'{name}: new exp_avg_sq not zero'
    print('[t9] new rows exp_avg / exp_avg_sq are zero-initialised')

    # 2/3) parameter count and geometry grew correctly
    assert g.get_xyz.shape[0] == n0 + n1, 'xyz count mismatch after extend'
    assert g.xyz_gradient_accum.shape[0] == n0 + n1, 'grad accum not extended'
    assert g.denom.shape[0] == n0 + n1, 'denom not extended'
    assert g.max_radii2D.shape[0] == n0 + n1, 'max_radii2D not extended'
    assert torch.allclose(g.get_xyz[:n0], old_xyz), 'old xyz values changed'
    print('[t9] params + densification accumulators extended in place')

    print('[t9] PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
