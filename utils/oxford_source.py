"""Oxford source-time / identity plumbing.

This module is the single explicit protocol shared by the long-lived root entry
and the frozen-A6 Oxford experiment copy.  It is opt-in: when the caller does
not set ``oxford_profile`` nothing in the legacy M3DGR path changes.

Terms used here, matching docs/arch/oxford_dataset_integration.md:

* source/header time -- the sensor header stamp (nanoseconds)
* publication time   -- the frontend's wall/ROS now() at publish time
* receive monotonic  -- the backend's clock when the ROS message arrived
* UID                -- a stable source identity, never an arrival counter

Image UIDs are ``cam0:<sec>.<nsec09d>`` (the same decimal text used by the
official Oxford NVS image names).  A cloud UID is ``cloud:<header.seq>`` and
carries the source UID of the image that actually coloured it.
"""
import json
import threading
from collections import OrderedDict

SCHEMA = 'oxford-source-meta-v1'
CAM0_SPLIT_SCHEMA = 'oxford-cam0-source-split-v1'
REPLAY_SCHEMA = 'oxford-a6-replay-v1'


def uid_from_time(prefix, secs, nsecs):
    secs = int(secs)
    nsecs = int(nsecs)
    if nsecs < 0 or nsecs >= 1000000000:
        raise ValueError('nsecs out of range')
    return '%s:%d.%09d' % (str(prefix), secs, nsecs)


def cam0_uid_from_stamp(stamp):
    return uid_from_time('cam0', stamp.secs, stamp.nsecs)


def cloud_uid_from_header(header, width=None, height=None):
    """Stable cloud key from the serialized header, not a producer seq.

    roscpp overwrites ``header.seq`` on publish, so seq cannot bind a cloud to
    its sidecar.  The header stamp (nanoseconds), frame id and dimensions are
    present on both sides and are not content hashes.
    """
    stamp_ns = int(header.stamp.to_nsec())
    sec, nsec = divmod(stamp_ns, 1000000000)
    frame = str(getattr(header, 'frame_id', '') or '')
    w = int(width) if width is not None else 0
    h = int(height) if height is not None else 0
    return 'cloud:%d.%09d:%s:%dx%d' % (sec, nsec, frame, w, h)


def parse_source_meta(text):
    """Parse one bounded sidecar record.  Bad input is unknown, never guessed."""
    try:
        payload = json.loads(str(text))
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict) or payload.get('schema') != SCHEMA:
        return None
    kind = payload.get('kind')
    if kind not in ('image', 'odom', 'cloud'):
        return None
    if not payload.get('id'):
        return None
    return payload


class SourceMetaCache:
    """Bounded cache keyed by (kind, stable id).

    A missing record is *unknown*.  The cache never returns a neighbouring or
    most-recent record; that would silently bind the wrong physical source.
    """

    def __init__(self, capacity=2048):
        self.capacity = max(1, int(capacity))
        self._lock = threading.Lock()
        self._items = OrderedDict()
        self._evicted = 0

    def put(self, meta):
        if not isinstance(meta, dict):
            return
        key = (meta.get('kind'), meta.get('id'))
        if not key[0] or not key[1]:
            return
        with self._lock:
            self._items[key] = dict(meta)
            self._items.move_to_end(key)
            while len(self._items) > self.capacity:
                self._items.popitem(last=False)
                self._evicted += 1

    def get(self, kind, stable_id):
        if not stable_id:
            return None
        with self._lock:
            item = self._items.get((kind, stable_id))
            if item is None:
                return None
            self._items.move_to_end((kind, stable_id))
            return dict(item)

    def stats(self):
        with self._lock:
            return dict(items=len(self._items), capacity=self.capacity,
                        evicted=self._evicted)


class Cam0SplitIndex:
    """Official Oxford cam0 in/out identity index.

    Both ``in`` and ``out`` are official held-out test sets: ``in`` is the
    trajectory-interior test set and ``out`` the trajectory-exterior one.  They
    are never training data.  A valid, actually observed source UID absent from
    both sets is an ordinary live/train frame; the sparse official list is not
    a train whitelist.  A missing, malformed or otherwise non-matching UID is
    ``unknown`` and must fail closed.
    """

    def __init__(self, payload, path=None):
        if payload.get('schema') != CAM0_SPLIT_SCHEMA:
            raise ValueError('unsupported Oxford cam0 split schema')
        self.path = None if path is None else str(path)
        self.camera = str(payload.get('camera', 'cam0'))
        self.out = set(str(x) for x in payload.get('out', []) or [])
        self.in_set = set(str(x) for x in payload.get('in', []) or [])
        # Both are test; keep separate labels for reporting/evaluation only.
        self.test_set = self.in_set | self.out
        self.tolerance_ns = int(payload.get('tolerance_ns', 0) or 0)

    @classmethod
    def load(cls, path):
        with open(path) as stream:
            return cls(json.load(stream), path)

    def classify(self, source_uid):
        if not source_uid:
            return 'unknown', 'missing_source_uid'
        uid = str(source_uid)
        # A UID that is not even in the canonical ``cam0:<sec>.<nsec09d>``
        # form cannot identify a physical source; it is unknown, never a live
        # train frame.  (A valid UID merely absent from the sparse official
        # list remains an ordinary live/train frame below.)
        try:
            prefix, frac = uid.split(':', 1)
            sec, nsec = frac.split('.', 1)
            if prefix != self.camera:
                return 'unknown', 'malformed_source_uid'
            int(sec)
            if len(nsec) != 9 or not nsec.isdigit():
                return 'unknown', 'malformed_source_uid'
        except (ValueError, AttributeError):
            return 'unknown', 'malformed_source_uid'
        if uid in self.in_set:
            return 'test', 'official_in_test'
        if uid in self.out:
            return 'test', 'official_out_test'
        if self.tolerance_ns > 0:
            try:
                prefix, frac = uid.split(':', 1)
                sec, nsec = frac.split('.')
                target = int(sec) * 1000000000 + int(nsec)
                tol = self.tolerance_ns
                for known, split in ([(u, 'test') for u in self.in_set]
                                     + [(u, 'test') for u in self.out]):
                    try:
                        ks, kn = known.split(':', 1)[1].split('.')
                        value = int(ks) * 1000000000 + int(kn)
                    except (IndexError, ValueError):
                        continue
                    if abs(value - target) <= tol:
                        return split, 'tolerance_match'
            except (ValueError, AttributeError):
                pass
        return 'train', 'live_uid_not_in_official_split'


def cloud_source_gate(pc_data, split_index=None):
    """Return (ok, reason) for a bridge-cloud *before* queue/bootstrap/extend.

    The colour source must be present and must not be an official held-out
    frame.  Unknown is rejected; a grey fallback is never invented here.
    """
    ox = (pc_data or {}).get('oxford') or {}
    color_uid = ox.get('color_source_uid')
    if not color_uid:
        return False, 'missing_color_source_uid'
    # Explicit "this cloud has no colour" is not a colour source; never let the
    # backend invent a grey fill for it.
    if ox.get('has_color') is False:
        return False, 'missing_color_data'
    # The official UID index is authoritative; a producer-supplied split label
    # must never be able to turn a held-out frame into training data.
    split = ox.get('color_source_split')
    if split_index is not None:
        split, _reason = split_index.classify(color_uid)
    if split in (None, 'unknown'):
        return False, 'unknown_color_source_uid'
    if split == 'test':
        return False, 'heldout_color_source_uid'
    return True, None
