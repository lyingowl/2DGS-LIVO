"""Per-frame lifecycle bookkeeping for the T-M1 measurement entry (plan.md 12.8.23.1 item 5).

One row per physical image, keyed by RGB MD5 because UID and publish header time
both move between runs.  The five events the plan asks for are recorded as:

``entry_iter``      the iteration at which the frame entered the sliding window
``first_sel_iter``  first iteration whose view sampling picked it
``n_selections``    how often it was picked (including picks skipped by the
                    visibility gate)
``n_updates``       how often it actually reached an optimizer step
``exit_iter``       when the provider evicted it from the window

``last_iter_seen`` is kept separately from ``exit_iter`` on purpose: the native
cached view stack can still train a frame after the provider evicted it, so
"left the window" and "last trained" are different facts (audit 12.1).

The object is only constructed when ``--frame_lifecycle_csv`` is given, so the
default training path never executes any of this code.
"""

import os
import tempfile
import threading

FRAME_LIFECYCLE_FIELDS = (
    'frame_uid', 'image_md5', 'split', 'entry_iter', 'first_sel_iter',
    'n_selections', 'n_updates', 'exit_iter', 'exit_reason', 'last_iter_seen',
    'header_ts', 'odom_header_ts', 'sync_delta_sec',
)


class FrameLifecycle:
    """Accumulates one record per image MD5 and rewrites a small CSV on demand."""

    def __init__(self, csv_path, run_id=''):
        self.csv_path = csv_path
        self.run_id = str(run_id or '')
        self._records = {}
        self._order = []
        # Window entry/exit is recorded by the provider ingest thread while
        # selection/update counts come from the training thread.
        self._lock = threading.Lock()

    # ── identity ────────────────────────────────────────────────────────────

    @staticmethod
    def key_of(cam):
        md5 = getattr(cam, 'image_md5', None)
        return md5 if md5 else None

    def _record(self, cam, split=None):
        key = self.key_of(cam)
        if key is None:
            return None
        rec = self._records.get(key)
        if rec is None:
            rec = {
                'frame_uid': int(getattr(cam, 'frame_uid', getattr(cam, 'uid', -1))),
                'image_md5': key,
                'split': split or 'train',
                'entry_iter': -1, 'first_sel_iter': -1,
                'n_selections': 0, 'n_updates': 0,
                'exit_iter': -1, 'exit_reason': '',
                'last_iter_seen': -1,
                'header_ts': float(getattr(cam, 'header_ts', float('nan'))),
                'odom_header_ts': float(getattr(cam, 'odom_header_ts', float('nan'))),
                'sync_delta_sec': float(getattr(cam, 'sync_delta_sec', float('nan'))),
            }
            self._records[key] = rec
            self._order.append(key)
        elif split and rec['split'] != split:
            rec['split'] = split
        return rec

    # ── events ──────────────────────────────────────────────────────────────

    def note_entry(self, cam, iteration, split='train'):
        with self._lock:
            rec = self._record(cam, split)
            if rec is not None and rec['entry_iter'] < 0:
                rec['entry_iter'] = int(iteration)

    def note_holdout(self, cam, iteration):
        """Register a frame diverted to the held-out set.

        It never enters the training window, so ``entry_iter`` stays -1 on purpose;
        a holdout row with ``n_updates > 0`` is a leak, and acceptance A3 checks it.
        """
        with self._lock:
            self._record(cam, 'test')

    def note_exit(self, cam, iteration, reason='evicted'):
        with self._lock:
            rec = self._record(cam)
            if rec is not None and rec['exit_iter'] < 0:
                rec['exit_iter'] = int(iteration)
                rec['exit_reason'] = str(reason)

    def note_in_window(self, cam):
        """Mark frames still inside the window when the run ended.

        ``exit_iter`` stays -1 on purpose: these frames were never evicted, and
        writing the final iteration there would fake an eviction.
        """
        with self._lock:
            rec = self._record(cam)
            if rec is not None and rec['exit_iter'] < 0 and not rec['exit_reason']:
                rec['exit_reason'] = 'in_window_at_end'

    def most_updated(self, cams):
        """The frame with the largest n_updates, for update-based window eviction.

        Returns None when no candidate is known yet, so the caller can fall back
        to FIFO instead of silently dropping the incoming frame.
        """
        best = None
        best_n = -1
        with self._lock:
            for cam in cams:
                rec = self._records.get(self.key_of(cam))
                if rec is None or rec['n_updates'] <= best_n:
                    continue
                best, best_n = cam, rec['n_updates']
        return best if best_n > 0 else None

    def note_selected(self, cam, iteration):
        with self._lock:
            rec = self._record(cam)
            if rec is None:
                return
            rec['n_selections'] += 1
            if rec['first_sel_iter'] < 0:
                rec['first_sel_iter'] = int(iteration)

    def note_updated(self, cam, iteration):
        with self._lock:
            rec = self._record(cam)
            if rec is None:
                return
            rec['n_updates'] += 1
            rec['last_iter_seen'] = int(iteration)

    # ── output ──────────────────────────────────────────────────────────────

    def rows(self):
        with self._lock:
            return [dict(self._records[k]) for k in self._order]

    def n_frames(self):
        with self._lock:
            return len(self._order)

    def flush(self):
        """Rewrite the whole table atomically; it holds at most a few hundred rows."""
        if not self.csv_path:
            return
        rows = self.rows()
        directory = os.path.dirname(self.csv_path) or '.'
        os.makedirs(directory, exist_ok=True)
        handle, tmp = tempfile.mkstemp(prefix='.frame_lifecycle.', dir=directory)
        try:
            with os.fdopen(handle, 'w', newline='') as f:
                f.write('run_id,' + ','.join(FRAME_LIFECYCLE_FIELDS) + '\n')
                for rec in rows:
                    f.write(','.join([self.run_id] + [self._fmt(rec, field)
                                                      for field in FRAME_LIFECYCLE_FIELDS]) + '\n')
            os.replace(tmp, self.csv_path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    @staticmethod
    def _fmt(rec, field):
        value = rec[field]
        if isinstance(value, float):
            return repr(value) if value == value else ''
        return str(value)
