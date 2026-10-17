"""Same-process monotonic evidence clock for dynamic-voxel publication.

Only two age comparisons are legal here:

* ``publish_age = publish_mono_ns - evidence.recv_mono_ns``
* ``source_age  = latest_source_ts - cell.last_source_ts``

Both operands of the first are host ``monotonic_ns`` values stamped in this
process.  Both operands of the second are LiDAR source-header seconds.  A
source header is never compared with wall or monotonic time, and no global
offset is applied.  Missing, non-finite, negative, cross-domain or otherwise
unbound evidence fails closed with an explicit reason.
"""
from __future__ import annotations

import math
import uuid

NS = 1_000_000_000
PUBLISH_MAX_AGE_NS = 100_000_000       # 0.1 s
SOURCE_MAX_AGE_SEC = 0.5               # 0.5 s
REFERENCE_MAX_AGE_NS = 100_000_000     # 0.1 s

CLOCK_UNBOUND = 'clock_unbound'
PUBLISH_LATE = 'publish_late'
STALE = 'stale'
FUTURE = 'future'
OUT_OF_ORDER = 'out_of_order'
NO_CONFIRMED_CELLS = 'no_confirmed_cells'


def new_clock_domain() -> str:
    """Stable identifier for this process's monotonic clock domain."""
    return uuid.uuid4().hex


def build_evidence(evidence_id: str, recv_mono_ns: int, clock_domain: str,
                   source_ts: float, stream_id: str,
                   pair_source_ts=None, pair_max_dt_sec=None) -> dict:
    evidence = {
        'evidence_id': str(evidence_id),
        'recv_mono_ns': int(recv_mono_ns),
        'clock_domain': str(clock_domain),
        'source_ts': float(source_ts),
        'stream_id': str(stream_id),
    }
    if pair_source_ts is not None:
        evidence['pair_source_ts'] = float(pair_source_ts)
    if pair_max_dt_sec is not None:
        evidence['pair_max_dt_sec'] = float(pair_max_dt_sec)
    return evidence


def _finite_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) \
        and math.isfinite(float(value))


def validate_evidence(evidence, clock_domain, expected_source_ts=None, *,
                      expected_stream_id=None, pair_max_dt_sec=0.1):
    """Validate receive identity and the actual source-time pairing contract.

    ``pair_source_ts`` is the source timestamp of the camera/keyframe used by
    the production nearest-cloud match.  A source timestamp is admissible only
    when it is within the already-configured LiDAR pairing window of that
    actual match.  This avoids treating an arbitrary larger source timestamp
    as a newly-authorized latest reference.
    """
    if not isinstance(evidence, dict):
        return CLOCK_UNBOUND
    evidence_id = evidence.get('evidence_id')
    domain = evidence.get('clock_domain')
    stream_id = evidence.get('stream_id')
    if not evidence_id or not isinstance(evidence_id, str):
        return CLOCK_UNBOUND
    if not clock_domain or domain != clock_domain:
        return CLOCK_UNBOUND
    if not isinstance(stream_id, str) or not stream_id:
        return CLOCK_UNBOUND
    if expected_stream_id is not None and stream_id != expected_stream_id:
        return CLOCK_UNBOUND
    recv = evidence.get('recv_mono_ns')
    source = evidence.get('source_ts')
    if not _finite_number(recv) or float(recv) < 0.0:
        return CLOCK_UNBOUND
    if not _finite_number(source) or float(source) <= 0.0:
        return CLOCK_UNBOUND
    pair_source = evidence.get('pair_source_ts')
    pair_window = evidence.get('pair_max_dt_sec')
    if (not _finite_number(pair_source) or float(pair_source) <= 0.0
            or not _finite_number(pair_window)
            or not _finite_number(pair_max_dt_sec)
            or float(pair_max_dt_sec) <= 0.0
            or float(pair_window) != float(pair_max_dt_sec)
            or abs(float(source) - float(pair_source)) > float(pair_max_dt_sec)):
        return CLOCK_UNBOUND
    if expected_source_ts is not None:
        if not _finite_number(expected_source_ts):
            return CLOCK_UNBOUND
        if float(source) != float(expected_source_ts):
            return CLOCK_UNBOUND
    return None


def evaluate_publish_gate(cell_evidence, latest_evidence, publish_mono_ns,
                          clock_domain, *,
                          max_publish_age_ns=PUBLISH_MAX_AGE_NS,
                          max_source_age_sec=SOURCE_MAX_AGE_SEC,
                          max_reference_age_ns=REFERENCE_MAX_AGE_NS,
                          expected_stream_id=None,
                          pair_max_dt_sec=0.1):
    """Evaluate the whole publish group; any bad member clears the group.

    ``cell_evidence`` is one constant-size evidence record per confirmed cell.
    ``latest_evidence`` is the newest accepted evidence of the same LiDAR
    stream and carries its own receive time.  Returns a dict with ``reason``
    (``None`` means publish) and the worst observed ages.
    """
    result = {
        'reason': None,
        'publish_age_sec': float('nan'),
        'source_age_sec': float('nan'),
        'reference_age_sec': float('nan'),
        'cells': len(cell_evidence or ()),
    }
    if not _finite_number(publish_mono_ns):
        result['reason'] = CLOCK_UNBOUND
        return result
    publish_mono_ns = float(publish_mono_ns)
    if not cell_evidence:
        result['reason'] = NO_CONFIRMED_CELLS
        return result

    latest_reason = validate_evidence(
        latest_evidence, clock_domain, expected_stream_id=expected_stream_id,
        pair_max_dt_sec=pair_max_dt_sec)
    if latest_reason is not None:
        result['reason'] = latest_reason
        return result
    latest_source_ts = float(latest_evidence['source_ts'])
    reference_age_ns = publish_mono_ns - float(latest_evidence['recv_mono_ns'])
    result['reference_age_sec'] = reference_age_ns / NS
    if reference_age_ns < 0.0 or reference_age_ns > float(max_reference_age_ns):
        result['reason'] = CLOCK_UNBOUND
        return result

    worst_publish_ns = -math.inf
    worst_source_age = -math.inf
    latest_recv_ns = float(latest_evidence['recv_mono_ns'])
    saw_publish_late = False
    saw_stale = False
    saw_future = False
    saw_out_of_order = False
    for evidence in cell_evidence:
        reason = validate_evidence(
            evidence, clock_domain, expected_stream_id=expected_stream_id,
            pair_max_dt_sec=pair_max_dt_sec)
        if reason is not None:
            result['reason'] = reason
            return result
        if evidence['stream_id'] != latest_evidence['stream_id']:
            result['reason'] = CLOCK_UNBOUND
            return result
        publish_age_ns = publish_mono_ns - float(evidence['recv_mono_ns'])
        worst_publish_ns = max(worst_publish_ns, publish_age_ns)
        if publish_age_ns < 0.0:
            result['reason'] = CLOCK_UNBOUND
            return result
        if publish_age_ns > float(max_publish_age_ns):
            saw_publish_late = True
        source_age = latest_source_ts - float(evidence['source_ts'])
        worst_source_age = max(worst_source_age, source_age)
        if source_age < 0.0:
            saw_future = True
        else:
            # A cell whose evidence arrived after the current source reference
            # is out of order even when its older source is still inside the
            # 0.5 s window.  The reference must not be rewound to legitimise it.
            if float(evidence['recv_mono_ns']) > latest_recv_ns:
                saw_out_of_order = True
            if source_age > float(max_source_age_sec):
                saw_stale = True

    result['publish_age_sec'] = worst_publish_ns / NS
    result['source_age_sec'] = worst_source_age
    if saw_future:
        result['reason'] = FUTURE
    elif saw_out_of_order:
        result['reason'] = OUT_OF_ORDER
    elif saw_stale:
        result['reason'] = STALE
    elif saw_publish_late:
        result['reason'] = PUBLISH_LATE
    return result
