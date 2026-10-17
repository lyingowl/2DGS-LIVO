"""Shared pose-jump / low-motion filtering used by both the online CameraProvider
(scene/__init__.py) and the offline ReplayCameraProvider (replay_bridge.py).

Extracted so the online and replay ingest paths cannot drift apart when the
pose-filter thresholds change. Pure functions, no ROS / torch dependency.
"""
import numpy as np


def rotation_geodesic_deg(R_prev: np.ndarray, R_curr: np.ndarray) -> float:
    """Geodesic angle (deg) between two rotation matrices."""
    dR = R_curr @ R_prev.T
    trace = float(np.trace(dR))
    cos_theta = (trace - 1.0) * 0.5
    cos_theta = max(-1.0, min(1.0, cos_theta))
    return float(np.degrees(np.arccos(cos_theta)))


def pose_filter_decision(step_m, rot_deg,
                         max_pose_step_m=0.0, max_pose_rot_deg=0.0,
                         min_pose_step_m=0.0, min_pose_rot_deg=0.0):
    """Decide whether to keep a frame given its motion relative to the previous kept frame.

    Returns (keep: bool, reason: str). reason is '' when keep is True, else
    'outlier' (motion exceeds max thresholds) or 'low_motion' (motion below min thresholds).

    The threshold semantics MUST match the original inline logic in
    scene/__init__.py CameraProvider._ingest_loop:
      - outlier if (max_pose_step_m > 0 and step > max_pose_step_m) OR
                   (max_pose_rot_deg > 0 and rot_deg > max_pose_rot_deg)
      - low_motion if (min_pose_step_m > 0 and step < min_pose_step_m) AND
                      (min_pose_rot_deg > 0 and rot_deg < min_pose_rot_deg)
    """
    if ((max_pose_step_m > 0 and step_m > max_pose_step_m) or
            (max_pose_rot_deg > 0 and rot_deg > max_pose_rot_deg)):
        return False, 'outlier'
    if ((min_pose_step_m > 0 and step_m < min_pose_step_m) and
            (min_pose_rot_deg > 0 and rot_deg < min_pose_rot_deg)):
        return False, 'low_motion'
    return True, ''
