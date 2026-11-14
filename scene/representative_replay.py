#!/usr/bin/env python3
"""GS-B5 bounded representative replay pool for accepted train cameras.

Only the online ``CameraProvider`` calls :meth:`RepresentativeReplayPool.offer`
when a genuinely accepted train camera *leaves* the live window.  The pool
keeps at most ``capacity`` Camera references together with their CPU pose
(world centre + camera-to-world rotation).  The training selector supplies the
uniform value ``u`` to :meth:`sample`; the pool itself never draws random
numbers, never changes admission/eviction, first-update accounting or loss.

The reduction rule is the one frozen by GS-B4: for a full pool, the 32 members
plus the new frame are scored by nearest-neighbour pose distance

    d(a, b) = ||C_a - C_b||_2 + 1 m * theta / (pi/6)

where ``theta`` is the shortest relative rotation angle.  The candidate with the
smallest nearest-neighbour distance is deleted; the new frame may be rejected.
Ties delete the new frame first, otherwise the oldest ``(source_time, uid)``.
"""

from __future__ import annotations

import math
import threading

import numpy as np


DEFAULT_CAPACITY = 32
DEFAULT_ROTATION_SCALE_M = 1.0
DEFAULT_ROTATION_UNIT_RAD = math.pi / 6.0


def pose_from_camera(camera):
    """Return ``(world_center, camera_to_world_rotation)`` on CPU.

    The project's ``Camera`` stores ``R`` such that the world centre is
    ``-R @ T`` and the same ``R`` is the camera-to-world rotation (see
    ``utils.graphics_utils.getWorld2View2``); this matches the GS-B4
    convention ``C = -R_wc^T t`` after the project-side transpose.  No CUDA
    tensor is touched, so pose maintenance stays on the ingestion thread.
    """
    rotation = np.asarray(camera.R, dtype=np.float64)
    translation = np.asarray(camera.T, dtype=np.float64)
    if rotation.shape != (3, 3) or translation.shape != (3,):
        raise ValueError('camera R/T must be 3x3 / 3-vector')
    center = -(rotation @ translation)
    return center, rotation


def relative_angle_rad(rotation_a, rotation_b):
    """Shortest rotation angle between two camera-to-world rotations."""
    cosine = (np.trace(rotation_a.T @ rotation_b) - 1.0) / 2.0
    return math.acos(float(np.clip(cosine, -1.0, 1.0)))


def pose_distance(a, b, rotation_scale_m=DEFAULT_ROTATION_SCALE_M,
                  rotation_unit_rad=DEFAULT_ROTATION_UNIT_RAD):
    """GS-B4 distance: metres + ``rotation_scale_m * theta / unit``."""
    metres = float(np.linalg.norm(np.asarray(a['center']) - np.asarray(b['center'])))
    theta = relative_angle_rad(a['rotation'], b['rotation'])
    return metres + float(rotation_scale_m) * theta / float(rotation_unit_rad)


class RepresentativeReplayPool:
    """At most ``capacity`` real off-window accepted-train camera references."""

    def __init__(self, capacity=DEFAULT_CAPACITY,
                 rotation_scale_m=DEFAULT_ROTATION_SCALE_M,
                 rotation_unit_rad=DEFAULT_ROTATION_UNIT_RAD,
                 log=None):
        capacity = int(capacity)
        if capacity <= 0:
            raise ValueError('representative replay capacity must be positive')
        if not (math.isfinite(float(rotation_scale_m))
                and float(rotation_scale_m) >= 0.0):
            raise ValueError('rotation_scale_m must be finite and non-negative')
        if not (math.isfinite(float(rotation_unit_rad))
                and float(rotation_unit_rad) > 0.0):
            raise ValueError('rotation_unit_rad must be finite and positive')
        self.capacity = capacity
        self.rotation_scale_m = float(rotation_scale_m)
        self.rotation_unit_rad = float(rotation_unit_rad)
        self._log = log
        self._lock = threading.RLock()
        self._members = []          # sorted by (source_time, uid)
        self._uids = set()
        self._stats = dict(
            offers=0, added=0, replaced=0, rejected_new=0,
            duplicate_offers=0, sample_calls=0, sample_hits=0,
            sample_empty=0, max_size=0, evictions=0, unique_uids=0,
        )
        self._events = []            # one row per non-duplicate offer at capacity
        self._rejections = []        # one row per rejected new frame

    # ── identity / ordering helpers ─────────────────────────────────────────
    @staticmethod
    def uid_of(camera):
        return int(getattr(camera, 'frame_uid', getattr(camera, 'uid', -1)))

    @staticmethod
    def source_time_of(camera):
        value = getattr(camera, 'header_ts', getattr(camera, 'ts', None))
        try:
            value = float(value)
        except (TypeError, ValueError):
            value = float('inf')
        return value if math.isfinite(value) else float('inf')

    def _sort_key(self, member):
        return (member['source_time'], member['uid'])

    def size(self):
        return len(self._members)

    def uids(self):
        return set(self._uids)

    # ── public API ──────────────────────────────────────────────────────────
    def offer(self, camera):
        """Offer one camera that has really left the live train window.

        Returns a JSON-safe action record.  Duplicate occurrences are ignored:
        the pool never holds the same source identity twice.
        """
        with self._lock:
            return self._offer_locked(camera)

    def _offer_locked(self, camera):
        uid = self.uid_of(camera)
        source_time = self.source_time_of(camera)
        if uid in self._uids:
            self._stats['duplicate_offers'] += 1
            return dict(action='duplicate', uid=uid, pool_size=self.size())
        self._stats['offers'] += 1
        center, rotation = pose_from_camera(camera)
        member = dict(uid=uid, source_time=source_time, center=center,
                      rotation=rotation, camera=camera)

        if len(self._members) < self.capacity:
            self._members.append(member)
            self._members.sort(key=self._sort_key)
            self._uids.add(uid)
            self._stats['added'] += 1
            self._stats['max_size'] = max(self._stats['max_size'], self.size())
            self._stats['unique_uids'] = len(self._uids)
            return dict(action='add', uid=uid, source_time=source_time,
                        pool_size=self.size(), pool_capacity=self.capacity)

        candidates = self._members + [member]
        nearest = {}
        for candidate in candidates:
            distances = [pose_distance(candidate, other,
                                       self.rotation_scale_m,
                                       self.rotation_unit_rad)
                         for other in candidates if other is not candidate]
            nearest[candidate['uid']] = min(distances)
        best = min(nearest.values())
        tied = [candidate for candidate in candidates
                if abs(nearest[candidate['uid']] - best) <= 1e-12]
        if any(candidate['uid'] == uid for candidate in tied):
            victim = member
            tie_rule = 'new_frame'
        else:
            victim = min(tied, key=self._sort_key)
            tie_rule = 'old_source_time_uid'

        event = dict(
            new_uid=uid, new_source_time=source_time,
            pool_size_before=self.capacity, min_distance=best,
            tie_rule=tie_rule, evicted_uid=victim['uid'],
            evicted_is_new=bool(victim['uid'] == uid),
            candidates=[dict(uid=candidate['uid'],
                             source_time=candidate['source_time'],
                             nearest_distance=nearest[candidate['uid']])
                        for candidate in candidates],
        )
        self._events.append(event)
        self._stats['evictions'] += 1
        if victim['uid'] == uid:
            self._stats['rejected_new'] += 1
            self._rejections.append(event)
            return dict(action='reject_new', uid=uid,
                        evicted_uid=victim['uid'], min_distance=best,
                        tie_rule=tie_rule, pool_size=self.size(),
                        pool_capacity=self.capacity)
        removed_uid = victim['uid']
        self._members = [candidate for candidate in self._members
                         if candidate['uid'] != removed_uid]
        self._uids.discard(removed_uid)
        self._members.append(member)
        self._members.sort(key=self._sort_key)
        self._uids.add(uid)
        self._stats['replaced'] += 1
        self._stats['unique_uids'] = len(self._uids)
        return dict(action='replace', uid=uid, evicted_uid=removed_uid,
                    min_distance=best, tie_rule=tie_rule,
                    pool_size=self.size(), pool_capacity=self.capacity)

    def sample(self, u):
        """Return the member at ``floor(u * size)``, or ``None`` when empty.

        ``u`` is supplied by the training selector (an independent random
        substream); the pool never draws it and never consumes the legacy
        sampler RNG.
        """
        return self.sample_meta(u)[0]

    def sample_meta(self, u):
        """Like :meth:`sample` but also return ``(camera, index, size)``.

        The extra index/size are audit values only; the selection contract is
        still ``sample(u)``.  Offer and sample share one lock because the
        Provider ingestion thread may evict a frame while training selects.
        """
        with self._lock:
            self._stats['sample_calls'] += 1
            if not self._members:
                self._stats['sample_empty'] += 1
                return None, None, 0
            value = float(u)
            if not math.isfinite(value):
                value = 0.0
            value = min(max(value, 0.0), 1.0 - 1e-12)
            size = len(self._members)
            index = min(int(math.floor(value * size)), size - 1)
            self._stats['sample_hits'] += 1
            return self._members[index]['camera'], index, size

    def members(self):
        with self._lock:
            return [dict(uid=member['uid'],
                         source_time=member['source_time'],
                         center=member['center'].tolist(),
                         rotation=member['rotation'].tolist())
                    for member in self._members]

    def events(self):
        with self._lock:
            return list(self._events)

    def stats(self):
        with self._lock:
            return dict(
                schema='gs-b5-representative-pool-v1',
                capacity=self.capacity,
                rotation_scale_m=self.rotation_scale_m,
                rotation_unit_rad=self.rotation_unit_rad,
                distance_rule='||Ca-Cb||_2 metres + rotation_scale_m * theta / '
                              'rotation_unit_rad; theta=acos(clamp((trace(Ra^T Rb)-1)/2,-1,1))',
                elimination_rule='delete the candidate with the smallest '
                                 'nearest-neighbour distance among capacity+1; the '
                                 'new frame may be rejected; ties delete the new '
                                 'frame first, else oldest (source_time, uid)',
                stats=dict(self._stats),
                final_pool_size=self.size(),
                final_members=self.members(),
                eviction_events=self.events(),
                rejected_new_events=list(self._rejections),
            )
