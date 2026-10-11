"""E-S6-R3 Task-S1 M1: MaskedAdam correctness vs torch Adam (CPU, no ROS).

Run: conda run -n gs_env python scripts/test_masked_adam_parity.py
"""
import math
import os
import sys

import torch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scene.masked_adam import MaskedAdam  # noqa: E402

TOL = 1e-6
SHAPES = [(8, 3), (8, 1, 3), (8, 15, 3), (8, 1), (8, 2), (8, 4)]
LR, EPS, B1, B2 = 1e-2, 1e-15, 0.9, 0.999


def _params(n, seed):
    g = torch.Generator().manual_seed(seed)
    return [torch.nn.Parameter(torch.randn((n,) + s[1:], generator=g)) for s in SHAPES]


def _set_grads(ps, step, seed):
    g = torch.Generator().manual_seed(seed * 1000 + step)
    for p in ps:
        p.grad = torch.randn(p.shape, generator=g)


def _opt(cls, ps):
    return cls([{'params': [p]} for p in ps], lr=LR, eps=EPS)


def _state(opt, p):
    st = opt.state[p]
    return st['exp_avg'], st['exp_avg_sq']


def test_full_visible_matches_adam():
    for lr_sched in (False, True):
        a, b = _params(8, 1), _params(8, 1)
        oa, ob = _opt(torch.optim.Adam, a), _opt(MaskedAdam, b)
        worst = 0.0
        for k in range(1, 61):
            if lr_sched:
                for o in (oa, ob):
                    for grp in o.param_groups:
                        grp['lr'] = LR * (0.99 ** k)
            _set_grads(a, k, 1)
            _set_grads(b, k, 1)
            oa.step()
            ob.step(visible_mask=torch.ones(8, dtype=torch.bool))
            for pa, pb in zip(a, b):
                worst = max(worst, (pa - pb).abs().max().item())
                for sa, sb in zip(_state(oa, pa), _state(ob, pb)):
                    worst = max(worst, (sa - sb).abs().max().item())
        assert worst <= TOL, f'full-visible max abs diff {worst} (lr_sched={lr_sched})'
        print(f'[M1] full-visible parity ok, lr_sched={lr_sched}, max diff {worst:.3e}')
    assert ob.stats['fallback_full_tensor_steps'] == 0
    assert ob.stats['masked_steps'] == 60 * len(SHAPES)


def test_partial_visible_freezes_invisible_rows():
    ps = _params(8, 2)
    opt = _opt(MaskedAdam, ps)
    ref = [torch.zeros(p.shape, dtype=torch.float64) for p in ps]
    ref_v = [torch.zeros(p.shape, dtype=torch.float64) for p in ps]
    ref_p = [p.detach().clone().double() for p in ps]
    gm = torch.Generator().manual_seed(7)
    worst = 0.0
    for k in range(1, 41):
        mask = torch.rand(8, generator=gm) > 0.5
        mask[0] = True
        before = [(p.detach().clone(), *[s.clone() for s in _state(opt, p)]) if p in opt.state
                  else None for p in ps]
        _set_grads(ps, k, 2)
        grads = [p.grad.detach().clone().double() for p in ps]
        opt.step(visible_mask=mask)
        bc1, bc2 = 1 - B1 ** k, 1 - B2 ** k
        for i, p in enumerate(ps):
            m = mask.view((-1,) + (1,) * (p.dim() - 1)).expand_as(p)
            ref[i] = torch.where(m, B1 * ref[i] + (1 - B1) * grads[i], ref[i])
            ref_v[i] = torch.where(m, B2 * ref_v[i] + (1 - B2) * grads[i] ** 2, ref_v[i])
            upd = ref[i] / (ref_v[i].sqrt() / math.sqrt(bc2) + EPS)
            ref_p[i] = torch.where(m, ref_p[i] - LR / bc1 * upd, ref_p[i])
            worst = max(worst, (p.detach().double() - ref_p[i]).abs().max().item())
            ea, es = _state(opt, p)
            worst = max(worst, (ea.double() - ref[i]).abs().max().item())
            worst = max(worst, (es.double() - ref_v[i]).abs().max().item())
            if before[i] is not None:
                inv = ~mask
                assert torch.equal(p.detach()[inv], before[i][0][inv]), 'invisible param changed'
                assert torch.equal(ea[inv], before[i][1][inv]), 'invisible exp_avg changed'
                assert torch.equal(es[inv], before[i][2][inv]), 'invisible exp_avg_sq changed'
    assert worst <= TOL, f'partial-visible max diff vs reference {worst}'
    print(f'[M1] partial-visible: invisible rows bitwise frozen; ref diff {worst:.3e}')


def test_empty_mask_and_counters():
    ps = _params(8, 3)
    opt = _opt(MaskedAdam, ps)
    _set_grads(ps, 1, 3)
    opt.step(visible_mask=torch.ones(8, dtype=torch.bool))
    snap = [p.detach().clone() for p in ps]
    _set_grads(ps, 2, 3)
    opt.step(visible_mask=torch.zeros(8, dtype=torch.bool))
    assert all(torch.equal(p.detach(), s) for p, s in zip(ps, snap)), 'empty mask moved params'
    assert opt.stats['empty_mask_steps'] == len(SHAPES)
    _set_grads(ps, 3, 3)
    opt.step(visible_mask=torch.ones(5, dtype=torch.bool))
    assert opt.stats['fallback_full_tensor_steps'] == len(SHAPES), opt.stats
    _set_grads(ps, 4, 3)
    opt.step()
    assert opt.stats['no_mask_steps'] == len(SHAPES), opt.stats
    assert opt.stats['fallback_full_tensor_steps'] == len(SHAPES), 'no-mask must not count as fallback'
    print('[M1] empty-mask / fallback / no-mask counters ok', opt.stats)


if __name__ == '__main__':
    test_full_visible_matches_adam()
    test_partial_visible_freezes_invisible_rows()
    test_empty_mask_and_counters()
    print('[M1] ALL PASS')
