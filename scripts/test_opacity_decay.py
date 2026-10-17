"""Regression test for GaussianModel.decay_opacity (Option B: soft opacity
decay in place of hard prune_points() for provisionally-dynamic Gaussians).

Context: gaussians.prune_points() on confirmed-dynamic voxels causes a
prune/regrow oscillation once a voxel's confirmed-dynamic status flickers,
because deletion is irreversible and densification then has to regrow the
point from scratch. decay_opacity() gives that a soft, reversible middle
step: multiplicatively decay opacity for masked points in place, only
escalating to a real prune_points() once opacity has decayed below a
threshold (done at the call site in train_slam.py, not in this method).

The critical property this test exists to verify: decay_opacity must mutate
`self._opacity` in place (same Parameter object, same underlying storage)
rather than replacing it via replace_tensor_to_optimizer(), the way
reset_opacity() does. replace_tensor_to_optimizer() deletes the optimizer's
stored Adam state (exp_avg/exp_avg_sq) for the *entire* opacity parameter and
reinitializes it to zero -- if decay_opacity did that, every confirmed-dynamic
iteration would wipe Adam momentum for every Gaussian's opacity, not just the
decayed ones, actively fighting the very train-convergence issue this whole
investigation started from. This test does not run any training; it only
exercises the real decay_opacity() method (called unbound-method-style on a
small object exposing the same attributes as GaussianModel, following the
pattern in scripts/test_merge_vectorized.py) with synthetic tensors.

Run with:

    python3 scripts/test_opacity_decay.py

Requires only torch (CPU is fine); does not require CUDA, ROS, or the
compiled simple_knn/diff-surfel-rasterization extensions (their import is
stubbed out below, same as test_merge_vectorized.py).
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

from scene.gaussian_model import GaussianModel  # noqa: E402
from utils.general_utils import inverse_sigmoid  # noqa: E402


class _FakeGaussianModel:
    """Exposes exactly the attributes decay_opacity() reads/writes, with a
    real @property for get_opacity (unlike a SimpleNamespace snapshot) so
    repeated decay_opacity() calls compound correctly, matching how the
    property behaves on the real class."""

    def __init__(self, opacity_raw: torch.Tensor):
        self._opacity = torch.nn.Parameter(opacity_raw.clone())
        self.opacity_activation = torch.sigmoid
        self.inverse_opacity_activation = inverse_sigmoid

    @property
    def get_opacity(self):
        return self.opacity_activation(self._opacity)

    decay_opacity = GaussianModel.decay_opacity


def _make_opacity_raw(n_points: int, device, seed: int) -> torch.Tensor:
    g = torch.Generator(device='cpu').manual_seed(seed)
    # Pre-sigmoid ("raw") opacity values spanning a wide range, including
    # values that sigmoid to very near 0 and very near 1.
    return (torch.rand(n_points, 1, generator=g) * 10 - 5).to(device)


def test_masked_points_decay_correctly(device):
    n = 200
    opacity_raw = _make_opacity_raw(n, device, seed=1)
    fake = _FakeGaussianModel(opacity_raw)
    before = fake.get_opacity.clone()

    mask = torch.zeros(n, dtype=torch.bool, device=device)
    mask[::3] = True  # every third point
    decay_rate = 0.4
    fake.decay_opacity(mask, decay_rate)

    after = fake.get_opacity
    expected_masked = torch.clamp(before[mask] * decay_rate, 1e-6, 1 - 1e-6)
    ok = torch.allclose(after[mask], expected_masked, atol=1e-5)
    detail = f"max_err={float((after[mask] - expected_masked).abs().max()):.3e}"
    return ok, detail


def test_unmasked_points_untouched(device):
    n = 200
    opacity_raw = _make_opacity_raw(n, device, seed=2)
    fake = _FakeGaussianModel(opacity_raw)
    before_raw = fake._opacity.detach().clone()

    mask = torch.zeros(n, dtype=torch.bool, device=device)
    mask[10:50] = True
    fake.decay_opacity(mask, 0.3)

    after_raw = fake._opacity.detach()
    ok = torch.equal(before_raw[~mask], after_raw[~mask])
    detail = "unmasked opacity bit-identical" if ok else "unmasked opacity CHANGED (bug)"
    return ok, detail


def test_parameter_identity_preserved(device):
    """The property this test guards: decay_opacity must not replace the
    Parameter object (as replace_tensor_to_optimizer/reset_opacity do), so
    the optimizer's exp_avg/exp_avg_sq state (keyed by id(parameter) in
    torch.optim.Adam) survives untouched for every point, not just the
    decayed ones."""
    n = 50
    opacity_raw = _make_opacity_raw(n, device, seed=3)
    fake = _FakeGaussianModel(opacity_raw)
    param_before = fake._opacity
    ptr_before = fake._opacity.data_ptr()

    mask = torch.ones(n, dtype=torch.bool, device=device)
    fake.decay_opacity(mask, 0.5)

    same_object = fake._opacity is param_before
    same_storage = fake._opacity.data_ptr() == ptr_before
    ok = same_object and same_storage
    detail = f"same_object={same_object} same_storage={same_storage}"
    return ok, detail


def test_repeated_decay_compounds(device):
    n = 100
    opacity_raw = _make_opacity_raw(n, device, seed=4)
    fake = _FakeGaussianModel(opacity_raw)
    before = fake.get_opacity.clone()
    mask = torch.ones(n, dtype=torch.bool, device=device)
    decay_rate = 0.5
    n_steps = 3
    for _ in range(n_steps):
        fake.decay_opacity(mask, decay_rate)
    expected = torch.clamp(before * (decay_rate ** n_steps), 1e-6, 1 - 1e-6)
    ok = torch.allclose(fake.get_opacity, expected, atol=1e-4)
    detail = f"max_err={float((fake.get_opacity - expected).abs().max()):.3e}"
    return ok, detail


def test_empty_mask_is_noop(device):
    n = 30
    opacity_raw = _make_opacity_raw(n, device, seed=5)
    fake = _FakeGaussianModel(opacity_raw)
    before_raw = fake._opacity.detach().clone()
    mask = torch.zeros(n, dtype=torch.bool, device=device)
    fake.decay_opacity(mask, 0.5)
    ok = torch.equal(before_raw, fake._opacity.detach())
    detail = "no-op confirmed" if ok else "opacity changed despite empty mask (bug)"
    return ok, detail


def test_clamping_avoids_nan_at_extremes(device):
    n = 6
    # Opacities right at the sigmoid extremes (raw -20 -> ~0, raw +20 -> ~1),
    # combined with decay_rate close to 1, to stress the clamp bounds.
    opacity_raw = torch.tensor([[-20.0], [20.0], [-20.0], [20.0], [0.0], [0.0]], device=device)
    fake = _FakeGaussianModel(opacity_raw)
    mask = torch.ones(n, dtype=torch.bool, device=device)
    fake.decay_opacity(mask, 0.999999)
    result = fake.get_opacity
    ok = bool(torch.isfinite(result).all()) and bool((result > 0).all()) and bool((result < 1).all())
    detail = f"opacity_range=({float(result.min()):.3e}, {float(result.max()):.3e}) finite={bool(torch.isfinite(result).all())}"
    return ok, detail


def test_none_mask_is_noop(device):
    n = 10
    opacity_raw = _make_opacity_raw(n, device, seed=6)
    fake = _FakeGaussianModel(opacity_raw)
    before_raw = fake._opacity.detach().clone()
    fake.decay_opacity(None, 0.5)
    ok = torch.equal(before_raw, fake._opacity.detach())
    detail = "no-op confirmed" if ok else "opacity changed despite mask=None (bug)"
    return ok, detail


def main():
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    print(f"Running decay_opacity regression on device={device}")

    cases = [
        ("masked points decay by exactly decay_rate", test_masked_points_decay_correctly),
        ("unmasked points untouched", test_unmasked_points_untouched),
        ("Parameter identity + storage preserved (no optimizer-state wipe)", test_parameter_identity_preserved),
        ("repeated decay compounds multiplicatively", test_repeated_decay_compounds),
        ("empty mask is a no-op", test_empty_mask_is_noop),
        ("clamping avoids NaN/out-of-range at sigmoid extremes", test_clamping_avoids_nan_at_extremes),
        ("mask=None is a no-op", test_none_mask_is_noop),
    ]

    all_ok = True
    for label, fn in cases:
        ok, detail = fn(device)
        status = 'PASS' if ok else 'FAIL'
        print(f"[{status}] {label}: {detail}")
        all_ok &= ok

    if all_ok:
        print("decay_opacity regression test passed")
    else:
        print("decay_opacity regression test FAILED")
        sys.exit(1)


if __name__ == "__main__":
    main()
