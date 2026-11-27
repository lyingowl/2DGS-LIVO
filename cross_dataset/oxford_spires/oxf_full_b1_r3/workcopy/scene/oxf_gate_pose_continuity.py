"""OXF-GATE: independent source-continuity reference for Oxford pose admission.

Experimental CPU-only module (default off).  It is the canonical source of the
new Oxford-only path; ``build_workcopy.py`` copies it to
``scene/oxf_gate_pose_continuity.py`` in the working copy and emits
``oxf_gate.patch``.

Why (approved OXF-GATE card, docs/graduation/oxf_cpu_diagnostics_prereg.md):
the legacy pose gate measures the frame-to-frame jump against the *last
admitted training camera*.  The rate limit admits at most one training camera
per 1.4285714286 s, so the reference is stale by design; after a real
admission gap the next source frame can be >2 m away and is rejected, and
because a rejected frame never advances the reference, every later frame stays
further away and the run self-locks (frozen run: last accept 6791.027,
first reject 6792.777 step 2.200 m, then 3.531 / 4.719 / ...).

The new path separates two references and changes **no threshold**:

* ``source`` reference: the last source-observed train pose.  A frame advances
  it only when it is a real train source, its world centre/rotation are finite,
  and the jump to the current source reference is within the *fixed* limits
  (2 m / 45 deg).  It advances before the min-motion / rate gates, so a
  training admission gap cannot freeze it.  A frame outside the fixed limits is
  a real source anomaly: it advances nothing (no automatic reset, no
  time-scaled allowance, no pending/anomaly confirmation).
* ``train`` reference: the last *really admitted* training camera.  Min-motion
  uses it; the rate limit keeps the existing last accepted train source stamp.
  It advances only after a real training append.

A single source spike therefore costs exactly one rejected frame: the next
frame is again within the fixed limits of the untouched source reference and is
accepted.  A source stream that really moves >2 m and stays there can still
stop the run; that boundary is reported, not fixed by relaxing the gate.
"""
import numpy as np

from scene.pose_filter_utils import rotation_geodesic_deg

OXF_GATE_SCHEMA = 'oxf-gate-pose-continuity-v1'
# Approved card constant (recorded for the trace docs; never used to scale a
# distance or rotation allowance at runtime).
MAX_SOURCE_INTERVAL_SEC = 1.4285714286


class OxfGateContinuity(object):
    """CPU-only state machine for the Oxford-only admission path."""

    def __init__(self, max_step_m=2.0, max_rot_deg=45.0,
                 min_step_m=0.1, min_rot_deg=5.0,
                 max_interval_sec=MAX_SOURCE_INTERVAL_SEC):
        self.max_step_m = float(max_step_m)
        self.max_rot_deg = float(max_rot_deg)
        self.min_step_m = float(min_step_m)
        self.min_rot_deg = float(min_rot_deg)
        self.max_interval_sec = float(max_interval_sec)

        self.source_center = None
        self.source_R = None
        self.source_ts = None
        self.train_center = None
        self.train_R = None
        self.train_ts = None

        self.stats = {
            'frames': 0,
            'source_advanced': 0,
            'train_advanced': 0,
            'keep': 0,
            'outlier': 0,
            'low_motion': 0,
            'nonfinite': 0,
            'bypass_rejected': 0,
        }
        self.trace = []

    # ── state helpers ───────────────────────────────────────────────────────
    def _advance_source(self, center, R, source_ts):
        self.source_center = np.array(center, dtype=np.float64, copy=True)
        self.source_R = np.array(R, dtype=np.float64, copy=True)
        self.source_ts = None if source_ts is None else float(source_ts)
        self.stats['source_advanced'] += 1

    def _advance_train(self, center, R, source_ts):
        self.train_center = np.array(center, dtype=np.float64, copy=True)
        self.train_R = np.array(R, dtype=np.float64, copy=True)
        self.train_ts = None if source_ts is None else float(source_ts)
        self.stats['train_advanced'] += 1

    def note_bypass_rejected(self, reason=None):
        """Count a non-train/unknown bypass frame rejected at CameraProvider."""
        self.stats['bypass_rejected'] = int(self.stats.get('bypass_rejected', 0)) + 1

    def note_train_admitted(self, center, R, source_ts):
        """Called by the provider only after a real training append returned."""
        self._advance_train(center, R, source_ts)

    # ── decision ────────────────────────────────────────────────────────────
    def decide(self, center, R, source_ts):
        """One decision record for a known, real train-source frame.

        Advances the source reference as soon as the *fixed* source-continuity
        gate passes, even if the provider later rejects the frame on min-motion
        or the rate limit.  A real anomaly advances nothing.
        """
        record = self._record(source_ts)
        self.stats['frames'] += 1

        if not (self._finite(center) and self._finite(R)):
            record['reason'] = 'nonfinite'
            self.stats['nonfinite'] += 1
            self.trace.append(record)
            return record

        if self.source_center is None:
            # First real train frame initialises the trusted reference.  The
            # train reference is initialised by the real append (provider).
            self._advance_source(center, R, source_ts)
            record.update(source_advanced=True, keep=True, reason=None)
            self.stats['keep'] += 1
            self.trace.append(record)
            return record

        step = float(np.linalg.norm(np.asarray(center) - self.source_center))
        rot = rotation_geodesic_deg(self.source_R, np.asarray(R, dtype=np.float64))
        record.update(step_source_m=step, rot_source_deg=rot)

        if step > self.max_step_m or rot > self.max_rot_deg:
            # Real source anomaly: no reference advances, no auto reset.
            record['reason'] = 'outlier'
            self.stats['outlier'] += 1
            self.trace.append(record)
            return record

        self._advance_source(center, R, source_ts)
        record['source_advanced'] = True

        # Min-motion against the last really admitted training camera.
        if (self.train_center is not None and
                (self.min_step_m > 0.0 or self.min_rot_deg > 0.0)):
            step_t = float(np.linalg.norm(np.asarray(center) - self.train_center))
            rot_t = rotation_geodesic_deg(self.train_R,
                                          np.asarray(R, dtype=np.float64))
            record.update(step_train_m=step_t, rot_train_deg=rot_t)
            if ((self.min_step_m > 0.0 and step_t < self.min_step_m) and
                    (self.min_rot_deg > 0.0 and rot_t < self.min_rot_deg)):
                record['reason'] = 'low_motion'
                self.stats['low_motion'] += 1
                self.trace.append(record)
                return record

        record.update(keep=True, reason=None)
        self.stats['keep'] += 1
        self.trace.append(record)
        return record

    # ── helpers ─────────────────────────────────────────────────────────────
    @staticmethod
    def _finite(value):
        return bool(np.isfinite(np.asarray(value, dtype=np.float64)).all())

    @staticmethod
    def _record(source_ts):
        return {
            'schema': OXF_GATE_SCHEMA,
            'source_ts': None if source_ts is None else float(source_ts),
            'step_source_m': None,
            'rot_source_deg': None,
            'dt_source_sec': None,
            'step_train_m': None,
            'rot_train_deg': None,
            'source_advanced': False,
            'train_advanced': False,
            'keep': False,
            'reason': None,
        }
