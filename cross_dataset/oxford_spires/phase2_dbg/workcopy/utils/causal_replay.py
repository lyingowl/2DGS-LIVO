"""Causal replay emitter for the completed Oxford global-8 record.

Single-purpose adapter, not a platform.  It reads the native replay NPZ files
(no copy, no re-encode, no second warp), keeps only a metadata/path index at
load time, and reads payload arrays only when an event is actually released.

Ordering is the recorded per-message processing wall clock ``recv_ts``.  The
strict cloud receive-entry monotonic field was never stored in this record, so
only recorded processing-wall order is claimed.  Source time stays separate:
image = its header/source stamp, cloud = ``oxford_reference_ns / 1e9``; cloud
publication/header epochs remain diagnostics only.

Two-phase release (O-2 conformance):

1. bootstrap: release the minimal prefix until the first train keyframe and the
   first train cloud have been handed to the real bounded queues, then wait
   until those items are consumed by the real providers.  No further event is
   released while the providers initialise.
2. READY: the caller invokes :meth:`mark_ready` only after both providers are
   actually initialised.  That call records the real READY instant, derives
   ``first_remaining_progress_sec`` from the released prefix, writes an atomic
   runtime marker, and only then resumes the remaining events at their original
   recorded wall intervals (1x, never compressed).

Keyframe queue overflow follows the live ``SLAMDataBridge`` contract: the new
keyframe is dropped and counted, never blocked/retried.  Clouds keep the real
``LatestCloudQueue`` (Latest-K) semantics; a new cloud is always accepted and
the oldest pending cloud is explicitly superseded.

Optional native R4 flow
    ``flow=`` may be supplied by the caller that already owns the run's
    ``FlowLedger``.  An occurrence is then created only when an event is
    actually released, tagged with the local replay receive time and the
    Oxford source UID/time.  The recorded stage is ``rgb_replayed`` /
    ``cloud_replayed`` (domain ``replay``), never a live ``rgb_received`` or
    an ATS ``synced`` outcome.  Queue-full drops close the occurrence with
    ``drop_full``; latest-queue eviction is recorded by the queue itself.
    With ``flow=None`` the pre-existing contract is unchanged.
"""
from collections import deque
import json
import os
import threading
import time
from pathlib import Path

import numpy as np


class CausalReplayError(RuntimeError):
    pass


_SCHEMA = 'oxford-causal-replay-ready-runtime-v1'


def resolve_release_plan_source_bag_run_id(release_plan, r3_probe=None):
    """Resolve provenance bag_run_id from release_plan without conflating run_id.

    Legacy release plans omit ``source_bag_run_id``; returning ``None`` keeps
    ``CausalReplayBridge``'s legacy fallback to ``run_id``.  When the key is
    explicitly present, empty/null/whitespace values fail closed (never falling
    back to ``run_id`` or passing ``None`` to bypass R3), and when R3 is active
    its ``mapping.bag_run_id`` must be a matching non-empty string.
    """
    if release_plan is None or 'source_bag_run_id' not in release_plan:
        return None
    val = release_plan.get('source_bag_run_id')
    if not isinstance(val, str) or not val.strip() or val != val.strip():
        raise CausalReplayError(
            'release_plan.source_bag_run_id must be a non-empty string when present')
    if r3_probe is not None:
        r3_bag_id = getattr(getattr(r3_probe, 'ledger', None), 'bag_run_id', None)
        if not isinstance(r3_bag_id, str) or not r3_bag_id.strip():
            raise CausalReplayError(
                'R3 mapping.bag_run_id must be non-empty when source_bag_run_id is specified')
        if val != r3_bag_id:
            raise CausalReplayError(
                'release_plan.source_bag_run_id %r != R3 mapping.bag_run_id %r'
                % (val, r3_bag_id))
    return val


class CausalReplayBridge:
    def __init__(self, replay_dir, split_index, keyframe_queue,
                 pointcloud_queue, speed=1.0, max_events=0,
                 max_source_sec=0.0, bootstrap_pause=False,
                 ready_path=None, run_id='', bootstrap_timeout_sec=300.0,
                 source_first=None, flow=None, source_bag_run_id=None):
        self.replay_dir = Path(replay_dir)
        self.split = split_index
        self.keyframe_queue = keyframe_queue
        self.pointcloud_queue = pointcloud_queue
        self.speed = max(1e-6, float(speed))
        self.max_events = int(max_events or 0)
        self.max_source_sec = float(max_source_sec or 0.0)
        self.bootstrap_pause = bool(bootstrap_pause)
        self.ready_path = None if not ready_path else Path(ready_path)
        self.run_id = str(run_id or '')
        if source_bag_run_id is None:
            self.source_bag_run_id = self.run_id or None
        else:
            if (not isinstance(source_bag_run_id, str)
                    or not source_bag_run_id.strip()
                    or source_bag_run_id != source_bag_run_id.strip()):
                raise CausalReplayError(
                    'source_bag_run_id must be a non-empty string without surrounding whitespace')
            self.source_bag_run_id = source_bag_run_id
        self.bootstrap_timeout_sec = max(0.0, float(bootstrap_timeout_sec))
        self._source_first_override = (
            None if source_first is None else float(source_first))
        # Optional native R4 ledger.  Occurrences are created only at actual
        # replay release time and are explicitly replay-domain: they never
        # fabricate a live ROS receive or an ATS sync.  Without a flow the old
        # call contract is unchanged.
        self.flow = flow
        self._events = []
        self._stop = threading.Event()
        self._ready_event = threading.Event()
        self._pause_consumed = threading.Event()
        self._thread = None
        self._stats = dict(
            events=0, keyframes=0, clouds=0, skipped_test=0,
            skipped_unknown=0, skipped_no_time=0, late=0, released=0,
            keyframe_enqueued=0, keyframe_dropped_full=0, clouds_put=0,
            cloud_dropped_full=0, flow_occurrences=0, flow_dropped_full=0,
            bootstrap_events=0, bootstrap_keyframes=0, bootstrap_clouds=0,
            bootstrap_timeout=0, ready=0, closed=0)
        self._max_arrived_source_ts = None
        self._start_mono = None
        self._bootstrap_count = 0
        self._resume_mono_ns = None
        self._ready_marker = None
        self._ready_lock = threading.Lock()
        self._cred_pc_cache = deque(maxlen=64)
        self._cred_pc_lock = threading.Lock()
        self._load()

    @property
    def a4_max_arrived_source_ts(self):
        return self._max_arrived_source_ts

    @property
    def source_first(self):
        return self._source_first

    @property
    def source_last(self):
        return self._source_last

    # ── metadata-only index ────────────────────────────────────────────────
    @staticmethod
    def _read_scalars(path, keys):
        with np.load(path, allow_pickle=False) as data:
            return {key: data[key] for key in keys if key in data.files}

    def _event_record(self, row):
        """Load the payload lazily; called only at release time."""
        path = self.replay_dir / row['path']
        with np.load(path, allow_pickle=False) as data:
            return {k: data[k] for k in data.files}

    def _load(self):
        manifest = self.replay_dir / 'manifest.jsonl'
        if not manifest.exists():
            raise CausalReplayError('missing manifest: %s' % manifest)
        order = 0
        sources = []
        recvs = []
        for line in manifest.read_text().splitlines():
            row = json.loads(line)
            if row.get('type') not in ('keyframe', 'pointcloud'):
                continue
            path = self.replay_dir / row['path']
            if not path.is_file():
                raise CausalReplayError('missing replay payload: %s' % path)
            if row['type'] == 'keyframe':
                meta = self._read_scalars(path, (
                    'recv_ts', 'header_ts', 'oxford_source_uid',
                    'oxford_source_header_ns', 'oxford_publication_ns',
                    'oxford_recv_mono_ns', 'oxford_image_domain',
                    'odom_header_ts'))
                uid = str(meta.get('oxford_source_uid', '') or '')
                split, _ = self.split.classify(uid) if self.split is not None \
                    else ('train', 'no_split_index')
                if split != 'train':
                    self._stats['skipped_test' if split == 'test'
                                else 'skipped_unknown'] += 1
                    continue
                recv = float(meta.get('recv_ts', float('nan')))
                src = float(meta.get('header_ts', float('nan')))
                if not (np.isfinite(recv) and np.isfinite(src)):
                    self._stats['skipped_no_time'] += 1
                    continue
                event = {
                    'kind': 'keyframe', 'order': order, 'row_idx': row.get('idx'),
                    'path': row['path'], 'uid': uid,
                    'recv_ts': recv, 'source_ts': src,
                    'source_uid': uid,
                    'header_ns': int(meta.get('oxford_source_header_ns', 0) or 0),
                    'publication_ns': int(meta.get('oxford_publication_ns', 0) or 0),
                    'recv_mono_ns': int(meta.get('oxford_recv_mono_ns', 0) or 0),
                    'image_domain': str(meta.get('oxford_image_domain', '') or ''),
                    'odom_header_ts': float(meta.get('odom_header_ts', float('nan'))),
                }
            else:
                meta = self._read_scalars(path, (
                    'recv_ts', 'oxford_reference_ns', 'oxford_color_source_uid',
                    'oxford_source_uid', 'oxford_scan_begin_ns',
                    'oxford_scan_end_ns', 'oxford_publication_ns', 'ts'))
                uid = str(meta.get('oxford_color_source_uid', '') or '')
                split, _ = self.split.classify(uid) if self.split is not None \
                    else ('train', 'no_split_index')
                if split != 'train':
                    self._stats['skipped_test' if split == 'test'
                                else 'skipped_unknown'] += 1
                    continue
                recv = float(meta.get('recv_ts', float('nan')))
                ref_ns = int(meta.get('oxford_reference_ns', 0) or 0)
                if ref_ns <= 0:
                    self._stats['skipped_no_time'] += 1
                    continue
                src = float(ref_ns) / 1e9
                if not np.isfinite(recv):
                    self._stats['skipped_no_time'] += 1
                    continue
                event = {
                    'kind': 'cloud', 'order': order, 'row_idx': row.get('idx'),
                    'path': row['path'], 'uid': uid,
                    'recv_ts': recv, 'source_ts': src,
                    'source_uid': str(meta.get('oxford_source_uid', '') or ''),
                    'reference_ns': ref_ns,
                    'scan_begin_ns': int(meta.get('oxford_scan_begin_ns', 0) or 0),
                    'scan_end_ns': int(meta.get('oxford_scan_end_ns', 0) or 0),
                    'publication_ns': int(meta.get('oxford_publication_ns', 0) or 0),
                    'publication_ts': float(meta.get('ts', 0.0) or 0.0),
                }
            self._events.append(event)
            sources.append(event['source_ts'])
            recvs.append(event['recv_ts'])
            order += 1
        # Recorded processing wall order; stable ties retain manifest order.
        self._events.sort(key=lambda e: (e['recv_ts'], e['order']))
        if self.max_events > 0:
            self._events = self._events[:self.max_events]
        if not self._events:
            raise CausalReplayError('no causal replay events')
        self._source_first = (float(self._source_first_override)
                              if self._source_first_override is not None
                              else min(sources))
        self._source_last = max(sources)
        self.span_sec = max(0.0, max(recvs) - min(recvs))
        self.source_span_sec = max(0.0, self._source_last - self._source_first)
        self._min_recv = min(recvs)
        self._max_recv = max(recvs)

    # ── payload construction at release time ───────────────────────────────
    def _provenance(self, event):
        progress = max(0.0, float(event['source_ts']) - self._source_first)
        return {
            'input_id': '%s:%s' % (event['kind'], event['uid']),
            'bag_progress_sec': progress,
            'bag_record_index': event.get('row_idx'),
            'bag_run_id': self.source_bag_run_id,
            'topic': 'rgb' if event['kind'] == 'keyframe' else 'cloud',
            'source_time': float(event['source_ts']),
            'progress_semantics': ('recorded source-header progress; release '
                                   'wall is separate'),
        }

    def _build_data(self, event):
        rec = self._event_record({'path': event['path']})
        provenance = self._provenance(event)
        if event['kind'] == 'keyframe':
            data = {
                'image': np.asarray(rec['image'], dtype=np.uint8),
                'pose': np.asarray(rec['pose'], dtype=np.float32),
                # Scheduling/age uses the release wall, mirroring the live
                # recv-mode bridge.  The source header stays the identity/time.
                'ts': event['recv_ts'],
                'header_ts': event['source_ts'],
                'odom_header_ts': event['odom_header_ts'],
                'recv_ts': event['recv_ts'],
                'rgb_recv_mono_ns': event['recv_mono_ns'],
                'time_mode': 'causal_replay',
                'input_provenance': provenance,
                'oxford': {
                    'source_uid': event['uid'],
                    'split': 'train',
                    'source_header_ns': event['header_ns'],
                    'publication_ns': event['publication_ns'],
                    'image_domain': event['image_domain'],
                    'replay_schema': 'oxford-a6-replay-v1',
                },
            }
            if 'image_md5' in rec:
                data['image_md5'] = str(rec['image_md5'])
            if 'fx' in rec:
                for key in ('fx', 'fy', 'cx', 'cy', 'calib_width',
                            'calib_height', 'image_width_input',
                            'image_height_input'):
                    if key in rec:
                        data[key] = rec[key]
            return data
        data = {
            'xyz': np.asarray(rec['xyz'], dtype=np.float32),
            'rgb': np.asarray(rec['rgb'], dtype=np.float32),
            'normals': np.asarray(rec['normals'], dtype=np.float32),
            'count': int(rec.get('count', len(rec['xyz']))),
            'ts': event['source_ts'],
            'header_ts': event['source_ts'],
            'recv_ts': event['recv_ts'],
            'publication_ts': event.get('publication_ts', 0.0),
            'input_provenance': provenance,
            'oxford': {
                'source_uid': event['source_uid'],
                'color_source_uid': event['uid'],
                'color_source_split': 'train',
                'reference_ns': event['reference_ns'],
                'scan_begin_ns': event['scan_begin_ns'],
                'scan_end_ns': event['scan_end_ns'],
                'publication_ns': event['publication_ns'],
            },
        }
        return data

    # ── release ────────────────────────────────────────────────────────────
    def _wait_until(self, target_mono):
        now = time.monotonic()
        if target_mono > now:
            time.sleep(target_mono - now)
        else:
            self._stats['late'] += 1

    def _replay_occurrence(self, event, data, topic):
        """Create a replay-domain occurrence at the actual release instant.

        The ledger gets a real locally-generated occurrence ID and the Oxford
        source UID/time association.  ``rgb_replayed``/``cloud_replayed`` is a
        replay-domain stage: it is not a live ``rgb_received`` and never claims
        an ATS ``synced`` outcome.
        """
        if self.flow is None:
            return None
        oid = self.flow.new_occurrence(topic)
        if oid is None:
            return None
        data['flow_occurrence_id'] = oid
        self.flow.event(topic + '_replayed', oid,
                        domain='replay', topic=topic,
                        source_uid=event.get('source_uid') or None,
                        source_time=float(event['source_ts']),
                        replay_recv_ts=float(event['recv_ts']),
                        release_contract='recorded_processing_wall_1x',
                        live_receive_observed=False,
                        ats_sync_observed=False)
        self._stats['flow_occurrences'] += 1
        return oid

    def _release(self, event):
        data = self._build_data(event)
        topic = 'rgb' if event['kind'] == 'keyframe' else 'cloud'
        oid = self._replay_occurrence(event, data, topic)
        if event['kind'] == 'keyframe':
            data['ts'] = time.time()  # release wall, never the source stamp
            self._stats['released'] += 1
            if self.keyframe_queue.full():
                # Live SLAMDataBridge contract: drop and count, never block.
                self._stats['keyframe_dropped_full'] += 1
                if oid is not None:
                    self.flow.event('drop_full', oid, topic='rgb',
                                    domain='replay',
                                    reason='keyframe_queue_full')
                    self._stats['flow_dropped_full'] += 1
                return False
            if oid is not None:
                self.flow.event('enqueued', oid, topic='rgb', domain='replay',
                                queue_size=self.keyframe_queue.qsize() + 1)
            self.keyframe_queue.put(data)
            self._stats['keyframe_enqueued'] += 1
            self._stats['keyframes'] += 1
            return True
        if self.pointcloud_queue.full():
            self._stats['cloud_dropped_full'] += 1
            if oid is not None:
                self.flow.event('drop_full', oid, topic='cloud',
                                domain='replay',
                                reason='pointcloud_queue_full')
                self._stats['flow_dropped_full'] += 1
            return False
        if oid is not None:
            self.flow.event('enqueued', oid, topic='cloud', domain='replay',
                            point_count=int(data.get('count') or 0),
                            source_time=float(data.get('ts', 0.0)),
                            queue_size=(self.pointcloud_queue.qsize() + 1))
        with self._cred_pc_lock:
            self._cred_pc_cache.append({'ts': float(data['ts']), 'xyz': data['xyz']})
        self.pointcloud_queue.put(data)
        self._max_arrived_source_ts = max(
            self._max_arrived_source_ts or data['ts'], data['ts'])
        self._stats['clouds_put'] += 1
        self._stats['clouds'] += 1
        self._stats['released'] += 1
        return True

    def _release_from(self, index, anchor_mono, anchor_recv):
        for event in self._events[index:]:
            if self._stop.is_set():
                return
            target = anchor_mono + (event['recv_ts'] - anchor_recv) / self.speed
            self._wait_until(target)
            if self._stop.is_set():
                return
            self._release(event)
            self._stats['events'] += 1

    def _queues_empty(self):
        try:
            kf_empty = bool(self.keyframe_queue.empty())
        except Exception:
            kf_empty = self.keyframe_queue.qsize() == 0
        try:
            pc_empty = bool(self.pointcloud_queue.empty())
        except Exception:
            pc_empty = self.pointcloud_queue.qsize() == 0
        return kf_empty and pc_empty

    def _wait_bootstrap_consumed(self):
        deadline = time.monotonic() + self.bootstrap_timeout_sec
        while not self._stop.is_set():
            if (self._stats['keyframe_enqueued'] > 0
                    and self._stats['clouds_put'] > 0
                    and self._queues_empty()):
                return True
            if time.monotonic() >= deadline:
                self._stats['bootstrap_timeout'] = 1
                return False
            time.sleep(0.01)
        return False

    def _run(self):
        self._start_mono = time.monotonic()
        if not self.bootstrap_pause:
            self._release_from(0, self._start_mono, self._min_recv)
            self._stats['closed'] = 1
            return
        # Minimal bootstrap prefix: stop as soon as one train keyframe and one
        # train cloud have been offered to their real queues.
        for index, event in enumerate(self._events):
            if self._stop.is_set():
                return
            target = self._start_mono + (event['recv_ts'] - self._min_recv) / self.speed
            self._wait_until(target)
            self._release(event)
            self._stats['events'] += 1
            self._bootstrap_count = index + 1
            self._stats['bootstrap_events'] = index + 1
            self._stats['bootstrap_keyframes'] = self._stats['keyframe_enqueued']
            self._stats['bootstrap_clouds'] = self._stats['clouds_put']
            if (self._stats['keyframe_enqueued'] > 0
                    and self._stats['clouds_put'] > 0):
                break
        # Freeze release until the real providers have consumed the prefix and
        # the caller records READY.  Nothing here advances the event cursor.
        self._wait_bootstrap_consumed()
        self._pause_consumed.set()
        while not self._stop.is_set() and not self._ready_event.wait(0.1):
            pass
        if self._stop.is_set():
            return
        if self._bootstrap_count >= len(self._events):
            self._stats['closed'] = 1
            return
        self._release_from(self._bootstrap_count, self._resume_mono_ns,
                           self._events[self._bootstrap_count]['recv_ts'])
        self._stats['closed'] = 1

    def start(self):
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, daemon=True,
                                            name='causal_replay_emitter')
            self._thread.start()
        return self

    def mark_ready(self, now_wall=None, now_mono_ns=None):
        """Record real READY and resume the remaining recorded wall schedule.

        Must be called only after both real providers are initialised and the
        first train camera has been consumed.  The prefix source progress is
        derived from the events actually released, never from a prepared file.
        """
        with self._ready_lock:
            if self._ready_marker is not None:
                return dict(self._ready_marker)
            now_wall = time.time() if now_wall is None else float(now_wall)
            now_mono_ns = (time.monotonic_ns() if now_mono_ns is None
                           else int(now_mono_ns))
            prefix = self._events[:self._bootstrap_count] if self.bootstrap_pause \
                else self._events[:self._stats['events']]
            if prefix:
                prefix_source = max(e['source_ts'] for e in prefix)
                prefix_recv = max(e['recv_ts'] for e in prefix)
                prefix_order = prefix[-1]['order']
            else:
                prefix_source = self._source_first
                prefix_recv = self._min_recv
                prefix_order = -1
            first_remaining = max(0.0, float(prefix_source) - self._source_first)
            next_event = (self._events[self._bootstrap_count]
                          if self._bootstrap_count < len(self._events) else None)
            marker = {
                'schema': _SCHEMA,
                'run_id': self.run_id,
                'state': 'runtime-ready',
                'ready_wall_sec': now_wall,
                'ready_monotonic_ns': now_mono_ns,
                'replay_dir': str(self.replay_dir),
                'source_first': self._source_first,
                'source_last': self._source_last,
                'events_total': len(self._events),
                'prefix_released_events': len(prefix),
                'prefix_released_keyframes': int(self._stats['keyframe_enqueued']),
                'prefix_released_clouds': int(self._stats['clouds_put']),
                'prefix_last_event_order': int(prefix_order),
                'prefix_last_recv_ts': float(prefix_recv),
                'prefix_last_source_ts': float(prefix_source),
                'first_remaining_progress_sec': first_remaining,
                'next_event_order': None if next_event is None else int(next_event['order']),
                'next_event_recv_ts': None if next_event is None else float(next_event['recv_ts']),
                'next_event_source_ts': None if next_event is None else float(next_event['source_ts']),
                'release_speed': float(self.speed),
                'recorded_wall_span_sec': float(self.span_sec),
                'source_span_sec': float(self.source_span_sec),
                'bootstrap_timeout': bool(self._stats['bootstrap_timeout']),
                'strict_cloud_receive_mono_known': False,
                'note': ('real provider-consumed prefix READY; remaining events '
                         'follow their recorded wall intervals at 1x; this is '
                         'recorded processing-wall order, not strict packet order'),
            }
            if self.ready_path is not None:
                self.ready_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.ready_path.with_suffix(
                    self.ready_path.suffix + '.tmp.%d' % os.getpid())
                with open(tmp, 'w') as stream:
                    json.dump(marker, stream, indent=2, sort_keys=True)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(tmp, self.ready_path)
            self._ready_marker = marker
            self._resume_mono_ns = now_mono_ns / 1e9
            self._stats['ready'] = 1
            self._ready_event.set()
            return dict(marker)

    def stop_accepting(self, timeout=5.0):
        self._stop.set()
        self._ready_event.set()
        if self._thread is not None:
            self._thread.join(timeout=float(timeout))

    def kf_stats(self):
        stats = dict(self._stats)
        stats['queue_size'] = (self.keyframe_queue.qsize()
                               if hasattr(self.keyframe_queue, 'qsize') else None)
        return stats

    def get_cred_lidar_points(self, query_ts, max_dt=0.3):
        """Return nearest causally-released train cloud xyz within max_dt for CRED-D2."""
        with self._cred_pc_lock:
            if not self._cred_pc_cache:
                return None
            best = min(self._cred_pc_cache, key=lambda x: abs(x['ts'] - float(query_ts)))
        if abs(best['ts'] - float(query_ts)) > float(max_dt):
            return None
        return best['xyz']

    def stats(self):
        return dict(self._stats, span_sec=self.span_sec,
                    source_span_sec=self.source_span_sec,
                    first_recv_ts=self._min_recv, last_recv_ts=self._max_recv,
                    event_count=len(self._events),
                    bootstrap_count=self._bootstrap_count,
                    ready_marker=self._ready_marker)
