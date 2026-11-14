"""Pure train-admission rate limiter used by the online CameraProvider.

GS-B1 adds one optional gate at the point where a frame has already passed the
original identity-split, pose and low-motion rules and is about to be accepted
as a train camera.  The gate uses the RGB source timestamp (``header_ts``)
only.  It never falls back to host time and never looks at the mutable camera
``uid``; source identity stays bound by the existing image-identity probe.

Default ``min_interval_sec=0`` is a no-op and preserves the pre-GS-B1 path.
"""
import math


def train_accept_rate_decision(source_ts, last_accept_source_ts,
                               min_interval_sec):
    """Return a decision dict for one already-policy-approved train candidate.

    Keys:
      accepted   : bool
      cause      : None | 'invalid_source_time' | 'source_time_regression' | 'too_soon'
      source_ts  : finite positive source time or None
      delta_sec  : source_ts - last_accept_source_ts when both are finite

    Only an accepted train frame may advance ``last_accept_source_ts``; this
    function does not mutate state.  Test frames and frames rejected by the
    original policy must not call it.
    """
    try:
        interval = float(min_interval_sec)
    except (TypeError, ValueError):
        raise ValueError('min_interval_sec must be a finite non-negative number')
    if not math.isfinite(interval) or interval < 0.0:
        raise ValueError('min_interval_sec must be a finite non-negative number')

    source = None
    if source_ts is not None:
        try:
            candidate = float(source_ts)
        except (TypeError, ValueError):
            candidate = None
        if candidate is not None and math.isfinite(candidate) and candidate > 0.0:
            source = candidate

    if interval == 0.0:
        # Compatibility path: no source-time validation and no gating.
        return dict(accepted=True, cause=None, source_ts=source, delta_sec=None)

    if source is None:
        return dict(accepted=False, cause='invalid_source_time',
                    source_ts=None, delta_sec=None)
    if last_accept_source_ts is None:
        return dict(accepted=True, cause=None, source_ts=source, delta_sec=None)
    try:
        last = float(last_accept_source_ts)
    except (TypeError, ValueError):
        return dict(accepted=False, cause='invalid_last_accept',
                    source_ts=source, delta_sec=None)
    if not math.isfinite(last) or last <= 0.0:
        return dict(accepted=False, cause='invalid_last_accept',
                    source_ts=source, delta_sec=None)
    if source < last:
        return dict(accepted=False, cause='source_time_regression',
                    source_ts=source, delta_sec=source - last)
    delta = source - last
    if delta < interval:
        return dict(accepted=False, cause='too_soon',
                    source_ts=source, delta_sec=delta)
    return dict(accepted=True, cause=None, source_ts=source, delta_sec=delta)
