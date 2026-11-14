"""Recording format for one D5 detector session.

The detector is a pure function of an ordered input stream: world-frame xyz,
LiDAR origin, observation time (the original cloud receive wall time) and scan
id, plus the warm-up clear events.  This module writes exactly that stream so
the same C++ core can be re-run on CPU without ROS or FAST-LIVO2.

Layout of one recording directory::

    manifest.json       parameters, effective core config, hashes, counts
    frames.jsonl        one line per processed scan, in actual processing order
    points.bin          raw little-endian float32 xyz, back to back
    skipped.jsonl       gate rejections, duplicates and replaced pending scans
    events.jsonl        warm-up clear events and node start/stop

The full input clouds are stored so free/occupancy history can be rebuilt
offline.  Per-cell history is *not* recorded for the whole map: the replay
command traces only the cells the user asks for.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import numpy as np

RECORDING_SCHEMA = 'tmr-d5-recording-v1'
FRAME_SCHEMA = 'tmr-d5-recording-frame-v1'
SKIP_SCHEMA = 'tmr-d5-recording-skip-v1'
EVENT_SCHEMA = 'tmr-d5-recording-event-v1'


def _atomic_json(path: Path, payload) -> None:
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True,
                              default=_json_default) + '\n')
    tmp.replace(path)


def _json_default(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    raise TypeError('not JSON serialisable: %r' % (value,))


class Recorder:
    """Append-only recording of the inputs actually consumed by the detector."""

    def __init__(self, directory, manifest: dict, resume=False):
        self.directory = Path(directory)
        if self.directory.exists() and any(self.directory.iterdir()):
            if not resume:
                raise FileExistsError(
                    'recording directory is not empty: %s' % self.directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.manifest = dict(manifest)
        self.manifest.setdefault('schema', RECORDING_SCHEMA)
        self.manifest['created_unix'] = time.time()
        self.manifest['points_dtype'] = '<f4'
        self.manifest['points_components'] = 3
        self._frames = open(self.directory / 'frames.jsonl', 'w')
        self._skips = open(self.directory / 'skipped.jsonl', 'w')
        self._events = open(self.directory / 'events.jsonl', 'w')
        self._points = open(self.directory / 'points.bin', 'wb')
        self._offset = 0
        self._index = 0
        self._points_total = 0
        self._closed = False
        _atomic_json(self.directory / 'manifest.json', self.manifest)
        self.event('node_start')

    # ---- events ---------------------------------------------------------
    def event(self, kind, **fields):
        row = dict(schema=EVENT_SCHEMA, kind=kind, at_unix=time.time(), **fields)
        self._events.write(json.dumps(row, sort_keys=True, default=_json_default) + '\n')
        self._events.flush()
        return row

    def skip(self, kind, decision, recv_unix, recv_mono_ns=None):
        """Record an admitted/rejected message that the core never consumed.

        These lines preserve the real arrival order for diagnostics; they do not
        change the detector and are not replayed into the core.
        """
        row = dict(schema=SKIP_SCHEMA, kind=kind,
                   recv_unix=float(recv_unix),
                   recv_mono_ns=recv_mono_ns,
                   header_ts=decision.get('header_ts'),
                   header_seq=decision.get('header_seq'),
                   layout=decision.get('layout'),
                   reason=decision.get('reason'),
                   source=decision.get('source'))
        if kind == 'pending_replaced' and decision.get('replaced') is not None:
            row['replaced'] = decision['replaced']
        self._skips.write(json.dumps(row, sort_keys=True, default=_json_default) + '\n')
        self._skips.flush()

    def warmup_clear(self, state, header_ts, scan_id, elapsed_sec=None):
        self.event('warmup_clear', state=state, header_ts=float(header_ts),
                   scan_id=int(scan_id),
                   elapsed_sec=None if elapsed_sec is None else float(elapsed_sec))

    # ---- one consumed scan ---------------------------------------------
    def frame(self, *, points, source, scan_id, header_ts, origin, pose,
              recv_unix, recv_mono_ns, warmup, core_stats,
              core_confirmed_cells, core_candidate_cells,
              published_state, published_reason, published_valid,
              published_counts, published_confirmed_cells,
              published_timely, n_published_confirmed_points):
        pts = np.ascontiguousarray(points, dtype='<f4')
        if pts.ndim != 2 or pts.shape[1] != 3:
            raise ValueError('points must be (N,3), got %r' % (pts.shape,))
        offset = self._offset
        self._points.write(pts.tobytes())
        self._offset += int(pts.nbytes)
        self._points_total += int(pts.shape[0])
        warmup_active = bool((warmup or {}).get('active'))
        effective = [] if warmup_active else [
            [int(v) for v in row] for row in core_confirmed_cells]
        row = dict(
            schema=FRAME_SCHEMA, kind='frame', index=self._index,
            scan_id=int(scan_id),
            header_ts=float(header_ts),
            header_seq=(None if source.get('header_seq') is None
                        else int(source['header_seq'])),
            header_frame=source.get('header_frame'),
            session_id=source.get('session_id'),
            source=source,
            recv_unix=float(recv_unix),
            recv_mono_ns=None if recv_mono_ns is None else int(recv_mono_ns),
            origin=[float(v) for v in origin],
            pose=pose,
            warmup=warmup,
            points=dict(offset=offset, count=int(pts.shape[0])),
            core=dict(core_stats),
            core_confirmed_cells=[[int(v) for v in c] for c in core_confirmed_cells],
            core_candidate_cells=[[int(v) for v in c] for c in core_candidate_cells],
            effective_confirmed_cells=effective,
            published=dict(
                state=published_state, reason=published_reason,
                valid=bool(published_valid), timely=published_timely,
                counts=published_counts,
                confirmed_cells=[[int(v) for v in c]
                                 for c in published_confirmed_cells],
                n_confirmed_points=int(n_published_confirmed_points),
            ),
        )
        self._frames.write(json.dumps(row, sort_keys=True, default=_json_default) + '\n')
        self._frames.flush()
        self._index += 1
        return row

    def close(self, summary: dict | None = None):
        if self._closed:
            return
        self._closed = True
        self.event('node_stop')
        self.manifest.update(
            frame_count=self._index,
            points_total=self._points_total,
            points_bytes=self._offset,
            stopped_unix=time.time(),
            complete=True,
        )
        if summary is not None:
            self.manifest['node_summary'] = summary
        _atomic_json(self.directory / 'manifest.json', self.manifest)
        for stream in (self._frames, self._skips, self._events, self._points):
            try:
                stream.close()
            except OSError:
                pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


# ---- reading ------------------------------------------------------------
def read_manifest(directory) -> dict:
    return json.loads((Path(directory) / 'manifest.json').read_text())


def read_jsonl(path):
    path = Path(path)
    if not path.is_file():
        return
    with open(path, encoding='utf-8') as stream:
        for line in stream:
            line = line.strip()
            if line:
                yield json.loads(line)


class RecordingReader:
    """Read a recording in the exact order the detector consumed it."""

    def __init__(self, directory):
        self.directory = Path(directory)
        self.manifest = read_manifest(self.directory)
        self.frames = list(read_jsonl(self.directory / 'frames.jsonl'))
        self.events = list(read_jsonl(self.directory / 'events.jsonl'))
        self.skipped = list(read_jsonl(self.directory / 'skipped.jsonl'))
        self.n_points_total = int(self.manifest.get('points_total') or 0)
        self._points = None

    def points(self, frame) -> np.ndarray:
        if self._points is None:
            path = self.directory / 'points.bin'
            size = path.stat().st_size
            expected = int(self.manifest.get('points_bytes') or size)
            if size != expected:
                raise ValueError('points.bin size %d != manifest %d' % (size, expected))
            self._points = np.memmap(path, dtype='<f4', mode='r',
                                     shape=(size // 4,))
        spec = frame['points']
        start = int(spec['offset']) // 4
        count = int(spec['count']) * 3
        return np.asarray(self._points[start:start + count]).reshape(-1, 3)

    def close(self):
        self._points = None
