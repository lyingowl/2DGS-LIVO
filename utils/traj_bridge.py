"""ROS + TUM localization bridge for online 2DGS SLAM.

Provides:
  - ``w2c_to_world_body``: exact mathematical inverse of
    ``ros_bridge.compose_w2c`` for both ``lidar_legacy`` and ``imu_fastlivo``.
  - ``TrajectoryBridge``: records raw odometry and refined keyframe poses in
    world body/IMU frame, optionally publishes ``/slam_2dgs/odom`` and
    ``/slam_2dgs/path`` when ROS is active, and exports strictly sorted,
    unique-timestamp TUM trajectories plus ``pose_refine_summary.json``.

Pure-CPU compatible when ``rospy`` / ROS messages are unavailable.
"""
from __future__ import annotations

import json
import math
import os
import threading
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

POSE_CHAIN_CHOICES = ("lidar_legacy", "imu_fastlivo")


def _rotmat_to_quat_xyzw(R: np.ndarray) -> np.ndarray:
    """Convert a 3x3 proper rotation matrix to canonical unit quaternion ``[x, y, z, w]``.

    Exact inverse of ``ros_bridge.py:odom_to_matrix`` quaternion expansion.
    """
    M = np.asarray(R, dtype=np.float64).reshape(3, 3)
    tr = float(M[0, 0] + M[1, 1] + M[2, 2])
    if tr > 0.0:
        s = 2.0 * math.sqrt(max(1.0 + tr, 1e-15))
        w = 0.25 * s
        x = (M[2, 1] - M[1, 2]) / s
        y = (M[0, 2] - M[2, 0]) / s
        z = (M[1, 0] - M[0, 1]) / s
    elif M[0, 0] >= M[1, 1] and M[0, 0] >= M[2, 2]:
        s = 2.0 * math.sqrt(max(1.0 + M[0, 0] - M[1, 1] - M[2, 2], 1e-15))
        w = (M[2, 1] - M[1, 2]) / s
        x = 0.25 * s
        y = (M[0, 1] + M[1, 0]) / s
        z = (M[0, 2] + M[2, 0]) / s
    elif M[1, 1] >= M[2, 2]:
        s = 2.0 * math.sqrt(max(1.0 + M[1, 1] - M[0, 0] - M[2, 2], 1e-15))
        w = (M[0, 2] - M[2, 0]) / s
        x = (M[0, 1] + M[1, 0]) / s
        y = 0.25 * s
        z = (M[1, 2] + M[2, 1]) / s
    else:
        s = 2.0 * math.sqrt(max(1.0 + M[2, 2] - M[0, 0] - M[1, 1], 1e-15))
        w = (M[1, 0] - M[0, 1]) / s
        x = (M[0, 2] + M[2, 0]) / s
        y = (M[1, 2] + M[2, 1]) / s
        z = 0.25 * s

    q = np.array([x, y, z, w], dtype=np.float64)
    n = float(np.linalg.norm(q))
    if n <= 0.0:
        return np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float64)
    q /= n
    if q[3] < 0.0:
        q = -q
    return q


def _invert_se3(T: np.ndarray) -> np.ndarray:
    M = np.asarray(T, dtype=np.float64).reshape(4, 4)
    R = M[:3, :3]
    t = M[:3, 3]
    inv = np.eye(4, dtype=np.float64)
    inv[:3, :3] = R.T
    inv[:3, 3] = -(R.T @ t)
    return inv


def w2c_to_world_body(
    R_cam_T: np.ndarray,
    T_cw: np.ndarray,
    T_lidar_camera: np.ndarray,
    pose_chain: str = "lidar_legacy",
    T_imu_lidar: Optional[np.ndarray] = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """Invert ``ros_bridge.compose_w2c`` back to world body/IMU ``(pos_xyz, quat_xyzw)``.

    Args:
        R_cam_T: ``(3, 3)`` camera rotation stored in 2DGS ``Camera.R``
            convention (``R_cam_T = T_w2c[:3, :3].T``).
        T_cw: ``(3,)`` camera translation ``T_w2c[:3, 3]``.
        T_lidar_camera: ``(4, 4)`` LiDAR-to-camera extrinsic matrix.
        pose_chain: ``'lidar_legacy'`` or ``'imu_fastlivo'``.
        T_imu_lidar: ``(4, 4)`` LiDAR-to-IMU extrinsic (required when
            ``pose_chain == 'imu_fastlivo'``).

    Returns:
        ``(position_xyz (3,), quat_xyzw (4,))`` as ``float64`` numpy arrays.
    """
    if pose_chain not in POSE_CHAIN_CHOICES:
        raise ValueError(f"[traj_bridge] unknown pose_chain={pose_chain!r}")
    R_t = np.asarray(R_cam_T, dtype=np.float64).reshape(3, 3)
    t_cw = np.asarray(T_cw, dtype=np.float64).reshape(3)
    T_lc = np.asarray(T_lidar_camera, dtype=np.float64).reshape(4, 4)

    # T_w2c = [[R_t.T, t_cw], [0, 1]]  =>  T_c2w = [[R_t, -R_t @ t_cw], [0, 1]]
    T_c2w = np.eye(4, dtype=np.float64)
    T_c2w[:3, :3] = R_t
    T_c2w[:3, 3] = -(R_t @ t_cw)

    if pose_chain == "lidar_legacy":
        T_wb = T_c2w @ T_lc
    else:
        if T_imu_lidar is None:
            raise ValueError("[traj_bridge] imu_fastlivo requires T_imu_lidar")
        T_il_inv = _invert_se3(np.asarray(T_imu_lidar, dtype=np.float64).reshape(4, 4))
        T_wb = T_c2w @ T_lc @ T_il_inv

    pos_xyz = T_wb[:3, 3].copy()
    quat_xyzw = _rotmat_to_quat_xyzw(T_wb[:3, :3])
    return pos_xyz, quat_xyzw


def _normalize_pose(
    pos_xyz: np.ndarray, quat_xyzw: np.ndarray
) -> Tuple[np.ndarray, np.ndarray]:
    p = np.asarray(pos_xyz, dtype=np.float64).reshape(3).copy()
    q = np.asarray(quat_xyzw, dtype=np.float64).reshape(4).copy()
    n = float(np.linalg.norm(q))
    if n > 0.0 and math.isfinite(n):
        q /= n
    else:
        q = np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float64)
    if q[3] < 0.0:
        q = -q
    return p, q


def _sorted_unique_rows(
    records: Dict[Any, Tuple[float, np.ndarray, np.ndarray, int]]
) -> List[Tuple[float, np.ndarray, np.ndarray]]:
    """Return strictly increasing unique-timestamp rows; keep latest update on ties."""
    ordered = sorted(records.values(), key=lambda item: (item[0], item[3]))
    dedup: Dict[float, Tuple[float, np.ndarray, np.ndarray]] = {}
    for ts, pos, quat, _seq in ordered:
        if not math.isfinite(ts):
            continue
        if not (np.all(np.isfinite(pos)) and np.all(np.isfinite(quat))):
            continue
        dedup[ts] = (ts, pos, quat)
    return [dedup[k] for k in sorted(dedup.keys())]


def _write_tum(path: str, rows: List[Tuple[float, np.ndarray, np.ndarray]]) -> int:
    with open(path, "w", encoding="utf-8") as fh:
        for ts, p, q in rows:
            fh.write(
                f"{ts:.9f} {p[0]:.9f} {p[1]:.9f} {p[2]:.9f} "
                f"{q[0]:.9f} {q[1]:.9f} {q[2]:.9f} {q[3]:.9f}\n"
            )
    return len(rows)


def _metric_summary(values: List[float]) -> Dict[str, Optional[float]]:
    if not values:
        return {"mean": None, "median": None, "p95": None, "max": None}
    arr = np.asarray(values, dtype=np.float64)
    return {
        "mean": float(np.mean(arr)),
        "median": float(np.median(arr)),
        "p95": float(np.percentile(arr, 95)),
        "max": float(np.max(arr)),
    }


class TrajectoryBridge:
    """Thread-safe raw/refined trajectory recorder with optional ROS publishing."""

    def __init__(
        self,
        enable_ros_pub: bool = False,
        frame_id: str = "camera_init",
        odom_topic: str = "/slam_2dgs/odom",
        path_topic: str = "/slam_2dgs/path",
    ) -> None:
        self._lock = threading.Lock()
        self._frame_id = str(frame_id)
        self._odom_topic = str(odom_topic)
        self._path_topic = str(path_topic)
        self._enable_ros_pub = bool(enable_ros_pub)
        self._ros_pub_active = False
        self._rospy = None
        self._odom_cls = None
        self._path_cls = None
        self._pose_stamped_cls = None
        self._odom_pub = None
        self._path_pub = None

        self._raw: Dict[Any, Tuple[float, np.ndarray, np.ndarray, int]] = {}
        self._refined: Dict[Any, Tuple[float, np.ndarray, np.ndarray, int]] = {}
        self._seq = 0
        self._stats_log: List[Dict[str, Any]] = []

        if self._enable_ros_pub:
            self._init_ros_publishers()

    def _init_ros_publishers(self) -> None:
        try:
            import rospy
            from geometry_msgs.msg import PoseStamped
            from nav_msgs.msg import Odometry, Path

            if not rospy.core.is_initialized() or rospy.is_shutdown():
                return
            self._rospy = rospy
            self._odom_cls = Odometry
            self._path_cls = Path
            self._pose_stamped_cls = PoseStamped
            self._odom_pub = rospy.Publisher(self._odom_topic, Odometry, queue_size=10)
            self._path_pub = rospy.Publisher(self._path_topic, Path, queue_size=2)
            self._ros_pub_active = True
        except Exception:
            self._ros_pub_active = False

    def _make_key(self, header_ts: float, uid: Optional[Any]) -> Any:
        return ("uid", uid) if uid is not None else ("ts", float(header_ts))

    def record_raw(
        self,
        header_ts: float,
        position_xyz: np.ndarray,
        quat_xyzw: np.ndarray,
        *,
        uid: Optional[Any] = None,
    ) -> None:
        """Record a pre-refinement odometry pose keyed by ``uid`` or ``header_ts``."""
        ts = float(header_ts)
        pos, quat = _normalize_pose(position_xyz, quat_xyzw)
        key = self._make_key(ts, uid)
        with self._lock:
            self._seq += 1
            self._raw[key] = (ts, pos, quat, self._seq)

    def record_refined(
        self,
        header_ts: float,
        position_xyz: np.ndarray,
        quat_xyzw: np.ndarray,
        *,
        uid: Optional[Any] = None,
        stats: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Record/update a refined pose and optionally publish ROS odom + path."""
        ts = float(header_ts)
        pos, quat = _normalize_pose(position_xyz, quat_xyzw)
        key = self._make_key(ts, uid)
        with self._lock:
            self._seq += 1
            self._refined[key] = (ts, pos, quat, self._seq)
            if isinstance(stats, dict):
                self._stats_log.append(dict(stats))
            publish_rows = _sorted_unique_rows(self._refined) if self._ros_pub_active else None

        if publish_rows is not None:
            self._publish_ros(ts, pos, quat, publish_rows)

    def _publish_ros(
        self,
        header_ts: float,
        pos: np.ndarray,
        quat: np.ndarray,
        path_rows: List[Tuple[float, np.ndarray, np.ndarray]],
    ) -> None:
        if not self._ros_pub_active or self._rospy is None:
            return
        try:
            if self._rospy.is_shutdown():
                return
            stamp = self._rospy.Time.from_sec(float(header_ts))

            odom = self._odom_cls()
            odom.header.stamp = stamp
            odom.header.frame_id = self._frame_id
            odom.pose.pose.position.x = float(pos[0])
            odom.pose.pose.position.y = float(pos[1])
            odom.pose.pose.position.z = float(pos[2])
            odom.pose.pose.orientation.x = float(quat[0])
            odom.pose.pose.orientation.y = float(quat[1])
            odom.pose.pose.orientation.z = float(quat[2])
            odom.pose.pose.orientation.w = float(quat[3])
            self._odom_pub.publish(odom)

            path_msg = self._path_cls()
            path_msg.header.stamp = stamp
            path_msg.header.frame_id = self._frame_id
            for r_ts, r_p, r_q in path_rows:
                ps = self._pose_stamped_cls()
                ps.header.stamp = self._rospy.Time.from_sec(float(r_ts))
                ps.header.frame_id = self._frame_id
                ps.pose.position.x = float(r_p[0])
                ps.pose.position.y = float(r_p[1])
                ps.pose.position.z = float(r_p[2])
                ps.pose.orientation.x = float(r_q[0])
                ps.pose.orientation.y = float(r_q[1])
                ps.pose.orientation.z = float(r_q[2])
                ps.pose.orientation.w = float(r_q[3])
                path_msg.poses.append(ps)
            self._path_pub.publish(path_msg)
        except Exception:
            pass

    def export(self, out_dir: str) -> Dict[str, Any]:
        """Write raw/refined TUM files and ``pose_refine_summary.json`` under ``out_dir``."""
        os.makedirs(out_dir, exist_ok=True)
        with self._lock:
            raw_rows = _sorted_unique_rows(self._raw)
            refined_rows = _sorted_unique_rows(self._refined)
            stats_copy = list(self._stats_log)

        raw_path = os.path.join(out_dir, "trajectory_raw_odom.tum")
        ref_path = os.path.join(out_dir, "trajectory_refined.tum")
        summary_path = os.path.join(out_dir, "pose_refine_summary.json")

        raw_n = _write_tum(raw_path, raw_rows)
        ref_n = _write_tum(ref_path, refined_rows)

        accepted = [s for s in stats_copy if bool(s.get("accepted"))]
        rejected = [s for s in stats_copy if not bool(s.get("accepted"))]
        d_trans = [float(s["delta_trans_m"]) for s in accepted if "delta_trans_m" in s and math.isfinite(float(s["delta_trans_m"]))]
        d_rot = [float(s["delta_rot_deg"]) for s in accepted if "delta_rot_deg" in s and math.isfinite(float(s["delta_rot_deg"]))]
        elapsed = [float(s["elapsed_ms"]) for s in stats_copy if "elapsed_ms" in s and math.isfinite(float(s["elapsed_ms"]))]
        l_before = [float(s["loss_before"]) for s in accepted if "loss_before" in s and math.isfinite(float(s["loss_before"]))]
        l_after = [float(s["loss_after"]) for s in accepted if "loss_after" in s and math.isfinite(float(s["loss_after"]))]

        n_calls = len(stats_copy)
        summary: Dict[str, Any] = {
            "schema": "pose-refine-summary-v1",
            "raw_count": raw_n,
            "refined_count": ref_n,
            "refine_calls": n_calls,
            "accepted_count": len(accepted),
            "rejected_count": len(rejected),
            "accept_rate": (float(len(accepted)) / float(n_calls)) if n_calls > 0 else 0.0,
            "delta_trans_m": _metric_summary(d_trans),
            "delta_rot_deg": _metric_summary(d_rot),
            "elapsed_ms": _metric_summary(elapsed),
            "loss_before_mean": float(np.mean(l_before)) if l_before else None,
            "loss_after_mean": float(np.mean(l_after)) if l_after else None,
            "ros_pub_requested": self._enable_ros_pub,
            "ros_pub_active": self._ros_pub_active,
            "raw_tum_path": raw_path,
            "refined_tum_path": ref_path,
        }
        with open(summary_path, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2, sort_keys=True)
            fh.write("\n")
        return summary
