"""Regression test for the prune-category accounting added by T-OR-1 (plan.md §12.8.21.5).

Context: the online replay loop collapses after the first opacity reset, because
reset_opacity() caps every Gaussian at 0.01 while opacity_cull prunes below 0.05, and a
sliding-window loop never re-observes the points that were visible only in evicted
frames. Choosing among the R0-R3 arms requires the three prune categories to be counted
SEPARATELY (plan §12.8.21.6), which is why densify_and_prune() no longer builds one
fused logical_or mask but delegates to build_prune_masks().

That refactor is only safe if the union mask it hands to prune_points() is identical to
the mask the pre-T-OR chain of torch.logical_or produced, so most of this test is a
randomized old-vs-new equivalence check over the exact legacy expression, including the
legacy gate that keeps the screen/world categories disabled while max_screen_size is
falsy (that gate is what --size_prune_from_iter now controls).

Run with:

    python3 scripts/test_opacity_prune_counts.py

Requires only torch (CPU is fine); does not require CUDA, ROS, or the compiled
simple_knn/diff-surfel-rasterization extensions (their import is stubbed out below, same
as test_opacity_decay.py).
"""

import sys
import types
from pathlib import Path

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

from scene.gaussian_model import build_prune_masks, opacity_quantiles  # noqa: E402


def _legacy_prune_mask(opacity, min_opacity, max_radii2D, max_screen_size, scaling_max, extent):
    """Verbatim pre-T-OR composition from GaussianModel.densify_and_prune()."""
    prune_mask = (opacity < min_opacity).squeeze()
    if max_screen_size:
        big_points_vs = max_radii2D > max_screen_size
        big_points_ws = scaling_max > 0.1 * extent
        prune_mask = torch.logical_or(torch.logical_or(prune_mask, big_points_vs), big_points_ws)
    return prune_mask


def _counts(masks):
    return (int(masks['opacity'].sum()), int(masks['screen'].sum()),
            int(masks['world'].sum()), int(masks['union'].sum()))


def test_only_opacity_category_fires():
    opacity = torch.tensor([[0.06], [0.04], [0.01]])
    masks = build_prune_masks(opacity, 0.05)
    counts = _counts(masks)
    # 0.06 stays, 0.04 and 0.01 are pruned; no other category is enabled.
    return counts == (2, 0, 0, 2), f'counts={counts} expect=(2, 0, 0, 2)'


def test_overlap_counted_in_each_category_once_in_union():
    # Point 0 fails all three categories, point 1 only opacity, point 2 nothing.
    opacity = torch.tensor([[0.01], [0.02], [0.9]])
    radii = torch.tensor([50.0, 1.0, 1.0])
    scaling = torch.tensor([9.0, 1.0, 1.0])
    masks = build_prune_masks(opacity, 0.05, max_radii2D=radii, max_screen_size=20,
                              scaling_max=scaling, extent=10.0)
    counts = _counts(masks)
    # opacity: points 0+1 -> 2 ; screen: point 0 -> 1 ; world: 9.0 > 0.1*10 -> point 0 -> 1
    # union: points 0+1 -> 2 (a point in all three is never counted twice)
    return counts == (2, 1, 1, 2) and bool(masks['opacity'][0]) and bool(masks['screen'][0]) \
        and bool(masks['world'][0]), f'counts={counts} expect=(2, 1, 1, 2)'


def test_screen_and_world_disabled_without_max_screen_size():
    opacity = torch.tensor([[0.9], [0.9]])
    radii = torch.tensor([1e6, 1e6])
    scaling = torch.tensor([1e6, 1e6])
    for disabled in (None, 0):
        masks = build_prune_masks(opacity, 0.05, max_radii2D=radii, max_screen_size=disabled,
                                  scaling_max=scaling, extent=1.0)
        if _counts(masks) != (0, 0, 0, 0):
            return False, f'max_screen_size={disabled} -> {_counts(masks)} expect (0, 0, 0, 0)'
    masks = build_prune_masks(opacity, 0.05, max_radii2D=radii, max_screen_size=20,
                              scaling_max=scaling, extent=1.0)
    return _counts(masks) == (0, 2, 2, 2), f'enabled -> {_counts(masks)} expect (0, 2, 2, 2)'


def test_thresholds_are_strict_on_all_three_sides():
    opacity = torch.tensor([[0.05]])          # == min_opacity -> kept
    radii = torch.tensor([20.0])              # == max_screen_size -> kept
    scaling = torch.tensor([1.0])             # == 0.1 * extent (extent=10) -> kept
    masks = build_prune_masks(opacity, 0.05, max_radii2D=radii, max_screen_size=20,
                              scaling_max=scaling, extent=10.0)
    counts = _counts(masks)
    return counts == (0, 0, 0, 0), f'boundary counts={counts} expect=(0, 0, 0, 0)'


def test_union_matches_legacy_mask_randomized():
    gen = torch.Generator(device='cpu').manual_seed(20261015)
    mismatches = 0
    for _ in range(300):
        n = int(torch.randint(2, 500, (1,), generator=gen))
        opacity = torch.rand(n, 1, generator=gen)
        radii = torch.rand(n, generator=gen) * 40.0
        scaling = torch.rand(n, generator=gen) * 0.4
        extent = float(0.5 + torch.rand(1, generator=gen).item())
        min_opacity = float(0.005 + 0.05 * torch.rand(1, generator=gen).item())
        # Exercise every arm's gate state: disabled, R0-style enabled, R1 threshold.
        max_screen_size = [None, 0, 20][int(torch.randint(3, (1,), generator=gen))]
        masks = build_prune_masks(opacity, min_opacity, max_radii2D=radii,
                                  max_screen_size=max_screen_size, scaling_max=scaling,
                                  extent=extent)
        legacy = _legacy_prune_mask(opacity, min_opacity, radii, max_screen_size, scaling, extent)
        if masks['union'].shape != legacy.reshape(-1).shape or \
                not torch.equal(masks['union'], legacy.reshape(-1)):
            mismatches += 1
    return mismatches == 0, f'{mismatches}/300 randomized cases differ from legacy mask'


def test_pruned_point_membership_matches_legacy():
    # Beyond counts: the selected SET must be identical, otherwise an arm comparison
    # in T-OR-2 would silently change which points survive, not just how they are logged.
    gen = torch.Generator(device='cpu').manual_seed(7)
    opacity = torch.rand(400, 1, generator=gen)
    radii = torch.rand(400, generator=gen) * 40.0
    scaling = torch.rand(400, generator=gen) * 0.4
    masks = build_prune_masks(opacity, 0.05, max_radii2D=radii, max_screen_size=20,
                              scaling_max=scaling, extent=1.0)
    legacy = _legacy_prune_mask(opacity, 0.05, radii, 20, scaling, 1.0)
    same = torch.equal(masks['union'], legacy)
    idx_new = torch.nonzero(masks['union']).flatten()
    idx_old = torch.nonzero(legacy.reshape(-1)).flatten()
    return same and torch.equal(idx_new, idx_old), \
        f'set identical={same} n_union={int(idx_new.numel())}'


def test_opacity_quantiles_ordering_and_empty():
    op = torch.rand(5000, 1, generator=torch.Generator().manual_seed(3))
    p5, p50, p95 = opacity_quantiles(op)
    ordered = p5 <= p50 <= p95
    # numpy cross-check on the activated values.
    ref5, ref50, ref95 = [float(v) for v in
                          torch.quantile(op.reshape(-1), torch.tensor([0.05, 0.5, 0.95]))]
    matches = abs(p5 - ref5) < 1e-6 and abs(p50 - ref50) < 1e-6 and abs(p95 - ref95) < 1e-6
    empty = opacity_quantiles(torch.zeros(0, 1)) == [0.0, 0.0, 0.0]
    # R2's whole point is that the reset cap shows up in these quantiles.
    capped = opacity_quantiles(torch.full((100, 1), 0.01))
    return ordered and matches and empty and abs(capped[1] - 0.01) < 1e-6, \
        f'ordered={ordered} matches={matches} empty={empty} capped_p50={capped[1]:.4f}'


def main():
    cases = [
        ('only opacity category fires', test_only_opacity_category_fires),
        ('overlapping point counted in each category and once in union',
         test_overlap_counted_in_each_category_once_in_union),
        ('screen/world disabled while max_screen_size is falsy',
         test_screen_and_world_disabled_without_max_screen_size),
        ('strict > / < on all three thresholds', test_thresholds_are_strict_on_all_three_sides),
        ('union mask == legacy logical_or chain (300 randomized cases)',
         test_union_matches_legacy_mask_randomized),
        ('pruned point set identical to legacy', test_pruned_point_membership_matches_legacy),
        ('opacity p5/p50/p95 ordering, empty map, reset cap visible',
         test_opacity_quantiles_ordering_and_empty),
    ]

    all_ok = True
    for label, fn in cases:
        ok, detail = fn()
        print(f"[{'PASS' if ok else 'FAIL'}] {label}: {detail}")
        all_ok &= ok

    print('prune-category accounting test passed' if all_ok
          else 'prune-category accounting test FAILED')
    if not all_ok:
        sys.exit(1)


if __name__ == '__main__':
    main()
