"""Opt-in lifecycle accounting with bounded live state and disk-backed totals.

Camera identity is an occurrence (UID, MD5), so repeated identical RGB exposures
are distinct. Window exit freezes its count; later old-stack updates keep their
own streamed events. Weak keys retain counters only while a Camera is owned by
the provider, stack or optimizer. SQLite/CSV retain complete history on disk.
"""
import csv
from contextlib import nullcontext
import json
import os
import sqlite3
import tempfile
import threading
import weakref

FRAME_LIFECYCLE_FIELDS = (
    'frame_uid', 'image_md5', 'split', 'entry_iter', 'first_sel_iter',
    'n_selections', 'n_updates', 'exit_iter', 'exit_reason', 'last_iter_seen',
    'header_ts', 'odom_header_ts', 'sync_delta_sec',
)
EVENT_FIELDS = ('event_schema', 'event_version', 'event_seq', 'run_id', 'event', 'iteration', 'n_updates_at_exit',
                'n_updates_after_exit') + FRAME_LIFECYCLE_FIELDS


class FrameLifecycle:
    def __init__(self, csv_path, run_id='', map_lock=None, observer=None):
        if not csv_path:
            raise ValueError('lifecycle requires a disk output path')
        self.csv_path, self.run_id = str(csv_path), str(run_id or '')
        directory = os.path.dirname(self.csv_path) or '.'
        os.makedirs(directory, exist_ok=True)
        self._map_lock, self.observer = map_lock, observer
        self._lock = threading.RLock()
        self._records = weakref.WeakKeyDictionary()
        self._db = sqlite3.connect(self.csv_path + '.sqlite3', check_same_thread=False)
        self._db.execute('PRAGMA cache_size=-1024')
        self._db.execute('PRAGMA mmap_size=0')
        self._db.execute('CREATE TABLE IF NOT EXISTS records '
                         '(seq INTEGER PRIMARY KEY, occurrence TEXT UNIQUE, payload TEXT)')
        if self._db.execute('SELECT COUNT(*) FROM records').fetchone()[0]:
            self._db.close()
            raise FileExistsError('nonempty lifecycle database: ' + self.csv_path)
        self.event_path = self.csv_path.replace('.csv', '') + '_events.csv'
        if os.path.exists(self.event_path) and os.path.getsize(self.event_path):
            self._db.close()
            raise FileExistsError('nonempty lifecycle event file: ' + self.event_path)
        self._event_seq = 0
        self._events = open(self.event_path, 'w', newline='')
        self._writer = csv.DictWriter(self._events, fieldnames=EVENT_FIELDS)
        self._writer.writeheader()

    @staticmethod
    def key_of(cam):
        md5 = getattr(cam, 'image_md5', None)
        if not md5:
            return None
        return '%d:%s' % (int(getattr(cam, 'frame_uid', getattr(cam, 'uid', -1))), md5)

    def _record(self, cam, split=None):
        key = self.key_of(cam)
        if key is None:
            return None
        # A history decode can produce another live Camera for the same UID.
        # Read the disk-backed latest row so alternating old-stack/history picks
        # cannot overwrite each other's increments with a stale object-local row.
        row = self._db.execute('SELECT payload FROM records WHERE occurrence=?', (key,)).fetchone()
        rec = json.loads(row[0]) if row else {
                'frame_uid': int(getattr(cam, 'frame_uid', getattr(cam, 'uid', -1))),
                'image_md5': getattr(cam, 'image_md5'), 'split': split or 'train',
                'entry_iter': -1, 'first_sel_iter': -1, 'n_selections': 0,
                'n_updates': 0, 'exit_iter': -1, 'exit_reason': '', 'last_iter_seen': -1,
                'header_ts': float(getattr(cam, 'header_ts', float('nan'))),
                'odom_header_ts': float(getattr(cam, 'odom_header_ts', float('nan'))),
                'sync_delta_sec': float(getattr(cam, 'sync_delta_sec', float('nan'))),
                'n_updates_at_exit': None,
            }
        self._records[cam] = rec
        if split and rec['split'] != split:
            raise ValueError('lifecycle occurrence changed split: ' + key)
        return rec

    def _write(self, cam, rec, event, iteration):
        if rec is None:
            return
        self._db.execute('INSERT INTO records(occurrence,payload) VALUES(?,?) '
                         'ON CONFLICT(occurrence) DO UPDATE SET payload=excluded.payload',
                         (self.key_of(cam), json.dumps(rec)))
        at_exit = rec['n_updates_at_exit']
        row = {key: rec[key] for key in FRAME_LIFECYCLE_FIELDS}
        self._event_seq += 1
        row.update(event_schema=1, event_version='lifecycle_events_v1',
                   event_seq=self._event_seq, run_id=self.run_id, event=event, iteration=int(iteration),
                   n_updates_at_exit=at_exit,
                   n_updates_after_exit=rec['n_updates'] - at_exit if at_exit is not None else '')
        self._writer.writerow(row)
        if self.observer is not None:
            self.observer(event, cam, dict(rec))

    def note_entry(self, cam, iteration, split='train'):
        with (self._map_lock if self._map_lock is not None else nullcontext()), self._lock:
            rec = self._record(cam, split)
            if rec is not None and rec['entry_iter'] < 0:
                rec['entry_iter'] = int(iteration)
                self._write(cam, rec, 'entry', iteration)

    def note_holdout(self, cam, iteration):
        with (self._map_lock if self._map_lock is not None else nullcontext()), self._lock:
            rec = self._record(cam, 'test')
            self._write(cam, rec, 'holdout', iteration)
            # Holdouts can never be updated, so no active counter is required.
            self._records.pop(cam, None)

    def note_exit(self, cam, iteration, reason='evicted'):
        with (self._map_lock if self._map_lock is not None else nullcontext()), self._lock:
            rec = self._record(cam)
            if rec is not None and rec['exit_iter'] < 0:
                rec.update(exit_iter=int(iteration), exit_reason=str(reason),
                           n_updates_at_exit=rec['n_updates'])
                self._write(cam, rec, 'exit', iteration)

    def note_in_window(self, cam):
        with (self._map_lock if self._map_lock is not None else nullcontext()), self._lock:
            rec = self._record(cam)
            if rec is not None and rec['exit_iter'] < 0 and not rec['exit_reason']:
                rec['exit_reason'] = 'in_window_at_end'
                self._write(cam, rec, 'in_window_at_end', rec['last_iter_seen'])

    def most_updated(self, cams):
        best, best_n = None, 0
        with (self._map_lock if self._map_lock is not None else nullcontext()), self._lock:
            for cam in cams:
                # Refresh from disk: a separately decoded history object may
                # have updated this occurrence since the window object last ran.
                row = self._db.execute('SELECT payload FROM records WHERE occurrence=?',
                                       (self.key_of(cam),)).fetchone()
                rec = json.loads(row[0]) if row else None
                if rec is not None and rec['n_updates'] > best_n:
                    best, best_n = cam, rec['n_updates']
        return best

    def note_selected(self, cam, iteration):
        with (self._map_lock if self._map_lock is not None else nullcontext()), self._lock:
            rec = self._record(cam)
            if rec is not None:
                rec['n_selections'] += 1
                if rec['first_sel_iter'] < 0:
                    rec['first_sel_iter'] = int(iteration)
                self._write(cam, rec, 'selected', iteration)

    def note_updated(self, cam, iteration):
        with (self._map_lock if self._map_lock is not None else nullcontext()), self._lock:
            rec = self._record(cam)
            if rec is not None:
                rec['n_updates'] += 1
                rec['last_iter_seen'] = int(iteration)
                self._write(cam, rec, 'optimized', iteration)

    def rows(self):
        # Streaming compatibility interface, not an accumulated in-memory table.
        with (self._map_lock if self._map_lock is not None else nullcontext()), self._lock:
            cursor = self._db.execute('SELECT payload FROM records ORDER BY seq')
            for row in cursor:
                yield {key: json.loads(row[0])[key] for key in FRAME_LIFECYCLE_FIELDS}

    def n_frames(self):
        with (self._map_lock if self._map_lock is not None else nullcontext()), self._lock:
            return int(self._db.execute('SELECT COUNT(*) FROM records').fetchone()[0])

    def flush(self):
        with (self._map_lock if self._map_lock is not None else nullcontext()), self._lock:
            self._events.flush()
            self._db.commit()
            directory = os.path.dirname(self.csv_path) or '.'
            handle, tmp = tempfile.mkstemp(prefix='.frame_lifecycle.', dir=directory)
            try:
                with os.fdopen(handle, 'w', newline='') as stream:
                    writer = csv.DictWriter(stream, fieldnames=('run_id',) + FRAME_LIFECYCLE_FIELDS)
                    writer.writeheader()
                    for rec in self.rows():
                        writer.writerow({'run_id': self.run_id, **rec})
                os.replace(tmp, self.csv_path)
            except BaseException:
                if os.path.exists(tmp):
                    os.unlink(tmp)
                raise

    def close(self):
        self.flush()
        with (self._map_lock if self._map_lock is not None else nullcontext()), self._lock:
            self._events.close()
            self._db.close()
            self._records.clear()
