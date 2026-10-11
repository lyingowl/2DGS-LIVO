import math
import torch
from torch.optim import Optimizer


class MaskedAdam(Optimizer):
    """Adam optimizer that can apply updates only to a boolean-visible mask

    Usage: construct like torch.optim.Adam (same param_groups). Call
    `step(visible_mask=mask_tensor)` where `mask_tensor` is a 1D boolean
    tensor of length P matching the leading dimension of per-point params.

    If a parameter tensor does not have a leading dimension equal to
    mask.numel(), the optimizer falls back to applying Adam update to the
    entire tensor (unchanged behavior for global params).
    """

    def __init__(self, params, lr=1e-3, betas=(0.9, 0.999), eps=1e-8, weight_decay=0):
        defaults = dict(lr=lr, betas=betas, eps=eps, weight_decay=weight_decay)
        super().__init__(params, defaults)
        # Audit counters: pure Python integers, never GPU tensors
        self.stats = {
            'masked_steps': 0,
            'empty_mask_steps': 0,
            'fallback_full_tensor_steps': 0,
            'no_mask_steps': 0,
        }

    def step(self, visible_mask=None, closure=None):
        loss = None
        if closure is not None:
            loss = closure()

        if visible_mask is not None:
            if not isinstance(visible_mask, torch.Tensor):
                visible_mask = torch.tensor(visible_mask, dtype=torch.bool)
            visible_mask = visible_mask.to(self.param_groups[0]['params'][0].device)

        for group in self.param_groups:
            for p in group['params']:
                if p.grad is None:
                    continue
                grad = p.grad
                if grad.is_sparse:
                    raise RuntimeError('MaskedAdam does not support sparse gradients')

                state = self.state.setdefault(p, {})

                # State initialization
                if 'step' not in state:
                    state['step'] = 0
                    state['exp_avg'] = torch.zeros_like(p.data)
                    state['exp_avg_sq'] = torch.zeros_like(p.data)

                exp_avg = state['exp_avg']
                exp_avg_sq = state['exp_avg_sq']
                beta1, beta2 = group['betas']

                state['step'] += 1
                bias_correction1 = 1 - beta1 ** state['step']
                bias_correction2 = 1 - beta2 ** state['step']

                lr = group['lr']
                eps = group['eps']

                # If mask provided and matches first dim, update only masked rows
                if visible_mask is not None and p.dim() >= 1 and p.shape[0] == visible_mask.numel():
                    idx = visible_mask.nonzero(as_tuple=False).squeeze(1)
                    if idx.numel() == 0:
                        self.stats['empty_mask_steps'] += 1
                        continue

                    self.stats['masked_steps'] += 1
                    g_sub = grad[idx]
                    exp_avg_sub = exp_avg[idx]
                    exp_avg_sq_sub = exp_avg_sq[idx]

                    exp_avg_sub.mul_(beta1).add_(g_sub, alpha=1 - beta1)
                    exp_avg_sq_sub.mul_(beta2).addcmul_(g_sub, g_sub, value=1 - beta2)

                    denom = (exp_avg_sq_sub.sqrt() / math.sqrt(bias_correction2)).add_(eps)
                    step_size = lr / bias_correction1

                    update = exp_avg_sub / denom
                    if group.get('weight_decay', 0) != 0:
                        update = update + group['weight_decay'] * p.data[idx]

                    p.data[idx] = p.data[idx] - step_size * update

                    # store back
                    exp_avg[idx] = exp_avg_sub
                    exp_avg_sq[idx] = exp_avg_sq_sub
                else:
                    # Full-tensor Adam update (fallback)
                    if visible_mask is not None:
                        # visible_mask provided but shape mismatch: record as fallback
                        self.stats['fallback_full_tensor_steps'] += 1
                    else:
                        # No mask provided: standard full-tensor update
                        self.stats['no_mask_steps'] += 1

                    exp_avg.mul_(beta1).add_(grad, alpha=1 - beta1)
                    exp_avg_sq.mul_(beta2).addcmul_(grad, grad, value=1 - beta2)

                    denom = (exp_avg_sq.sqrt() / math.sqrt(bias_correction2)).add_(eps)
                    step_size = lr / bias_correction1

                    update = exp_avg / denom
                    if group.get('weight_decay', 0) != 0:
                        update = update + group['weight_decay'] * p.data

                    p.data.add_(update, alpha=-step_size)

        return loss
