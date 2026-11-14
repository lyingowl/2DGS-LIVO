#!/usr/bin/env python3
"""GS-A3 targeted contract tests (CPU / tiny tensors, no training, no GPU).

Checks the four acceptance-critical invariants requested for this round:

1. S1 post-step truncation zeroes Adam ``exp_avg`` only on the hit axes; the
   other axis, ``exp_avg_sq`` and ``step`` are unchanged, and the physical
   scale is actually ``<= 0.25 m`` after the write.
2. MF_fix(1) mask is strictly ``ROI & (photo | geom)``; no box -> all-zero;
   outside-ROI count is zero; the old fallback_cc branch no longer fires.
3. MF_fix(2) observation queue is source-indexed, causal (arrival <= decision),
   keeps a 2 s window, and rejects test/fixed-40 identities.
4. Source rejection only uses an already-arrived observation with
   ``dt <= 0.1 s``, an ROI projection, valid rendered depth/alpha and
   ``z <= z_render + tau``; unknown/stale contexts pass through and are
   accounted.
5. Default-OFF equivalence: the new GaussianModel hooks do nothing unless
   enabled, and ``build_train_mask(mask_on=False)`` returns an empty mask.
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

WORKTREE = Path('/home/zcyf/Project/2d-gaussian-splatting')
A3_SOURCE = WORKTREE / 'output/stage_sota/gs_a3/source/repo'
sys.path[:0] = [str(A3_SOURCE), str(WORKTREE / 'scripts')]

from scene.gs_a3_dynamic_mask import build_train_mask, masked_ssim  # noqa: E402
from scene.gs_a3_scale import clamp_runtime_zero_moment  # noqa: E402
from scene.gs_a3_source_filter import (  # noqa: E402
    A3ObservationQueue, A3SourceFilter)


class _FakeGaussians:
    def __init__(self, values):
        self._scaling = torch.nn.Parameter(
            torch.log(torch.tensor(values, dtype=torch.float32)))
        self._opacity = torch.zeros((values.shape[0], 1))


class _FakeAdamState:
    def __init__(self, log_param, exp_avg, exp_avg_sq, step):
        self.state = {
            log_param: dict(exp_avg=exp_avg, exp_avg_sq=exp_avg_sq,
                            step=step)}


def test_scale_moment_reset():
    values = np.array([[0.30, 0.20], [0.10, 0.10], [0.40, 0.26]],
                      dtype=np.float32)
    g = _FakeGaussians(values)
    avg = torch.tensor([[1.0, 2.0], [3.0, 4.0], [-5.0, 6.0]])
    sq = torch.tensor([[7.0, 8.0], [9.0, 10.0], [11.0, 12.0]])
    step = torch.tensor(42.0)
    g.optimizer = SimpleNamespace(state=_FakeAdamState(
        g._scaling, avg, sq, step).state)
    sq_before = sq.clone()
    rec = clamp_runtime_zero_moment(g, 0.25, optimizer_state=g.optimizer.state)
    phys = torch.exp(g._scaling.detach())
    hit = torch.tensor(values) > 0.25
    assert int(rec['n_hit_params']) == int(hit.sum()) == 3
    assert int(rec['n_hit_axis0']) == 2 and int(rec['n_hit_axis1']) == 1
    assert bool((phys <= 0.25 + 1e-6).all())
    # hit axes are exactly zero after the call
    assert bool((avg[hit] == 0).all())
    # non-hit axes keep their exact momentum
    assert bool((avg[~hit] == torch.tensor([2.0, 3.0, 4.0])).all())
    assert bool((sq == sq_before).all())
    assert int(rec['step_sum_after']) == 42
    assert rec['exp_avg_sq_unchanged'] is True
    assert rec['step_unchanged'] is True
    assert int(rec['adam_nonzero_before']) == 3
    assert int(rec['adam_nonzero_after']) == 0
    print('PASS scale_moment_reset', json.dumps(
        {k: rec[k] for k in ('n_hit_axis0', 'n_hit_axis1', 'max_before',
                             'after_max')}))


def _tensors(height=24, width=32):
    rgb = torch.zeros((3, height, width))
    gt = torch.zeros((3, height, width))
    depth = torch.full((1, height, width), 5.0)
    alpha = torch.ones((height, width))
    return rgb, gt, depth, alpha


def test_mask_contract():
    height, width = 24, 32
    rgb, gt, depth, alpha = _tensors(height, width)
    # residual only inside the box; outside the box is also high (must be cut)
    rgb[0, 5:12, 6:14] = 0.8
    rgb[0, 20:23, 25:30] = 0.8
    gt[:] = 0.0
    boxes = [[5, 4, 15, 13]]
    lidar = np.full((height, width), 4.0, dtype=np.float32)
    mask, stats = build_train_mask(rgb, gt, depth, alpha, lidar, 0.0, boxes)
    roi = np.zeros((height, width), dtype=bool)
    roi[0:14, 1:21] = True  # 5 px dilation covers the box plus border
    assert stats['mode'] == 'roi'
    assert stats['mask_outside_roi'] == 0
    assert not bool(mask[20:23, 25:30].any())  # no union outside ROI
    assert bool(mask[5:12, 6:14].any())       # photo branch inside ROI
    # no boxes -> zero mask, no fallback
    mask0, stats0 = build_train_mask(rgb, gt, depth, alpha, lidar, 0.0, [])
    assert stats0['mode'] == 'no_box' and int(mask0.sum()) == 0
    # geometry branch inside ROI even with low photo residual
    rgb2, gt2, depth2, alpha2 = _tensors(height, width)
    lidar2 = np.full((height, width), 1.0, dtype=np.float32)
    mask2, stats2 = build_train_mask(rgb2, gt2, depth2, alpha2,
                                     lidar2, 0.0, boxes)
    assert stats2['geom_seed_pixels'] > 0
    assert stats2['mask_outside_roi'] == 0
    assert bool(mask2[5:12, 6:14].any())
    # OFF equivalence
    mask_off, stats_off = build_train_mask(
        rgb, gt, depth, alpha, lidar, 0.0, boxes, mask_on=False)
    assert stats_off['mode'] == 'disabled' and int(mask_off.sum()) == 0
    print('PASS mask_contract', json.dumps(
        {k: stats[k] for k in ('mode', 'pixels', 'roi_pixels',
                               'mask_outside_roi')}))


def _camera(ts, R=None, T=None, md5='x'):
    cam = SimpleNamespace(
        header_ts=float(ts), R=np.eye(3, dtype=np.float32),
        T=np.zeros(3, dtype=np.float32), fx=10.0, fy=10.0, cx=16.0, cy=12.0,
        image_width_input=32, image_height_input=24, frame_uid=int(ts * 10),
        image_md5=md5, uid=int(ts * 10),
        original_image=torch.zeros((3, 24, 32)))
    return cam


def test_observation_queue():
    q = A3ObservationQueue(max_age_sec=2.0)
    q.note_arrival(_camera(10.0, md5='train10'), split='train',
                   arrival_mono=100.0, boxes=[[1, 1, 5, 5]])
    q.note_arrival(_camera(10.5, md5='test10'), split='test', is_test=True,
                   arrival_mono=101.0, boxes=[[1, 1, 5, 5]])
    q.note_arrival(_camera(10.5, md5='fixed'), split='train',
                   is_fixed40=True, arrival_mono=101.0, boxes=[[1, 1, 5, 5]])
    q.note_arrival(_camera(11.0, md5='train11'), split='train',
                   arrival_mono=102.0, boxes=[])
    obs, dt, wm = q.nearest(10.4, decision_mono=102.5)
    assert obs['image_md5'] == 'train10' and abs(dt - 0.4) < 1e-6
    assert q.stats['skipped_test'] == 1 and q.stats['skipped_fixed40'] == 1
    # causal: a record that arrived after the decision instant is not eligible
    obs2, dt2, _ = q.nearest(11.0, decision_mono=101.5)
    assert obs2['image_md5'] == 'train10'
    # 2 s source trim: adding 13.5 evicts the 10.x records
    q.note_arrival(_camera(13.5, md5='train13'), split='train',
                   arrival_mono=105.0, boxes=[])
    obs3, _, _ = q.nearest(10.0, decision_mono=106.0)
    assert obs3['image_md5'] == 'train13'
    print('PASS observation_queue', json.dumps(q.stats))


class _FakeRenderModule:
    def __init__(self, depth_value=2.0):
        self.depth_value = depth_value

    def render(self, cam, gaussians, pipe, bg, scaling_modifier=1.0):
        depth = torch.full((1, 24, 32), self.depth_value)
        alpha = torch.ones((24, 32))
        return dict(surf_depth=depth, rend_alpha=alpha)


def _fake_gaussians(n=64):
    g = SimpleNamespace()
    g.get_xyz = torch.zeros((n, 3))
    return g


def test_source_filter_rejects_roi_front_points():
    import gaussian_renderer
    original_render = gaussian_renderer.render
    gaussian_renderer.render = _FakeRenderModule(depth_value=2.0).render
    try:
        q = A3ObservationQueue()
        cam = _camera(20.0)
        # box covers the whole image so all points are ROI
        q.note_arrival(cam, split='train', arrival_mono=200.0,
                       boxes=[[0, 0, 31, 23]])
        f = A3SourceFilter(_fake_gaussians(), pipe=SimpleNamespace(),
                           background=torch.zeros(3),
                           observation_queue=q, detections={}, map_lock=None,
                           model_path=None, min_updates=0)
        # 3 points in front of the rendered surface, 1 behind it
        xyz = np.array([[0.0, 0.0, 1.0], [0.1, 0.0, 1.5],
                        [-0.1, 0.0, 2.1], [0.0, 0.0, 5.0]], dtype=np.float32)
        keep, info = f.filter_points(xyz, 20.0, is_bootstrap=False)
        assert info['reason'] == 'filtered'
        # z=1.0/1.5 <= 2.0+tau -> reject; z=2.1 also <= 2.0+0.15? no (2.15)
        # z=2.1 is exactly below 2.0+max(0.15,0.03*2.1)=2.15 -> reject
        assert int(info['rejected']) == 3
        assert bool(keep[-1])
        # stale cloud (dt > 0.1 s) -> entire cloud passes and is unknown
        keep2, info2 = f.filter_points(xyz, 25.0, is_bootstrap=False)
        assert int(info2['rejected']) == 0 and info2['reason'] == 'dt'
        # no box -> pass and record no_box
        q2 = A3ObservationQueue()
        q2.note_arrival(_camera(20.0), split='train', arrival_mono=200.0,
                        boxes=[])
        f2 = A3SourceFilter(_fake_gaussians(), pipe=SimpleNamespace(),
                            background=torch.zeros(3),
                            observation_queue=q2, detections={}, map_lock=None,
                            model_path=None, min_updates=0)
        _, info3 = f2.filter_points(xyz, 20.0, is_bootstrap=False)
        assert info3['reason'] == 'no_box' and info3['rejected'] == 0
    finally:
        gaussian_renderer.render = original_render
    print('PASS source_filter_rejects_roi_front_points',
          json.dumps(dict(rejected=int(info['rejected']),
                          dt_reason=info2['reason'],
                          no_box=info3['reason'])))


def test_default_off_equivalence():
    from scene.gaussian_model import GaussianModel
    gm = GaussianModel.__new__(GaussianModel)
    gm._a3_birth_max_scale = None
    gm._a3_step_max_scale = None
    gm._a3_clamp_records = []
    gm._a3_step_index = 0
    gm._scaling = torch.nn.Parameter(torch.log(torch.tensor(
        [[0.4, 0.4]], dtype=torch.float32)))
    gm._opacity = None
    gm.optimizer = None
    assert gm._a3_apply_step_clamp() is None
    assert gm._a3_apply_birth_clamp(torch.zeros((1, 2)), 'x') is not \
        None  # unchanged passthrough
    assert int(torch.exp(gm._scaling).max() > 0.25) == 1
    assert gm._a3_clamp_records == []
    print('PASS default_off_equivalence')


def test_masked_ssim_support():
    a = torch.zeros((3, 16, 16))
    b = torch.zeros((3, 16, 16))
    b[:, :, 8:] = 1.0
    valid = torch.ones((16, 16), dtype=torch.bool)
    valid[:, 8:] = False
    value = masked_ssim(a, b, valid)
    assert abs(float(value) - 1.0) < 1e-5
    print('PASS masked_ssim_support', float(value))


def main():
    test_scale_moment_reset()
    test_mask_contract()
    test_observation_queue()
    test_source_filter_rejects_roi_front_points()
    test_default_off_equivalence()
    test_masked_ssim_support()
    print('ALL_GS_A3_CONTRACT_TESTS_PASS')


if __name__ == '__main__':
    main()
