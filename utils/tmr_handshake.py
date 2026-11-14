"""PF1 minimal external-publish / backend-ready handshake for the frozen bag.

The frozen input is the current derived bag.  Bag progress uses the bag record
time (the ``t`` field stored by ``rosbag record``), never the ROS message header.
The publication origin is the earliest first-record time across the three input
topics, so every topic is mapped onto one shared origin.

Two pieces live here:

* Pure record/coverage/manifest helpers used by ``scripts/pf1_bag_manifest.py``
  and exercised directly by the CPU tests (no rosbag import required).
* ``PrefixReplayHandshake``: a small, ROS-free state machine that publishes a
  frozen startup prefix, pauses, waits for a backend ready signal carrying a
  run id, then releases the remaining inputs exactly once at 1x.  Stale/duplicate
  ready signals never re-trigger a release; a bounded ready timeout fails loudly.

This task deliberately does not record, play ROS, train, or touch the bag.
"""
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import threading

# Canonical bag topic names for the derived_w1 input contract.
TOPIC_MAP = {
    'rgb': '/rgb_img',
    'odom': '/aft_mapped_to_init',
    'cloud': '/cloud_registered',
}
TOPIC_ORDER = ('rgb', 'odom', 'cloud')
SCHEMA = 'tmr-pf1-bag-manifest-v1'
HANDSHAKE_SCHEMA = 'tmr-pf1-handshake-v1'
# Same slop the production ApproximateTimeSynchronizer uses (ros_bridge.py).
SYNC_SLOP_SEC = 0.05
DEFAULT_TARGETS_SEC = (120.0, 140.0)
DEFAULT_WARMUP_SEC = 5.0
DEFAULT_MEASUREMENT_SEC = 145.0
DEFAULT_READY_TIMEOUT_SEC = 30.0
DEFAULT_PREFIX_CEILING_SEC = 2.0
# Safety margin: the startup prefix must carry more than a single sample per
# topic so the production ATS queue and Providers reliably see a first pair.
DEFAULT_PREFIX_MIN_COUNTS = {'rgb': 2, 'odom': 2, 'cloud': 2}


@dataclass
class BagRecord:
    """One bag record in global read order.

    ``index`` is the 0-based position in bag read order (the publication order).
    ``bag_time_sec`` is the bag record time; ``header_time_sec`` is the message
    header stamp when present else ``None``.
    """
    index: int
    topic: str
    bag_time_sec: float
    header_time_sec: float = None

    @property
    def key(self):
        for name, ros in TOPIC_MAP.items():
            if ros == self.topic:
                return name
        return None


def _topic_key(topic):
    for name, ros in TOPIC_MAP.items():
        if ros == topic or ros == '/' + topic.lstrip('/'):
            return name
    return topic


def summarize_records(records):
    """Per-topic coverage, header health and shared publication origin."""
    by_topic = {name: [] for name in TOPIC_ORDER}
    for record in records:
        key = record.key
        if key in by_topic:
            by_topic[key].append(record)
    coverage = {}
    all_first = []
    for name in TOPIC_ORDER:
        rows = by_topic[name]
        entry = dict(ros_topic=TOPIC_MAP[name], count=len(rows),
                     first_record_sec=None, last_record_sec=None,
                     first_header_sec=None, last_header_sec=None,
                     header_missing=0, header_duplicate=0, header_nonmonotonic=0)
        if rows:
            entry['first_record_sec'] = float(rows[0].bag_time_sec)
            entry['last_record_sec'] = float(rows[-1].bag_time_sec)
            all_first.append(float(rows[0].bag_time_sec))
            headers = []
            for row in rows:
                if row.header_time_sec is None or not math.isfinite(float(row.header_time_sec)):
                    entry['header_missing'] += 1
                    continue
                headers.append(float(row.header_time_sec))
            if headers:
                entry['first_header_sec'] = headers[0]
                entry['last_header_sec'] = headers[-1]
            for prev, cur in zip(headers, headers[1:]):
                if cur == prev:
                    entry['header_duplicate'] += 1
                elif cur < prev:
                    entry['header_nonmonotonic'] += 1
        coverage[name] = entry
    origin = min(all_first) if all_first else None
    return coverage, origin


def _has_synced_pair(records):
    """True once an rgb/odom pair within the production sync slop is present."""
    best_rgb = None
    for record in records:
        key = record.key
        if record.header_time_sec is None:
            continue
        if key == 'rgb' and best_rgb is None:
            best_rgb = record
    rgb_headers = [r.header_time_sec for r in records if r.key == 'rgb' and r.header_time_sec is not None]
    odom_headers = [r.header_time_sec for r in records if r.key == 'odom' and r.header_time_sec is not None]
    for a in rgb_headers:
        for b in odom_headers:
            if abs(a - b) <= SYNC_SLOP_SEC:
                return True
    return False


def choose_prefix_end(records, ceiling_sec=DEFAULT_PREFIX_CEILING_SEC,
                      target_keys=TOPIC_ORDER, require_sync=True,
                      min_counts=None):
    """Freeze the startup prefix by global record index.

    The prefix extends until every required topic has at least ``min_counts``
    records and (optionally) an rgb/odom pair within the sync slop exists, but
    never past ``ceiling_sec`` of bag progress.  Returns a dict with the selected
    index, the reasons and the initialization feasibility.
    """
    if min_counts is None:
        min_counts = DEFAULT_PREFIX_MIN_COUNTS
    if not records:
        return dict(end_record_index=-1, record_count=0, has_topic={k: False for k in TOPIC_ORDER},
                    has_synced_pair=False, initialization_ok=False, ceiling_sec=ceiling_sec,
                    min_counts=dict(min_counts), reason='empty input')
    origin = min(r.bag_time_sec for r in records)
    end = len(records) - 1
    counts = {k: 0 for k in TOPIC_ORDER}
    for record in records:
        key = record.key
        if key in counts:
            counts[key] += 1
        progress = record.bag_time_sec - origin
        enough = all(counts[k] >= min_counts.get(k, 1) for k in target_keys)
        if enough and (not require_sync or _has_synced_pair(records[:record.index + 1])):
            end = record.index
            break
        if progress >= ceiling_sec:
            end = record.index
            break
    prefix = records[:end + 1]
    seen = {k: any(r.key == k for r in prefix) for k in TOPIC_ORDER}
    synced = _has_synced_pair(prefix)
    initialization_ok = all(seen[k] for k in target_keys) and (synced or not require_sync)
    reasons = []
    if not all(seen[k] for k in target_keys):
        reasons.append('missing startup topic: ' + ','.join(k for k in target_keys if not seen[k]))
    if require_sync and not synced:
        reasons.append('no rgb/odom pair within %.3fs slop' % SYNC_SLOP_SEC)
    return dict(end_record_index=end, record_count=len(prefix), has_topic=seen,
                has_synced_pair=synced, initialization_ok=initialization_ok,
                ceiling_sec=ceiling_sec, min_counts=dict(min_counts),
                reason='; '.join(reasons) if reasons else 'prefix covers first cloud+camera+pair with count margin')


def build_manifest(records, *, bag_path, bag_sha256=None, bag_size_bytes=None,
                   targets_sec=DEFAULT_TARGETS_SEC, wall_protocol=None,
                   prefix_ceiling_sec=DEFAULT_PREFIX_CEILING_SEC,
                   extra_limitations=None):
    """Deterministic manifest from record tuples (no rosbag dependency)."""
    coverage, origin = summarize_records(records)
    targets = [float(t) for t in targets_sec]
    target_alignment = {}
    last_progress = {}
    for name in TOPIC_ORDER:
        last = coverage[name]['last_record_sec']
        last_progress[name] = None if last is None or origin is None else float(last - origin)
    for target in targets:
        target_alignment['%g' % target] = {
            name: (last_progress[name] is not None and last_progress[name] >= target)
            for name in TOPIC_ORDER
        }
    prefix = choose_prefix_end(records, ceiling_sec=prefix_ceiling_sec)
    if origin is not None:
        last_prefix = records[prefix['end_record_index']].bag_time_sec
        prefix['prefix_end_progress_sec'] = float(last_prefix - origin)
    protocol = dict(warmup_sec=DEFAULT_WARMUP_SEC, measurement_sec=DEFAULT_MEASUREMENT_SEC,
                    ready_timeout_sec=DEFAULT_READY_TIMEOUT_SEC, rate=1.0)
    if wall_protocol:
        protocol.update(wall_protocol)
    limitations = [
        'source exposure/color composition not recorded in this bag; unknown, PF2 scope',
        'headers are diagnostics only; bag record order is the publication order',
    ]
    if extra_limitations:
        limitations.extend(extra_limitations)
    return dict(
        schema=SCHEMA,
        bag_path=str(bag_path),
        bag_sha256=bag_sha256,
        bag_size_bytes=bag_size_bytes,
        record_count=len(records),
        publication_origin_sec=origin,
        origin_definition='min over topics of first bag-record time; bag record time, not ROS header',
        topics=coverage,
        last_record_progress_sec=last_progress,
        targets_sec=targets,
        target_alignment=target_alignment,
        wall_protocol=protocol,
        startup_prefix=prefix,
        limitations=limitations,
    )


def write_manifest(manifest, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    return path


class HandshakeError(RuntimeError):
    pass


class PrefixReplayHandshake:
    """Publish frozen prefix, wait for matching ready, release remaining once at 1x.

    ``publish(record)`` is injected, as is ``clock`` (monotonic seconds).  The
    machine is intentionally free of ROS and of fixed sleeps so the CPU tests can
    drive it deterministically.  ``start`` must be called once; afterwards the
    caller polls ``tick(now)`` and calls ``on_ready(run_id, now)`` when a ready
    signal arrives.
    """

    def __init__(self, prefix_records, remaining_records, publish, clock,
                 *, run_id, ready_timeout_sec=DEFAULT_READY_TIMEOUT_SEC,
                 rate=1.0, require_initialization=True,
                 stop_bag_time_sec=None):
        self.prefix = list(prefix_records)
        self.remaining = list(remaining_records)
        self._publish = publish
        self._clock = clock
        self.run_id = str(run_id)
        self.ready_timeout_sec = float(ready_timeout_sec)
        if not math.isfinite(self.ready_timeout_sec) or self.ready_timeout_sec <= 0:
            raise ValueError('ready_timeout_sec must be positive')
        self.rate = float(rate)
        if self.rate <= 0:
            raise ValueError('rate must be positive')
        self.stop_bag_time_sec = (None if stop_bag_time_sec is None
                                  else float(stop_bag_time_sec))
        self.window_stopped = False
        self.require_initialization = bool(require_initialization)
        if self.require_initialization:
            seen = {k: any(r.key == k for r in self.prefix) for k in TOPIC_ORDER}
            if not all(seen.values()) or not _has_synced_pair(self.prefix):
                raise HandshakeError('startup prefix lacks initial cloud/camera/pair: %s' % seen)
        if self.remaining:
            base = min(r.bag_time_sec for r in self.remaining)
        elif self.prefix:
            base = max(r.bag_time_sec for r in self.prefix)
        else:
            base = 0.0
        self._base = base
        self.phase = 'created'
        self.released = False
        self.published_indices = []
        self.replay_log = []
        self.failure = None
        self._deadline = None
        self._replay_start = None
        self._next_remaining = 0
        self.published_prefix_count = 0

    # -- lifecycle ---------------------------------------------------------
    def start(self):
        if self.phase != 'created':
            return self.phase
        self.phase = 'waiting_ready'
        for record in self.prefix:
            self._publish(record)
            self.published_indices.append(record.index)
        self.published_prefix_count = len(self.prefix)
        self._deadline = self._clock() + self.ready_timeout_sec
        if not self.remaining:
            # Nothing to gate on: a bag that is all prefix is already complete.
            self.phase = 'complete'
        return self.phase

    def _expire_if_timed_out(self, now):
        """Apply the one deadline rule shared by ``tick`` and ``on_ready``.

        A ready signal observed strictly after the deadline must not release any
        remaining input, no matter whether the caller polls the signal before or
        after calling ``tick``.  The deadline instant itself (``now ==
        deadline``) is allowed on both paths, since both compare with ``>``.
        """
        if self.phase == 'waiting_ready' and now > self._deadline:
            self.phase = 'failed'
            self.failure = 'ready timeout after %.1fs' % self.ready_timeout_sec
            self.replay_log.append(dict(event='timeout', at_sec=now,
                                        deadline_sec=self._deadline))
            return True
        return False

    def on_ready(self, run_id, now=None):
        """Handle a backend ready signal.

        Returns one of ``released`` / ``duplicate`` / ``stale`` / ``failed`` /
        ``ignored`` (signal arriving before start).
        """
        now = self._clock() if now is None else float(now)
        if self.phase == 'created':
            return 'ignored'
        if self.phase == 'failed':
            return 'failed'
        if self._expire_if_timed_out(now):
            return 'failed'
        if run_id != self.run_id:
            self.replay_log.append(dict(event='stale_ready', run_id=run_id, at_sec=now))
            return 'stale'
        if self.released:
            self.replay_log.append(dict(event='duplicate_ready', run_id=run_id, at_sec=now))
            return 'duplicate'
        if self.phase == 'complete':
            return 'duplicate'
        self.released = True
        self._replay_start = now
        self.phase = 'replaying'
        self.replay_log.append(dict(event='released', run_id=run_id, at_sec=now))
        self.tick(now)
        return 'released'

    def _release_remaining(self, now):
        while self._next_remaining < len(self.remaining):
            record = self.remaining[self._next_remaining]
            if (self.stop_bag_time_sec is not None
                    and float(record.bag_time_sec) > self.stop_bag_time_sec + 1e-9):
                # Short-window replay: stop at the frozen target progress and
                # complete normally instead of requiring the full bag release.
                self.window_stopped = True
                self.phase = 'complete'
                return
            due = (record.bag_time_sec - self._base) / self.rate
            if (now - self._replay_start) + 1e-9 < due:
                break
            self._publish(record)
            self.published_indices.append(record.index)
            self.replay_log.append(dict(event='released_record', index=record.index,
                                        topic=record.topic, at_sec=now,
                                        bag_time_sec=record.bag_time_sec))
            self._next_remaining += 1
        if self._next_remaining >= len(self.remaining):
            self.phase = 'complete'

    def tick(self, now=None):
        now = self._clock() if now is None else float(now)
        if self.phase == 'waiting_ready':
            self._expire_if_timed_out(now)
            return self.phase
        if self.phase == 'replaying':
            self._release_remaining(now)
        return self.phase

    def run_until_complete(self, poll_ready=None, timeout_sec=None, step_sec=0.001, sleep=None):
        """Blocking driver for the real ROS wrapper.

        ``poll_ready`` returns a run_id or ``None``.  ``sleep`` defaults to
        ``time.sleep``.  Returns the final phase.
        """
        import time as _time
        sleep = sleep or _time.sleep
        self.start()
        while self.phase not in ('complete', 'failed'):
            signal = poll_ready() if poll_ready else None
            if signal is not None:
                self.on_ready(signal)
            self.tick()
            if self.phase in ('complete', 'failed'):
                break
            sleep(step_sec)
        return self.phase

    def report(self):
        return dict(
            schema=HANDSHAKE_SCHEMA,
            run_id=self.run_id,
            phase=self.phase,
            failure=self.failure,
            released=self.released,
            prefix_count=self.published_prefix_count,
            remaining_count=len(self.remaining),
            released_remaining=self._next_remaining,
            published_indices=self.published_indices,
            published_total=len(self.published_indices),
            replay_log=self.replay_log,
            stop_bag_time_sec=self.stop_bag_time_sec,
            window_stopped=self.window_stopped,
        )


def _rosbag_reader(bag_path):
    """Default reader factory; imports rosbag lazily so CPU tests need no ROS."""
    import rosbag
    return rosbag.Bag(bag_path, 'r')


class BagMessageStream:
    """Sequential payload reader over bag record order.

    The publisher only needs the payload of the record it is about to publish.
    This reader opens the bag lazily, advances one record per ``take(index)`` and
    keeps no payload list, so a 1.5GB bag never becomes a multi-GB resident list.
    Access is strictly sequential: each index is read exactly once, a skip or a
    replay raises, and draining past the last record raises ``EOFError``.  The
    small per-record metadata index (index/topic/bag time) stays separate.

    ``open_reader`` is injectable so the CPU tests can supply a counting reader
    instead of rosbag.
    """

    def __init__(self, bag_path, open_reader=None):
        self.bag_path = str(bag_path)
        self._open_reader = open_reader or _rosbag_reader
        self._bag = None
        self._iterator = None
        self._cursor = 0
        self.read_count = 0

    def _ensure_open(self):
        if self._iterator is None:
            self._bag = self._open_reader(self.bag_path)
            self._iterator = iter(self._bag.read_messages())
        return self._iterator

    def take(self, index):
        """Return the payload for the next sequential ``index`` (or raise)."""
        index = int(index)
        if index != self._cursor:
            raise ValueError('bag message stream is sequential: requested index %d but cursor is %d'
                             % (index, self._cursor))
        iterator = self._ensure_open()
        try:
            _topic, message, _bag_time = next(iterator)
        except StopIteration:
            raise EOFError('bag exhausted before index %d' % index)
        self._cursor += 1
        self.read_count += 1
        return message

    def close(self):
        if self._bag is not None:
            self._bag.close()
        self._bag = None
        self._iterator = None


RELEASE_PLAN_FILE = 'release_plan.json'
BAG_PROVENANCE_FILE = 'bag_provenance.jsonl'
RELEASE_PLAN_SCHEMA = 'tmr-pf1-release-plan-v1'
BAG_PROVENANCE_SCHEMA = 'tmr-pf1-bag-record-provenance-v1'
# Sentinel distinguishing "no header supplied, use the legacy positional view"
# from an explicit ``None`` (a message whose header was absent).
_HEADER_UNSET = object()


def topic_key(topic):
    """Map a ROS topic name to its canonical key (``rgb``/``odom``/``cloud``)."""
    return _topic_key(topic)


PUBLISH_BOUNDARY_SLOP_SEC = 1e-9


def select_published_count(prefix_count, remaining_progress_sec, stop_progress_sec,
                           slop_sec=PUBLISH_BOUNDARY_SLOP_SEC):
    """Count the records the publisher releases for one target progress.

    This is the single implementation of the PF1 selection rule ``progress <=
    stop + slop`` over the frozen prefix plus the remaining records.  The live
    publisher feeds record times relative to the shared origin; the CPU runner
    feeds the same per-record ``bag_progress_sec`` index.  Keeping one function
    prevents the expected count from drifting away from what is published.
    """
    stop = float(stop_progress_sec)
    count = int(prefix_count)
    for progress in remaining_progress_sec:
        if float(progress) <= stop + slop_sec:
            count += 1
    return count


def write_release_plan(directory, *, run_id, bag_path, bag_sha256, origin_sec,
                       prefix, remaining, rate=1.0, target_progress_sec=140.0,
                       hard_limit_sec=150.0, prepared_at_unix=None,
                       deadline_offset_sec=None):
    """Write the frozen PF1 release plan read by the backend before ready.

    ``first_remaining_progress_sec`` is the shared-origin progress of the exact
    first record the state machine releases after ready; it is measured from the
    bag record order (never guessed from the prefix end) and pins the common
    optimization deadline.

    ``deadline_offset_sec`` is opt-in: when set, the plan carries an explicit
    ``ready + offset`` training budget independent of the input target.  When
    omitted, the legacy ``(target - first)/rate`` formula and the absence of the
    field are preserved.
    """
    import time as _time
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    if remaining:
        first = remaining[0]
        first_progress = float(first.bag_time_sec) - float(origin_sec)
        first_index = int(first.index)
        last_remaining_progress = float(remaining[-1].bag_time_sec) - float(origin_sec)
    elif prefix:
        first = prefix[-1]
        first_progress = float(first.bag_time_sec) - float(origin_sec)
        first_index = None
        last_remaining_progress = first_progress
    else:
        first_progress = 0.0
        first_index = None
        last_remaining_progress = 0.0
    payload = dict(
        schema=RELEASE_PLAN_SCHEMA,
        run_id=str(run_id),
        bag_path=str(bag_path),
        bag_sha256=bag_sha256,
        publication_origin_sec=float(origin_sec),
        rate=float(rate),
        target_progress_sec=float(target_progress_sec),
        hard_limit_sec=float(hard_limit_sec),
        prefix_last_index=(int(prefix[-1].index) if prefix else None),
        prefix_end_progress_sec=(None if not prefix else float(prefix[-1].bag_time_sec) - float(origin_sec)),
        first_remaining_index=first_index,
        first_remaining_progress_sec=first_progress,
        last_remaining_progress_sec=last_remaining_progress,
        deadline_definition='ready + (target_progress_sec - first_remaining_progress_sec)/rate',
        provenance_semantics='record-level bag boundary; message-internal source composition unknown',
        prepared_at_unix=(_time.time() if prepared_at_unix is None else float(prepared_at_unix)),
    )
    if deadline_offset_sec is not None:
        offset = float(deadline_offset_sec)
        if not math.isfinite(offset) or offset <= 0:
            raise ValueError('deadline_offset_sec must be finite and positive')
        payload['deadline_offset_sec'] = offset
        payload['deadline_definition'] = 'ready + deadline_offset_sec (explicit budget)'
    target = directory / RELEASE_PLAN_FILE
    tmp = directory / (RELEASE_PLAN_FILE + '.tmp')
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    tmp.replace(target)
    return payload


class BagRecordProvenanceWriter:
    """Append one sidecar record before each ROS publish.

    The record carries the run id, bag hash, bag record index, the message
    header stamp and the shared-origin progress.  The header stamp is copied
    unchanged from the bag payload and lets the backend correlate a received
    message to its declared record without touching the ROS header or the ATS
    contract.
    """

    def __init__(self, path, *, run_id, bag_sha256, origin_sec):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = str(run_id)
        self.bag_sha256 = bag_sha256
        self.origin_sec = float(origin_sec)
        self._stream = open(self.path, 'w')

    def record(self, record, header_time_sec=_HEADER_UNSET, header_seq=None):
        progress = float(record.bag_time_sec) - self.origin_sec
        if header_time_sec is _HEADER_UNSET:
            header_time_sec = getattr(record, 'header_time_sec', None)
        if header_time_sec is not None:
            try:
                header_time_sec = float(header_time_sec)
            except (TypeError, ValueError):
                header_time_sec = None
        # Some LiDAR streams publish several distinct clouds with one header
        # stamp.  The ROS header sequence is the only exact discriminator on
        # the wire; keep it optional so older sidecars and non-ROS probes still
        # work.  It is diagnostic identity, not a replacement for run/hash.
        if header_seq is not None:
            try:
                header_seq = int(header_seq)
            except (TypeError, ValueError):
                header_seq = None
        entry = dict(
            schema=BAG_PROVENANCE_SCHEMA,
            run_id=self.run_id,
            bag_sha256=self.bag_sha256,
            bag_record_index=int(record.index),
            topic_key=topic_key(record.topic),
            ros_topic=str(record.topic),
            bag_time_sec=float(record.bag_time_sec),
            bag_progress_sec=progress,
            header_time_sec=header_time_sec,
            header_seq=header_seq,
        )
        self._stream.write(json.dumps(entry, sort_keys=True) + '\n')
        self._stream.flush()
        return entry

    def close(self):
        if self._stream is not None:
            self._stream.close()
            self._stream = None


class BagRecordProvenanceReader:
    """Read the publisher sidecar and hand out record provenance per topic.

    The sidecar is written *before* each publish, but that ordering cannot rule
    out a ROS drop or a not-yet-visible line.  The caller therefore passes the
    received message header stamp *and* the actual wire ``Header.seq``.  Only
    an exact ``(stamp, seq)`` match is accepted.  Repeated stamps are real
    distinct messages, but their order is never guessed: a missing sequence,
    duplicate sequence, unseen line, or run/hash mismatch returns ``None``.

    ``next(topic)`` without a header keeps the legacy per-topic publication
    order view for ROS-free CPU probes; production callers must pass both the
    header and its wire sequence.
    """

    def __init__(self, path, *, run_id=None, bag_sha256=None):
        self.path = Path(path)
        self.run_id = None if run_id is None else str(run_id)
        self.bag_sha256 = bag_sha256
        self._lock = threading.RLock()
        self._offset = 0
        self._by_key = {name: [] for name in TOPIC_ORDER}
        self._cursor = {name: 0 for name in TOPIC_ORDER}
        self.errors = []
        self.mismatch_count = 0
        self.gap_count = 0
        self.duplicate_header_count = 0
        self.duplicate_resolved_count = 0
        self.header_seq_missing_count = 0
        self.header_missing_count = 0

    def _refresh(self):
        if not self.path.exists():
            return
        try:
            with open(self.path, 'rb') as stream:
                stream.seek(self._offset)
                chunk = stream.read()
            if not chunk:
                return
            # Never consume a trailing partial line: only complete, newline
            # terminated JSONL records are parsed and their bytes counted.
            last_newline = chunk.rfind(b'\n')
            if last_newline < 0:
                return
            complete = chunk[:last_newline + 1]
            self._offset += len(complete)
            for raw in complete.split(b'\n'):
                if not raw.strip():
                    continue
                try:
                    entry = json.loads(raw.decode('utf-8'))
                except (ValueError, UnicodeDecodeError):
                    self.errors.append('malformed provenance line')
                    continue
                key = entry.get('topic_key') or topic_key(entry.get('ros_topic', ''))
                if key in self._by_key:
                    self._by_key[key].append(entry)
        except OSError as exc:
            self.errors.append('provenance read failed: %s' % exc)

    def next(self, topic, header_time_sec=_HEADER_UNSET, header_seq=None):
        with self._lock:
            key = topic_key(topic)
            self._refresh()
            rows = self._by_key.get(key)
            if rows is None:
                return None
            if header_time_sec is _HEADER_UNSET:
                return self._next_positional(key, rows)
            return self._next_by_header(key, rows, header_time_sec, header_seq)

    def _next_positional(self, key, rows):
        index = self._cursor[key]
        if index >= len(rows):
            return None
        self._cursor[key] = index + 1
        return self._gate(rows[index])

    def _next_by_header(self, key, rows, header_time_sec, header_seq=None):
        try:
            wanted = float(header_time_sec)
        except (TypeError, ValueError):
            self.header_missing_count += 1
            self.gap_count += 1
            return None
        if not math.isfinite(wanted):
            self.header_missing_count += 1
            self.gap_count += 1
            return None
        wanted_seq = None
        if header_seq is not None:
            try:
                wanted_seq = int(header_seq)
            except (TypeError, ValueError):
                wanted_seq = None
        matches = []
        for entry in rows:
            if entry.get('_consumed'):
                continue
            recorded = entry.get('header_time_sec')
            if recorded is None:
                continue
            try:
                recorded = float(recorded)
            except (TypeError, ValueError):
                continue
            if recorded == wanted:
                matches.append(entry)
        if not matches:
            # The declared record is not (yet) visible, or its message was
            # dropped by ROS.  Do not fall back to publication order: that
            # would silently shift later records onto the wrong boundary.
            self.gap_count += 1
            return None
        if len(matches) > 1:
            self.duplicate_header_count += 1
        if wanted_seq is None:
            # Legacy sidecars without a sequence cannot identify a record
            # uniquely.  Keep the source unknown; never consume by order.
            self.header_seq_missing_count += 1
            self.mismatch_count += 1
            return None
        seq_matches = []
        for entry in matches:
            try:
                if int(entry.get('header_seq')) == wanted_seq:
                    seq_matches.append(entry)
            except (TypeError, ValueError):
                continue
        if len(seq_matches) != 1:
            # Missing, duplicated, or mismatched sequence: fail closed.
            self.mismatch_count += 1
            return None
        entry = seq_matches[0]
        entry['_consumed'] = True
        if len(matches) > 1:
            self.duplicate_resolved_count += 1
        return self._gate(entry)

    def _gate(self, entry):
        if self.run_id is not None and entry.get('run_id') != self.run_id:
            self.mismatch_count += 1
            return None
        if self.bag_sha256 is not None and entry.get('bag_sha256') != self.bag_sha256:
            self.mismatch_count += 1
            return None
        return self._as_provenance(entry)

    @staticmethod
    def _as_provenance(entry):
        publication = float(entry.get('bag_time_sec'))
        return dict(
            schema=entry.get('schema'),
            scope='bag_record',
            input_id='%s:%d' % (entry.get('run_id'), int(entry['bag_record_index'])),
            bag_run_id=entry.get('run_id'),
            bag_sha256=entry.get('bag_sha256'),
            bag_record_index=int(entry['bag_record_index']),
            bag_progress_sec=float(entry.get('bag_progress_sec')),
            publication_time=publication,
            components=[dict(publication_time=publication, source_time=None)],
            reason='record-level bag boundary only; message-internal source composition unknown',
        )

    def summary(self):
        return dict(run_id=self.run_id, bag_sha256=self.bag_sha256,
                    handed_out={name: self._cursor[name] for name in TOPIC_ORDER},
                    seen={name: len(rows) for name, rows in self._by_key.items()},
                    mismatch_count=self.mismatch_count, gap_count=self.gap_count,
                    duplicate_header_count=self.duplicate_header_count,
                    duplicate_resolved_count=self.duplicate_resolved_count,
                    header_seq_missing_count=self.header_seq_missing_count,
                    header_missing_count=self.header_missing_count,
                    errors=list(self.errors))


READY_FILE = 'ready.json'


def write_ready_marker(directory, run_id, monotonic_ns=None, wall_sec=None, **extra):
    """Backend side of the handshake: write the ready marker with the run id.

    Written atomically (temp + rename) so a reader never sees a partial file.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    payload = dict(schema=HANDSHAKE_SCHEMA, artifact='ready', run_id=str(run_id),
                   monotonic_ns=None if monotonic_ns is None else int(monotonic_ns),
                   wall_sec=wall_sec)
    payload.update(extra)
    target = directory / READY_FILE
    tmp = directory / (READY_FILE + '.tmp')
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    tmp.replace(target)
    return target


def poll_ready_marker(directory, expected_run_id=None):
    """Publisher side: return the ready run id, or ``None`` if not ready yet."""
    path = Path(directory) / READY_FILE
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text())
    except (ValueError, OSError):
        return None
    run_id = payload.get('run_id')
    if expected_run_id is not None and run_id != expected_run_id:
        return None
    return run_id
