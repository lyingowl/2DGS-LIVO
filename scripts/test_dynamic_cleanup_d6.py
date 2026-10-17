#!/usr/bin/env python3
"""SVC-D6 CPU checks: D5 cell boundary, exact matching, batch guard, real prune.

No ROS, CUDA, bag replay or detector is started.  The prune check uses the real
``GaussianModel.prune_points`` entry with a CPU optimizer, so parameter rows,
optimizer moments and per-point statistics are verified together.
"""
from __future__ import annotations

import csv
import json
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT))

from scene.gaussian_model import GaussianModel
from utils.dynamic_cleanup import (
    ExternalDynamicCleanup, cells_from_xyz, encode_cells, match_mask,
    batch_cap, load_rois, CSV_FIELDS, parse_status,
)

ROOT = Path(__file__).resolve().parents[1]
ROI = ROOT / 'output/s6/tmr_preflight/dynamic_cleanup_d6/rois_d6.json'
OUT = ROOT / 'output/s6/tmr_preflight/dynamic_cleanup_d6/checks/cpu.json'


def make_model(points):
    n = len(points)
    model = GaussianModel(0)
    model._xyz = torch.nn.Parameter(torch.tensor(points, dtype=torch.float32))
    model._features_dc = torch.nn.Parameter(torch.zeros(n, 1, 3))
    model._features_rest = torch.nn.Parameter(torch.zeros(n, 0, 3))
    model._opacity = torch.nn.Parameter(torch.zeros(n, 1))
    model._scaling = torch.nn.Parameter(torch.zeros(n, 2))
    model._rotation = torch.nn.Parameter(torch.zeros(n, 4))
    model.xyz_gradient_accum = torch.zeros(n, 1)
    model.denom = torch.zeros(n, 1)
    model.max_radii2D = torch.zeros(n)
    model.prune_radii = None
    model.merge_grad_accum = None
    model.merge_grad_denom = None
    model.optimizer = torch.optim.Adam([
        dict(params=[p], name=name, lr=1e-3) for name, p in (
            ('xyz', model._xyz), ('f_dc', model._features_dc),
            ('f_rest', model._features_rest), ('opacity', model._opacity),
            ('scaling', model._scaling), ('rotation', model._rotation))
    ])
    for group in model.optimizer.param_groups:
        group['params'][0].grad = torch.zeros_like(group['params'][0])
    model.optimizer.step()
    model.optimizer.zero_grad(set_to_none=True)
    return model


def blank_cleanup(log_path):
    obj = ExternalDynamicCleanup.__new__(ExternalDynamicCleanup)
    obj.voxel_size = 0.1
    obj.frame_id = 'camera_init'
    obj.max_fraction = 1.0
    obj.max_age_sec = 1.0
    obj.max_cells = 20000
    obj.rois = load_rois(ROI)
    obj._lock = threading.Lock()
    obj._latest = None
    obj._last_version = None
    obj._closed = False
    obj._static_initial = None
    obj._static_cum_deleted = 0
    obj._mono_fn = time.monotonic_ns
    obj._unix_fn = time.time
    obj.counters = dict(
        snapshots=0, replaced=0, consumed=0, state_skipped=0,
        old_version=0, stale_age=0, stale_before_prune=0,
        frame_mismatch=0, invalid=0,
        guard_rejected=0, guard_rejected_points=0, cleanup_events=0,
        deleted_total=0, moving_deleted_total=0, static_deleted_total=0,
        no_match_versions=0)
    obj._log_path = Path(log_path)
    obj._log_stream = open(obj._log_path, 'w', newline='')
    obj._writer = csv.DictWriter(obj._log_stream, fieldnames=CSV_FIELDS)
    obj._writer.writeheader()
    return obj


def snapshot(cells, version=7, state='confirmed', recv=None,
             recv_mono_ns=None):
    return dict(schema='tmr-d6-cleanup-v1', version=version, state=state,
                frame_id='camera_init', voxel_size=0.1,
                cells=[[int(v) for v in row] for row in cells],
                recv_unix=time.time() if recv is None else recv,
                recv_mono_ns=recv_mono_ns,
                publish_unix=time.time(), reason='confirmed_cells',
                counts={}, received_mono_ns=0)


def main():
    checks = {}
    points = np.asarray([
        [-0.3, 0.0, 0.0],
        [0.3, 0.0, 0.0],
        [0.1, 0.0, 0.0],
        [-0.1, 0.0, 0.0],
        [1.25, -2.75, 0.35],
        [4.48, 0.35, 1.99],
    ], dtype=np.float32)
    cells = cells_from_xyz(points)
    # D5 C++ uses floor(double(float32 value)/0.1).  float32 division would
    # round -0.3 to -3; the double rule must give -4.
    checks['negative_boundary_floor'] = bool(cells[0, 0] == -4)
    checks['float32_naive_would_differ'] = bool(
        int(np.floor(points[0, 0] / np.float32(0.1))) == -3)
    codes = encode_cells(cells)
    checks['codes_injective_small'] = len(set(codes.tolist())) == len(cells)
    try:
        encode_cells([[1 << 20, 0, 0]])
        checks['range_reject'] = False
    except ValueError:
        checks['range_reject'] = True

    confirmed = [cells[0], cells[5]]
    match, n_total, n_match = match_mask(points, confirmed)
    checks['exact_match_counts'] = bool(n_match == 2 and n_total == 6)
    checks['exact_match_indices'] = bool(match[0] and match[5]
                                         and not match[1:5].any())
    checks['cap_floor'] = bool(batch_cap(6, 0.01) == 0
                               and batch_cap(250, 0.01) == 2)
    parsed = parse_status(json.dumps(dict(
        cleanup_schema='tmr-d6-cleanup-v1', cleanup_voxel_size=0.1,
        cleanup_cells=[[1, -2, 3]], state='confirmed', frame_id='camera_init',
        source=dict(bag_record_index=42), recv_unix=123.5,
        recv_mono_ns=987654321)))
    checks['status_snapshot_atomic_fields'] = bool(
        parsed is not None and parsed['version'] == 42
        and parsed['cells'] == [[1, -2, 3]]
        and parsed['voxel_size'] == 0.1 and parsed['recv_unix'] == 123.5
        and parsed['recv_mono_ns'] == 987654321)
    checks['status_rejects_bad_json'] = parse_status('{not json') is None

    with tempfile.TemporaryDirectory() as tmp:
        # Guard path: matched 2 > floor(0.01*6)=0 -> whole batch discarded.
        model = make_model(points)
        obj = blank_cleanup(Path(tmp) / 'guard.csv')
        obj.max_fraction = 0.01
        obj._latest = snapshot(confirmed, version=7)
        result = obj.consume(model, 1)
        checks['guard_discarded_whole_batch'] = bool(
            result['deleted'] == 0 and len(model.get_xyz) == 6
            and obj.counters['guard_rejected'] == 1
            and obj.counters['guard_rejected_points'] == 2)
        obj._log_stream.close()

        # Real prune path: cap allows it; every parameter and optimizer row
        # plus per-point statistics must shrink by the same two points.
        model = make_model(points)
        obj = blank_cleanup(Path(tmp) / 'prune.csv')
        obj._latest = snapshot(confirmed, version=8)
        result = obj.consume(model, 2)
        lengths = {
            'xyz': len(model._xyz), 'f_dc': len(model._features_dc),
            'f_rest': len(model._features_rest), 'opacity': len(model._opacity),
            'scaling': len(model._scaling), 'rotation': len(model._rotation),
            'grad': len(model.xyz_gradient_accum), 'denom': len(model.denom),
            'radii': len(model.max_radii2D),
        }
        state_lengths = []
        for group in model.optimizer.param_groups:
            state = model.optimizer.state.get(group['params'][0], {})
            state_lengths.append(int(state['exp_avg'].shape[0]))
        checks['real_prune_deleted'] = bool(result['deleted'] == 2)
        checks['state_all_sliced'] = bool(all(v == 4 for v in lengths.values()))
        checks['optimizer_moments_sliced'] = bool(state_lengths
                                                  and all(v == 4 for v in state_lengths))
        checks['map_epoch_advanced'] = bool(model.map_epoch > 0)
        checks['retained_are_other_points'] = bool(
            torch.allclose(model._xyz.detach(),
                           torch.tensor(points[[1, 2, 3, 4]], dtype=torch.float32)))
        obj._log_stream.close()

        # Minimal prune-boundary age recheck: entry is fresh, then the same
        # monotonic clock advances 110 ms after matching.  The batch must not
        # call prune_points and the consumed version must not be retried.
        model = make_model(points)
        obj = blank_cleanup(Path(tmp) / 'stale_before_prune.csv')
        obj.max_age_sec = 0.1
        obj._latest = snapshot(confirmed, version=12, recv=1000.0,
                               recv_mono_ns=1_000_000_000)
        ticks = iter([1_000_000_000, 1_110_000_000])
        obj._mono_fn = lambda: next(ticks)
        obj._unix_fn = lambda: 1000.0
        r_recheck = obj.consume(model, 6)
        checks['stale_before_prune_no_delete'] = bool(
            r_recheck['deleted'] == 0
            and r_recheck['note'] == 'stale_before_prune'
            and float(r_recheck['prune_age_ms']) >= 110.0
            and len(model.get_xyz) == 6
            and obj.counters['stale_before_prune'] == 1
            and obj.counters['cleanup_events'] == 0)
        obj._latest = snapshot(confirmed, version=12, recv=2000.0,
                               recv_mono_ns=1_110_000_000)
        obj._mono_fn = lambda: 1_110_000_000
        r_retry = obj.consume(model, 7)
        checks['stale_version_not_retried'] = bool(
            r_retry is None and obj.counters['old_version'] == 1)
        obj._log_stream.close()

        # Old version / candidate / stale age are consumed once but never deleted.
        model = make_model(points)
        obj = blank_cleanup(Path(tmp) / 'skip.csv')
        obj._last_version = 9
        obj._latest = snapshot(confirmed, version=9)
        r_old = obj.consume(model, 3)
        obj._latest = snapshot(confirmed, version=10, state='candidate')
        r_candidate = obj.consume(model, 4)
        obj._latest = snapshot(confirmed, version=11, recv=0.0)
        r_stale = obj.consume(model, 5)
        checks['old_candidate_stale_no_delete'] = bool(
            r_old is None and r_candidate['deleted'] == 0
            and r_stale['deleted'] == 0 and len(model.get_xyz) == 6
            and obj.counters['old_version'] == 1
            and obj.counters['state_skipped'] == 1
            and obj.counters['stale_age'] == 1)
        obj._log_stream.close()

    checks['all'] = all(checks.values())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(dict(schema='tmr-d6-cpu-check-v1', checks=checks),
                              indent=2, sort_keys=True) + '\n')
    print(json.dumps(checks, indent=2, sort_keys=True))
    return 0 if checks['all'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
