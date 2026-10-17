"""SVC-D6 external dynamic-cell cleanup for the online Gaussian map.

The D5 detector is an independent process.  It publishes one status message per
input scan which, for a fresh confirmed result, carries the confirmed 0.1 m cell
indices, the original cloud receive time, and the source record identity.  This
module keeps exactly one latest snapshot, and the training loop consumes it once
inside the existing Gaussian writer lock.

The cleanup is a hard delete through ``GaussianModel.prune_points`` so every
parameter, optimizer state row and per-point statistic is sliced with the same
mask.  It never touches opacity or surfel scale.

Cell arithmetic deliberately mirrors D5's C++ ``floor(double(value)/0.1)``:
Gaussian centres are converted to float64 before the division.  Cell indices are
packed with the same 21-bit offset encoding as D5 after an explicit range check,
so matching is exact and collision-free inside the supported domain.
"""
from __future__ import annotations

import csv
import json
import math
import os
import threading
import time
from pathlib import Path

import numpy as np

CLEANUP_SCHEMA = 'tmr-d6-cleanup-v1'
CELL_OFFSET = 1 << 20
CELL_BITS = 21
CELL_MIN = -CELL_OFFSET
CELL_MAX = CELL_OFFSET - 1
_SENTINEL = np.uint64(0xFFFFFFFFFFFFFFFF)

CSV_FIELDS = (
    'iteration', 'version', 'state', 'bag_time_sec', 'recv_age_ms',
    'age_basis', 'n_total', 'n_match', 'cap', 'guard_rejected',
    'guard_rejected_points', 'n_deleted', 'roi_out', 'prune_age_ms',
    'prune_ms', 'cells', 'moving_roi_before', 'moving_roi_match',
    'moving_roi_after', 'moving_roi_after_fraction', 'static_roi_before',
    'static_roi_match', 'static_roi_after', 'static_roi_initial',
    'static_cum_deleted', 'static_cum_fraction', 'note',
)


def recv_age_ms(snapshot, *, now_mono_ns=None, now_unix=None):
    """Original cloud recv age; prefer the same-host monotonic stamp.

    D5 writes both ``recv_unix`` and ``recv_mono_ns`` at cloud receipt.  The
    monotonic path avoids wall-clock steps; when the field is absent (older
    publisher or archived message) the existing ``recv_unix`` is used as-is,
    never refreshed.  Returns ``(age_ms_or_None, basis)``.
    """
    mono = snapshot.get('recv_mono_ns')
    if mono is not None:
        try:
            mono = int(mono)
        except (TypeError, ValueError):
            mono = None
    if mono is not None:
        now = time.monotonic_ns() if now_mono_ns is None else int(now_mono_ns)
        return (now - mono) / 1e6, 'monotonic'
    recv = snapshot.get('recv_unix')
    if recv is None:
        return None, 'missing'
    now = time.time() if now_unix is None else float(now_unix)
    return (now - float(recv)) * 1000.0, 'wall'


def encode_cells(cells):
    """Exact 21-bit pack for validated int64 cell indices (same as D5 core).

    Raises ValueError instead of wrapping or silently colliding when a cell
    falls outside the D5 encoding domain.
    """
    arr = np.asarray(cells, dtype=np.int64)
    if arr.ndim != 2 or arr.shape[1] != 3:
        raise ValueError('cells must have shape (N, 3)')
    shifted = arr + CELL_OFFSET
    if ((shifted < 0) | (shifted >= (1 << CELL_BITS))).any():
        raise ValueError('cell outside D5 21-bit domain')
    return ((shifted[:, 0].astype(np.uint64))
            | (shifted[:, 1].astype(np.uint64) << np.uint64(21))
            | (shifted[:, 2].astype(np.uint64) << np.uint64(42)))


def cells_from_xyz(xyz, voxel_size=0.1):
    """float32 xyz -> float64 floor(xyz/voxel) exactly like D5 C++ floor_div."""
    pts = np.asarray(xyz)
    if pts.size == 0:
        return np.zeros((0, 3), dtype=np.int64)
    values = np.floor(pts.astype(np.float64) / float(voxel_size)).astype(np.int64)
    return values


def _pack_xyz(xyz, voxel_size):
    cells = cells_from_xyz(xyz, voxel_size)
    if len(cells) == 0:
        return np.zeros(0, dtype=np.uint64), cells
    valid = ((cells >= CELL_MIN) & (cells <= CELL_MAX)).all(axis=1)
    codes = np.full(len(cells), _SENTINEL, dtype=np.uint64)
    if valid.any():
        codes[valid] = encode_cells(cells[valid])
    return codes, cells


def match_mask(xyz, confirmed_cells, voxel_size=0.1):
    """Return (bool mask, total, matched) using exact D5 cell indexing."""
    confirmed = np.asarray(confirmed_cells, dtype=np.int64).reshape(-1, 3)
    if len(confirmed) == 0:
        return np.zeros(len(xyz), dtype=bool), 0, 0
    codes, _ = _pack_xyz(xyz, voxel_size)
    match = np.isin(codes, encode_cells(confirmed))
    return match, int(len(xyz)), int(match.sum())


def batch_cap(n_total, fraction):
    """M > floor(fraction*N) rejects the whole batch (no truncation)."""
    return int(math.floor(float(fraction) * int(n_total)))


def parse_status(data):
    """Parse one D5 status message into the self-contained snapshot dict."""
    try:
        payload = json.loads(data)
    except Exception:
        return None
    source = payload.get('source') or {}
    version = source.get('bag_record_index')
    try:
        version = int(version)
    except (TypeError, ValueError):
        version = None
    return dict(
        schema=payload.get('cleanup_schema'),
        version=version,
        state=str(payload.get('state') or 'unknown'),
        frame_id=str(payload.get('frame_id') or ''),
        voxel_size=payload.get('cleanup_voxel_size'),
        cells=payload.get('cleanup_cells'),
        recv_unix=payload.get('recv_unix'),
        recv_mono_ns=payload.get('recv_mono_ns'),
        bag_time_sec=((payload.get('source') or {}).get('bag_time_sec')),
        publish_unix=payload.get('publish_unix'),
        reason=payload.get('reason'),
        counts=payload.get('counts') or {},
        received_mono_ns=time.monotonic_ns(),
    )


def load_rois(path):
    """Load D5 moving-person spheres and the fixed static world box."""
    payload = json.loads(Path(path).read_text())
    moving = []
    for row in payload.get('moving_rois', []):
        moving.append(dict(uid=int(row['uid']),
                           center=np.asarray(row['center'], dtype=np.float64),
                           radius=float(row['radius'])))
    static = payload.get('static_roi') or {}
    box = static.get('box')
    if not box:
        raise ValueError('ROI file has no static_roi.box')
    box = np.asarray(box, dtype=np.float64)
    if box.shape != (3, 2):
        raise ValueError('static_roi.box must be 3x(low, high)')
    return dict(moving=moving, static_box=box,
                window=payload.get('replay_window_bag_sec'),
                source_bag_sha256=payload.get('bag_sha256'))


def _roi_masks(xyz, rois):
    moving = np.zeros(len(xyz), dtype=bool)
    for row in rois['moving']:
        d = xyz - row['center'][None, :]
        moving |= np.einsum('ij,ij->i', d, d) <= (row['radius'] ** 2)
    box = rois['static_box']
    static = ((xyz[:, 0] >= box[0, 0]) & (xyz[:, 0] <= box[0, 1])
              & (xyz[:, 1] >= box[1, 0]) & (xyz[:, 1] <= box[1, 1])
              & (xyz[:, 2] >= box[2, 0]) & (xyz[:, 2] <= box[2, 1]))
    return moving, static


class ExternalDynamicCleanup:
    """Latest-only subscriber plus one-shot hard-delete consumer."""

    def __init__(self, *, topic, frame_id, voxel_size, max_fraction,
                 max_age_sec, roi_json, log_csv, max_cells=20000,
                 snapshot_recorder=None):
        import rospy
        from std_msgs.msg import String

        self.voxel_size = float(voxel_size)
        self.frame_id = str(frame_id)
        self.max_fraction = float(max_fraction)
        self.max_age_sec = float(max_age_sec)
        self.max_cells = int(max_cells)
        self.rois = load_rois(roi_json)
        self._lock = threading.Lock()
        self._latest = None
        self._last_version = None
        self._closed = False
        self._static_initial = None
        self._static_cum_deleted = 0
        self._mono_fn = time.monotonic_ns
        self._unix_fn = time.time
        self.snapshot_recorder = snapshot_recorder
        self.counters = dict(
            snapshots=0, replaced=0, consumed=0, state_skipped=0,
            old_version=0, stale_age=0, stale_before_prune=0,
            frame_mismatch=0, invalid=0,
            guard_rejected=0, guard_rejected_points=0, cleanup_events=0,
            deleted_total=0, moving_deleted_total=0, static_deleted_total=0,
            no_match_versions=0)
        Path(log_csv).parent.mkdir(parents=True, exist_ok=True)
        self._log_path = Path(log_csv)
        self._log_stream = open(self._log_path, 'w', newline='')
        self._writer = csv.DictWriter(self._log_stream, fieldnames=CSV_FIELDS)
        self._writer.writeheader()
        self._log_stream.flush()
        self.sub = rospy.Subscriber(topic, String, self._on_status, queue_size=1)
        self.topic = topic

    def close(self):
        with self._lock:
            self._closed = True
            self._latest = None
        try:
            self._log_stream.flush()
            self._log_stream.close()
        except Exception:
            pass

    def _on_status(self, msg):
        snapshot = parse_status(msg.data)
        if snapshot is None:
            with self._lock:
                self.counters['invalid'] += 1
            return
        with self._lock:
            self.counters['snapshots'] += 1
            if self._latest is not None:
                self.counters['replaced'] += 1
            self._latest = snapshot

    def status(self):
        with self._lock:
            out = dict(self.counters)
            out['last_version'] = self._last_version
            out['static_initial'] = self._static_initial
            out['static_cum_deleted'] = self._static_cum_deleted
            out['log_csv'] = str(self._log_path)
            return out

    def consume(self, gaussians, iteration, on_prune=None):
        """Consume at most one snapshot; caller holds the Gaussian writer lock."""
        with self._lock:
            snapshot = self._latest
            self._latest = None
            closed = self._closed
        if closed or snapshot is None:
            return None
        if (snapshot['schema'] != CLEANUP_SCHEMA
                or snapshot['version'] is None
                or snapshot['voxel_size'] is None):
            with self._lock:
                self.counters['invalid'] += 1
            return None
        if self._last_version is not None and snapshot['version'] <= self._last_version:
            with self._lock:
                self.counters['old_version'] += 1
            return None
        self._last_version = snapshot['version']
        with self._lock:
            self.counters['consumed'] += 1

        now_mono_ns = self._mono_fn()
        now_unix = self._unix_fn()
        age_ms, age_basis = recv_age_ms(snapshot, now_mono_ns=now_mono_ns,
                                        now_unix=now_unix)
        row = dict(
            iteration=int(iteration), version=int(snapshot['version']),
            state=snapshot['state'],
            bag_time_sec=('' if snapshot.get('bag_time_sec') is None
                          else round(float(snapshot['bag_time_sec']), 6)),
            recv_age_ms=('' if age_ms is None else round(age_ms, 3)),
            age_basis=age_basis,
            n_total=0, n_match=0, cap='', guard_rejected=0,
            guard_rejected_points=0, n_deleted=0, roi_out='',
            prune_age_ms='', prune_ms=0.0,
            cells=(0 if not snapshot['cells'] else len(snapshot['cells'])),
            moving_roi_before='', moving_roi_match='', moving_roi_after='',
            moving_roi_after_fraction='', static_roi_before='',
            static_roi_match='', static_roi_after='', static_roi_initial='',
            static_cum_deleted=self._static_cum_deleted,
            static_cum_fraction='', note='')

        if snapshot['state'] != 'confirmed':
            with self._lock:
                self.counters['state_skipped'] += 1
            row['note'] = 'state_not_confirmed'
            self._write(row)
            return dict(row, deleted=0)
        if snapshot['frame_id'] != self.frame_id:
            with self._lock:
                self.counters['frame_mismatch'] += 1
            row['note'] = 'frame_mismatch'
            self._write(row)
            return dict(row, deleted=0)
        if age_ms is None or age_ms > self.max_age_sec * 1000.0:
            with self._lock:
                self.counters['stale_age'] += 1
            row['note'] = 'stale_age'
            self._write(row)
            return dict(row, deleted=0)
        if float(snapshot['voxel_size']) != self.voxel_size:
            with self._lock:
                self.counters['invalid'] += 1
            row['note'] = 'voxel_mismatch'
            self._write(row)
            return dict(row, deleted=0)
        if not snapshot['cells']:
            with self._lock:
                self.counters['no_match_versions'] += 1
            row['note'] = 'confirmed_empty'
            self._write(row)
            return dict(row, deleted=0)
        try:
            confirmed = np.asarray(snapshot['cells'], dtype=np.int64).reshape(-1, 3)
            if len(confirmed) > self.max_cells:
                raise ValueError('too many confirmed cells')
            encode_cells(confirmed)
        except (TypeError, ValueError):
            with self._lock:
                self.counters['invalid'] += 1
            row['note'] = 'invalid_cells'
            self._write(row)
            return dict(row, deleted=0)

        xyz = gaussians.get_xyz.detach().cpu().numpy()
        n_total = int(len(xyz))
        if n_total == 0:
            row['note'] = 'empty_map'
            self._write(row)
            return dict(row, deleted=0)
        match, n_total, n_match = match_mask(xyz, confirmed, self.voxel_size)
        cap = batch_cap(n_total, self.max_fraction)
        row.update(n_total=n_total, n_match=n_match, cap=cap,
                   roi_out=n_match)
        moving_before, static_before = _roi_masks(xyz, self.rois)
        moving_before_n = int(moving_before.sum())
        static_before_n = int(static_before.sum())
        if self._static_initial is None:
            self._static_initial = static_before_n
        moving_match = int((match & moving_before).sum())
        static_match = int((match & static_before).sum())
        row.update(moving_roi_before=moving_before_n,
                   moving_roi_match=moving_match,
                   static_roi_before=static_before_n,
                   static_roi_match=static_match,
                   static_roi_initial=self._static_initial,
                   roi_out=n_match - moving_match - static_match)

        if n_match == 0:
            with self._lock:
                self.counters['no_match_versions'] += 1
            if self.snapshot_recorder is not None:
                candidate = self.snapshot_recorder.consider(
                    gaussians, match, snapshot, row, iteration,
                    n_total=n_total, n_match=0,
                    moving_match=moving_match, static_match=static_match)
                if candidate is not None:
                    # A consumed confirmed version with zero matching cells is
                    # a control state, not a successful cleanup batch.
                    self.snapshot_recorder.commit(candidate, success=False)
            row['note'] = 'no_match'
            self._write(row)
            return dict(row, deleted=0)
        if n_match > cap:
            with self._lock:
                self.counters['guard_rejected'] += 1
                self.counters['guard_rejected_points'] += n_match
            row.update(guard_rejected=1, guard_rejected_points=n_match,
                       static_cum_deleted=self._static_cum_deleted,
                       note='batch_over_cap_discarded')
            self._write(row)
            return dict(row, deleted=0)

        candidate = None
        if self.snapshot_recorder is not None:
            # Capture is taken before the final age recheck so the capture
            # copy cannot move or replace the prune-boundary freshness check.
            candidate = self.snapshot_recorder.consider(
                gaussians, match, snapshot, row, iteration,
                n_total=n_total, n_match=n_match,
                moving_match=moving_match, static_match=static_match)

        prune_age_ms, _ = recv_age_ms(snapshot, now_mono_ns=self._mono_fn(),
                                      now_unix=self._unix_fn())
        row['prune_age_ms'] = ('' if prune_age_ms is None
                               else round(prune_age_ms, 3))
        if (prune_age_ms is None
                or prune_age_ms > self.max_age_sec * 1000.0):
            # The version was already consumed at entry and is not retried;
            # the whole batch is dropped at the actual prune boundary.
            with self._lock:
                self.counters['stale_before_prune'] += 1
            if self.snapshot_recorder is not None and candidate is not None:
                self.snapshot_recorder.discard(candidate)
            row['note'] = 'stale_before_prune'
            self._write(row)
            return dict(row, deleted=0)

        import torch
        mask = torch.from_numpy(match).to(gaussians.get_xyz.device)
        t0 = time.time()
        gaussians.prune_points(mask)
        prune_ms = (time.time() - t0) * 1000.0
        after_xyz = gaussians.get_xyz.detach().cpu().numpy()
        moving_after, static_after = _roi_masks(after_xyz, self.rois)
        n_deleted = n_match
        self._static_cum_deleted += static_match
        static_fraction = (0.0 if not self._static_initial
                           else self._static_cum_deleted / float(self._static_initial))
        moving_after_n = int(moving_after.sum())
        row.update(n_deleted=n_deleted, prune_ms=round(prune_ms, 4),
                   moving_roi_after=moving_after_n,
                   moving_roi_after_fraction=(0.0 if moving_before_n == 0 else
                                              moving_after_n / float(moving_before_n)),
                   static_roi_after=int(static_after.sum()),
                   static_cum_deleted=self._static_cum_deleted,
                   static_cum_fraction=static_fraction,
                   note='deleted')
        if self.snapshot_recorder is not None and candidate is not None:
            self.snapshot_recorder.commit(candidate, success=True)
        with self._lock:
            self.counters['cleanup_events'] += 1
            self.counters['deleted_total'] += n_deleted
            self.counters['moving_deleted_total'] += moving_match
            self.counters['static_deleted_total'] += static_match
        self._write(row)
        if on_prune is not None:
            try:
                on_prune(dict(row, moving_deleted=moving_match,
                              static_deleted=static_match))
            except Exception:
                pass
        return dict(row, deleted=n_deleted)

    def _write(self, row):
        try:
            clean = {key: row.get(key, '') for key in CSV_FIELDS}
            self._writer.writerow(clean)
            self._log_stream.flush()
        except Exception:
            pass
