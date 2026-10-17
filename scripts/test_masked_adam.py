import importlib.util
from pathlib import Path

import torch


_masked_adam_path = Path(__file__).resolve().parents[1] / 'scene' / 'masked_adam.py'
_spec = importlib.util.spec_from_file_location('masked_adam_module', _masked_adam_path)
_masked_adam_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_masked_adam_module)
MaskedAdam = _masked_adam_module.MaskedAdam


def simple_test():
    torch.manual_seed(0)
    # param shaped (8, 3) so leading dim=8 matches mask length
    p = torch.nn.Parameter(torch.zeros((8, 3), dtype=torch.float32))
    # fake gradient: ones
    g = torch.ones_like(p)
    p.grad = g

    opt = MaskedAdam([{'params': [p], 'lr': 0.1, 'betas': (0.9, 0.999), 'eps': 1e-8}], lr=0.1)

    # mask: only update first 3 rows
    mask = torch.tensor([1, 1, 1, 0, 0, 0, 0, 0], dtype=torch.bool)

    before = p.data.clone()
    opt.step(visible_mask=mask)
    after = p.data

    changed_rows = (before - after).abs().sum(dim=1) > 1e-9
    print('Changed rows:', changed_rows.tolist())
    assert changed_rows.sum().item() == 3, 'Exactly 3 rows should be updated'
    print('MaskedAdam basic test passed')


if __name__ == '__main__':
    simple_test()
