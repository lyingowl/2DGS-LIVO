"""GS-B7: one-shot host-exclusive profiler and deferred-scalar helper.

Default OFF.  Nothing in this module exists on the production path unless
``train_slam.py`` receives ``--b7_profile`` / ``--b7_defer_readbacks``.

B7-1 (``--b7_profile <dir>``)
-----------------------------
Records one row per training attempt inside the approved window
(``ready + start_delay_sec`` .. 200 attempts, never extended).  Host segments
use ``time.monotonic_ns`` only.  Raster/backward CUDA events are recorded
asynchronously per attempt and read exactly once in :meth:`B7Profile.finalize`
after a single ``torch.cuda.synchronize``; rows stay in memory and are written
in one batch.  No per-step synchronize is added by the profiler.

B7-2 (``--b7_defer_readbacks``)
-------------------------------
:class:`DeferredScalars` batches scalar readbacks that have *no* training
branch semantics and reads them once at the iteration's existing GPU
completion point (the R4 ``gpu_completed`` event synchronize).  The tensors are
retained, so the values are identical; only the host stall is moved.
"""
import csv
import json
import time
from pathlib import Path

import torch

# B7-1 exclusive host categories (ms).  Nested render sub-timers
# (``prep_zeros_alloc`` etc.) are reported as descriptive columns and are not
# added again in the closure.
HOST_CATEGORIES = (
    'select_lock',      # loop top -> gaussians_lock acquired (selection+wait)
    'render_prep',      # render() host span (incl. C++ prep_zeros_alloc)
    'post_render',      # unpack/gtprep/postgt/lidarprep host span
    'loss',             # residual/dynamic-mask/RGB/depth/regularizer host span
    'backward_host',    # total_loss.backward() host submit span
    'optimizer',        # Adam step host span (excl. R4 receipt work)
    'r4',               # capture/emit/effective-grad/gpu_completed receipt work
    'maintenance',      # densify/prune/merge/opacity-reset host span
    'tail',             # lock release -> next attempt (publish/log/CSV/R4 res)
)

_ROW_FIELDS = (
    ['iteration', 'cycle_ms'] + [name + '_ms' for name in HOST_CATEGORIES] +
    ['other_ms', 'render_prep_wall_ms', 'prep_zeros_alloc_ms',
     'prep_settings_ctor_ms', 'prep_attr_base_ms', 'prep_attr_geom_ms',
     'prep_features_ms', 'prep_gap_ms', 'raster_gpu_ms', 'backward_gpu_ms',
     'n_points', 'n_visible', 'optimized', 'valid_completion', 'skip_reason',
     'source_time_sec', 'cycle_mono_ns', 'r4_digest_ms']
)


class RenderTimer:
    """Duck-typed ``timing_detail`` for :func:`gaussian_renderer.render`.

    Fresh CUDA events per attempt so the event values can be read once at
    finalize; ``monotonic_clock`` asks ``render()`` to use its monotonic host
    clock for the prep sub-timers (the legacy ``TimingDetail`` keeps
    ``time.time``).
    """
    __slots__ = (
        'monotonic_clock', 'prep_call_detail',
        'evt_raster_start', 'evt_raster_end',
        'prep_zeros_alloc_ms', 'prep_settings_ctor_ms', 'prep_attr_base_ms',
        'prep_attr_geom_ms', 'prep_features_ms', 'prep_gap_ms',
        'render_prep_wall_ms', 'render_post_wall_ms',
    )

    def __init__(self):
        self.monotonic_clock = True
        self.prep_call_detail = True
        self.evt_raster_start = torch.cuda.Event(enable_timing=True)
        self.evt_raster_end = torch.cuda.Event(enable_timing=True)
        self.prep_zeros_alloc_ms = -1.0
        self.prep_settings_ctor_ms = -1.0
        self.prep_attr_base_ms = -1.0
        self.prep_attr_geom_ms = -1.0
        self.prep_features_ms = -1.0
        self.prep_gap_ms = -1.0
        self.render_prep_wall_ms = -1.0
        self.render_post_wall_ms = -1.0


class B7Profile:
    """Windowed per-attempt profiler; one instance per training process."""

    def __init__(self, out_dir, ready_ns=None, start_delay_sec=20.0,
                 max_attempts=200):
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.csv_path = self.out_dir / 'profile_attempts.csv'
        self.ready_ns = None if ready_ns is None else int(ready_ns)
        self.start_delay_sec = float(start_delay_sec)
        self.max_attempts = int(max_attempts)
        self.rows = []
        self._events = []          # aligned with self.rows: (raster_s,e,bwd_s,e)
        self._cur = None
        self._attempts = 0
        self._incomplete = 0
        self._finalized = False
        self.started_mono = None
        self.finished_mono = None

    # -- window -----------------------------------------------------------
    def begin(self, iteration, cycle_mono):
        """Start one attempt; returns True when this attempt is recorded."""
        if self._finalized:
            return False
        if self.ready_ns is None:
            return False
        now = time.monotonic()
        if now < self.ready_ns / 1e9 + self.start_delay_sec:
            return False
        if self._attempts >= self.max_attempts:
            return False
        self._attempts += 1
        if self.started_mono is None:
            self.started_mono = now
        self._cur = {
            'iteration': int(iteration),
            'cycle0': float(cycle_mono),
            'segs': {},
            'nested': {},
            'render_timer': None,
            'bwd_events': None,
            'meta': {},
        }
        return True

    def seg(self, name, t0, t1=None):
        cur = self._cur
        if cur is None:
            return
        if t1 is None:
            t1 = time.monotonic()
        cur['segs'][name] = cur['segs'].get(name, 0.0) + (t1 - t0)

    def sub(self, name, t0):
        """Nested (non-additive) descriptive timer inside an exclusive span."""
        cur = self._cur
        if cur is None or t0 is None:
            return
        cur['nested'][name] = (cur['nested'].get(name, 0.0)
                               + (time.monotonic() - t0))

    def render_timer(self):
        timer = RenderTimer()
        if self._cur is not None:
            self._cur['render_timer'] = timer
        return timer

    def backward_events(self):
        events = (torch.cuda.Event(enable_timing=True),
                  torch.cuda.Event(enable_timing=True))
        if self._cur is not None:
            self._cur['bwd_events'] = events
        return events

    def end(self, t_end, **meta):
        cur = self._cur
        if cur is None:
            return
        self._cur = None
        cycle = t_end - cur['cycle0']
        row = {'iteration': cur['iteration'],
               'cycle_ms': cycle * 1000.0,
               'cycle_mono_ns': int(cur['cycle0'] * 1e9)}
        for name in HOST_CATEGORIES:
            row[name + '_ms'] = cur['segs'].get(name, 0.0) * 1000.0
        row['other_ms'] = cycle * 1000.0 - sum(
            row[name + '_ms'] for name in HOST_CATEGORIES)
        row['r4_digest_ms'] = cur['nested'].get('r4_digest', 0.0) * 1000.0
        timer = cur['render_timer']
        if timer is not None:
            for key in ('render_prep_wall_ms', 'prep_zeros_alloc_ms',
                        'prep_settings_ctor_ms', 'prep_attr_base_ms',
                        'prep_attr_geom_ms', 'prep_features_ms',
                        'prep_gap_ms'):
                row[key] = float(getattr(timer, key, -1.0))
        row.update(meta)
        row.setdefault('valid_completion', 0)
        row.setdefault('skip_reason', '')
        self.rows.append(row)
        bwd = cur['bwd_events'] or (None, None)
        raster = (timer.evt_raster_start, timer.evt_raster_end) if timer else (None, None)
        self._events.append((raster[0], raster[1], bwd[0], bwd[1]))
        if self._attempts >= self.max_attempts and not self._finalized:
            self.finalize()

    def abort_attempt(self):
        """A selection that left the loop before training (not a counted attempt)."""
        if self._cur is not None:
            self._cur = None
            self._attempts -= 1
            self._incomplete += 1

    # -- output -----------------------------------------------------------
    def finalize(self):
        if self._finalized:
            return None
        self._finalized = True
        self.finished_mono = time.monotonic()
        if self.rows:
            # One device drain for the whole profile, after every event above
            # was recorded asynchronously.  No per-step synchronize exists.
            torch.cuda.synchronize()
        for row, (rs, re_, bs, be) in zip(self.rows, self._events):
            row['raster_gpu_ms'] = (rs.elapsed_time(re_)
                                    if rs is not None and re_ is not None else -1.0)
            row['backward_gpu_ms'] = (bs.elapsed_time(be)
                                      if bs is not None and be is not None else -1.0)
        self._write()
        return self.summary()

    def summary(self):
        n = len(self.rows)
        valid = sum(1 for row in self.rows if row.get('valid_completion'))
        points = [row.get('n_points') for row in self.rows
                  if row.get('n_points') is not None]
        src = [row.get('source_time_sec') for row in self.rows
               if row.get('source_time_sec') is not None]
        return {
            'schema': 'gs-b7-profile-v1',
            'clock': 'time.monotonic_ns for host; CUDA events read once after one synchronize',
            'attempts': n,
            'attempts_target': self.max_attempts,
            'complete': bool(n >= self.max_attempts),
            'incomplete_attempts': self._incomplete,
            'valid_completions': valid,
            'ready_ns': self.ready_ns,
            'start_delay_sec': self.start_delay_sec,
            'first_attempt_mono_offset_sec': (
                None if self.started_mono is None or self.ready_ns is None
                else self.started_mono - self.ready_ns / 1e9),
            'last_attempt_mono_offset_sec': (
                None if self.finished_mono is None or self.ready_ns is None
                else self.finished_mono - self.ready_ns / 1e9),
            'n_points_first': points[0] if points else None,
            'n_points_last': points[-1] if points else None,
            'source_time_first_sec': src[0] if src else None,
            'source_time_last_sec': src[-1] if src else None,
            'csv': str(self.csv_path),
        }

    def _write(self):
        with open(self.csv_path, 'w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=_ROW_FIELDS,
                                    extrasaction='ignore')
            writer.writeheader()
            for row in self.rows:
                writer.writerow(row)
        (self.out_dir / 'profile_summary.json').write_text(
            json.dumps(self.summary(), indent=2, sort_keys=True) + '\n')


class DeferredScalars:
    """Batch scalar readbacks into one device read at the natural sync point.

    ``put`` keeps the live tensor; ``flush`` stacks tensors by dtype and calls
    ``tolist()`` once per dtype group.  The values are the same values an
    immediate ``.item()`` would have returned, including int64 counts.
    """

    def __init__(self):
        self._items = []
        self._vals = {}

    def put(self, key, tensor):
        self._items.append((str(key), tensor))

    def __bool__(self):
        return True

    def flush(self):
        if self._items:
            groups = {}
            for key, tensor in self._items:
                scalar = tensor.detach().reshape(())
                groups.setdefault(scalar.dtype, []).append((key, scalar))
            for dtype, pairs in groups.items():
                stacked = torch.stack([value for _, value in pairs])
                for (key, _), value in zip(pairs, stacked.tolist()):
                    self._vals[key] = value
            self._items = []
        return self._vals

    def get(self, key, default=None):
        return self._vals.get(key, default)
