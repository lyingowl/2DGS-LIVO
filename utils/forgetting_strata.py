"""T-S6-R3-F forgetting-attribution stratification (frozen: plan.md 12.8.17).

Pure, ROS-free, CPU-testable stratification logic for the *stratified holdout*
protocol.  The protocol evaluates all test frames ONCE, at one checkpoint, on
ONE map snapshot, and then buckets those frames post hoc by how far in time
they sit behind the current training window boundary:

    distance_sec = window_latest_ts - frame.header_ts
    near : 0 <= distance_sec <= NEAR_MAX_SEC          (default 10 s)
    mid  : NEAR_MAX_SEC < distance_sec <= MID_MAX_SEC (default 10..60 s)
    far  : distance_sec > MID_MAX_SEC                 (default > 60 s)

Because every frame comes from the same render pass over the same map, the
only thing that varies between strata is the time distance; a systematic drop
in the far stratum therefore measures forgetting directly (plan.md 12.8.17.2).

Units and clock domain (IMPORTANT -- do not mix clocks)
-------------------------------------------------------
* Every timestamp handled here is in **seconds** (float).
* The clock domain is the **camera message header stamp** domain, i.e.
  ``Camera.header_ts`` as produced by the providers
  (``scene/__init__.py:154`` online, ``replay_bridge.py:230`` replay) from the
  ROS image header (``ros_bridge.py:174``).  Under ``/use_sim_time`` this is
  bag time, not wall time.  ``window_latest_ts`` must come from the SAME field
  of a camera in the current training window -- never from ``time.time()``,
  ``rospy.Time.now()``, ``cam.ts`` (recv/offset-based, ``ros_bridge.py:163``)
  or ``cam.lidar_cloud_ts``.
* ``distance_sec`` is therefore a duration in seconds within one clock domain;
  negative values mean the frame's stamp is newer than the window maximum
  (only possible when the window snapshot and the scored frame are read at
  different moments) and are clamped to 0.0 by :func:`compute_distance_sec`.

Provenance of the thresholds
----------------------------
The 10 s / 60 s cut points are a **Planner engineering choice**, frozen in
plan.md 12.8.17.3, and are NOT derived from an external basis.  The protocol
allows them to be widened exactly once, and only if the reason is recorded as
"insufficient sample" (plan.md 12.8.17.3 / 12.8.17.6) -- never to steer a
conclusion.  Report both values as engineering settings.

This module has no torch / rospy / GPU dependency: numpy only.  It is safe to
import and unit-test on a CPU-only machine.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

__all__ = [
    'SCHEMA_VERSION',
    'STRATA',
    'STRATUM_NEAR',
    'STRATUM_MID',
    'STRATUM_FAR',
    'STRATUM_ALL',
    'INSUFFICIENT_SAMPLE_MARKER',
    'MIN_STRATUM_FRAMES',
    'NEAR_MAX_SEC',
    'MID_MAX_SEC',
    'FORGETTING_FRAME_FIELDS',
    'compute_distance_sec',
    'assign_stratum',
    'distance_and_stratum',
    'window_latest_ts',
    'is_insufficient_sample',
    'summarize_stratum',
    'aggregate_strata',
    'format_stratum_table',
]

# Schema version written into every produced row/table.
SCHEMA_VERSION = 1

# Frozen stratum labels (public data; safe to write into CSV).
STRATUM_NEAR = 'near'
STRATUM_MID = 'mid'
STRATUM_FAR = 'far'
STRATUM_ALL = 'all'
STRATA = (STRATUM_NEAR, STRATUM_MID, STRATUM_FAR)

# Explicit marker for a stratum that cannot support a conclusion.  It is a
# string so it survives CSV round-trips, and it is NEVER replaced by a dropped
# row or by a merge into a neighbouring stratum.
INSUFFICIENT_SAMPLE_MARKER = 'insufficient_sample'

# Frozen minimum sample size per stratum (plan.md 12.8.17.3).
MIN_STRATUM_FRAMES = 5

# Frozen cut points, seconds.  Planner engineering values, see module docstring.
NEAR_MAX_SEC = 10.0
MID_MAX_SEC = 60.0

# Required per-frame columns carried forward from the train_slam.py hook into
# the analyzer.  Types are documented in FORGETTING_FRAME_COLUMN_TYPES below.
FORGETTING_FRAME_FIELDS: Tuple[str, ...] = (
    'schema', 'run_id', 'iteration', 'split', 'uid',
    'header_ts', 'window_latest_ts', 'distance_sec', 'stratum',
    'psnr', 'ssim', 'n_gaussians', 'map_epoch',
)
from utils.rgb_metrics import METRIC_FIELDS
FORGETTING_FRAME_FIELDS += METRIC_FIELDS

#: name -> human-readable type, for the frozen CSV schema of
#: ``forgetting_strata.csv``.  Kept next to the field list so the writer and
#: the analyzer cannot drift apart.
FORGETTING_FRAME_COLUMN_TYPES: Dict[str, str] = {
    'schema': 'int',
    'run_id': 'str',
    'iteration': 'int',
    'split': 'str',            # 'test' | 'train' (train rows: keep=False)
    'uid': 'int',
    'header_ts': 'float (s, camera header clock)',
    'window_latest_ts': 'float (s, same clock)',
    'distance_sec': 'float (s, >= 0)',
    'stratum': 'str (near|mid|far|unknown)',
    'psnr': 'float (dB)',
    'ssim': 'float',
    'n_gaussians': 'int',
    'map_epoch': 'int',
}


# ─────────────────────────────────────────────────────────────────────────────
# distance / stratum
# ─────────────────────────────────────────────────────────────────────────────

def compute_distance_sec(frame_header_ts: float, window_latest_ts: float) -> float:
    """Signed -> clamped time distance of a frame behind the window head.

    Parameters
    ----------
    frame_header_ts : float
        ``Camera.header_ts`` of the frame being bucketed, in seconds, in the
        camera header-stamp clock domain.
    window_latest_ts : float
        ``max(c.header_ts)`` over the current training window, same clock.

    Returns
    -------
    float
        ``max(0.0, window_latest_ts - frame_header_ts)`` in seconds.  Clamped
        at 0 so an out-of-window-later frame (snapshot/read skew) lands in the
        nearest stratum instead of producing a negative-distance bucket.
        NaN inputs propagate a NaN (callers must treat that as `unknown`,
        never as a valid stratum).
    """
    d = float(window_latest_ts) - float(frame_header_ts)
    if not np.isfinite(d):
        return float(d)
    return d if d > 0.0 else 0.0


def assign_stratum(distance_sec: float,
                   near_max_sec: float = NEAR_MAX_SEC,
                   mid_max_sec: float = MID_MAX_SEC) -> str:
    """Bucket a distance into one of the three frozen strata.

    Boundaries are inclusive at the upper edge and match plan.md 12.8.17.3:
    ``near`` for ``0 <= d <= 10``, ``mid`` for ``10 < d <= 60``, ``far`` for
    ``d > 60``.  A NaN / non-finite distance returns ``'unknown'`` -- it must
    never be silently coerced into a stratum.
    """
    d = float(distance_sec)
    if not np.isfinite(d):
        return 'unknown'
    if d <= float(near_max_sec):
        return STRATUM_NEAR
    if d <= float(mid_max_sec):
        return STRATUM_MID
    return STRATUM_FAR


def distance_and_stratum(frame_header_ts: float, window_latest_ts: float,
                         near_max_sec: float = NEAR_MAX_SEC,
                         mid_max_sec: float = MID_MAX_SEC) -> Tuple[float, str]:
    """Convenience: ``(distance_sec, stratum)`` for one frame."""
    d = compute_distance_sec(frame_header_ts, window_latest_ts)
    return d, assign_stratum(d, near_max_sec, mid_max_sec)


def window_latest_ts(cameras: Iterable[Any]) -> Optional[float]:
    """Max ``header_ts`` over an iterable of cameras (one window snapshot).

    Reads ``cam.header_ts`` (never ``cam.ts`` / ``lidar_cloud_ts``).  Returns
    ``None`` when the iterable is empty or carries no finite ``header_ts``.
    The iterable must be a single, already-taken window snapshot; the caller
    reads it once per checkpoint so every frame of that checkpoint is bucketed
    against the same denominator value.
    """
    values: List[float] = []
    for cam in cameras or ():
        ts = getattr(cam, 'header_ts', None)
        if ts is None:
            continue
        try:
            ts = float(ts)
        except (TypeError, ValueError):
            continue
        if np.isfinite(ts):
            values.append(ts)
    if not values:
        return None
    return float(max(values))


# ─────────────────────────────────────────────────────────────────────────────
# aggregation
# ─────────────────────────────────────────────────────────────────────────────

def is_insufficient_sample(n_frames: int,
                           min_frames: int = MIN_STRATUM_FRAMES) -> bool:
    """True when a stratum is below the frozen minimum sample size."""
    return int(n_frames) < int(min_frames)


def _percentile(values: Sequence[float], p: float) -> Optional[float]:
    """Linear-interpolation percentile (numpy default), None when empty."""
    if not len(values):
        return None
    return float(np.percentile(np.asarray(values, dtype=np.float64), p * 100.0))


def summarize_stratum(psnr_values: Sequence[float], ssim_values: Sequence[float],
                      min_frames: int = MIN_STRATUM_FRAMES) -> Dict[str, Any]:
    """Per-stratum statistics for the table required by plan.md 12.8.17.4.

    Returns a dict with ``n_frames, psnr_median, psnr_mean, psnr_p10,
    ssim_mean, ssim_median, insufficient_sample, marker``.

    * ``psnr_values`` / ``ssim_values`` are per-frame numbers (dB and unitless
      respectively); non-finite entries are dropped before aggregation.
    * When ``n_frames < min_frames`` the row is flagged
      ``insufficient_sample=True`` and ``marker`` is set to
      ``INSUFFICIENT_SAMPLE_MARKER``.  The numeric fields are still filled in
      (so the reader can see why), but the marker is the thing a consumer must
      key on: such a stratum **must not be reported as a conclusion**, and it
      must never be dropped from the table or merged into a neighbour.
    """
    psn = [float(v) for v in (psnr_values or ()) if np.isfinite(float(v))]
    ssi = [float(v) for v in (ssim_values or ()) if np.isfinite(float(v))]
    n = len(psn)
    insufficient = is_insufficient_sample(n, min_frames)
    return {
        'n_frames': n,
        'psnr_median': _percentile(psn, 0.5),
        'psnr_mean': float(np.mean(psn)) if psn else None,
        'psnr_p10': _percentile(psn, 0.1),
        'ssim_mean': float(np.mean(ssi)) if ssi else None,
        'ssim_median': _percentile(ssi, 0.5),
        'insufficient_sample': bool(insufficient),
        'marker': INSUFFICIENT_SAMPLE_MARKER if insufficient else '',
    }


def aggregate_strata(rows: Iterable[Dict[str, Any]],
                     near_max_sec: float = NEAR_MAX_SEC,
                     mid_max_sec: float = MID_MAX_SEC,
                     min_frames: int = MIN_STRATUM_FRAMES,
                     distance_key: str = 'distance_sec',
                     psnr_key: str = 'psnr',
                     ssim_key: str = 'ssim',
                     stratum_key: str = 'stratum',
                     split: str = 'test') -> Dict[str, Dict[str, Any]]:
    """Build the four-row stratum table of plan.md 12.8.17.4.

    ``rows`` are per-frame dicts (as written by the train_slam.py hook).  Only
    rows whose ``split`` matches (default ``'test'``) take part: the protocol
    scores held-out test frames, so train-window frames are not evidence.

    stratum assignment is recomputed from ``distance_sec`` when present, else
    from the row's own ``stratum`` label; ``'unknown'`` rows are excluded from
    every stratum AND from the pooled ``all`` row (they carry no usable time
    information).

    Returns ``{'near': {...}, 'mid': {...}, 'far': {...}, 'all': {...}}`` where
    each value is the :func:`summarize_stratum` dict plus ``stratum`` and the
    exact ``uids`` that landed in it (the per-stratum uid list plan.md
    12.8.17.4 asks for, so a reviewer can re-derive the row).  A stratum with
    no frames is still present, with ``n_frames=0`` and the
    ``insufficient_sample`` marker -- never silently omitted.
    """
    buckets: Dict[str, Dict[str, List[float]]] = {
        s: {'psnr': [], 'ssim': [], 'uids': []} for s in STRATA
    }
    pooled: Dict[str, List[float]] = {'psnr': [], 'ssim': []}

    for row in rows or ():
        if split is not None and str(row.get('split', split)) != str(split):
            continue
        label = row.get(stratum_key)
        if distance_key in row and row.get(distance_key) not in (None, ''):
            try:
                label = assign_stratum(float(row[distance_key]),
                                       near_max_sec, mid_max_sec)
            except (TypeError, ValueError):
                label = 'unknown'
        if label not in STRATA:
            continue
        try:
            psnr = float(row.get(psnr_key)) if row.get(psnr_key) not in (None, '') else None
        except (TypeError, ValueError):
            psnr = None
        try:
            ssim = float(row.get(ssim_key)) if row.get(ssim_key) not in (None, '') else None
        except (TypeError, ValueError):
            ssim = None
        uid = row.get('uid')
        buckets[label]['uids'].append(uid)
        if psnr is not None and np.isfinite(psnr):
            buckets[label]['psnr'].append(psnr)
            pooled['psnr'].append(psnr)
        if ssim is not None and np.isfinite(ssim):
            buckets[label]['ssim'].append(ssim)
            pooled['ssim'].append(ssim)

    table: Dict[str, Dict[str, Any]] = {}
    for label in STRATA:
        summary = summarize_stratum(buckets[label]['psnr'],
                                    buckets[label]['ssim'], min_frames)
        summary['stratum'] = label
        summary['uids'] = sorted(buckets[label]['uids'], key=lambda v: (v is None, v))
        table[label] = summary

    pooled_summary = summarize_stratum(pooled['psnr'], pooled['ssim'], min_frames)
    pooled_summary['stratum'] = STRATUM_ALL
    pooled_summary['uids'] = []
    table[STRATUM_ALL] = pooled_summary
    return table


def format_stratum_table(table: Dict[str, Dict[str, Any]]) -> str:
    """Render the plan.md 12.8.17.4 table as plain text (report-ready)."""
    header = f"{'stratum':>7} {'n_frames':>8} {'PSNR_med':>9} {'PSNR_mean':>9} {'PSNR_p10':>9} {'SSIM_mean':>9}  note"
    lines = [header, '-' * len(header)]
    labels = list(STRATA) + [STRATUM_ALL]
    for label in labels:
        row = table.get(label)
        if row is None:
            continue
        def _fmt(v):
            return '' if v is None else f'{float(v):.3f}'
        lines.append(
            f"{label:>7} {row.get('n_frames', 0):>8d} "
            f"{_fmt(row.get('psnr_median')):>9} {_fmt(row.get('psnr_mean')):>9} "
            f"{_fmt(row.get('psnr_p10')):>9} {_fmt(row.get('ssim_mean')):>9}  "
            f"{row.get('marker', '')}"
        )
    return '\n'.join(lines)
