"""Regression test for GaussianModel._merge_close_points_impl vectorization.

Context: the merge routine used to run a Python `for g in range(n_groups)`
loop over voxel groups, and several per-group branches (`spread > ...`,
`grad_mean > ...`) forced a GPU->CPU sync via boolean-tensor branching. With
--use_fov_merge scoping merges to only the visible subset this still measured
multi-second stalls (up to ~11.5s) in real offline-replay training runs,
because merge groups still numbered in the thousands. `_merge_close_points_impl`
was rewritten to use `scatter_reduce_` and do zero per-group Python work on the
common path (normal_consistency_threshold == 0, the default).

This script re-implements the OLD loop-based semantics verbatim as a reference
and compares it against the ACTUAL shipped implementation in
scene/gaussian_model.py (called unbound-method-style on a duck-typed fake
`self`, so this exercises the real code, not a re-derivation of it) across
randomized configs and edge cases. Run with:

    python3 scripts/test_merge_vectorized.py

Requires the gs_env conda environment (torch + CUDA). CPU-only machines will
still run correctly but slower; the test does not require simple_knn/diff-
surfel-rasterization, so scene.gaussian_model's distCUDA2 import is stubbed
out below rather than requiring the compiled CUDA extension to be importable.
"""

import sys
import types
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

# scene.gaussian_model imports simple_knn._C at module load time purely for
# create_from_pcd's distCUDA2 call, which this test never exercises. Stub it
# out so the test does not require the compiled extension to be importable.
if 'simple_knn' not in sys.modules:
    simple_knn_pkg = types.ModuleType('simple_knn')
    simple_knn_c = types.ModuleType('simple_knn._C')
    simple_knn_c.distCUDA2 = lambda x: torch.ones(x.shape[0], device=x.device)
    simple_knn_pkg._C = simple_knn_c
    sys.modules['simple_knn'] = simple_knn_pkg
    sys.modules['simple_knn._C'] = simple_knn_c

from scene.gaussian_model import GaussianModel  # noqa: E402


def _device():
    return torch.device('cuda' if torch.cuda.is_available() else 'cpu')


def _reference_merge_old(self, candidate_idx, voxel_size, grad_threshold, min_group_points,
                          radius_scale, max_spread_ratio, reset_momentum, debug,
                          normal_consistency_threshold, avg_attributes):
    """Verbatim reimplementation of the pre-vectorization loop-based logic.

    Kept deliberately unchanged from the original code (not a re-derivation)
    so this is a real regression oracle, not a test that encodes the same
    assumptions as the new implementation.
    """
    if candidate_idx.numel() == 0:
        return None
    xyz = self.get_xyz
    n_total = xyz.shape[0]
    cand_xyz = xyz[candidate_idx]
    voxel_coords = torch.floor(cand_xyz / voxel_size).to(torch.int64)
    _, inverse = torch.unique(voxel_coords, dim=0, return_inverse=True)
    n_groups = int(inverse.max().item()) + 1 if inverse.numel() > 0 else 0
    grads = self.xyz_gradient_accum / torch.clamp_min(self.denom, 1)
    grads[grads.isnan()] = 0.0
    grads = grads.squeeze(-1)
    cand_grad = grads[candidate_idx]
    scaling = self.get_scaling
    rotation = self._rotation
    opacity = self.get_opacity
    f_dc = self._features_dc
    f_rest = self._features_rest
    new_xyz_list, new_scaling_list, new_rotation_list = [], [], []
    new_opacity_list, new_fdc_list, new_frest_list = [], [], []
    remove_local_mask = torch.zeros(candidate_idx.shape[0], dtype=torch.bool, device=xyz.device)
    for g in range(n_groups):
        group_local_idx = torch.nonzero(inverse == g, as_tuple=False).squeeze(-1)
        group_size = int(group_local_idx.shape[0])
        if group_size < min_group_points:
            continue
        group_global_idx = candidate_idx[group_local_idx]
        group_xyz = xyz[group_global_idx]
        centroid = group_xyz.mean(dim=0)
        spread = torch.norm(group_xyz - centroid, dim=-1).max()
        if spread > max_spread_ratio * voxel_size:
            continue
        if grad_threshold is not None and grad_threshold > 0:
            if cand_grad[group_local_idx].mean() > grad_threshold:
                continue
        if normal_consistency_threshold > 0:
            normals_group = self._rotation_to_normals(rotation[group_global_idx])
            if not self._merge_group_normal_consistent(normals_group, normal_consistency_threshold):
                continue
        group_scaling = scaling[group_global_idx]
        merged_scale = group_scaling.max(dim=0).values * radius_scale
        if avg_attributes:
            merged_rotation = self._average_rotation_quaternion(rotation[group_global_idx])
            merged_opacity = opacity[group_global_idx].mean(dim=0)
            merged_fdc = f_dc[group_global_idx].mean(dim=0)
            merged_frest = f_rest[group_global_idx].mean(dim=0)
        else:
            rep_global = group_global_idx[0]
            merged_rotation = rotation[rep_global]
            merged_opacity = opacity[rep_global]
            merged_fdc = f_dc[rep_global]
            merged_frest = f_rest[rep_global]
        new_xyz_list.append(centroid)
        new_scaling_list.append(merged_scale)
        new_rotation_list.append(merged_rotation)
        new_opacity_list.append(merged_opacity)
        new_fdc_list.append(merged_fdc)
        new_frest_list.append(merged_frest)
        remove_local_mask[group_local_idx] = True
    if len(new_xyz_list) == 0:
        return None
    new_xyz = torch.stack(new_xyz_list, dim=0)
    new_scaling = torch.stack(new_scaling_list, dim=0)
    new_rotation = torch.stack(new_rotation_list, dim=0)
    new_opacity = torch.stack(new_opacity_list, dim=0)
    new_fdc = torch.stack(new_fdc_list, dim=0)
    new_frest = torch.stack(new_frest_list, dim=0)
    remove_global_idx = candidate_idx[remove_local_mask]
    prune_mask = torch.zeros(n_total, dtype=torch.bool, device=xyz.device)
    prune_mask[remove_global_idx] = True
    return new_xyz, new_scaling, new_rotation, new_opacity, new_fdc, new_frest, prune_mask


def _make_fake_gaussians(n_points, device, seed, sh_rest_dim=15, spread=4.0, correlated_rotation=False):
    """Build a duck-typed stand-in exposing exactly what the merge impl reads.

    correlated_rotation=True perturbs a single base rotation slightly for every
    point instead of drawing independent uniform rotations, so groups can
    actually pass a strict normal_consistency_threshold in tests that need it
    (independent uniform-random rotations essentially never agree to cos>=0.9).
    """
    g = torch.Generator(device='cpu').manual_seed(seed)
    xyz = (torch.rand(n_points, 3, generator=g) - 0.5) * spread
    xyz = xyz.to(device)
    denom = torch.randint(1, 5, (n_points, 1), generator=g).to(device).float()
    grad_accum = torch.rand(n_points, 1, generator=g).to(device) * denom
    scaling_raw = torch.log(torch.rand(n_points, 2, generator=g).to(device) * 0.05 + 1e-3)
    rotation = torch.rand(n_points, 4, generator=g) - 0.5
    if correlated_rotation:
        base = torch.rand(1, 4, generator=g) - 0.5
        rotation = base.expand(n_points, -1) + 0.05 * rotation
    rotation = rotation.to(device)
    rotation = torch.nn.functional.normalize(rotation, dim=-1)
    opacity_raw = torch.rand(n_points, 1, generator=g).to(device) * 4 - 2  # pre-sigmoid
    f_dc = torch.rand(n_points, 1, 3, generator=g).to(device)
    f_rest = torch.rand(n_points, sh_rest_dim, 3, generator=g).to(device)

    fake = SimpleNamespace()
    fake._xyz = xyz
    fake.xyz_gradient_accum = grad_accum
    fake.denom = denom
    fake._scaling = scaling_raw
    fake._rotation = rotation
    fake._opacity = opacity_raw
    fake._features_dc = f_dc
    fake._features_rest = f_rest
    fake.scaling_activation = torch.exp
    fake.opacity_activation = torch.sigmoid
    fake.get_xyz = xyz

    class _Prop:
        pass
    # get_xyz/get_scaling/get_opacity are @property on the real class; on a
    # SimpleNamespace we just compute them once up front since none of the
    # merge code mutates them in place before reading.
    fake.get_scaling = fake.scaling_activation(fake._scaling)
    fake.get_opacity = fake.opacity_activation(fake._opacity)

    fake._rotation_to_normals = GaussianModel._rotation_to_normals.__get__(fake)
    fake._merge_group_normal_consistent = GaussianModel._merge_group_normal_consistent.__get__(fake)
    fake._average_rotation_quaternion = GaussianModel._average_rotation_quaternion.__get__(fake)

    appended = {'count': 0}

    def append_merged_points(xyz_new, scaling_new, rotation_new, opacity_new, fdc_new, frest_new,
                              reset_momentum=False):
        appended['xyz'] = xyz_new
        appended['scaling'] = scaling_new
        appended['rotation'] = rotation_new
        appended['opacity'] = opacity_new
        appended['fdc'] = fdc_new
        appended['frest'] = frest_new
        appended['count'] = xyz_new.shape[0]

    def prune_points(mask):
        appended['prune_mask'] = mask.clone()

    fake.append_merged_points = append_merged_points
    fake.prune_points = prune_points
    fake._appended = appended
    return fake


def _sort_key(xyz_tensor):
    rounded = torch.round(xyz_tensor * 1e4) / 1e4
    order = np.lexsort([rounded[:, 2].cpu().numpy(), rounded[:, 1].cpu().numpy(),
                         rounded[:, 0].cpu().numpy()])
    return order


def _compare_new_vs_old(new_result, old_result, n_total, atol=1e-5, rtol=1e-5):
    if new_result is None and old_result is None:
        return True, "both empty"
    if new_result is None or old_result is None:
        return False, f"one empty, other not (new={new_result is not None}, old={old_result is not None})"

    (n_xyz, n_scale, n_rot, n_op, n_fdc, n_frest, n_prune) = new_result
    (o_xyz, o_scale, o_rot, o_op, o_fdc, o_frest, o_prune) = old_result

    if n_xyz.shape[0] != o_xyz.shape[0]:
        return False, f"group count mismatch: new={n_xyz.shape[0]} old={o_xyz.shape[0]}"

    order_new = _sort_key(n_xyz)
    order_old = _sort_key(o_xyz)

    checks = [
        ('xyz', n_xyz, o_xyz), ('scaling', n_scale, o_scale),
        ('opacity', n_op, o_op), ('fdc', n_fdc, o_fdc), ('frest', n_frest, o_frest),
    ]
    for name, nv, ov in checks:
        if not torch.allclose(nv[order_new], ov[order_old], atol=atol, rtol=rtol):
            diff = (nv[order_new] - ov[order_old]).abs().max().item()
            return False, f"{name} mismatch, max abs diff={diff}"

    # Rotation can legitimately differ by sign (quaternion double cover) only
    # when avg_attributes averages signs; representative-copy path is exact.
    rot_new = n_rot[order_new]
    rot_old = o_rot[order_old]
    same = torch.allclose(rot_new, rot_old, atol=atol, rtol=rtol)
    flipped = torch.allclose(rot_new, -rot_old, atol=atol, rtol=rtol)
    if not (same or flipped):
        diff = (rot_new - rot_old).abs().max().item()
        return False, f"rotation mismatch, max abs diff={diff}"

    pruned_new = set(torch.nonzero(n_prune, as_tuple=False).squeeze(-1).tolist())
    pruned_old = set(torch.nonzero(o_prune, as_tuple=False).squeeze(-1).tolist())
    if pruned_new != pruned_old:
        return False, f"prune_mask index sets differ: new-only={pruned_new - pruned_old} old-only={pruned_old - pruned_new}"

    return True, "match"


def _run_case(label, n_points, candidate_idx, voxel_size, grad_threshold, min_group_points,
              radius_scale, max_spread_ratio, avg_attributes, normal_consistency_threshold,
              device, seed, spread=4.0, correlated_rotation=False):
    fake_new = _make_fake_gaussians(n_points, device, seed, spread=spread,
                                     correlated_rotation=correlated_rotation)
    fake_old = _make_fake_gaussians(n_points, device, seed, spread=spread,
                                     correlated_rotation=correlated_rotation)  # identical tensors, independent objects

    GaussianModel._merge_close_points_impl(
        fake_new, candidate_idx, voxel_size, grad_threshold, min_group_points,
        radius_scale, max_spread_ratio, reset_momentum=False, debug=False,
        normal_consistency_threshold=normal_consistency_threshold, avg_attributes=avg_attributes,
    )
    new_result = None
    if 'xyz' in fake_new._appended:
        new_result = (fake_new._appended['xyz'], fake_new._appended['scaling'],
                      fake_new._appended['rotation'], fake_new._appended['opacity'],
                      fake_new._appended['fdc'], fake_new._appended['frest'],
                      fake_new._appended['prune_mask'])

    old_result = _reference_merge_old(
        fake_old, candidate_idx, voxel_size, grad_threshold, min_group_points,
        radius_scale, max_spread_ratio, reset_momentum=False, debug=False,
        normal_consistency_threshold=normal_consistency_threshold, avg_attributes=avg_attributes,
    )

    ok, detail = _compare_new_vs_old(new_result, old_result, n_points)
    status = 'PASS' if ok else 'FAIL'
    print(f"[{status}] {label}: {detail}")
    return ok


def main():
    device = _device()
    print(f"Running merge vectorization regression on device={device}")
    all_ok = True

    rng = np.random.RandomState(0)
    for seed in range(8):
        n_points = int(rng.choice([50, 200, 1000, 5000]))
        voxel_size = float(rng.choice([0.3, 0.6, 1.0]))
        min_group_points = int(rng.choice([1, 2, 3, 5]))
        grad_threshold = float(rng.choice([0.0, 0.05, 0.5]))
        radius_scale = float(rng.choice([1.0, 1.5, 2.0]))
        max_spread_ratio = float(rng.choice([0.3, 0.75, 2.0]))
        avg_attributes = bool(rng.choice([True, False]))
        candidate_idx = torch.arange(n_points, device=device)
        ok = _run_case(
            f"random seed={seed} n={n_points} voxel={voxel_size} min_grp={min_group_points} "
            f"grad_thr={grad_threshold} spread_ratio={max_spread_ratio} avg={avg_attributes}",
            n_points, candidate_idx, voxel_size, grad_threshold, min_group_points,
            radius_scale, max_spread_ratio, avg_attributes, 0.0, device, seed,
        )
        all_ok &= ok

    # Edge cases.
    device_cpu_ok = True

    ok = _run_case("edge: zero candidates", 100, torch.empty(0, dtype=torch.int64, device=device),
                    0.1, 0.0, 2, 1.5, 0.75, False, 0.0, device, 100)
    all_ok &= ok

    ok = _run_case("edge: single candidate", 50, torch.tensor([3], device=device),
                    0.1, 0.0, 1, 1.5, 0.75, False, 0.0, device, 101)
    all_ok &= ok

    # All points crammed into one voxel (tiny voxel_size denominator forces one group).
    fake_check = _make_fake_gaussians(30, device, seed=102)
    huge_voxel = 100.0
    ok = _run_case("edge: all candidates in one voxel", 30,
                    torch.arange(30, device=device),
                    huge_voxel, 0.0, 1, 1.5, 1000.0, False, 0.0, device, 102)
    all_ok &= ok

    # All points in separate voxels (voxel smaller than point spacing -> no merge).
    ok = _run_case("edge: all candidates in separate voxels", 30,
                    torch.arange(30, device=device),
                    1e-6, 0.0, 1, 1.5, 0.75, False, 0.0, device, 103)
    all_ok &= ok

    # Non-sorted, restricted candidate_idx simulating --use_fov_merge's visible subset.
    # Points drawn from a small spread (dense cluster) with voxel_size large
    # enough relative to it (spread/voxel ~= 2 bins/axis for 60 points) that
    # several multi-point groups reliably form instead of hitting the
    # empty-result path. grad_threshold=0.6 lets some (not all) groups pass,
    # since fake gradients average ~0.3-0.7 here -- this exercises the
    # grad-filter branch instead of rejecting every group.
    perm = torch.randperm(200, device=device)[:60]
    ok = _run_case("edge: shuffled visible-subset candidate_idx (FOV merge simulation)",
                    200, perm, 0.5, 0.6, 2, 1.5, 2.0, True, 0.0, device, 104, spread=1.0)
    all_ok &= ok

    # Restrictive spread ratio rejects most (but not all) groups.
    ok = _run_case("edge: restrictive max_spread_ratio rejects groups",
                    500, torch.arange(500, device=device), 0.3, 0.0, 1, 1.5, 0.05, False, 0.0,
                    device, 105)
    all_ok &= ok

    # Normal-consistency check enabled (exercises the presorted per-group loop
    # that only runs over groups surviving the cheap filters). Dense cluster +
    # comparable voxel_size so groups reliably have >=2 members, and correlated
    # rotations so some groups actually pass a strict cos>=0.9 threshold
    # (independent uniform-random rotations essentially never do, which would
    # make this case indistinguishable from normal_consistency_threshold=0).
    ok = _run_case("edge: normal_consistency_threshold=0.9, avg_attributes=False",
                    300, torch.arange(300, device=device), 0.5, 0.0, 2, 1.5, 2.0, False, 0.9,
                    device, 106, spread=1.0, correlated_rotation=True)
    all_ok &= ok
    ok = _run_case("edge: normal_consistency_threshold=0.9, avg_attributes=True",
                    300, torch.arange(300, device=device), 0.5, 0.0, 2, 1.5, 2.0, True, 0.9,
                    device, 107, spread=1.0, correlated_rotation=True)
    all_ok &= ok

    if all_ok:
        print("merge vectorization regression test passed")
    else:
        print("merge vectorization regression test FAILED")
        sys.exit(1)


if __name__ == "__main__":
    main()
