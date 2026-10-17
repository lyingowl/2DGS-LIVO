#!/usr/bin/env python3
"""Minimal CPU check for D7 limited snapshot capture (no ROS/GPU/bag)."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from utils.dynamic_cleanup_capture import CleanupSnapshotRecorder  # noqa: E402

OUT = ROOT / 'output/s6/tmr_preflight/dynamic_cleanup_render_d7/checks/capture_cpu.json'


class FakeGaussians:
    def __init__(self, n=5):
        self._xyz = torch.arange(n * 3, dtype=torch.float32).reshape(n, 3)
        self._features_dc = torch.ones(n, 1, 3)
        self._features_rest = torch.ones(n, 3, 3)
        self._opacity = torch.ones(n, 1)
        self._scaling = torch.ones(n, 2)
        self._rotation = torch.ones(n, 4)
        self.active_sh_degree = 2
        self.max_sh_degree = 3


def snap(version, bag_time, cells=None):
    return dict(version=version, bag_time_sec=bag_time, cells=cells or [[1, 2, 3]],
                recv_age_ms=1.0)


def main():
    checks = {}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        cfg = dict(
            schema='tmr-d7-snapshot-capture-config-v1', dir=str(tmp / 'snapshots'),
            bag_origin_sec=0.0, max_snapshots=3, white_background=False,
            person_windows=[dict(name='uid31', start=8.0, end=12.0, label_uid=31),
                            dict(name='uid79', start=24.0, end=27.0, label_uid=79)],
            selection_rule='test')
        (tmp / 'cfg.json').write_text(json.dumps(cfg))
        rec = CleanupSnapshotRecorder(tmp / 'cfg.json')
        g = FakeGaussians()
        mask1 = np.array([True, False, True, False, False])
        c1 = rec.consider(g, mask1, snap(101, 9.0), {}, 1, n_total=5, n_match=2,
                          moving_match=1, static_match=0)
        checks['candidate_uid31'] = bool(c1 is not None and 'uid31' in c1.groups)
        rec.commit(c1, success=True)
        # Zero-mask fallback in uid79 window.
        c2 = rec.consider(g, np.zeros(5, dtype=bool), snap(102, 25.0), {}, 2,
                          n_total=5, n_match=0, moving_match=0, static_match=0)
        checks['zero_fallback_selected'] = bool(c2 is not None and c2.groups == ['uid79'])
        rec.commit(c2, success=False)
        # ROI-out max: 2 then 3, second replaces first.
        c3 = rec.consider(g, np.array([True, True, False, False, False]),
                          snap(103, 15.0), {}, 3, n_total=5, n_match=2,
                          moving_match=0, static_match=0)
        rec.commit(c3, success=True)
        c4 = rec.consider(g, np.array([True, True, True, False, False]),
                          snap(104, 16.0), {}, 4, n_total=5, n_match=3,
                          moving_match=0, static_match=0)
        rec.commit(c4, success=True)
        manifest = rec.close()
        state = np.load(tmp / 'snapshots/uid31/state.npz')
        mask = np.load(tmp / 'snapshots/uid31/mask.npy')
        meta31 = json.loads((tmp / 'snapshots/uid31/meta.json').read_text())
        meta79 = json.loads((tmp / 'snapshots/uid79/meta.json').read_text())
        meta_out = json.loads((tmp / 'snapshots/roi_out_max/meta.json').read_text())
        checks['state_roundtrip'] = bool(
            np.array_equal(state['_xyz'], g._xyz.numpy())
            and np.array_equal(state['mask'], mask1)
            and np.array_equal(state['_features_rest'], g._features_rest.numpy()))
        checks['mask_and_meta_uid31'] = bool(
            mask.sum() == 2 and meta31['delete_n'] == 2
            and meta31['success'] is True and meta31['active_sh_degree'] == 2)
        checks['zero_mask_fallback_meta'] = bool(
            meta79['delete_n'] == 0 and meta79['success'] is False
            and meta79['selected_reason'] == 'zero_mask_fallback')
        checks['roi_out_max_replaced'] = bool(
            meta_out['version'] == 104 and meta_out['roi_out'] == 3
            and len(manifest['groups']) == 3 and manifest['writes'])
        checks['no_writer_errors'] = not manifest['errors']
    checks['all'] = all(checks.values())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(dict(schema='tmr-d7-capture-cpu-check-v1', checks=checks),
                              indent=2, sort_keys=True) + '\n')
    print(json.dumps(checks, indent=2, sort_keys=True))
    return 0 if checks['all'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
