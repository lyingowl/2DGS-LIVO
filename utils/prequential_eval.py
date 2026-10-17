"""T-S6-R3-Q1 prequential (sequential hold-out) evaluation.

Frozen protocol: plan.md section 12.8.12.  A frame is evaluated exactly once,
on the first time it is selected for training, before it participates in that
training iteration; the frame then trains as usual.  This module contains the
pure order/uniqueness bookkeeping plus the CSV archives, so
``scripts/test_prequential_order.py`` can verify the acceptance clauses 1/2
without ROS or CUDA.

Frozen mask contract (M-detector pack, see
``docs/stage6/s6_r3q1_mdetector_interface.md``):
  PNG, mode L, size == camera render size, values exactly one of
  0 = static, 1 = dynamic, 2 = unknown.
  - PSNR_static  : pixels with value 0 only (dynamic and unknown excluded)
  - PSNR_dynamic : pixels with value 1 only
  - PSNR_full    : all pixels
  - n_unknown_pixels is reported separately and never folded into static.
A missing or malformed mask is a hard error (mask_dir set) so a silent
fallback can never turn dynamic/unknown pixels into "static".

Default OFF: ``train_slam.py`` constructs no evaluator unless
``--prequential_eval`` is passed, and then all inputs are read-only; the
training sampling distribution is untouched.
"""

import csv
import hashlib
import json
import math
import os
import time

from utils.rgb_metrics import (METRIC_FIELDS, METRIC_VERSION, AGGREGATE_FIELDS,
                               metric_record, aggregate_records, ensure_csv_schema)

SCHEMA_VERSION = 2

MASK_STATIC = 0
MASK_DYNAMIC = 1
MASK_UNKNOWN = 2
MASK_VALUES = (MASK_STATIC, MASK_DYNAMIC, MASK_UNKNOWN)


class PrequentialOrderError(RuntimeError):
    """Raised when the prequential ordering/uniqueness contract is violated."""


class PrequentialTracker:
    """Order/uniqueness bookkeeping with B-2 separated event phases.

    Phases per selection: ``eval`` (first selection only), ``selected``,
    then exactly one of ``optimized`` / ``skipped`` (when the training loop
    reports the outcome).  A single ``trained`` field is intentionally NOT
    used: selection is not proof that backward/optimizer actually ran.
    """

    def __init__(self):
        self.eval_iter = {}
        self.select_iter = {}
        self.optimized_iter = {}
        self.skipped_iter = {}
        self.eval_seq = {}
        self.selections_by_uid = {}
        self.events = []          # ordered (phase, uid, iteration)
        self.order_violations = []
        self.duplicate_evaluations = []

    def needs_evaluation(self, uid: int) -> bool:
        return int(uid) not in self.eval_iter

    def note_evaluated(self, uid: int, iteration: int, seq: int = 0):
        uid = int(uid)
        if uid in self.eval_iter:
            self.duplicate_evaluations.append((uid, iteration))
            raise PrequentialOrderError(
                f'uid {uid} evaluated twice (first at iter {self.eval_iter[uid]}, '
                f'again at iter {iteration})')
        if uid in self.select_iter:
            self.order_violations.append(
                ('select_before_eval', uid, self.select_iter[uid], iteration))
            raise PrequentialOrderError(
                f'uid {uid} selected at iter {self.select_iter[uid]} before '
                f'evaluation at iter {iteration}')
        self.eval_iter[uid] = int(iteration)
        self.eval_seq[uid] = int(seq)
        self.events.append(('eval', uid, int(iteration)))

    def note_selected(self, uid: int, iteration: int):
        uid = int(uid)
        if uid not in self.eval_iter:
            self.order_violations.append(('select_before_eval', uid, None, iteration))
            raise PrequentialOrderError(
                f'uid {uid} selected for training at iter {iteration} before evaluation')
        self.select_iter.setdefault(uid, int(iteration))
        self.selections_by_uid[uid] = self.selections_by_uid.get(uid, 0) + 1
        self.events.append(('selected', uid, int(iteration)))

    def note_outcome(self, uid: int, iteration: int, optimized: bool,
                     skip_reason: str = ''):
        uid = int(uid)
        if uid not in self.select_iter:
            self.order_violations.append(('outcome_before_select', uid, None, iteration))
            raise PrequentialOrderError(
                f'uid {uid} outcome at iter {iteration} before selection')
        phase = 'optimized' if optimized else 'skipped'
        if optimized:
            self.optimized_iter.setdefault(uid, int(iteration))
        else:
            self.skipped_iter[uid] = self.skipped_iter.get(uid, 0) + 1
        self.events.append((phase, uid, int(iteration)))

    def first_event_phase(self, uid: int):
        for phase, ev_uid, _ in self.events:
            if ev_uid == int(uid):
                return phase
        return None

    @property
    def n_evaluated(self) -> int:
        return len(self.eval_iter)

    @property
    def n_selected(self) -> int:
        return len(self.select_iter)

    @property
    def n_optimized(self) -> int:
        return len(self.optimized_iter)

    @property
    def n_skipped(self) -> int:
        return sum(self.skipped_iter.values())

    def summary(self) -> dict:
        first_phase = {}
        for phase, uid, _ in self.events:
            if uid not in first_phase:
                first_phase[uid] = phase
        return {
            'n_evaluated': self.n_evaluated,
            'n_selected': self.n_selected,
            'n_optimized': self.n_optimized,
            'n_skipped': self.n_skipped,
            'n_events': len(self.events),
            'order_violations': list(self.order_violations),
            'duplicate_evaluations': list(self.duplicate_evaluations),
            'all_first_events_are_eval':
                all(ph == 'eval' for ph in first_phase.values()),
        }


def camera_image_md5(cam) -> str:
    """MD5 of the uint8 image reconstructed from ``cam.original_image``.

    Delegates to the canonical implementation in :mod:`utils.image_identity` so the
    prequential table, the frame-identity probe and production training all agree.
    """
    from utils.image_identity import camera_image_md5 as _canonical
    return _canonical(cam)


def load_three_class_mask(path: str, height: int, width: int):
    """Load and validate a frozen-contract 3-class mask (see module docstring)."""
    import numpy as np
    from PIL import Image

    if not os.path.exists(path):
        raise FileNotFoundError(f'[prequential] missing mask: {path}')
    with Image.open(path) as im:
        arr = np.asarray(im.convert('L'), dtype=np.uint8)
    if arr.shape[0] != int(height) or arr.shape[1] != int(width):
        raise ValueError(
            f'[prequential] mask shape {tuple(arr.shape)} != render shape '
            f'({int(height)}, {int(width)}) for {path}')
    values = set(int(v) for v in np.unique(arr).tolist())
    if not values.issubset(set(MASK_VALUES)):
        raise ValueError(
            f'[prequential] mask values {sorted(values)} for {path} violate the '
            f'frozen contract {{0=static, 1=dynamic, 2=unknown}}')
    return arr


def subset_psnr(image, gt, selector):
    """PSNR over pixels; empty domains return (NaN, 0), never a valid score."""
    record = metric_record(image, gt, selector)
    return record['psnr'], record['n_elements'] // 3


def evaluate_render_metrics(image, gt, mask_np=None, mask_source=''):
    """Compute the three-column metrics from rendered/GT tensors and a mask.

    ``image`` and ``gt`` are (3,H,W) in [0,1] on the same device.
    ``mask_np`` is the uint8 HxW array or None (live / full-only mode).
    """
    import torch

    image = torch.clamp(image, 0.0, 1.0)
    gt = torch.clamp(gt, 0.0, 1.0)
    metrics = {
        'psnr_full': None,
        'psnr_static': None,
        'psnr_dynamic': None,
        'n_static_pixels': 0,
        'n_dynamic_pixels': 0,
        'n_unknown_pixels': 0,
        'n_total_pixels': int(image.shape[1] * image.shape[2]),
        'mask_source': mask_source,
        'mask_found': 0,
    }
    full_record = metric_record(image, gt)
    metrics.update({k: full_record[k] for k in METRIC_FIELDS})
    metrics['psnr_full'] = full_record['psnr']
    if mask_np is None:
        return metrics
    mask = torch.from_numpy(mask_np).to(device=image.device)
    metrics['mask_found'] = 1
    static_sel = mask == MASK_STATIC
    dynamic_sel = mask == MASK_DYNAMIC
    metrics['n_static_pixels'] = int(static_sel.sum().item())
    metrics['n_dynamic_pixels'] = int(dynamic_sel.sum().item())
    metrics['n_unknown_pixels'] = int((mask == MASK_UNKNOWN).sum().item())
    for name, selector in [('static', static_sel), ('dynamic', dynamic_sel)]:
        record = metric_record(image, gt, selector, mask_id=name,
                               eval_event_id=full_record['eval_event_id'])
        metrics['psnr_' + name] = record['psnr']
        metrics.update({name + '_' + k: record[k] for k in METRIC_FIELDS
                        if k not in ('image_md5', 'eval_event_id')})
    return metrics


def _median_p10(values):
    vals = sorted(float(v) for v in values)
    if not vals:
        return None, None, None, None

    def q(p):
        if len(vals) == 1:
            return vals[0]
        pos = p * (len(vals) - 1)
        lo = int(math.floor(pos))
        hi = min(lo + 1, len(vals) - 1)
        frac = pos - lo
        return vals[lo] * (1 - frac) + vals[hi] * frac

    return q(0.5), q(0.1), vals[0], vals[-1]


FRAME_FIELDS = [
    'schema', 'run_id', 'iteration', 'uid', 'split', 'seq', 'window_index',
    'header_ts', 'ts', 'lidar_cloud_ts', 'replay_index', 'image_md5',
    'psnr_full', 'l1_full', 'psnr_static', 'psnr_dynamic',
    'n_dynamic_pixels', 'n_unknown_pixels', 'n_total_pixels', 'n_static_pixels',
    'mask_source', 'mask_found', 'eval_ms', 'first_eval', 'selected',
    'map_epoch', 'n_gaussians_eval', 'snapshot_mode',
] + [k for k in METRIC_FIELDS if k != 'image_md5'] + [
    name + '_' + k for name in ('static', 'dynamic') for k in METRIC_FIELDS
    if k not in ('image_md5', 'eval_event_id')]

OUTCOME_FIELDS = [
    'schema', 'run_id', 'uid', 'iteration', 'event', 'skip_reason',
    'eval_seq', 'eval_iteration', 'first_selection',
]

UID_FIELDS = [
    'schema', 'run_id', 'uid', 'split', 'header_ts', 'ts', 'lidar_cloud_ts',
    'replay_index', 'image_md5', 'image_name', 'first_eval_iteration',
    'first_eval_seq',
]

WINDOW_FIELDS = [
    'schema', 'run_id', 'window_index', 'n_frames', 'first_uid', 'last_uid',
    'first_iteration', 'last_iteration', 'psnr_full_median', 'psnr_full_p10',
    'psnr_full_min', 'psnr_full_max', 'psnr_static_median', 'psnr_dynamic_median',
    'n_dynamic_pixels', 'n_unknown_pixels', 'complete',
] + list(METRIC_FIELDS) + list(AGGREGATE_FIELDS)


class PrequentialEvaluator:
    """Frame-level prequential recorder with order/uniqueness enforcement.

    Parameters
    ----------
    eval_fn : callable(cam, iteration) -> dict
        Gated render/eval function returning metrics (see
        ``evaluate_render_metrics``).  The evaluator calls it exactly once per
        uid, on that uid's first selection.
    csv_path / uid_map_path / window_csv_path : str or None
        Archive paths.  Parent directories are created.
    window_size : int
        Number of triggers per window-level summary row (frozen suggestion:
        32, i.e. the training window size).  0 disables window summaries.
    run_id : str
        Label written into every row.
    strict : bool
        Raise PrequentialOrderError on duplicate evaluation or train-before-eval.
    """

    def __init__(self, eval_fn, csv_path=None, uid_map_path=None,
                 window_csv_path=None, outcome_csv_path=None, window_size=32,
                 run_id='', strict=True):
        self.eval_fn = eval_fn
        self.csv_path = csv_path
        self.uid_map_path = uid_map_path
        self.window_csv_path = window_csv_path
        self.outcome_csv_path = outcome_csv_path
        self.window_size = int(window_size or 0)
        self.run_id = str(run_id or '')
        self.strict = bool(strict)
        self.tracker = PrequentialTracker()
        self._seq = 0
        self._window_rows = []
        self._window_values = []
        self._window_static = []
        self._window_dynamic = []
        self._window_dynamic_px = 0
        self._window_unknown_px = 0
        self._started = time.time()
        self._closed = False

    @property
    def n_evaluated(self) -> int:
        return self._seq

    def _write_row(self, path, fields, row):
        if not path:
            return
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        ensure_csv_schema(path, fields)
        exists = os.path.exists(path) and os.path.getsize(path) > 0
        with open(path, 'a', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            if not exists:
                writer.writeheader()
            writer.writerow(row)

    def _float_or_empty(self, value):
        return '' if value is None else float(value)

    def run(self, cam, iteration: int, split: str = 'train') -> bool:
        """Record one selection; evaluate first (once), then mark selected.

        Must be called while the training lock is held (the caller controls the
        snapshot): evaluation and the training forward then share one map
        snapshot (B-1).  The outcome (optimized/skipped) is reported separately
        through ``note_outcome`` (B-2).
        """
        uid = int(getattr(cam, 'uid', -1))
        if not self.tracker.needs_evaluation(uid):
            self.tracker.note_selected(uid, iteration)
            return False
        t0 = time.time()
        metrics = self.eval_fn(cam, iteration)
        eval_ms = float(metrics.get('eval_ms', (time.time() - t0) * 1000.0))
        self._seq += 1
        self.tracker.note_evaluated(uid, iteration, seq=self._seq)
        self.tracker.note_selected(uid, iteration)

        window_index = (self._seq - 1) // self.window_size if self.window_size > 0 else 0
        image_md5 = str(metrics.get('image_md5') or camera_image_md5(cam))
        row = {
            'schema': SCHEMA_VERSION,
            'run_id': self.run_id,
            'iteration': int(iteration),
            'uid': uid,
            'split': str(split),
            'seq': self._seq,
            'window_index': window_index,
            'header_ts': float(getattr(cam, 'header_ts', float('nan'))),
            'ts': float(getattr(cam, 'ts', float('nan'))),
            'lidar_cloud_ts': float(getattr(cam, 'lidar_cloud_ts', float('nan'))),
            'replay_index': int(getattr(cam, 'replay_index', uid)),
            'image_md5': image_md5,
            'psnr_full': self._float_or_empty(metrics.get('psnr_full')),
            'l1_full': self._float_or_empty(metrics.get('l1_full')),
            'psnr_static': self._float_or_empty(metrics.get('psnr_static')),
            'psnr_dynamic': self._float_or_empty(metrics.get('psnr_dynamic')),
            'n_dynamic_pixels': int(metrics.get('n_dynamic_pixels', 0)),
            'n_unknown_pixels': int(metrics.get('n_unknown_pixels', 0)),
            'n_total_pixels': int(metrics.get('n_total_pixels', 0)),
            'n_static_pixels': int(metrics.get('n_static_pixels', 0)),
            'mask_source': str(metrics.get('mask_source', '')),
            'mask_found': int(metrics.get('mask_found', 0)),
            'eval_ms': eval_ms,
            'first_eval': 1,
            'selected': 1,
            'map_epoch': int(metrics.get('map_epoch', 0)),
            'n_gaussians_eval': int(metrics.get('n_gaussians_eval', 0)),
            'snapshot_mode': str(metrics.get('snapshot_mode', 'external_lock')),
        }
        row.update({k: metrics.get(k, '') for k in FRAME_FIELDS if k in METRIC_FIELDS or k.startswith(('static_', 'dynamic_'))})
        row['image_md5'] = image_md5
        if metrics.get('metric_version') == METRIC_VERSION:
            row['eval_event_id'] = '%s:first:%d:%d:%s' % (self.run_id, uid, self._seq, metrics['eval_event_id'])
        self._write_row(self.csv_path, FRAME_FIELDS, row)
        self._write_row(self.uid_map_path, UID_FIELDS, {
            'schema': SCHEMA_VERSION,
            'run_id': self.run_id,
            'uid': uid,
            'split': str(split),
            'header_ts': float(getattr(cam, 'header_ts', float('nan'))),
            'ts': float(getattr(cam, 'ts', float('nan'))),
            'lidar_cloud_ts': float(getattr(cam, 'lidar_cloud_ts', float('nan'))),
            'replay_index': int(getattr(cam, 'replay_index', uid)),
            'image_md5': image_md5,
            'image_name': str(getattr(cam, 'image_name', '')),
            'first_eval_iteration': int(iteration),
            'first_eval_seq': self._seq,
        })
        self._accumulate_window(row)
        return True

    def note_outcome(self, cam, iteration: int, optimized: bool,
                     skip_reason: str = ''):
        """B-2: record whether the selected frame was actually optimized.

        Called once per training iteration after the backward/optimizer or the
        skip branch, while the training lock is still held.  Selection is not
        equivalent to parameter updates; this records the distinction.
        """
        uid = int(getattr(cam, 'uid', -1))
        self.tracker.note_outcome(uid, iteration, optimized, skip_reason)
        self._write_row(self.outcome_csv_path, OUTCOME_FIELDS, {
            'schema': SCHEMA_VERSION,
            'run_id': self.run_id,
            'uid': uid,
            'iteration': int(iteration),
            'event': 'optimized' if optimized else 'skipped',
            'skip_reason': str(skip_reason or ''),
            'eval_seq': int(self.tracker.eval_seq.get(uid, -1)),
            'eval_iteration': int(self.tracker.eval_iter.get(uid, -1)),
            'first_selection': int(self.tracker.select_iter.get(uid, -1) == iteration),
        })

    def _accumulate_window(self, row):
        if self.window_size <= 0 or not self.window_csv_path:
            return
        self._window_rows.append(row)
        if row['psnr_full'] != '':
            self._window_values.append(float(row['psnr_full']))
        if row['psnr_static'] != '':
            self._window_static.append(float(row['psnr_static']))
        if row['psnr_dynamic'] != '':
            self._window_dynamic.append(float(row['psnr_dynamic']))
        self._window_dynamic_px += int(row['n_dynamic_pixels'])
        self._window_unknown_px += int(row['n_unknown_pixels'])
        if len(self._window_rows) >= self.window_size:
            self._emit_window(complete=1)

    def _emit_window(self, complete: int):
        if not self._window_rows or not self.window_csv_path:
            self._window_rows = []
            self._window_values = []
            self._window_static = []
            self._window_dynamic = []
            return
        med, p10, vmin, vmax = _median_p10(self._window_values)
        stat_med, _, _, _ = _median_p10(self._window_static)
        dyn_med, _, _, _ = _median_p10(self._window_dynamic)
        first = self._window_rows[0]
        last = self._window_rows[-1]
        self._write_row(self.window_csv_path, WINDOW_FIELDS, {
            'schema': SCHEMA_VERSION,
            'run_id': self.run_id,
            'window_index': int(first['window_index']),
            'n_frames': len(self._window_rows),
            'first_uid': int(first['uid']),
            'last_uid': int(last['uid']),
            'first_iteration': int(first['iteration']),
            'last_iteration': int(last['iteration']),
            'psnr_full_median': self._float_or_empty(med),
            'psnr_full_p10': self._float_or_empty(p10),
            'psnr_full_min': self._float_or_empty(vmin),
            'psnr_full_max': self._float_or_empty(vmax),
            'psnr_static_median': self._float_or_empty(stat_med),
            'psnr_dynamic_median': self._float_or_empty(dyn_med),
            'n_dynamic_pixels': int(self._window_dynamic_px),
            'n_unknown_pixels': int(self._window_unknown_px),
            'complete': int(complete),
            **aggregate_records([dict(r, psnr=float(r['psnr_full']))
                                 for r in self._window_rows
                                 if r.get('metric_version') == METRIC_VERSION]),
        })
        self._window_rows = []
        self._window_values = []
        self._window_static = []
        self._window_dynamic = []
        self._window_dynamic_px = 0
        self._window_unknown_px = 0

    def close(self, extra: dict = None):
        if self._closed:
            return None
        self._emit_window(complete=0)
        summary = self.tracker.summary()
        summary.update({
            'schema': SCHEMA_VERSION,
            'run_id': self.run_id,
            'n_evaluated_events': self._seq,
            'wall_sec': time.time() - self._started,
            'window_size': self.window_size,
        })
        if extra:
            summary.update(extra)
        if self.uid_map_path:
            path = self.uid_map_path.replace('.csv', '_summary.json')
            with open(path, 'w') as f:
                json.dump(summary, f, indent=2, sort_keys=True)
            summary['summary_path'] = path
        self._closed = True
        return summary
