"""CPU checks for EDGE-MAP-R1's train-view photometric loss integration."""

import ast
import csv
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from utils.cred_slam_adapter import SlamCredibilityAdapter
from utils.credible_edge_loss import _strong_edges
from utils.loss_utils import l1_loss, ssim
from utils.slam_health import weighted_ssim_loss


def _production_loss():
    # Load the production definitions without opening ROS or CUDA sockets.
    path = ROOT / 'train_slam.py'
    tree = ast.parse(path.read_text(encoding='utf-8'))
    names = ('_compute_rgb_loss', '_compute_weighted_rgb_loss')
    definitions = ast.Module(body=[node for node in tree.body
                                   if isinstance(node, ast.FunctionDef) and node.name in names],
                             type_ignores=[])
    namespace = {'torch': torch}
    exec(compile(definitions, str(path), 'exec'), namespace)

    training = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                    and node.name == 'training')
    hooks = [node for node in ast.walk(training) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Name) and node.func.id == names[-1]]
    assert len(hooks) == 1
    assert isinstance(hooks[0].args[1], ast.Name) and hooks[0].args[1].id == 'gt_image'
    assert {keyword.arg for keyword in hooks[0].keywords} == {'viewpoint_cam', 'cred_adapter', 'model_path'}
    return namespace[names[-1]]


class _Credibility:
    enabled = True
    cfg = SimpleNamespace(soft_weight_floor=0.9)
    compute_soft_l1_weight_map = SlamCredibilityAdapter.compute_soft_l1_weight_map

    def __init__(self, cached_q=None):
        self.cached_q = cached_q

    def get_q_hat(self, uid):
        assert uid == 123
        return self.cached_q


def _fixture():
    gt = torch.zeros((3, 4, 5))
    gt[0, :, 2:] = 0.5
    prediction = (gt + torch.linspace(0.05, 0.3, gt.numel()).reshape_as(gt)).requires_grad_()
    q_hat = np.full((4, 5), 0.3, dtype=np.float32)
    q_hat[0, 1] = 0.8
    q_hat[0, 2] = 0.79
    q_hat[1, 1] = 1.0
    q_hat[2, 1] = 0.95
    camera = SimpleNamespace(original_image=gt, frame_uid=123, cred_q_hat=q_hat)
    return gt, prediction, camera


def test_loss_and_logging(loss):
    gt, prediction, camera = _fixture()
    opt = SimpleNamespace(lambda_dssim=0.2)
    q_hat = camera.cred_q_hat.copy()
    cred = _Credibility()
    args = SimpleNamespace(cred_d2_loss_weight=True, cred_d2_ssim_weight=True)
    base_weights = torch.as_tensor(cred.compute_soft_l1_weight_map(q_hat)).unsqueeze(0)
    expected_edges = np.zeros((4, 5), dtype=bool)
    expected_edges[:2, 1:3] = True
    assert np.array_equal(_strong_edges(gt), expected_edges)
    expected_weights = base_weights.clone()
    expected_weights[0, 0, 1] *= 1.5
    expected_weights[0, 1, 1] *= 1.5

    def run(iteration, model_path):
        residual = (prediction - gt).detach().abs().mean(0)
        return loss(prediction, gt, residual, None, args, iteration, opt, l1_loss, ssim,
                    cred_adapter=cred, viewpoint_cam=camera, model_path=model_path)

    with TemporaryDirectory() as output:
        log = Path(output) / 'edge_l1_train.csv'
        baseline = run(10, output)
        assert not log.exists() and not hasattr(camera, '_credible_edge_mask')
        args.credible_edge_l1 = True
        candidate = run(10, output)
        run(11, output)
        cached = camera._credible_edge_mask
        run(50, output)
        assert camera._credible_edge_mask is cached
        with log.open(newline='', encoding='utf-8') as stream:
            rows = list(csv.DictReader(stream))
        expected_row = {'frame_uid': '123', 'pixels': '20', 'edge_pixels': '4', 'boosted_pixels': '2'}
        assert rows == [dict(expected_row, iteration='10'), dict(expected_row, iteration='50')]

    abs_error = (prediction - gt).abs()
    assert torch.equal(baseline[0], candidate[0])
    assert torch.equal(baseline[1], candidate[1])
    assert torch.equal(baseline[2], (abs_error * base_weights).sum() / base_weights.sum() / 3)
    expected_l1 = (abs_error * expected_weights).sum() / expected_weights.sum() / 3
    assert torch.equal(candidate[2], expected_l1)
    unchanged_dssim = weighted_ssim_loss(prediction, gt, base_weights)
    assert torch.equal(candidate[3], 0.8 * expected_l1 + 0.2 * unchanged_dssim)
    candidate[2].backward()
    expected_gradient = (expected_weights / expected_weights.sum() / 3).expand_as(prediction)
    torch.testing.assert_close(prediction.grad, expected_gradient)
    assert np.array_equal(camera.cred_q_hat, q_hat)

    # The adapter's existing frame-UID fallback receives the same edge treatment.
    camera.cred_q_hat = None
    cred.cached_q = q_hat
    torch.testing.assert_close(run(10, None)[2], expected_l1)


def test_fallbacks(loss):
    gt, prediction, camera = _fixture()
    args = SimpleNamespace(cred_d2_loss_weight=True, credible_edge_l1=True)
    opt = SimpleNamespace(lambda_dssim=0.2)
    cred = _Credibility()

    def run(dynamic_mask=None):
        residual = (prediction - gt).detach().abs().mean(0)
        return loss(prediction, gt, residual, dynamic_mask, args, 1, opt, l1_loss, ssim,
                    cred_adapter=cred, viewpoint_cam=camera)

    for invalid_q in (None, np.ones((2, 3), dtype=np.float32)):
        camera.cred_q_hat = invalid_q
        result = run()
        assert torch.equal(result[2], l1_loss(prediction, gt))
        assert not hasattr(camera, '_credible_edge_mask')

    camera.cred_q_hat = np.ones((4, 5), dtype=np.float32)
    for modes in ({'robust_rgb_loss': True}, {'exclude_dynamic_from_rgb_loss': True}):
        args.__dict__.update(modes)
        mask = torch.zeros((4, 5), dtype=torch.bool)
        mask[0, 1] = True
        args.credible_edge_l1 = False
        baseline = run(mask)
        args.credible_edge_l1 = True
        candidate = run(mask)
        assert all(torch.equal(a, b) for a, b in zip(baseline[:3], candidate[:3]))
        assert not hasattr(camera, '_credible_edge_mask')
        args.__dict__.update(dict.fromkeys(modes, False))

    gt = torch.full_like(gt, 0.7)
    camera.original_image = gt
    assert not _strong_edges(gt).any()
    args.credible_edge_l1 = False
    baseline = run()
    args.credible_edge_l1 = True
    candidate = run()
    assert torch.equal(baseline[2], candidate[2])


if __name__ == '__main__':
    torch.set_num_threads(1)
    production_loss = _production_loss()
    test_loss_and_logging(production_loss)
    test_fallbacks(production_loss)
    print('EDGE-MAP-R1 CPU loss and train integration checks passed')
