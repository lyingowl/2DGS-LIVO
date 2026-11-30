"""Opt-in observations of live LiDAR batches and first insertions in 2 m cells."""

import json
from pathlib import Path
import time

import numpy as np


class CloudBatchObserver:
    CELL_SIZE_M = 2.0
    MAX_CELLS = 100_000
    MAX_SAMPLES = 50_000

    def __init__(self, model_path, batch_min_points, restored_map):
        self.path = Path(model_path) / 'cloud_batch_regions.json'
        self.batch_min_points = batch_min_points
        self.restored_map = restored_map
        self.counts = dict(batches_dispatched=0, dedup_no_novel=0, write_attempts=0,
                           positive_writes=0, zero_add_writes=0, added_points=0,
                           lock_acquisitions=0, lock_wait_total_ns=0)
        self.overflow = False
        self._lock_wait_ns = []
        self._batches = []
        self._regions = {}
        self._bootstrap_cells = set()
        self._bootstrap_xyz = None
        self._first_candidate_ns = None
        self._candidate = None
        self._batch = None
        self._inserted = None
        self._map_points_before = None
        self._latest_lock_wait_ns = None

    def _sample(self, records, value):
        if len(records) < self.MAX_SAMPLES:
            records.append(value)
        else:
            self.overflow = True

    def lock_acquired(self, request_ns):
        wait_ns = time.monotonic_ns() - request_ns
        self._latest_lock_wait_ns = wait_ns
        if self._batch is not None:
            self._batch[5] = wait_ns
        self.counts['lock_acquisitions'] += 1
        self.counts['lock_wait_total_ns'] += wait_ns
        self._sample(self._lock_wait_ns, wait_ns)

    def bootstrap(self, xyz):
        self._bootstrap_xyz = xyz

    def admit(self, xyz):
        now = time.monotonic_ns()
        self._candidate = (xyz, now)
        if self._first_candidate_ns is None:
            self._first_candidate_ns = now

    def dispatch(self, points, clouds):
        self._batch = [points, clouds, self._first_candidate_ns, time.monotonic_ns(),
                       self._latest_lock_wait_ns, None, None, None]
        self._first_candidate_ns = None
        self.counts['batches_dispatched'] += 1

    def no_novel(self):
        self.counts['dedup_no_novel'] += 1

    def write_started(self, map_points):
        self.counts['write_attempts'] += 1
        self._map_points_before = map_points

    def write_returned(self, xyz, map_points):
        now = time.monotonic_ns()
        added = int(map_points - self._map_points_before)
        if self._batch is not None:
            self._batch[-2:] = [now, added]
        self.counts['added_points'] += added
        if added:
            self.counts['positive_writes'] += 1
            self._inserted = (xyz[:added], now)
        else:
            self.counts['zero_add_writes'] += 1

    def _cells(self, xyz):
        finite = xyz[np.isfinite(xyz).all(axis=1)]
        quantized = np.floor(finite / self.CELL_SIZE_M).astype(np.int64)
        return map(tuple, np.unique(quantized, axis=0).tolist())

    def finish_cloud(self):
        """Process spatial data on the ingest thread after releasing the map lock."""
        if self._bootstrap_xyz is not None:
            for cell in self._cells(self._bootstrap_xyz):
                if len(self._bootstrap_cells) >= self.MAX_CELLS:
                    self.overflow = True
                    break
                self._bootstrap_cells.add(cell)
            self._bootstrap_xyz = None
        if self._candidate is not None:
            xyz, now = self._candidate
            for cell in self._cells(xyz):
                if cell in self._bootstrap_cells or cell in self._regions:
                    continue
                if len(self._regions) >= self.MAX_CELLS:
                    self.overflow = True
                    break
                self._regions[cell] = [now, None]
            self._candidate = None
        if self._inserted is not None:
            xyz, now = self._inserted
            for cell in self._cells(xyz):
                entry = self._regions.get(cell)
                if entry is not None and entry[1] is None:
                    entry[1] = now
            self._inserted = None
        if self._batch is not None:
            self._sample(self._batches, self._batch)
            self._batch = None

    def close(self, pending_points, queue_size, provider_stats):
        payload = {
            'batch_min_points': self.batch_min_points,
            'cell_size_m': self.CELL_SIZE_M,
            'region_fields': ['x', 'y', 'z', 'first_candidate_mono_ns', 'first_insert_mono_ns'],
            'regions': [[*cell, *times] for cell, times in self._regions.items()],
            'batch_fields': ['candidate_points', 'contributing_clouds', 'first_candidate_mono_ns',
                             'dispatch_mono_ns', 'dispatch_lock_wait_ns', 'commit_lock_wait_ns',
                             'write_returned_mono_ns', 'added_points'],
            'batches': self._batches,
            'lock_wait_ns': self._lock_wait_ns,
            'counts': self.counts,
            'bootstrap_cells': len(self._bootstrap_cells),
            'restored_map': self.restored_map,
            'terminal_pending_points': pending_points,
            'terminal_queue_size': queue_size,
            'provider_stats': provider_stats,
            'overflow': self.overflow,
        }
        tmp_path = self.path.with_suffix('.tmp')
        with tmp_path.open('w', encoding='utf-8') as stream:
            json.dump(payload, stream, separators=(',', ':'), allow_nan=False)
        tmp_path.replace(self.path)
